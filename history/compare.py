"""Review a Wayback comparison copy without saving the body or comments."""

import json
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from history.captures import clean, links
from history.report import AUDIT, ROOT, lookup, read

COMPARISONS = ROOT / "comparisons"


def compare(content, url, flags):
    soup = BeautifulSoup(content, "lxml", from_encoding="utf-8")
    blocks = soup.select(".post.type-post")
    if len(blocks) != 1:
        raise ValueError("No unique post")
    post = blocks[0]
    body = post.select_one(".postentry,.entry-content")
    title = post.select_one(".posttitle,.entry-title")
    canonical = soup.select_one('link[rel="canonical"]')
    if (
        not body
        or not title
        or not canonical
        or urlsplit(canonical["href"]).path != urlsplit(url).path
    ):
        raise ValueError("Post identity not confirmed")
    text = clean(body)
    domains = {urlsplit(a["target"]).hostname for a in links(body, url)}
    return dict(
        title=clean(title),
        canonical=canonical["href"],
        review=[
            dict(
                original_link=x["original_link"],
                domain_present=urlsplit(x["resolved_link"]).hostname in domains,
                anchor_present=x["anchor"].casefold() in text.casefold(),
            )
            for x in flags
        ],
    )


def main():
    COMPARISONS.mkdir(exist_ok=True)
    flags = read(AUDIT / "spam-links/by-post.csv")
    copies = lookup()
    done = set()
    for file in COMPARISONS.glob("*.jsonl"):
        for line in file.open():
            row = json.loads(line)
            if row.get("review"):
                done.add(row["snapshot"])
    file = COMPARISONS / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".jsonl")
    with file.open("x") as out, httpx.Client(timeout=35) as client:
        for url in dict.fromkeys(x["post_url"] for x in flags):
            items = [x for x in flags if x["post_url"] == url]
            copy = (
                copies.get(("revision", url), ("",))[0] or items[0]["comparison_copy"]
            )
            if not copy or copy in done:
                continue
            if urlsplit(copy).hostname != "web.archive.org":
                raise ValueError(copy)
            rec = dict(url=url, snapshot=copy, checked_at=datetime.now(UTC).isoformat())
            try:
                r = client.get(
                    copy.replace("/https://", "id_/https://").replace(
                        "/http://", "id_/http://"
                    )
                )
                rec["http"] = r.status_code
                if r.status_code == 200:
                    rec.update(compare(r.content, url, items))
                else:
                    rec["retry_after"] = r.headers.get("retry-after")
            except (httpx.HTTPError, ValueError) as e:
                rec["error"] = str(e)
            out.write(json.dumps(rec) + "\n")
            out.flush()
            if rec.get("http") in (403, 429, 503):
                break
            time.sleep(5)


if __name__ == "__main__":
    main()
