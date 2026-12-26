"""Find earlier versions and candidate citations. Preserve API responses."""

import csv
import json
import sys
import time
from datetime import UTC, datetime

import httpx

from history.check import ROOT, documents

REVIEW = ROOT / "editorial.csv"
LOOKUPS = ROOT / "availability"


def queries():
    with REVIEW.open() as f:
        ids = {row["id"] for row in csv.DictReader(f)}
    for record in documents():
        for post in record.get("posts", []):
            if post["id"] in ids:
                yield ("revision", post["url"], "20130101")
    with (ROOT.parent / "spam-links/review.csv").open() as f:
        for post in csv.DictReader(f):
            if not post["comparison_copy"]:
                yield "revision", post["post"], "20130101"


def citations():
    seen = set()
    with (ROOT.parent / "replacements/by-post.csv").open() as f:
        for row in csv.DictReader(f):
            u = row["resolved_link"]
            if u in seen or row["new_link"] or row["category"] == "malformed hostname":
                continue
            seen.add(u)
            yield "citation", u, row["published"][:10].replace("-", "")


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
        for purpose, url, date in dict.fromkeys(q for q in queue if q):
            if (url, date) in done:
                continue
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
                if r.is_success:
                    rec["response"] = r.json()
                else:
                    rec["retry_after"] = r.headers.get("retry-after")
            except (httpx.HTTPError, ValueError) as e:
                rec["error"] = str(e)
            out.write(json.dumps(rec) + "\n")
            out.flush()
            if rec.get("http") in (403, 429, 503):
                break
            time.sleep(1.5)


if __name__ == "__main__":
    run(citations() if "--citations" in sys.argv else queries())
