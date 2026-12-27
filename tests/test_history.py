from history.captures import parse
from history.compare import compare
from history.report import classify, url_key

URL = "https://statmodeling.stat.columbia.edu/2008/01/01/example/"
HTML = f"""
<link rel="canonical" href="{URL}">
<div class="post post-11 type-post">
<h1 class="entry-title">A &amp; B</h1>
<time class="entry-date" datetime="2008-01-01T13:57:23-05:00">Jan</time>
<div class="entry-content">
<p>Discard body. <a href="https://example.org/paper">paper</a>
<a href="https://example.org/paper">same target</a>
<a href="/2008/01/02/other/">internal</a></p>
</div>
<div class="comment"><a href="https://example.org/spam">Ignore comment</a></div>
</div>""".encode()


def test_archive():
    (post,) = parse(HTML, URL)
    assert post["id"] == "11" and post["title"] == "A & B"
    assert post["published"] == "2008-01-01T13:57:23"
    assert [a["anchor"] for a in post["links"]] == ["paper", "same target"]
    assert "Discard body" not in str(post)


def test_legacy_datetime():
    html = HTML.replace(
        b'<time class="entry-date" datetime="2008-01-01T13:57:23-05:00">Jan</time>',
        b'<span class="postdate">1 January 2008, 1:57 p.m.</span>',
    )
    (post,) = parse(html, URL)
    assert post["published"] == "2008-01-01T13:57"


def test_revision():
    sample = dict(
        original_link="https://example.org/z",
        resolved_link="https://example.org/z",
        anchor="absent",
    )
    result = compare(HTML, URL, [sample])["review"][0]
    assert result["domain_present"] and not result["anchor_present"]


def test_classification():
    assert classify(403, "", URL) == "access restricted"
    assert classify(None, "", URL) == "inconclusive"
    assert classify(404, "", URL) == "missing"
    assert classify(200, "https://example.org/", URL) == "review redirect"
    assert url_key("https://WWW.example.org") == url_key("https://www.example.org/")
    assert url_key("https://example.org/?q=a") != url_key("https://example.org/?q=b")


def test_check_join_by_input_line(tmp_path, monkeypatch):
    import json

    from history import report

    monkeypatch.setattr(report, "CHECKS", tmp_path)
    tmp_path = tmp_path / "batch"
    tmp_path.mkdir()
    (tmp_path / "input.txt").write_text("https://a.org/\nhttps://b.org/\n")
    (tmp_path / "meta.json").write_text(json.dumps({"checked_until": "2026-12-25"}))
    entries = [
        dict(url="https://b.org/", span=dict(line=2), status=dict(code=200)),
        dict(url="https://wrong.org/", span=dict(line=1), status=dict(code=200)),
    ]
    (tmp_path / "result.json").write_text(
        json.dumps({"success_map": {"input.txt": entries}})
    )
    result = dict(report.checks())
    assert result["https://a.org/"]["category"] == "check URL mismatch"
    assert result["https://b.org/"]["category"] == "reachable"


def test_archive_verification():
    import httpx

    from history.verify import inspect

    def respond(request):
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            content=b"<title>Paper</title><body>Never save me</body>",
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        data = inspect(
            client, "https://web.archive.org/web/20050101000000/http://example.org/"
        )
    assert data["title"] == "Paper"
    assert "Never save" not in str(data)


def test_duplicate_references_have_independent_judgments():
    from history.report import ROOT, read

    rows = read(ROOT / "judgments.csv")
    keys = {(r["post_url"], r["original_link"], r["new_link"]) for r in rows}
    assert len(keys) == len(rows)
    assert all(
        x["reason"]
        and x["new_link"].startswith("https://")
        and " " not in x["new_link"]
        for x in rows
    )
    book = [r for r in rows if r["original_link"].endswith("/~gelman/book")]
    assert len({x["post_url"] for x in book}) == 2
    assert len({x["new_link"] for x in book}) == 1


def test_old_monthly_address_preserves_original_link():
    old = "http://andrewgelman.com/2008/01/example/"
    html = HTML.replace(URL.encode(), old.encode())
    (post,) = parse(html, "http://andrewgelman.com/")
    assert post["url"] == old
    assert post["published"] == "2008-01-01T13:57:23"
    assert not list(parse(html.replace(b"/2008/01/example", b"/2008/02/example"), old))
    assert not list(parse(html.replace(b"andrewgelman.com", b"other.org"), old))


def test_homepage_resume(tmp_path, monkeypatch):
    import json

    from history import homepages

    monkeypatch.setattr(homepages, "ROOT", tmp_path)
    monkeypatch.setattr(
        homepages, "documents", lambda: [{"digest": "seen", "posts": [{}]}]
    )
    data = [
        ["timestamp", "original", "digest"],
        ["20210101100000", "https://andrewgelman.com", "seen"],
        ["20210112100000", "https://andrewgelman.com", "new"],
        ["20210122100000", "https://other.org/", "unrelated"],
    ]
    (tmp_path / "wayback-old.json").write_text(json.dumps(data))
    assert list(homepages.queue()) == [
        ("20210112100000", "https://andrewgelman.com/", "new")
    ]


def test_excerpt_cannot_erase_earlier_link(monkeypatch):
    from history import report

    (post,) = parse(HTML, URL)
    records = [
        dict(url=URL, capture="20200101", digest="first", posts=[post]),
        dict(
            url=URL, capture="20220101", digest="second", posts=[dict(post, links=[])]
        ),
    ]
    monkeypatch.setattr(report, "documents", lambda: iter(records))
    rows = list(report.historical_links())
    assert [(r["digest"], r["link_number"]) for r in rows] == [
        ("first", 1),
        ("first", 2),
    ]


def test_arxiv_redirect_preserves_paper_and_version():
    pdf = "https://arxiv.org/pdf/1006.5366v4"
    assert classify(200, pdf, pdf + ".pdf") == "same arXiv PDF path"
    assert classify(200, pdf[:-2], pdf + ".pdf") == "review redirect"
    assert (
        classify(200, pdf.replace("arxiv.org", "example.org"), pdf + ".pdf")
        == "review redirect"
    )


def test_stop_after_inflight_lookups(monkeypatch, tmp_path):
    import json

    from history import recover

    monkeypatch.setattr(recover, "LOOKUPS", tmp_path)

    def lookup(client, purpose, url, date):
        return dict(url=url, http=429 if url == "1" else 200)

    monkeypatch.setattr(recover, "lookup_one", lookup)
    recover.run([("citation", str(i), "20040101") for i in range(12)])
    receipts = [json.loads(s) for s in next(tmp_path.glob("*.jsonl")).open()]
    assert {r["url"] for r in receipts} == {"0", "1", "2"}


def test_monthly_archive_requires_same_date():
    import pytest

    old = HTML.replace(
        URL.encode(), b"http://andrewgelman.com/2008/01/example/"
    ).replace(
        b'<time class="entry-date" datetime="2008-01-01T13:57:23-05:00">Jan</time>',
        b'<span class="postdate">1 January 2008, 1:57 pm</span>',
    )
    assert compare(old, URL, [])["title"] == "A & B"
    with pytest.raises(ValueError):
        compare(old.replace(b"1 January", b"2 January"), URL, [])
    with pytest.raises(ValueError):
        compare(old.replace(b"andrewgelman.com", b"example.org"), URL, [])


def test_only_unambiguous_insertions_have_recovery_context():
    from history.passages import excerpt

    before, after = "one two three four five", "six seven eight nine ten"
    old = f"{before} {after}"
    new = f"{before} inserted store link {after}"
    assert excerpt(old, new, "store link") == dict(
        before=before, after=after, inserted_words=3
    )
    assert excerpt(old, new + " store link", "store link") is None
    assert excerpt(old.replace("five", "different"), new, "store link") is None
    assert excerpt(old, new, "two") is None
    assert excerpt(old, old + " store link", "store link") is None


def test_spam_judgments_refer_to_dated_sources():
    from history.report import ROOT, read

    rows = read(ROOT / "spam-review.csv")
    assert len(rows) == len({(r["post_url"], r["number"]) for r in rows})
    for row in rows:
        assert row["reason"] and row["reviewer"]
        assert row["comparison_copy"].startswith("https://web.archive.org/web/")
        assert (
            row["comparison_copy"].split("/")[4][:8]
            < row["observed"].replace("-", "")[:8]
        )
        if row["assessment"] == "likely spam":
            assert row["comparison_result"] == "anchor and domain absent"
