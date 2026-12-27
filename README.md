# Blog replay

Replay one public blog in order on Bluesky. The example covers all 55 posts on the
[2004 StatModeling archive](https://statmodeling.stat.columbia.edu/2004/). See Andrew Gelman’s [proposal](https://statmodeling.stat.columbia.edu/2019/02/20/statmodeling-retro/),
[launch](https://statmodeling.stat.columbia.edu/2022/05/10/statretro-twitter-feed/)
and [update](https://statmodeling.stat.columbia.edu/2025/11/19/statretro-the-twitter-feed-that-spits-out-our-old-blog-posts-one-at-a-time-every-8-hours/).
Publishing starts disabled. Twitter/X is left for a future adapter.

## Five workstreams

| Stream | Output | Coverage |
| --- | --- | --- |
| [Inventory](#statmodeling-coverage) | [Observed posts](data/archive/observed.csv) | Partial. See [annual coverage](data/archive/coverage.csv). |
| [Broken links](audit/broken-links/) | [Destination checks](audit/broken-links/checks.csv) | 2004 only |
| [Spam links](audit/spam-links/) | [Dated comparisons and judgments](audit/evidence/spam-review.csv) | [Review method and limits](history/#spam-review-and-recovery) |
| [Replacements](audit/replacements/) | [Replacement candidates](audit/replacements/candidates.csv) | 2004 only |
| [Posting bot](#operate-after-approval) | [Replay state and log](data/state.json) | Dry run by default |

The public [archive checkpoint](data/archive/) from December 26, 2026 at
20:34 UTC spans 2004–2026. It includes historical observations and labels
inferred URLs. Multiple addresses for a single post ID remain visible.
The 2004 checks and replacement lists above are the original baseline.
The annual table summarizes the wider audit. Full check logs stay local
because some third-party links carry session information.

Inventory collection and posting have independent switches. The bot reads
only the [replay CSV](data/posts.csv) and its own state. The [audit pipeline](history/) preserves the original evidence and generates
separate review tables by post. The three link reviews share a
[source list](audit/links.csv) and never edit the blog or change replay order.

## Preview offline after installing dependencies

Run from the repository root with Python 3.13. No account is needed.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python replay.py --dry-run
python replay.py --after https://statmodeling.stat.columbia.edu/2004/10/12/a_weblog_for_re/
```

The second preview shows

```text
2004-10-13 · The Electoral College favors voters in small states
https://statmodeling.stat.columbia.edu/2004/10/13/the_electoral_c/
```

## Prepare the inventory

For another blog, prepare a [CSV](data/posts.csv)
with a stable text ID, blog-local ISO timestamp, plain title and canonical URL.
The 2004 rows use permalink slugs and displayed minutes. Later WordPress
rows use numeric IDs and local seconds. Preserve existing IDs on refresh.

```sh
python inventory.py --csv archive.csv
# Or, where the public API permits access
python inventory.py --wordpress https://example.org --delay 5
```

Each command replaces data/posts.csv after validation. Review the diff and commit
it. Exact duplicates collapse, conflicting IDs or links fail, and ties sort by
ID as text. Gaps over 30 days warn (adjust with --gap-days). A quiet period
alone cannot prove a post is missing. The [WordPress importer](https://developer.wordpress.org/rest-api/reference/posts/)
requests only public metadata, waits between pages and stops on
denial, changing totals or missing rows. Respect any retry delay. Use a manual
export if blocked. Use the host’s crawl delay.

## StatModeling coverage

The three [year](https://statmodeling.stat.columbia.edu/2004/) [archive](https://statmodeling.stat.columbia.edu/2004/page/2/)
[pages](https://statmodeling.stat.columbia.edu/2004/page/3/) yielded 19 October,
21 November and 15 December posts.

[Public Bluesky links](data/bluesky-links.csv) are an independent cross-check.
On December 25, 2026, the public author feed of statmodeling.bsky.social returned
1,475 entries with 1,469 distinct dated blog links from April 2024 onward.
The CSV records the first matching embed or link per entry and keeps the newest
occurrence per URL. Bluesky timestamps describe announcements. These rows never
enter the replay queue.

The optional metadata workflow in gojiplus/blogreplay uses COLLECT_METADATA=true.
It extracts outbound links in memory and preserves dated metadata receipts.
It requests up to 100 posts every two hours from 2005 through December 25, 2026.
It respects the [one-hour delay](https://statmodeling.stat.columbia.edu/robots.txt)
and records progress in data/collection.json. A denial or inconsistent page
pauses collection. Resolve the cause before changing paused to ready. Set
COLLECT_METADATA=false to stop the schedule. Avoid concurrent local imports.

## Operate after approval

1. Use a private repository with main as the default branch. Allow Actions to
   push state commits to main. Add Actions secrets BSKY_HANDLE and BSKY_PASSWORD
   for a dedicated bot with an app password. Keep credentials out of Git.
2. In Actions → Blog replay, preview the first entry. On fresh state, use
   **start** for an inclusive permalink or **after** for the last published
   permalink. Leave both blank to begin at the oldest post.
3. Set repository variable REPLAY_ENABLED to true and dispatch with dry_run
   unchecked and the same starting choice. Check the result before setting
   REPLAY_SCHEDULE to true. Runs at 00:17, 08:17 and 16:17 UTC share one lock.
   Each eight-hour UTC window allows one confirmation. Delays can change actual
   spacing. Missed windows never accumulate. Exhaustion leaves state unchanged.
4. Pause by setting REPLAY_ENABLED to false. Let any active run finish.
   To resume, restore true. Leave starting fields blank on subsequent dispatches.

## Recover a failed run

[data/state.json](data/state.json) holds the bot account ID, pending record and
publication log. Before sending, the workflow pushes the exact text, link,
replay time and [record key](https://atproto.com/specs/tid). On a timeout or
failed final push, dispatch again from main with blank starting fields.
The bot reads that key and accepts a matching record or creates it only on
RecordNotFound. Confirmation moves the entry into the log. Recovery consumes
that run. Never clear pending state or rewind Git to retry. If the account,
record or inventory conflicts, pause and compare the last state commit with
the account and CSV before restoring the correct inputs.

Run `make ci-docker` with Docker and actionlint. Tests use a temporary Git remote
and simulated Bluesky responses. No credentials are required.
