# Historical evidence

The optional audit is separate from the posting bot. Use the project root
as the working directory. The bot only reads data/posts.csv and its state.
The [2004 review](../audit/) is a first pass. Its tables are preserved,
including the original findings when subsequent checks differ.

## Source records

* data/wordpress/ holds a dated receipt per collector attempt. The public
  API supplies the original title, ID, permalink, date and rendered post.
  Parse only outbound anchors in memory. Do not retain bodies or comments.
  A denial is an observation about access. It says nothing about post count.
* audit/evidence/2004-anchors.csv records the original indexed archive
  readings. The index may normalize schemes and escapes. Link numbers are
  from the index for that page. The initial review has day precision and no
  raw HTTP log. The existing CSVs and Git history are the evidence for it.
* For historical comparisons, history.index reads sorted [Common Crawl
  indexes](https://commoncrawl.org/cdxj-index) using byte ranges.
  history.captures reads the selected WARC records, retaining only post
  metadata, links, index digest, capture date, file name, byte range and
  request outcome. A digest locates the observation in the capture logs.
  It does not establish what is currently on WordPress.
* Each lychee run has a UTC start directory, exact input, command, completion
  time and JSON output. The check reference is the path, result group and
  input line. The pilot omitted success detail, so its inputs were rechecked.
  HTTP 404 and 410 indicate missing targets at check time. A homepage or HTML
  redirect from a PDF needs review. A timeout, access denial or parser mismatch
  is inconclusive. A successful HTTP response does not establish relevance.
* Editorial judgments are keyed to a post ID, anchor position and domain.
  Review the anchor against the post and earlier versions. A topic match alone
  cannot establish spam. Compare domain and visible wording separately.
* The Internet Archive availability responses retain both the date requested
  and the actual snapshot date. A suggested snapshot may postdate an edit.
  Confirm identity and content before recommending any change.

## Reproduce

Install history/requirements.txt and lychee. Local evidence packages include
original query strings and redirect histories. Keep them private. Extract a
package into a separate directory to reproduce its tables. To refresh a work
copy, run these commands in order. They do not publish or edit the blog.

```sh
python -m history.report
python -m history.check 200 1
python -m history.recover
python -m history.report
python -m history.compare
python -m history.recover --citations
python -m history.report
```

The first report builds a queue from the supplied evidence. The check command
takes a batch size and number of batches. Respect source restrictions and
retry delays. Stop on access blocks. To add historical metadata when access
permits, run `python -m history.index YEAR-WEEK` with a published crawl ID,
then `python -m history.captures 10` for up to ten unfinished records.
The first run of the downloader encountered a block after 924 captures.
Its log retains 760 denials. Subsequent runs stop at the first denial.

## Outputs

data/observed.csv contains metadata observed in the live inventory or a dated
capture. data/unresolved.csv lists candidate paths with no such observation.
Neither is the publishing queue. Use the three by-post.csv files under audit
to trace a post to each original URL, destination check, spam finding or
proposed replacement. A blank new_link means no candidate was established.
Spam suspects are excluded from repair proposals. Counts are occurrences
unless explicitly labeled unique targets. A post with zero external links
still appears in the metadata. Missing posts are not zero-link posts.

Run `python -m history.verify` after rebuilding to inspect candidate
snapshots. This logs the observed media type, status and title. The
verification field is reserved for a separate judgment about the match.
Use `python -m history.report` again after each completed batch.

`python -m history.freeze` builds a private, timestamped ZIP under audit/runs/
from a copy of the evidence, checks the input line for each reported result,
and adds the code, tables and SHA256SUMS. From the extracted directory run
`shasum -a 256 -c SHA256SUMS` before and after rebuilding the reports to check
that they reproduce. If an input changes, preserve the old package and make
a new one. The earlier-copies table points to captures where both the
anchor and its domain were absent before the affected observation.
An earlier copy is evidence for reviewing a passage. It does not prove that
all of the earlier wording was original.

`python -m history.rss` streams two fixed GitHub revisions of the
[Daily R archive](https://github.com/yufree/daily), retaining only dated
metadata and outbound link fields. Those two revisions yielded 4,240
rows with no usable external anchors. A feed date may differ from the
publication date implied by the permalink. Unresolved paths are leads,
including potential aliases. The yearly coverage file counts distinct
observed URLs and separate unresolved paths, never a percentage of the
unknown blog total.

The replacement ledger preserves every referring post even when several
posts share a URL. A judgment is keyed by the post URL, original link and
specific archived copy. A different snapshot needs a new review. The
decision column separates `propose` (credible substitute), `backup only`
(access was inconclusive or the original responded), `review` (unassessed
candidate) and `unresolved` (no candidate). A proposal never edits the site.
Preserve previous judgments when a new version becomes available.

The reviewer and UTC date identify who proposed each change and when.
Codex judgments are suggestions based on the recorded evidence. They do
not indicate approval by the blog owner. The check time and the date of
the archived page are separate from that review date.

## Scraping archived pages

The [Wayback CDX index](https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server)
lists archived URLs, timestamps and content digests. The query log
`audit/evidence/archive-index.json` records the exact queries, dates, counts
and failures. The first dated-path query hit its 30,000-row limit in November
2019. Query strings and alternate paths can consume multiple rows per post.

Run `python -m history.homepages --fill` with the indexes in place. It
reads monthly listings and a rolling sample of homepages from both domains
at least nine days apart within each year, then checks individual permalinks
still missing. Each response goes to a dated JSONL file under
`audit/evidence/captures/`. The scraper requests the next page when the previous response finishes.
A denial, retry instruction or HTTP 503 stops the run.
The separate availability lookup uses up to three concurrent requests.
It saves responses already in flight before stopping on such a signal. Check the last
receipt before restarting. Reports refresh every 50 requests and at the end.
Run the separate link checks again as coverage grows.

The old blog sometimes used year/month/slug URLs. For matching, the parser
takes the day from the displayed date. Inspect `original_post_url` and
`inferred_url` before treating a reconstructed address as canonical.
`untitled.json` quarantines the October 11, 2004 archive observation.
The posting queue stays separate.

The by-post tables use the live inventory when available, then the newest
archived observation. A homepage can contain an excerpt. Absence there
cannot establish removal. The private `audit/broken-links/all-captures.csv`
preserves each archived occurrence including repeated and superseded ones.
A malformed hostname gets a separate classification. A proposed hostname
correction requires a checked destination and a recorded editorial decision.

## Spam review and recovery

[Reviewed links](../audit/evidence/spam-review.csv) records the affected
post, capture, link position, destination domain, initial assessment, revised
assessment, reason, reviewer and earlier copy. The local by-post file also
contains the exact href and anchor. The 2004 baseline uses the link numbers
from the public index. Later rows use the anchor order in the post body.

I screened destination names, commercial phrases, unrelated local services,
repeated suspect domains and clusters of sales pitches in a single post.
These are leads for editorial review. An old copy missing a link is
consistent with a later edit, including a legitimate one. A strong commercial
or contextual mismatch plus an earlier copy lacking both anchor and domain
supports a likely spam judgment. Neither proves who edited the post or
whether the link survives today. Comments were excluded.

Run these commands from the project root with the local evidence package.

```sh
python -m history.report
python -m history.recover
python -m history.compare
python -m history.report
python -m history.passages
python -m history.report
```

The comparison checks the individual post on both blog domains. A
year/month/slug address also requires a matching displayed publication day.
The earliest successful comparison is shown. Earlier checks remain in
`audit/evidence/comparisons/`. An anchor match means that its text occurred
somewhere in the earlier post. It does not establish the same link position.

For pairs of Wayback pages with the same numeric post ID, the passage step
uses Python's standard sequence matcher to isolate insertions in normalized
text. The link and its exact anchor must appear together once, and at least
five words must match on each side. The private earlier-copies table stores
those two short fragments and the number of intervening words in the later
version. Multiple links may refer to one insertion. A blank means no reliable
boundary was established. Compare the pages before editing. No script edits
the site or retains full posts.
