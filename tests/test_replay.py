import json
import re
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
import regex
from atproto import models
from atproto.exceptions import BadRequestError

import bluesky
import inventory
import replay

NOW = datetime(2026, 1, 1, 1, tzinfo=UTC)
POSTS = inventory.read()[:3]


def test_source_order():
    assert [
        (p["published"], p["url"].split("/")[-2])
        for p in inventory.normalize(reversed(POSTS))
    ] == [
        ("2004-10-12T16:47", "a_weblog_for_re"),
        ("2004-10-13T13:27", "the_electoral_c"),
        ("2004-10-13T17:02", "why_its_rationa"),
    ]
    assert (
        bluesky.record(POSTS[2], NOW)["text"]
        == "2004-10-13 · Why it’s rational to vote\n" + POSTS[2]["url"]
    )


def test_ties_duplicates_gaps():
    a, b, c = POSTS
    tied = dict(b, published=a["published"])
    assert inventory.normalize([tied, a, a]) == [a, tied]
    for conflict in (
        dict(a, id="other"),
        dict(a, url=c["url"]),
        dict(a, title="changed"),
    ):
        with pytest.raises(ValueError):
            inventory.normalize([a, conflict])
    with pytest.warns(UserWarning, match="gap"):
        inventory.normalize([a, dict(c, published="2005-01-01T00:00")])


def test_pages(monkeypatch):
    def get(self, url, params):
        assert params["_fields"] == "id,date,title,link"
        i = params["page"] - 1
        row = dict(
            id=i,
            date=POSTS[i]["published"],
            title={"rendered": "A &amp; B"},
            link=POSTS[i]["url"],
        )
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            headers={"X-WP-Total": count, "X-WP-TotalPages": "2"},
            json=[row],
        )

    monkeypatch.setattr(httpx.Client, "get", get)
    monkeypatch.setattr(inventory.time, "sleep", lambda n: None)
    count = "2"
    assert inventory.wordpress("https://example.org")[1]["title"] == "A & B"
    count = "3"
    with pytest.raises(ValueError, match="Incomplete"):
        inventory.wordpress("https://example.org")


@pytest.mark.parametrize("unit", ["a", "👩🏽‍🔬", "e\u0301", "🇺🇸"])
def test_limits(unit):
    post = dict(POSTS[0], title=unit * 500)
    result = bluesky.record(post, NOW)
    text = result["text"]
    assert len(regex.findall(r"\X", text)) <= 300 and len(text.encode()) <= 3000
    title = text.split(" · ")[1].splitlines()[0]
    assert title.endswith("…") and not title[:-1].replace(unit, "")
    facet = result["facets"][0]
    index = facet["index"]
    assert text.encode()[index["byteStart"] : index["byteEnd"]].decode() == post["url"]
    assert facet["features"][0]["uri"] == post["url"]
    with pytest.raises(ValueError):
        bluesky.record(dict(post, url=post["url"] + "x" * 300), NOW)


def test_tid(monkeypatch):
    monkeypatch.setattr(bluesky.time, "time_ns", lambda: int(NOW.timestamp()) * 10**9)
    key = bluesky.tid()
    assert re.fullmatch("[234567abcdefghij][a-z2-7]{12}", key)
    number = 0
    for char in key:
        number = number * 32 + "234567abcdefghijklmnopqrstuvwxyz".index(char)
    assert number >> 10 == int(NOW.timestamp() * 1e6)


@pytest.fixture
def state():
    return dict(account=None, start=None, pending=None, log=[])


def test_single_step(state):
    bot = Mock(did="bot")
    bot.ensure.return_value = "at://bot/post/key"

    def tick(hours, **kw):
        replay.run(
            POSTS,
            state,
            NOW + timedelta(hours=hours),
            publisher=lambda: bot,
            save=lambda s: None,
            **kw,
        )

    tick(0, after=POSTS[0]["url"])
    tick(1)
    assert [e["id"] for e in state["log"]] == [POSTS[1]["id"]]
    tick(80)
    tick(88)
    assert bot.ensure.call_count == 2
    assert state["log"][-1]["url"] == POSTS[2]["url"]


def test_preview(state, capsys):
    before = deepcopy(state)
    replay.run(POSTS, state, NOW, start=POSTS[1]["url"])
    assert POSTS[1]["url"] in capsys.readouterr().out
    assert before == state
    with pytest.raises(ValueError):
        replay.run(POSTS, state, NOW, after="unknown")


def test_failed_push(state):
    bot = Mock(did="bot")
    with pytest.raises(OSError):
        replay.run(
            POSTS, state, NOW, publisher=lambda: bot, save=Mock(side_effect=OSError)
        )
    bot.ensure.assert_not_called()


def test_lost_response(state):
    bot = object.__new__(bluesky.Bluesky)
    bot.did = "did:plc:example"
    bot.repo = Mock()
    missing = BadRequestError(
        SimpleNamespace(content=SimpleNamespace(error="RecordNotFound"))
    )
    bot.repo.get_record.side_effect = missing
    disk = []

    def save(s):
        disk.append(json.dumps(s))

    def lost(data):
        pending = json.loads(disk[-1])["pending"]
        assert data.rkey == pending["key"]
        wire = data.model_dump(mode="json", by_alias=True, exclude_none=True)["record"]
        assert wire == pending["record"]
        bot.repo.get_record.side_effect = None
        bot.repo.get_record.return_value = models.ComAtprotoRepoGetRecord.Response(
            uri=f"at://{bot.did}/{bluesky.POST}/{data.rkey}", cid="cid", value=wire
        )
        raise TimeoutError

    bot.repo.create_record.side_effect = lost
    with pytest.raises(TimeoutError):
        replay.run(POSTS, state, NOW, publisher=lambda: bot, save=save)
    assert not json.loads(disk[-1])["log"]
    replay.run(
        POSTS,
        json.loads(disk[-1]),
        NOW + timedelta(days=2),
        publisher=lambda: bot,
        save=save,
    )
    assert (
        bot.repo.get_record.call_args_list[0] == bot.repo.get_record.call_args_list[1]
    )
    bot.repo.create_record.assert_called_once()
    final = json.loads(disk[-1])
    assert not final["pending"] and len(final["log"]) == 1
    assert final["log"][0]["replay"] == NOW.isoformat()
    bot.repo.get_record.return_value.value.text = "collision"
    with pytest.raises(ValueError, match="Different record"):
        replay.run(POSTS, json.loads(disk[0]), NOW, publisher=lambda: bot, save=save)


def test_git_recovery(tmp_path, monkeypatch, state):
    import subprocess

    monkeypatch.chdir(tmp_path)

    def git(*args):
        return subprocess.check_output(["git", *args], text=True)

    git("init", "--bare", "-b", "main", "remote")
    git("init", "-b", "main", "runner")
    monkeypatch.chdir(tmp_path / "runner")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.org")
    git("config", "commit.gpgsign", "false")
    git("remote", "add", "origin", str(tmp_path / "remote"))
    replay.STATE.parent.mkdir()
    replay.STATE.write_text(json.dumps(state))
    git("add", str(replay.STATE))
    git("commit", "-m", "initial")

    def remote():
        return json.loads(git("--git-dir=../remote", "show", "main:data/state.json"))

    bot = Mock(did="did:plc:test")

    def interrupted(key, payload):
        assert remote()["pending"] == dict(key=key, post=POSTS[0], record=payload)
        raise TimeoutError

    bot.ensure.side_effect = interrupted
    with pytest.raises(TimeoutError):
        replay.run(POSTS, state, NOW, publisher=lambda: bot)
    key = remote()["pending"]["key"]
    bot.ensure.side_effect = None
    bot.ensure.return_value = f"at://{bot.did}/{bluesky.POST}/{key}"
    replay.run(POSTS, remote(), NOW, publisher=lambda: bot)
    assert remote()["pending"] is None
    assert remote()["log"][0]["uri"] == bot.ensure.return_value


def test_sdk_http(monkeypatch):
    from atproto import Client

    bot = object.__new__(bluesky.Bluesky)
    bot.did = "did:plc:example"
    bot.repo = Client().com.atproto.repo
    key = bluesky.tid()
    payload = bluesky.record(POSTS[2], NOW)
    uri = f"at://{bot.did}/{bluesky.POST}/{key}"
    calls = []

    def respond(self, request, **kwargs):
        calls.append(request.url.path.split(".")[-1])
        if len(calls) == 1:
            return httpx.Response(
                400,
                json={"error": "RecordNotFound", "message": "missing"},
                request=request,
            )
        result = dict(uri=uri, cid="cid")
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["rkey"] == key and body["record"] == payload
        else:
            result["value"] = payload
        return httpx.Response(200, json=result, request=request)

    monkeypatch.setattr(httpx.Client, "send", respond)
    assert bot.ensure(key, payload) == uri
    assert bot.ensure(key, payload) == uri
    assert calls == ["getRecord", "createRecord", "getRecord"]
