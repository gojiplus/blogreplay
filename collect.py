"""Bounded StatModeling backfill. One WordPress page per scheduled run."""

import json
from datetime import UTC, datetime
from pathlib import Path
from time import time
from urllib.parse import parse_qsl, urlsplit

import httpx
from bs4 import BeautifulSoup

from history.captures import links
from inventory import STATMODELING, normalize, page_of_posts, read, write

PROGRESS = Path("data/collection.json")


def collect():
    state = json.loads(PROGRESS.read_text())
    if state["status"] != "ready" or time() < state["next_request"]:
        print(state)
        return
    posts = read()
    previous = [p for p in posts if p["published"] >= "2005"]
    page = state["page"]
    if len(previous) != 100 * (page - 1):
        raise ValueError("Inventory disagrees with collection progress")
    state.update(status="paused", next_request=int(time()) + 3601)
    PROGRESS.write_text(json.dumps(state, indent=2) + "\n")
    folder = Path("data/wordpress")
    folder.mkdir(exist_ok=True)
    now = datetime.now(UTC)
    path = folder / (now.strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    event = dict(page=page, observed=now.isoformat(), posts=[])

    def inspect(post, body):
        parsed = BeautifulSoup(body, "lxml")
        citations = []
        for link in links(parsed, post["url"]):
            keys = {k.lower() for k, v in parse_qsl(urlsplit(link["target"]).query)}
            if keys.intersection(
                {
                    "sessionid",
                    "sig",
                    "token",
                    "auth",
                    "access_token",
                    "signature",
                    "password",
                    "key",
                    "email",
                }
            ):
                event["redacted_links"] = event.get("redacted_links", 0) + 1
                continue
            citations.append(link)
        event["posts"].append(dict(**post, links=citations))

    def observe(response):
        event.update(
            source=str(response.request.url),
            http=response.status_code,
            retry_after=response.headers.get("retry-after"),
            count=response.headers.get("X-WP-Total"),
            pages=response.headers.get("X-WP-TotalPages"),
        )

    try:
        with httpx.Client(timeout=45, event_hooks={"response": [observe]}) as client:
            rows, total, pages = page_of_posts(
                client,
                STATMODELING,
                page,
                inspect_post=inspect,
                after="2004-12-31T23:59:59",
                before="2026-12-26T00:00:00",
            )
    finally:
        with path.open("x") as f:
            json.dump(event, f, ensure_ascii=False)
            f.write("\n")
    if (
        not total
        or total != state.setdefault("total", total)
        or pages != (total + 99) // 100
    ):
        raise ValueError("WordPress totals changed")
    merged = normalize(posts + rows)
    if (
        not rows
        or min(p["published"] for p in rows) < posts[-1]["published"]
        or len(merged) != len(posts) + len(rows)
        or len(previous) + len(rows) != min(page * 100, total)
    ):
        raise ValueError("Missing, reordered or repeated posts")
    write(merged)
    state.update(page=page + 1, status="done" if page == pages else "ready")
    PROGRESS.write_text(json.dumps(state, indent=2) + "\n")


if __name__ == "__main__":
    collect()
