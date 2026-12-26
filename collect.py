"""Bounded StatModeling backfill. One WordPress page per scheduled run."""

import json
from pathlib import Path
from time import time

import httpx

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
    with httpx.Client(timeout=45) as client:
        rows, total, pages = page_of_posts(
            client,
            STATMODELING,
            page,
            after="2004-12-31T23:59:59",
            before="2026-12-26T00:00:00",
        )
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
