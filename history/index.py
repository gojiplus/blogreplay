"""Locate public blog captures in Common Crawl's sorted CDXJ indexes."""

import gzip
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path("audit/evidence/index")
HOST = "edu,columbia,stat,statmodeling)"
BASE = "https://data.commoncrawl.org/"


def fetch(client, url, start, end):
    with client.stream("GET", url, headers={"Range": f"bytes={start}-{end}"}) as r:
        r.raise_for_status()
        expected = f"bytes {start}-{end}/"
        if r.status_code != 206 or not r.headers["Content-Range"].startswith(expected):
            raise ValueError("Unexpected byte range")
        return r.read()


def index(client, crawl):
    base = f"{BASE}cc-index/collections/CC-MAIN-{crawl}/indexes/"
    url = base + "cluster.idx"
    high = int(client.head(url).raise_for_status().headers["Content-Length"])
    last = high - 1
    low = 0
    # The public index API timed out. Binary search avoids downloading the
    # full monthly index just to locate the block preceding one host.
    while high - low > 500000:
        pos = (high + low) // 2
        key = fetch(client, url, pos, pos + 8191).splitlines()[1].decode().split(" ")[0]
        if key < HOST:
            low = pos
        else:
            high = pos
    lines = fetch(
        client, url, max(0, low - 65536), min(last, high + 65536)
    ).splitlines()[1:-1]
    entries = [line.decode().split("\t") for line in lines]
    start = max(i for i, row in enumerate(entries) if row[0] < HOST)
    if entries[-1][0] < HOST or entries[-1][0].startswith(HOST):
        raise ValueError("Incomplete cluster window")
    for key, fn, offset, size, *_ in entries[start:]:
        if key > HOST and not key.startswith(HOST):
            break
        block = fetch(client, base + fn, int(offset), int(offset) + int(size) - 1)
        for line in gzip.decompress(block).decode().splitlines():
            if line.startswith(HOST):
                _, ts, j = line.split(" ", 2)
                item = json.loads(j)
                if item.get("status") == "200" and item.get("mime") == "text/html":
                    yield dict(
                        item,
                        ts=ts,
                        source=base + fn,
                        observed_at=datetime.now(UTC).isoformat(),
                    )


def main(crawls):
    ROOT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=45) as client:
        for crawl in crawls:
            out = ROOT / (crawl + ".jsonl.gz")
            if out.exists():
                continue
            temp = out.with_suffix(".tmp")
            try:
                rows = list(index(client, crawl))
                with gzip.open(temp, "wt", encoding="utf8") as f:
                    for row in rows:
                        f.write(json.dumps(row) + "\n")
                temp.replace(out)
                print(crawl, len(rows), flush=True)
            except (httpx.HTTPError, ValueError, KeyError, IndexError, OSError) as e:
                print(crawl, str(e)[:180], flush=True)
                if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in {
                    401,
                    403,
                    429,
                    503,
                }:
                    raise


if __name__ == "__main__":
    main(sys.argv[1:])
