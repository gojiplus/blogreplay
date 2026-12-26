"""Check one URL once per campaign. Preserve input order and lychee evidence."""

import csv
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path("audit/evidence")
CHECKS = ROOT / "checks"


def documents():
    for path in sorted((ROOT / "captures").glob("*.jsonl")):
        with path.open() as f:
            for line in f:
                if line.endswith("\n"):
                    yield json.loads(line)


def eligible(url):
    try:
        u = urlsplit(url)
        return (
            u.scheme in ("http", "https")
            and u.hostname
            and not u.username
            and u.port in (None, 80, 443)
            and not any(c.isspace() for c in url)
            and u.hostname not in {"statmodeling.stat.columbia.edu", "web.archive.org"}
            and not any(
                w in url.lower()
                for w in (
                    "unsubscribe",
                    "logout",
                    "access_token",
                    "password=",
                    "token=",
                    "signature=",
                )
            )
        )
    except ValueError:
        return False


def wordpress():
    for path in sorted(Path("data/wordpress").glob("*.json")):
        event = json.loads(path.read_text())
        if event.get("http") == 200:
            yield path, event


def targets():
    for path, event in wordpress():
        for post in event["posts"]:
            for link in post["links"]:
                yield link["target"]
    with (ROOT / "2004-anchors.csv").open() as f:
        yield from (r["target"] for r in csv.DictReader(f))
    for record in documents():
        for post in record.get("posts", []):
            for link in post["links"]:
                yield link["target"]


def run(batch):
    path = CHECKS / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path.mkdir(parents=True)
    (path / "input.txt").write_text("\n".join(batch) + "\n")
    args = [
        "lychee",
        "--no-progress",
        "-v",
        "--exclude-all-private",
        "--max-retries",
        "0",
        "--host-concurrency",
        "1",
        "--host-request-interval",
        "1s",
        "--timeout",
        "12",
        "--max-concurrency",
        "20",
        "--format",
        "json",
        "--output",
        "result.tmp",
        "input.txt",
    ]
    result = subprocess.run(args, cwd=path, capture_output=True)
    if result.returncode not in (0, 2):
        raise RuntimeError(result.stderr.decode()[-500:])
    report = json.loads((path / "result.tmp").read_text())
    meta = dict(
        command=args, checked_until=datetime.now(UTC).isoformat(), count=len(batch)
    )
    (path / "meta.json").write_text(json.dumps(meta) + "\n")
    (path / "result.tmp").rename(path / "result.json")
    print(path.name, len(batch), report["successful"], report["errors"], flush=True)


def main(size, limit):
    seen = set()
    for path in CHECKS.glob("*/result.json"):
        if "-v" not in json.loads(path.with_name("meta.json").read_text())["command"]:
            continue
        seen.update(path.with_name("input.txt").read_text().splitlines())
    for _ in range(limit):
        urls = list(
            dict.fromkeys(u for u in targets() if u not in seen and eligible(u))
        )
        if not urls:
            break
        # Interleave hosts so a popular destination never needs a burst.
        groups = {}
        for url in urls:
            groups.setdefault(urlsplit(url).hostname, []).append(url)
        batch = []
        while len(batch) < size and groups:
            for host in sorted(groups, key=lambda x: -len(groups[x])):
                batch.append(groups[host].pop(0))
                if not groups[host]:
                    del groups[host]
                if len(batch) == size:
                    break
        run(batch)
        seen.update(batch)
        time.sleep(1)


if __name__ == "__main__":
    import sys

    main(int(sys.argv[1]), int(sys.argv[2]))
