"""One invocation handles at most one entry, including recovery."""

import argparse
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import bluesky
import inventory

STATE = Path("data/state.json")


def checkpoint(state):
    temp = STATE.with_suffix(".tmp")
    temp.write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    temp.replace(STATE)
    subprocess.run(
        ["git", "commit", "-m", "Checkpoint replay", "--", str(STATE)], check=True
    )
    subprocess.run(["git", "push", "origin", "HEAD:main"], check=True)


def position(posts, url):
    for i, post in enumerate(posts):
        if post["url"] == url:
            return i
    raise ValueError(f"Missing permalink: {url}")


def slot(when):
    return int(when.timestamp()) // (8 * 3600)


def run(
    posts,
    state,
    now,
    *,
    start=None,
    after=None,
    publisher=None,
    save=checkpoint,
    adapter=bluesky,
):
    log = state["log"]
    pending = state["pending"]
    if state["start"]:
        if start or after:
            raise ValueError("Starting options require fresh state")
        i = position(posts, state["start"])
        for entry in log:
            if (
                i >= len(posts)
                or posts[i]["url"] != entry["url"]
                or posts[i]["id"] != entry["id"]
            ):
                raise ValueError("Inventory changed within published history")
            i += 1
    else:
        if log or pending:
            raise ValueError("Missing start")
        i = 0
        if start:
            i = position(posts, start)
        elif after:
            i = position(posts, after) + 1
    if i == len(posts):
        if pending:
            raise ValueError("Pending post missing")
        print("Inventory exhausted")
        return
    post = posts[i]
    if pending:
        if pending["post"] != post:
            raise ValueError("Restore the pending inventory row")
        payload = pending["record"]
    else:
        payload = adapter.record(post, now)
    print(payload["text"])
    if publisher is None:
        return
    if log and slot(datetime.fromisoformat(log[-1]["confirmed"])) >= slot(now):
        print("Already handled this UTC slot")
        return
    bot = publisher()
    if state["account"] and state["account"] != bot.did:
        raise ValueError("Wrong bot account")
    if not pending:
        state["account"] = bot.did
        state["start"] = state["start"] or post["url"]
        pending = state["pending"] = dict(post=post, key=adapter.tid(), record=payload)
        save(state)
    uri = bot.ensure(pending["key"], payload)
    log.append(
        dict(
            id=post["id"],
            url=post["url"],
            original=post["published"],
            replay=payload["createdAt"],
            confirmed=now.isoformat(),
            uri=uri,
        )
    )
    state["pending"] = None
    save(state)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--publish", action="store_true")
    point = parser.add_mutually_exclusive_group()
    point.add_argument("--start")
    point.add_argument("--after")
    args = parser.parse_args()
    if args.publish and os.getenv("GITHUB_ACTIONS") != "true":
        parser.error("Live runs use the serialized Actions workflow")
    run(
        inventory.read(),
        json.loads(STATE.read_text(encoding="utf8")),
        datetime.now(UTC),
        start=args.start,
        after=args.after,
        publisher=bluesky.Bluesky if args.publish else None,
    )
