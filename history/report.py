"""Join observed citations to dated evidence. Offline and reproducible."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from history.captures import DOMAIN, POST, choices
from history.check import CHECKS, ROOT, documents, wordpress
from history.recover import LOOKUPS, REVIEW, versions

AUDIT = ROOT.parent


def read(path):
    with Path(path).open(newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    rows = list(rows)
    if not rows:
        raise ValueError(f"No rows for {path}")
    path = Path(path)
    temp = path.with_suffix(".tmp")
    with temp.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    temp.replace(path)
    print(path, len(rows))


def lookup():
    snapshots = {}
    for file in sorted(LOOKUPS.glob("*.jsonl")):
        for i, line in enumerate(file.open(), 1):
            q = json.loads(line)
            r = q.get("response", {})
            closest = r.get("archived_snapshots", {}).get("closest", {})
            link = closest.get("url", "").replace(
                "http://web.archive.org/", "https://web.archive.org/"
            )
            if not closest.get("available") or str(closest.get("status")) != "200":
                link = ""
            status = (
                "unverified"
                if link
                else (
                    "no snapshot returned"
                    if r and not r.get("error")
                    else "lookup failed"
                )
            )
            snapshots[q["purpose"], q["url"]] = (link, status, f"{file}:{i}")
    return snapshots


def url_key(url):
    u = urlsplit(url)
    return (
        u.scheme,
        (u.hostname or "").encode("idna"),
        u.port,
        unquote(u.path or "/"),
        unquote(u.query),
    )


def classify(code, final, original):
    if code in (404, 410):
        return "missing"
    if code in (401, 403, 429):
        return "access restricted"
    if not code or not 200 <= code < 300:
        return "inconclusive"
    if final:
        host = urlsplit(final).hostname
        # arXiv drops .pdf without changing the paper or its version.
        src, dst = urlsplit(original), urlsplit(final)
        if (
            src.hostname == host == "arxiv.org"
            and src.path.startswith("/pdf/")
            and src.path == dst.path + ".pdf"
            and src.query == dst.query
        ):
            return "same arXiv PDF path"
        if host in {"accounts.google.com", "login.microsoftonline.com"}:
            return "login page"
        if host in {"www.hugedomains.com", "www.networksolutions.com"}:
            return "wrong destination"
        if urlsplit(final).path in ("", "/") and urlsplit(original).path.strip("/"):
            return "review redirect"
        if urlsplit(original).path.lower().endswith(".pdf") and not urlsplit(
            final
        ).path.lower().endswith(".pdf"):
            return "review redirect"
    return "reachable"


def checks():
    for path in sorted(CHECKS.glob("*/result.json")):
        meta = json.loads(path.with_name("meta.json").read_text())
        inputs = path.with_name("input.txt").read_text().splitlines()
        report = json.loads(path.read_text())
        for key in ["success_map", "error_map", "timeout_map", "excluded_map"]:
            for item in report.get(key, {}).get("input.txt", []):
                line = item["span"]["line"]
                original = inputs[line - 1]
                status = item["status"]
                code = status.get("code")
                chain = item.get("redirects", {}).get("redirects", [])
                final = chain[-1]["url"] if chain else ""
                category = classify(code, final, original)
                if url_key(original) != url_key(item["url"]):
                    category = "check URL mismatch"
                yield original, dict(
                    category=category,
                    http=code or "",
                    redirect=final,
                    checked_by_utc=meta["checked_until"],
                    check_record=f"{path}:{key}:{line}",
                )


def observations():
    posts = {}
    with open("data/posts.csv") as f:
        for p in csv.DictReader(f):
            posts[p["url"]] = dict(
                post_id=p["id"],
                published=p["published"],
                post_title=p["title"],
                post_url=p["url"],
                source="data/posts.csv",
                observed="2026-12-25" if p["published"].startswith("2004") else "",
            )
    anchors = defaultdict(list)
    for a in read(ROOT / "2004-anchors.csv"):
        anchors[a["post"]].append(
            dict(
                number=a["link_number"],
                anchor=a["anchor"],
                href=a["target"],
                target=a["target"],
            )
        )
        posts[a["post"]]["source"] = a["source"]
    for path, event in wordpress():
        for p in event["posts"]:
            if p["url"] in posts:
                posts[p["url"]].update(source=str(path), observed=event["observed"])
                anchors[p["url"]] = p["links"]
    latest = {}
    for row in documents():
        for p in row.get("posts", []):
            path = urlsplit(p["url"]).path
            if not POST.fullmatch(path):
                day = p["published"][:10].replace("-", "/")
                path = f"/{day}/{path.strip('/').split('/')[-1]}/"
            url = "https://" + DOMAIN + path
            if url in posts or (url in latest and latest[url][0] >= row["capture"]):
                continue
            source = row.get("snapshot") or f"Common Crawl {row['digest']}"
            latest[url] = (row["capture"], source, p)
    for url, (stamp, source, p) in latest.items():
        posts[url] = dict(
            post_id=p["id"],
            published=p["published"],
            post_title=p["title"],
            post_url=url,
            source=source,
            original_post_url=p["url"],
            observed=stamp,
        )
        anchors[url] = p["links"]
    for post in posts.values():
        post.setdefault("original_post_url", post["post_url"])
        post["inferred_url"] = post["post_url"] != post["original_post_url"]
    ordered = sorted(posts.values(), key=lambda p: (p["published"], p["post_id"]))
    return ordered, anchors


def historical_links():
    """Retain every archived occurrence, including links omitted by later excerpts."""
    for row in documents():
        for post in row.get("posts", []):
            for a in post["links"]:
                yield dict(
                    post_id=post["id"],
                    published=post["published"],
                    post_title=post["title"],
                    original_post_url=post["url"],
                    capture=row["capture"],
                    source=row.get("snapshot") or row["url"],
                    digest=row["digest"],
                    link_number=a["number"],
                    anchor=a["anchor"],
                    original_link=a["href"],
                    resolved_link=a["target"],
                )


def comparisons():
    out = {}
    for path in sorted((ROOT / "comparisons").glob("*.jsonl")):
        for i, line in enumerate(path.open(), 1):
            data = json.loads(line)
            for item in data.get("review", []):
                if item["domain_present"]:
                    status = "same domain in capture"
                elif item["anchor_present"]:
                    status = "anchor remains without domain"
                else:
                    status = "anchor and domain absent"
                key = data["url"], item["original_link"]
                if (
                    key in out
                    and out[key][2].split("/")[4] <= data["snapshot"].split("/")[4]
                ):
                    continue
                out[key] = (
                    status,
                    f"{path}:{i}",
                    data["snapshot"],
                )
    return out


def build():
    posts, anchors = observations()
    write("data/observed.csv", posts)
    if any(documents()):
        write(AUDIT / "broken-links/all-captures.csv", historical_links())
    observed = {urlsplit(r["post_url"]).path for r in posts}
    pending = {}
    for x in choices():
        path = urlsplit(x["url"]).path
        if (
            path not in observed
            and len(path.strip("/").split("/")) == 4
            and path.split("/")[3].isdigit()
        ):
            pending[path] = dict(
                path=path,
                archive_capture=x["ts"],
                archive_digest=x["digest"],
                bluesky_post="",
            )
    for x in read("data/bluesky-links.csv"):
        path = urlsplit(x["url"]).path
        if path not in observed:
            pending.setdefault(
                path,
                dict(path=path, archive_capture="", archive_digest="", bluesky_post=""),
            )["bluesky_post"] = x["bluesky_post"]
    feeds = {}
    for file in sorted(ROOT.glob("feed-*.jsonl")):
        for line in file.open():
            feed = json.loads(line)
            path = urlsplit(feed["url"]).path
            if path in observed:
                continue
            pending.setdefault(
                path,
                dict(path=path, archive_capture="", archive_digest="", bluesky_post=""),
            )
            feeds[path] = feed
    copies = {}
    for file in sorted(ROOT.glob("cdx-*.json")):
        for i, (stamp, url, digest) in enumerate(json.loads(file.read_text())[1:], 2):
            u = urlsplit(url)
            if (
                u.hostname != DOMAIN
                or u.query
                or not POST.fullmatch(u.path)
                or u.path in observed
            ):
                continue
            pending.setdefault(
                u.path,
                dict(
                    path=u.path, archive_capture="", archive_digest="", bluesky_post=""
                ),
            )
            copies[u.path] = (
                f"https://web.archive.org/web/{stamp}id_/{url}",
                digest,
                f"{file}:{i}",
            )
    for path, row in pending.items():
        row["wayback_url"], row["wayback_digest"], row["wayback_source"] = copies.get(
            path, ("", "", "")
        )
        feed = feeds.get(path, {})
        row.update(
            post_url=feed.get("url", "https://statmodeling.stat.columbia.edu" + path),
            feed_title=feed.get("title", ""),
            feed_date=feed.get("date", ""),
            feed_source=(
                (
                    "https://github.com/yufree/daily/blob/"
                    + feed["commit"]
                    + "/"
                    + feed["path"]
                )
                if feed
                else ""
            ),
        )
    alias_counts = Counter(unquote(p).rstrip("/").casefold() for p in pending)
    for path, row in pending.items():
        row["possible_alias"] = alias_counts[unquote(path).rstrip("/").casefold()] > 1
    write("data/unresolved.csv", [pending[p] for p in sorted(pending)])
    checked = dict(checks())
    old = {r["target"]: r for r in read(AUDIT / "broken-links/checks.csv")}
    candidates = {r["target"]: r for r in read(AUDIT / "replacements/candidates.csv")}
    spam = {(r["post"], r["target"]): r for r in read(AUDIT / "spam-links/review.csv")}
    judgments = {(r["id"], r["number"], r["domain"]): r for r in read(REVIEW)}
    for decision in read(ROOT / "spam-review.csv"):
        key = (decision["id"], decision["number"], decision["domain"])
        judgments[key] = decision
    snapshots = lookup()
    with (ROOT / "2004-wayback.jsonl").open() as f:
        for i, line in enumerate(f, 1):
            u, code, label, location = json.loads(line)
            if code == 200 and label:
                candidates[u]["status"] = (
                    "image response" if label == "image/gif" else "page title checked"
                )
                candidates[u]["title"] = label
                candidates[u]["ref"] = f"audit/evidence/2004-wayback.jsonl:{i}"
    checked_copies = {}
    for f in sorted((ROOT / "verification").glob("*.jsonl")):
        for i, line in enumerate(f.open(), 1):
            rec = json.loads(line)
            checked_copies[rec["snapshot"]] = (rec, f"{f}:{i}")
    live = ROOT / "live-alternatives.jsonl"
    if live.exists():
        for i, line in enumerate(live.open(), 1):
            rec = json.loads(line)
            checked_copies[rec["url"]] = (rec, f"{live}:{i}")
    decisions = {
        (x["post_url"], x["original_link"], x["new_link"]): x
        for x in read(ROOT / "judgments.csv")
    }
    comparison = comparisons()
    citations = []
    repairs = []
    flagged = []
    for p in posts:
        url = p["post_url"]
        for a in anchors[url]:
            target = a["target"]
            original = old.get(target, {})
            test = checked.get(
                target,
                dict(
                    category="unchecked",
                    http="",
                    redirect="",
                    checked_by_utc="",
                    check_record="",
                ),
            )
            host = urlsplit(target).netloc
            if any(ch.isspace() for ch in host):
                test = dict(test, category="malformed hostname")
            row = dict(
                **p,
                link_number=a["number"],
                anchor=a["anchor"],
                original_link=a["href"],
                resolved_link=target,
                **test,
                prior_finding=original.get("finding", ""),
            )
            citations.append(row)
            review = judgments.get(
                (p["post_id"], str(a["number"]), urlsplit(target).hostname)
            ) or spam.get((url, target))
            if review:
                link, status, ref = snapshots.get(
                    ("revision", url), ("", "not checked", "")
                )
                observed, source, copy = comparison.get(
                    (url, a["href"]), ("not compared", "", "")
                )
                if copy:
                    ref = next(
                        (
                            snapshots[(k, u)][2]
                            for k, u, _ in versions(url)
                            if snapshots.get((k, u), ("",))[0] == copy
                        ),
                        source,
                    )
                    status = "compared"
                flagged.append(
                    dict(
                        **row,
                        topic=review.get("category", "commercial insertion"),
                        assessment=review["assessment"],
                        initial_assessment=review.get(
                            "initial_assessment", review["assessment"]
                        ),
                        reason=review.get("reason", ""),
                        reviewer=review.get("reviewer", ""),
                        reviewed_date_utc=review.get("reviewed_date_utc", ""),
                        comparison_copy=copy
                        or link
                        or review.get("comparison_copy", ""),
                        comparison_result=observed,
                        comparison_record=source,
                        lookup_result=status,
                        evidence=ref,
                    )
                )
                continue
            corrected = target.replace(host, host.replace(" ", ""), 1)
            if corrected != target and corrected in checked_copies:
                new = corrected
                status = "live page checked"
                ref = checked_copies[new][1]
            elif target in candidates:
                c = candidates[target]
                new, status, ref = (
                    c["archive_candidate"],
                    c["status"],
                    c.get("ref", "audit/replacements/candidates.csv"),
                )
            elif test["category"] in {
                "malformed hostname",
                "missing",
                "wrong destination",
                "review redirect",
            }:
                new, status, ref = snapshots.get(
                    ("citation", target), ("", "not checked", "")
                )
            else:
                continue
            record, record_ref = checked_copies.get(new, ({}, ""))
            title = record.get("title", candidates.get(target, {}).get("title", ""))
            judgment = decisions.get((url, a["href"], new), {})
            repairs.append(
                dict(
                    **row,
                    new_link=new,
                    replacement_type=(
                        "hostname correction"
                        if status == "live page checked"
                        else "Wayback" if new else "unresolved"
                    ),
                    verification="editorial match" if judgment else status,
                    decision=judgment.get(
                        "decision", "review" if new else "unresolved"
                    ),
                    reviewed_date_utc=judgment.get("reviewed_date_utc", ""),
                    reviewer=judgment.get("reviewer", ""),
                    reason=judgment.get("reason", ""),
                    initial_status=status,
                    snapshot_time=(
                        new.split("/")[4]
                        if new.startswith("https://web.archive.org/")
                        else ""
                    ),
                    candidate_checked_at=record.get("checked_at", ""),
                    snapshot_http=record.get("http", ""),
                    snapshot_title=" ".join(title.split()),
                    verification_record=record_ref,
                    evidence=ref,
                )
            )
    write(AUDIT / "broken-links/by-post.csv", citations)
    write(AUDIT / "spam-links/by-post.csv", flagged)
    write(AUDIT / "replacements/by-post.csv", repairs)
    contexts = {}
    for file in sorted((ROOT / "passages").glob("*.jsonl")):
        for i, line in enumerate(file.open(), 1):
            record = json.loads(line)
            for entry in record.get("review", []):
                if entry["match"]:
                    key = (
                        record["post_id"],
                        record["source"],
                        record["earlier"],
                        entry["original_link"],
                    )
                    contexts[key] = (entry["match"], f"{file}:{i}")
    recovery = []
    for r in flagged:
        if r["comparison_result"] != "anchor and domain absent":
            continue
        capture = r["comparison_copy"].split("/")[4]
        observed = r["observed"].replace("-", "").replace("T", "").replace(":", "")
        if capture[:8] >= observed[:8]:
            continue
        context, record_ref = contexts.get(
            (r["post_id"], r["source"], r["comparison_copy"], r["original_link"]),
            ({}, ""),
        )
        recovery.append(
            dict(
                post_id=r["post_id"],
                published=r["published"],
                post_title=r["post_title"],
                post_url=r["post_url"],
                affected_capture=r["observed"],
                affected_source=r["source"],
                suspect_anchor=r["anchor"],
                suspect_link=r["original_link"],
                earlier_date=capture,
                earlier_post=r["comparison_copy"],
                comparison_record=r["comparison_record"],
                preceding_words=context.get("before", ""),
                following_words=context.get("after", ""),
                added_words=context.get("inserted_words", ""),
                passage_record=record_ref,
                recommendation="Compare with earlier copy before editing",
            )
        )
    if recovery:
        write(AUDIT / "spam-links/earlier-copies.csv", recovery)

    def counts(rows):
        return Counter(r["published"][:4] for r in rows)

    coverage = dict(
        posts_observed=counts(posts),
        unresolved_paths=Counter(k[1:5] for k in pending),
        link_occurrences=counts(citations),
        http_404_or_410=counts(r for r in citations if r["category"] == "missing"),
        spam_review=counts(flagged),
        earlier_copy=counts(recovery),
        replacement_rows=counts(repairs),
        with_candidate=counts(r for r in repairs if r["new_link"]),
        proposed=counts(r for r in repairs if r["decision"] == "propose"),
    )
    write(
        "data/coverage.csv",
        [
            dict(year=y, **{k: v[y] for k, v in coverage.items()})
            for y in sorted(set().union(*coverage.values()))
        ],
    )


if __name__ == "__main__":
    build()
