"""Read one blog's public metadata, in the blog's local time."""

import argparse
import csv
import html
import time
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx

CSV = Path("data/posts.csv")
FIELDS = ("id", "published", "title", "url")


def normalize(rows, gap_days=30):
    ids, urls = {}, {}
    for row in rows:
        if set(row) != set(FIELDS) or not all(
            row[k] and row[k].strip() for k in FIELDS
        ):
            raise ValueError("Expected nonempty id,published,title,url")
        stamp = datetime.fromisoformat(row["published"])
        if stamp.tzinfo or not row["published"].startswith(
            stamp.date().isoformat() + "T"
        ):
            raise ValueError("Use blog-local YYYY-MM-DDTHH:MM[:SS]")
        url = row["url"]
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ("https", "http")
            or not parsed.hostname
            or parsed.username is not None
            or any(c.isspace() or ord(c) < 32 for c in url)
        ):
            raise ValueError(f"Invalid URL: {url}")
        key = row["id"]
        if (key in ids and ids[key] != row) or (url in urls and urls[url] != key):
            raise ValueError(f"Conflicting ID or permalink: {key} {url}")
        ids[key] = row
        urls[url] = key
    posts = sorted(
        ids.values(), key=lambda p: (datetime.fromisoformat(p["published"]), p["id"])
    )
    if not posts:
        raise ValueError("Empty inventory")
    for a, b in zip(posts, posts[1:]):
        if datetime.fromisoformat(b["published"]) - datetime.fromisoformat(
            a["published"]
        ) > timedelta(days=gap_days):
            warnings.warn(f"Possible gap: {a['url']} to {b['url']}")
    return posts


def read(path=CSV, gap_days=30):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return normalize(csv.DictReader(f), gap_days)


STATMODELING = "https://statmodeling.stat.columbia.edu"


def page_of_posts(client, site, page, *, inspect_post=None, **window):
    endpoint = site.rstrip("/") + "/wp-json/wp/v2/posts"
    params = dict(
        status="publish",
        orderby="date",
        order="asc",
        per_page=100,
        _fields="id,date,title,link",
    )
    if inspect_post:
        params["_fields"] += ",content.rendered"
    response = client.get(endpoint, params=dict(params, page=page, **window))
    response.raise_for_status()
    count = int(response.headers["X-WP-Total"])
    pages = int(response.headers["X-WP-TotalPages"])
    rows = []
    for post in response.json():
        rows.append(
            dict(
                id=str(post["id"]),
                published=post["date"],
                title=html.unescape(post["title"]["rendered"]),
                url=post["link"],
            )
        )
        if inspect_post:
            inspect_post(rows[-1], post["content"]["rendered"])
    return rows, count, pages


def wordpress(site, gap_days=30, delay=2):
    if urlsplit(site).hostname == urlsplit(STATMODELING).hostname:
        delay = max(delay, 3600)
    rows = []
    with httpx.Client(timeout=30) as client:
        page = 1
        while True:
            batch, count, pages = page_of_posts(client, site, page)
            rows.extend(batch)
            if page == 1:
                expected = count, pages
            if (count, pages) != expected or not 1 <= page <= pages:
                raise ValueError("WordPress page totals changed")
            if page == pages:
                break
            page += 1
            time.sleep(delay)
    posts = normalize(rows, gap_days)
    if len(posts) != count or len(rows) != count:
        raise ValueError("Incomplete or overlapping WordPress pages")
    return posts


def write(posts):
    temp = CSV.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(posts)
    temp.replace(CSV)
    print(
        f"{len(posts)} posts, {posts[0]['published']} through {posts[-1]['published']}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--csv", type=Path)
    source.add_argument("--wordpress")
    parser.add_argument("--gap-days", type=int, default=30)
    parser.add_argument("--delay", type=int, default=2)
    args = parser.parse_args()
    posts = (
        read(args.csv, args.gap_days)
        if args.csv
        else wordpress(args.wordpress, args.gap_days, args.delay)
    )
    write(posts)
