"""Review a Wayback comparison copy without saving the body or comments."""

import json
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from history.captures import BLOGS, clean, links
from history.recover import versions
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
    # The month-only permalink must also agree on the displayed day.
    paths = [urlsplit(url).path]
    date = post.select_one(".postdate")
    if (
        date
        and canonical
        and urlsplit(canonical["href"]).hostname == "andrewgelman.com"
    ):
        published = datetime.strptime(
            clean(date).replace(".", ""), "%d %B %Y, %I:%M %p"
        )
        if paths[0].startswith(published.strftime("/%Y/%m/%d/")):
            paths.extend(
                urlsplit(u).path for kind, u, _ in versions(url) if kind == "monthly"
            )
    if (
        not body
        or not title
        or not canonical
        or urlsplit(canonical["href"]).hostname not in BLOGS
        or not clean(body)
        or urlsplit(canonical["href"]).path not in paths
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
                done.update(
                    (row["snapshot"], x["original_link"]) for x in row["review"]
                )
    file = COMPARISONS / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".jsonl")
    with file.open("x") as out, httpx.Client(timeout=35) as client:
        urls = dict.fromkeys(x["post_url"] for x in flags)
        for url in sorted(
            urls,
            key=lambda u: -sum(
                x["post_url"] == u
                and x["comparison_result"] != "anchor and domain absent"
                for x in flags
            ),
        ):
            items = [x for x in flags if x["post_url"] == url]
            if all(x["comparison_result"] == "anchor and domain absent" for x in items):
                continue
            options = [copies.get((kind, u), ("",))[0] for kind, u, _ in versions(url)]
            options.extend(x["comparison_copy"] for x in items)
            cutoff = items[0]["observed"].replace("-", "")[:8]
            copy = min(
                (s for s in options if s and s.split("/")[4][:8] < cutoff), default=""
            )
            if not copy or all((copy, x["original_link"]) in done for x in items):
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
            if (
                rec.get("http") in (401, 403, 429, 503)
                or rec.get("retry_after")
                or "http" not in rec
            ):
                break
            time.sleep(2)


if __name__ == "__main__":
    main()
