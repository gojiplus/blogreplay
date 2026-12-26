"""Check proposed captures on the archive host. Titles are evidence for review."""

import json
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from history.report import AUDIT, ROOT, read

PAGES = ROOT / "verification"


def inspect(client, link):
    url = link.replace("/https://", "id_/https://", 1).replace(
        "/http://", "id_/http://", 1
    )
    if urlsplit(url).netloc != "web.archive.org" or not url.startswith("https://"):
        raise ValueError("Not a Wayback link")
    obs = dict(snapshot=link, requested=url, checked_at=datetime.now(UTC).isoformat())
    try:
        with client.stream("GET", url) as r:
            obs.update(
                http=r.status_code,
                mime=r.headers.get("content-type", ""),
                location=r.headers.get("location"),
                retry_after=r.headers.get("retry-after"),
            )
            if r.status_code == 200:
                buf = bytearray()
                for chunk in r.iter_bytes(16384):
                    buf.extend(chunk)
                    if len(buf) >= 131072 or b"</title>" in buf.lower():
                        break
                if "html" in obs["mime"]:
                    title = BeautifulSoup(bytes(buf), "lxml").title
                    if title:
                        obs["title"] = " ".join(title.stripped_strings)[:250]
                elif buf.startswith(b"%PDF-"):
                    obs["format"] = "PDF"
    except httpx.HTTPError as e:
        obs["error"] = str(e)
    return obs


def main():
    PAGES.mkdir(exist_ok=True)
    seen = set()
    for file in PAGES.glob("*.jsonl"):
        for line in file.open():
            rec = json.loads(line)
            if rec.get("http") == 200:
                seen.add(rec["snapshot"])
    rows = read(AUDIT / "replacements/by-post.csv")
    file = PAGES / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".jsonl")
    with file.open("x") as out, httpx.Client(timeout=30) as client:
        for row in rows:
            url = row["new_link"]
            if not url or url in seen or row["verification"] != "unverified":
                continue
            result = inspect(client, url)
            out.write(json.dumps(result) + "\n")
            out.flush()
            seen.add(url)
            if "error" in result:
                break
            if result.get("http") in (401, 403, 429, 503) or result.get("retry_after"):
                break


if __name__ == "__main__":
    main()
