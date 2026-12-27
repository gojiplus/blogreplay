"""Find earlier versions and candidate citations. Preserve API responses."""

import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from itertools import batched

import httpx

from history.check import ROOT

REVIEW = ROOT / "editorial.csv"
LOOKUPS = ROOT / "availability"


def versions(url):
    yield "revision", url, "20130101"
    if url.split("/")[3] < "2019":
        old = url.replace(
            "https://statmodeling.stat.columbia.edu", "http://andrewgelman.com"
        )
        yield "legacy", old, "20160101"
        if url.split("/")[3] < "2013":
            yield "monthly", "/".join(
                old.split("/")[:5] + old.split("/")[6:]
            ), "20121201"


def queries():
    with (ROOT.parent / "spam-links/by-post.csv").open() as f:
        for row in csv.DictReader(f):
            if row["comparison_result"] != "anchor and domain absent":
                yield from versions(row["post_url"])


def citations():
    seen = set()
    with (ROOT.parent / "replacements/by-post.csv").open() as f:
        for row in csv.DictReader(f):
            u = row["resolved_link"]
            if u in seen or row["new_link"] or row["category"] == "malformed hostname":
                continue
            seen.add(u)
            yield "citation", u, row["published"][:10].replace("-", "")


def lookup_one(client, purpose, url, date):
    rec = dict(
        purpose=purpose,
        url=url,
        date=date,
        checked_at=datetime.now(UTC).isoformat(),
    )
    try:
        r = client.get(
            "https://archive.org/wayback/available",
            params={"url": url, "timestamp": date},
        )
        rec["http"] = r.status_code
        rec["retry_after"] = r.headers.get("retry-after")
        if r.is_success:
            rec["response"] = r.json()
    except (httpx.HTTPError, ValueError) as e:
        rec["error"] = str(e)
    return rec


def run(queue):
    LOOKUPS.mkdir(exist_ok=True)
    done = set()
    for file in LOOKUPS.glob("*.jsonl"):
        for line in file.open():
            rec = json.loads(line)
            if rec.get("response") and not rec["response"].get("error"):
                done.add((rec["url"], rec["date"]))
    file = LOOKUPS / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".jsonl")
    with file.open("x") as out, httpx.Client(timeout=30) as client:
        pending = (q for q in dict.fromkeys(queue) if (q[1], q[2]) not in done)
        with ThreadPoolExecutor(max_workers=3) as pool:
            for batch in batched(pending, 3):
                stop = False
                for future in as_completed(
                    [pool.submit(lookup_one, client, *q) for q in batch]
                ):
                    rec = future.result()
                    out.write(json.dumps(rec) + "\n")
                    out.flush()
                    if rec.get("http") in (401, 403, 429, 503) or rec.get(
                        "retry_after"
                    ):
                        stop = True
                if stop:
                    break


if __name__ == "__main__":
    run(citations() if "--citations" in sys.argv else queries())
