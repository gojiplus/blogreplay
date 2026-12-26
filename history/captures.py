"""Read public WARC ranges. Retain metadata and links only."""

import gzip
import json
import re
import sys
import time
from datetime import UTC, datetime
from io import BytesIO
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from warcio.archiveiterator import ArchiveIterator

from history.index import BASE, ROOT, fetch

OUT = ROOT.parent / "captures"
POST = re.compile(r"/20\d\d/\d\d/\d\d/[^/]+/?$")
DOMAIN = "statmodeling.stat.columbia.edu"
BLOGS = {DOMAIN, "andrewgelman.com", "www.andrewgelman.com"}


def clean(tag):
    return " ".join(tag.get_text(" ", strip=True).split())


def links(body, base):
    for n, a in enumerate(body.select("a[href]"), 1):
        raw = a["href"].strip()
        if not raw or raw.startswith("#"):
            continue
        try:
            target = urljoin(base, raw)
            parsed = urlsplit(target)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                continue
            if parsed.username or parsed.hostname in BLOGS:
                continue
        except ValueError:
            continue
        yield dict(number=n, href=raw, target=target, anchor=clean(a)[:200])


def parse(data, url):
    soup = BeautifulSoup(data, "lxml", from_encoding="utf-8")
    canonical = soup.select_one('link[rel="canonical"]')
    blocks = soup.select(".post.type-post")
    for block in blocks:
        title = block.select_one(".entry-title,.posttitle")
        body = block.select_one(".entry-content,.postentry")
        when = block.select_one("time.entry-date,.postdate")
        ident = re.search(
            r"post-(\d+)", block.get("id", "") + " " + " ".join(block.get("class", []))
        )
        if not all([body, title, when, ident]):
            continue
        link = title.find("a", href=True)
        if not link and len(blocks) == 1:
            link = canonical
        if not link:
            continue
        address = urljoin(url, link["href"])
        parsed = urlsplit(address)
        monthly = parsed.hostname in BLOGS - {DOMAIN} and re.fullmatch(
            r"/20\d\d/\d\d/[^/]+/?", parsed.path
        )
        if parsed.hostname not in BLOGS or not (monthly or POST.fullmatch(parsed.path)):
            continue
        raw = when.get("datetime", clean(when))
        if "datetime" in when.attrs:
            dt = datetime.fromisoformat(raw).replace(tzinfo=None)
        else:
            dt = datetime.strptime(raw.replace(".", ""), "%d %B %Y, %I:%M %p")
        if not parsed.path.startswith(
            dt.strftime("/%Y/%m/" if monthly else "/%Y/%m/%d/")
        ):
            continue
        yield dict(
            id=ident[1],
            url=address,
            title=clean(title),
            published=dt.isoformat(
                timespec="seconds" if "datetime" in when.attrs else "minutes"
            ),
            displayed=raw,
            links=list(links(body, address)),
        )


def choices():
    selected = {}
    for file in sorted(ROOT.glob("*.jsonl.gz")):
        with gzip.open(file) as f:
            for line in f:
                row = json.loads(line)
                u = urlsplit(row["url"])
                if u.hostname != DOMAIN:
                    continue
                if not POST.fullmatch(u.path) and not re.fullmatch(
                    r"/(?:20\d\d/(?:\d\d/)?)?(?:page/\d+/)?", u.path
                ):
                    continue
                if u.query and not u.query.startswith("replytocom="):
                    continue
                if row["ts"] > selected.get(u.path, {}).get("ts", ""):
                    selected[u.path] = row
    return sorted(selected.values(), key=lambda x: urlsplit(x["url"]).path)


def download(client, row):
    start = int(row["offset"])
    evidence = dict(
        url=row["url"],
        capture=row["ts"],
        digest=row["digest"],
        filename=row["filename"],
        offset=start,
        length=int(row["length"]),
        checked_at=datetime.now(UTC).isoformat(),
    )
    try:
        data = fetch(
            client, BASE + row["filename"], start, start + int(row["length"]) - 1
        )
        rec = next(ArchiveIterator(BytesIO(data)))
        if (
            rec.rec_headers.get_header("WARC-Target-URI") != row["url"]
            or rec.rec_type != "response"
        ):
            raise ValueError("Unexpected WARC record")
        evidence["posts"] = list(parse(rec.content_stream().read(), row["url"]))
        if not evidence["posts"]:
            evidence["error"] = "no complete post metadata"
    except httpx.HTTPStatusError as exc:
        evidence["http"] = exc.response.status_code
        evidence["retry_after"] = exc.response.headers.get("retry-after")
        evidence["error"] = str(exc)
    except (ValueError, httpx.HTTPError, StopIteration, OSError) as exc:
        evidence["error"] = f"{type(exc).__name__}: {exc}"
    return evidence


def main(limit):
    OUT.mkdir(parents=True, exist_ok=True)
    done = set()
    for f in OUT.glob("*.jsonl"):
        for line in f.open():
            record = json.loads(line)
            if record.get("posts"):
                done.add(record["digest"])
    queue = [r for r in choices() if r["digest"] not in done][:limit]
    print("pending", len(queue), flush=True)
    file = OUT / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".jsonl")
    with file.open("x") as f, httpx.Client(timeout=30) as client:
        for row in queue:
            result = download(client, row)
            f.write(json.dumps(result, ensure_ascii=False) + "\n")
            f.flush()
            if result.get("http") in {401, 403, 429, 503} or (
                "error" in result and "http" not in result and "posts" not in result
            ):
                raise SystemExit(
                    "Request stopped. Inspect last record before resuming."
                )
            time.sleep(2)


if __name__ == "__main__":
    main(int(sys.argv[1]))
