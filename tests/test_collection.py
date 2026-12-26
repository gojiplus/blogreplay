import csv
import json
from unittest.mock import Mock

import pytest

import collect
import inventory


def test_archive():
    posts = inventory.read()
    year = [p for p in posts if p["published"].startswith("2004")]
    assert len(year) == 55
    assert year[-1]["url"].endswith("/2004/12/31/a_day_late_and/")


def test_broken_links():
    year = [p for p in inventory.read() if p["published"].startswith("2004")]
    with open("audit/links.csv") as f:
        links = list(csv.DictReader(f))
    with open("audit/broken-links/checks.csv") as f:
        results = list(csv.DictReader(f))
    assert {x["post"] for x in links} <= {p["url"] for p in year}
    assert {x["target"] for x in links} == {x["target"] for x in results}
    assert len(links) == 71 and len(results) == 69
    assert sum(x["http"] == "404" for x in results) == 6


def test_backfill(tmp_path, monkeypatch):
    first = inventory.read()[0]
    monkeypatch.chdir(tmp_path)
    inventory.CSV.parent.mkdir()
    inventory.write([first])
    progress = collect.PROGRESS
    progress.write_text(json.dumps(dict(status="ready", page=1, next_request=0)))
    rows = [
        dict(
            id=str(i),
            title="Example",
            published="2005-01-01T12:00",
            url=f"https://example.org/{i}",
        )
        for i in range(101)
    ]
    fetch = Mock(side_effect=[(rows[:100], 101, 2), (rows[100:], 101, 2)])
    monkeypatch.setattr(collect, "page_of_posts", fetch)
    monkeypatch.setattr(collect, "time", lambda: 100)
    with pytest.warns(UserWarning):
        collect.collect()
    collect.collect()
    assert fetch.call_count == 1
    monkeypatch.setattr(collect, "time", lambda: 4000)
    with pytest.warns(UserWarning):
        collect.collect()
    assert json.loads(progress.read_text())["status"] == "done"
    with pytest.warns(UserWarning):
        assert len(inventory.read()) == 102


def test_denied(tmp_path, monkeypatch):
    first = inventory.read()[0]
    monkeypatch.chdir(tmp_path)
    inventory.CSV.parent.mkdir()
    inventory.write([first])
    collect.PROGRESS.write_text(
        json.dumps(dict(status="ready", page=1, next_request=0))
    )
    fetch = Mock(side_effect=PermissionError)
    monkeypatch.setattr(collect, "page_of_posts", fetch)
    with pytest.raises(PermissionError):
        collect.collect()
    collect.collect()
    fetch.assert_called_once()
    assert inventory.read() == [first]
    assert json.loads(collect.PROGRESS.read_text())["status"] == "paused"


def test_editorial_review():
    with open("audit/links.csv") as f:
        links = {(r["post"], r["target"]) for r in csv.DictReader(f)}
    with open("audit/spam-links/review.csv") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 11 and len({r["post"] for r in rows}) == 7
    assert all((r["post"], r["target"]) in links for r in rows)


def test_replacement_candidates():
    with open("audit/links.csv") as f:
        targets = {r["target"] for r in csv.DictReader(f)}
    with open("audit/replacements/candidates.csv") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 15
    for row in rows:
        assert row["target"] in targets
        assert row["archive_candidate"].startswith("https://web.archive.org/web/")
        assert row["status"] in {
            "unverified",
            "page title matched",
            "PDF title and four authors matched",
        }


def test_wordpress_evidence(monkeypatch, tmp_path):
    import httpx

    first = inventory.read()[0]
    monkeypatch.chdir(tmp_path)
    inventory.CSV.parent.mkdir()
    inventory.write([first])
    collect.PROGRESS.write_text(
        json.dumps(dict(status="ready", page=1, next_request=0))
    )

    def reply(request):
        assert request.url.params["_fields"] == "id,date,title,link,content.rendered"
        return httpx.Response(
            200,
            headers={"X-WP-Total": "1", "X-WP-TotalPages": "1"},
            json=[
                dict(
                    id=123,
                    title={"rendered": "A &amp; B"},
                    link="https://example.org/a/",
                    date="2005-01-01T10:00:00",
                    content={
                        "rendered": "<p>Leave out this sentence. "
                        '<a href="https://external.org/a">citation</a></p>'
                    },
                )
            ],
        )

    client = httpx.Client
    monkeypatch.setattr(
        collect.httpx,
        "Client",
        lambda **opts: client(transport=httpx.MockTransport(reply), **opts),
    )
    with pytest.warns(UserWarning):
        collect.collect()
    raw = next(collect.Path("data/wordpress").glob("*.json")).read_text()
    event = json.loads(raw)
    assert "Leave out" not in raw
    assert event["posts"][0]["links"][0]["anchor"] == "citation"
    assert event["http"] == 200 and event["posts"][0]["title"] == "A & B"
