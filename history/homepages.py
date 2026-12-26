"""Sample overlapping archived homepages across years, retaining link evidence."""

import json
import re
import subprocess
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx

from history.captures import BLOGS, DOMAIN, OUT, POST, parse
from history.check import ROOT, documents


def queue():
    seen = {
        row["digest"]
        for row in documents()
        if row.get("posts") or row.get("http") == 302
    }
    years = defaultdict(list)
    for path in sorted(ROOT.glob("wayback-*.json")):
        for stamp, url, digest in reversed(json.loads(path.read_text())[1:]):
            if urlsplit(url).hostname not in BLOGS or urlsplit(url).path not in (
                "",
                "/",
            ):
                continue
            url = url.rstrip("/") + "/" if not urlsplit(url).path else url
            day = datetime.strptime(stamp[:8], "%Y%m%d")
            rows = years[day.year]
            if rows and (rows[-1][0] - day).days < 9:
                continue
            rows.append((day, stamp, url, digest))
    # Spread partial runs across the calendar instead of filling December first.
    for rows in years.values():
        rows.sort(key=lambda row: row[0].day)
    for i in range(max(map(len, years.values()), default=0)):
        for year in sorted(years, reverse=True):
            if i < len(years[year]):
                _, stamp, url, digest = years[year][i]
                if digest not in seen:
                    yield stamp, url, digest
                    seen.add(digest)


def gaps(monthly=False):
    """Select untouched permalinks and monthly lists from saved CDX results."""
    from history.report import observations

    posts, _ = observations()
    known = {urlsplit(p["post_url"]).path for p in posts}
    seen = {r["digest"] for r in documents() if r.get("posts")}
    exception = ROOT / "untitled.json"
    if exception.exists():
        seen.add(json.loads(exception.read_text())["digest"])
    months = []
    years = defaultdict(list)
    for file in sorted(ROOT.glob("cdx-*.json")):
        for stamp, url, digest in json.loads(file.read_text())[1:]:
            u = urlsplit(url)
            if u.hostname != DOMAIN or u.query or digest in seen or u.path in known:
                continue
            if re.fullmatch(r"/20[0-9]{2}/[0-9]{2}/", u.path):
                months.append((stamp, url, digest))
            elif POST.fullmatch(u.path):
                years[u.path[1:5]].append((stamp, url, digest))
            seen.add(digest)
    if monthly:
        yield from months
        return
    for i in range(max(map(len, years.values()), default=0)):
        for year in sorted(years, key=lambda y: -len(years[y])):
            if i < len(years[year]):
                yield years[year][i]


def run(individual=False):
    OUT.mkdir(exist_ok=True, parents=True)
    path = OUT / datetime.now(UTC).strftime("home-%Y%m%dT%H%M%S%fZ.jsonl")
    todo = list(gaps()) if individual else list(gaps(monthly=True)) + list(queue())
    print("pages", len(todo), flush=True)
    failures = 0
    with httpx.Client(timeout=35) as client, path.open("x") as f:
        for n, (stamp, url, digest) in enumerate(todo, 1):
            snapshot = f"https://web.archive.org/web/{stamp}id_/{url}"
            row = dict(
                url=url,
                capture=stamp,
                digest=digest,
                snapshot=snapshot,
                checked_at=datetime.now(UTC).isoformat(),
            )
            try:
                r = client.get(snapshot)
                row.update(
                    http=r.status_code,
                    location=r.headers.get("location"),
                    retry_after=r.headers.get("retry-after"),
                )
                if r.status_code == 200:
                    if r.headers.get("memento-datetime"):
                        if (
                            parsedate_to_datetime(
                                r.headers["memento-datetime"]
                            ).strftime("%Y%m%d%H%M%S")
                            != stamp
                        ):
                            raise ValueError("Unexpected capture date")
                    row["posts"] = list(parse(r.content, url))
            except (httpx.HTTPError, ValueError) as exc:
                row["error"] = str(exc)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            failures = 0 if row.get("posts") or row.get("http") == 302 else failures + 1
            if (
                row.get("http") in {401, 403, 429, 503}
                or row.get("retry_after")
                or failures >= 5
            ):
                break
            if n % 50 == 0:
                subprocess.run([sys.executable, "-m", "history.report"])
            time.sleep(3)
    subprocess.run([sys.executable, "-m", "history.report"], check=True)
    if todo and (row.get("http") in {401, 403, 429, 503} or row.get("retry_after")):
        raise SystemExit("Archive unavailable. Inspect last response.")
    if failures >= 5:
        raise SystemExit("Five pages without usable metadata. Inspect responses.")


if __name__ == "__main__":
    run()
    if "--fill" in sys.argv:
        run(individual=True)
