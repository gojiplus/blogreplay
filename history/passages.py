"""Locate short restoration contexts without retaining post bodies."""

import json
import time
from datetime import UTC, datetime
from difflib import SequenceMatcher
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from history.captures import clean
from history.report import AUDIT, ROOT, read

OUT = ROOT / "passages"


def excerpt(old, new, anchor):
    # A changed paragraph or a repeated phrase is ambiguous. Require an
    # insertion with unchanged words on both sides and a unique anchor.
    a, b, key = old.split(), new.split(), anchor.split()
    if not key or anchor in old or new.count(anchor) != 1:
        return None
    blocks = SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    for left, right in zip(blocks, blocks[1:]):
        pos = left.a + left.size
        start = left.b + left.size
        if pos != right.a or min(left.size, right.size) < 5:
            continue
        if not any(
            b[j : j + len(key)] == key for j in range(start, right.b - len(key) + 1)
        ):
            continue
        context = " ".join(a[pos - 5 : pos + 5])
        if old.count(context) != 1:
            continue
        return dict(
            before=" ".join(a[pos - 5 : pos]),
            after=" ".join(a[pos : pos + 5]),
            inserted_words=right.b - start,
        )


def article(content, ident):
    soup = BeautifulSoup(content, "lxml", from_encoding="utf-8")
    blocks = soup.select(f"#post-{ident}.post.type-post")
    if len(blocks) != 1:
        raise ValueError("No unique matching WordPress ID")
    body = blocks[0].select_one(".entry-content,.postentry")
    if not body or body.select_one(".more-link"):
        raise ValueError("Missing or abbreviated post")
    return body


def fetch(client, url):
    if urlsplit(url).netloc != "web.archive.org" or not url.startswith("https://"):
        raise ValueError("Unexpected archive source")
    if "id_/" not in url:
        url = url.replace("/http://", "id_/http://", 1).replace(
            "/https://", "id_/https://", 1
        )
    response = client.get(url)
    response.raise_for_status()
    return response.content


def main():
    OUT.mkdir(exist_ok=True)
    rows = read(AUDIT / "spam-links/by-post.csv")
    done = {
        (r["source"], r["earlier"], r["post_id"])
        for p in OUT.glob("*.jsonl")
        for line in p.open()
        if (r := json.loads(line)).get("review")
    }
    file = OUT / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ.jsonl")
    with file.open("x") as out, httpx.Client(timeout=30) as client:
        for ident in dict.fromkeys(r["post_id"] for r in rows):
            items = [
                r
                for r in rows
                if r["post_id"] == ident
                and r["comparison_result"] == "anchor and domain absent"
            ]
            if not items or not ident.isdigit():
                continue
            src, early = items[0]["source"], items[0]["comparison_copy"]
            if (
                not src.startswith("https://web.archive.org/")
                or (src, early, ident) in done
            ):
                continue
            rec = dict(
                post_id=ident,
                source=src,
                earlier=early,
                checked_at=datetime.now(UTC).isoformat(),
            )
            stop = False
            try:
                old = clean(article(fetch(client, early), ident))
                new = article(fetch(client, src), ident)
                review = []
                for row in items:
                    if row["comparison_copy"] != early:
                        continue
                    anchors = [
                        a
                        for a in new.select("a[href]")
                        if a["href"].strip() == row["original_link"]
                        and clean(a) == row["anchor"]
                    ]
                    if len(anchors) == 1:
                        review.append(
                            dict(
                                original_link=row["original_link"],
                                match=excerpt(old, clean(new), row["anchor"]),
                            )
                        )
                rec["review"] = review
            except (ValueError, httpx.HTTPError) as e:
                rec["error"] = str(e)
                stop = isinstance(e, httpx.HTTPError) and (
                    not isinstance(e, httpx.HTTPStatusError)
                    or e.response.status_code not in (302, 404)
                )
            out.write(json.dumps(rec) + "\n")
            out.flush()
            if stop:
                break
            time.sleep(2)


if __name__ == "__main__":
    main()
