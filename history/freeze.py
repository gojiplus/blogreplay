"""Make a timestamped, private, reproducible copy of the audit."""

import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from history.report import read


def files():
    for root in ("history", "data", "tests", "audit"):
        for path in Path(root).rglob("*"):
            if (
                not path.is_file()
                or "runs" in path.parts
                or "__pycache__" in path.parts
            ):
                continue
            if path.suffix not in (
                ".py",
                ".csv",
                ".txt",
                ".json",
                ".jsonl",
                ".gz",
                ".md",
            ):
                continue
            if "checks" in path.parts and not path.with_name("result.json").exists():
                continue
            if path.name == "by-post.csv" or path.name in (
                "observed.csv",
                "unresolved.csv",
            ):
                continue
            yield path
    for p in [
        "README.md",
        "inventory.py",
        "collect.py",
        "bluesky.py",
        "replay.py",
        "requirements.txt",
    ]:
        yield Path(p)


def validate(folder):
    posts = read(folder / "data/observed.csv")
    links = read(folder / "audit/broken-links/by-post.csv")
    spam = read(folder / "audit/spam-links/by-post.csv")
    repairs = read(folder / "audit/replacements/by-post.csv")
    sources = {p["post_url"] for p in posts}
    if len(sources) != len(posts):
        raise ValueError("Duplicate post URL")

    def keys(rows):
        return {(r["post_url"], r["link_number"], r["original_link"]) for r in rows}

    refs = keys(links)
    if len(refs) != len(links) or any(r["post_url"] not in sources for r in links):
        raise ValueError("Missing post or duplicate citation")
    if keys(spam) & keys(repairs) or (keys(spam) | keys(repairs)) - refs:
        raise ValueError("Ambiguous citation")
    for row in links:
        if row["check_record"]:
            path, key, line = row["check_record"].split(":")
            inputs = (folder / path).with_name("input.txt").read_text().splitlines()
            if inputs[int(line) - 1] != row["resolved_link"]:
                raise ValueError("Wrong check record")
    for row in repairs:
        if row["new_link"] and not row["evidence"]:
            raise ValueError("Missing evidence")


def freeze():
    root = Path("audit/runs")
    root.mkdir(exist_ok=True, mode=0o700)
    out = root / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".zip")
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        tmp = Path(scratch)
        for src in files():
            dest = tmp / src
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = src.read_bytes()
            if src.suffix == ".jsonl" and not data.endswith(b"\n"):
                data = data[: data.rfind(b"\n") + 1]
            dest.write_bytes(data)
        subprocess.run(
            [sys.executable, "-B", "-m", "history.report"], cwd=tmp, check=True
        )
        validate(tmp)
        paths = sorted(p for p in tmp.rglob("*") if p.is_file())
        manifest = tmp / "SHA256SUMS"
        manifest.write_text(
            "".join(
                f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(tmp)}\n"
                for p in paths
            )
        )
        temp = out.with_suffix(".tmp")
        with zipfile.ZipFile(temp, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in paths + [manifest]:
                archive.write(path, path.relative_to(tmp))
        with zipfile.ZipFile(temp) as archive:
            if archive.testzip():
                raise ValueError("Invalid archive")
        os.chmod(temp, 0o600)
        temp.rename(out)
    print(out)


if __name__ == "__main__":
    freeze()
