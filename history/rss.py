"""Extract dated leads and links from the public Daily R feed archive."""

import json
import subprocess
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from bs4 import BeautifulSoup

from history.captures import DOMAIN, links

REVISIONS = (
    "8df02ca83b03b28ddcd14fba0e487bdbd1c23733",
    "be1e2e8bd6f621d98d41ba8bac88e0ff32293beb",
)


def extract(stream):
    raw = stream.read(16384).split(b"\n---", 1)[0]
    if b"statmodeling.stat.columbia.edu/" not in raw.split(b"\ndescription:", 1)[0]:
        return
    entry = yaml.safe_load(raw)
    url = entry.get("linkTitle", "")
    if urlsplit(url).hostname != DOMAIN:
        return
    snippet = BeautifulSoup(str(entry.get("description", "")), "lxml")
    return dict(
        url=url,
        date=str(entry["date"]),
        title=entry["title"],
        links=list(links(snippet, url)),
    )


def collect(rev):
    out = Path("audit/evidence") / f"feed-{rev}.jsonl"
    if out.exists():
        return
    count = 0
    observed = datetime.now(UTC).isoformat()
    with subprocess.Popen(
        ["gh", "api", f"repos/yufree/daily/tarball/{rev}"], stdout=subprocess.PIPE
    ) as cmd, out.with_suffix(".tmp").open("w") as f:
        with tarfile.open(fileobj=cmd.stdout, mode="r|gz") as files:
            for item in files:
                if (
                    not item.isfile()
                    or "/content/post/" not in item.name
                    or not item.name.endswith(".md")
                ):
                    continue
                entry = extract(files.extractfile(item))
                if not entry:
                    continue
                row = dict(
                    **entry,
                    observed=observed,
                    commit=rev,
                    path=item.name.split("/", 1)[1],
                )
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                count += 1
        cmd.stdout.read()
        if cmd.wait() or not count:
            raise RuntimeError("Incomplete archive")
    out.with_suffix(".tmp").rename(out)
    print(rev, count, flush=True)


if __name__ == "__main__":
    for revision in REVISIONS:
        collect(revision)
