# Blog replay

Replay one public blog in order on Bluesky. The example uses the first three
StatModeling posts from Andrew Gelman’s [proposal](https://statmodeling.stat.columbia.edu/2019/02/20/statmodeling-retro/),
[launch](https://statmodeling.stat.columbia.edu/2022/05/10/statretro-twitter-feed/)
and [update](https://statmodeling.stat.columbia.edu/2025/11/19/statretro-the-twitter-feed-that-spits-out-our-old-blog-posts-one-at-a-time-every-8-hours/).
Publishing starts disabled. Twitter/X is left for a future adapter.

## Preview offline after installing dependencies

Run from the repository root with Python 3.13. No account is needed.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python replay.py --dry-run
python replay.py --after https://statmodeling.stat.columbia.edu/2004/10/12/a_weblog_for_re/
```

The second command previews

```text
2004-10-13 · The Electoral College favors voters in small states
https://statmodeling.stat.columbia.edu/2004/10/13/the_electoral_c/
```

## Prepare the inventory

Use the original inventory if available. Map it to the [example CSV](data/posts.csv)
with a stable text ID, blog-local ISO timestamp, plain title and canonical URL.
The example uses slugs and the minutes displayed on the pages. WordPress supplies
numeric IDs and local seconds. Choose one ID scheme before starting.

```sh
python inventory.py --csv archive.csv
# Or, where the public API permits access
python inventory.py --wordpress https://statmodeling.stat.columbia.edu
```

Each command replaces data/posts.csv after validation. Review the diff and commit
it. Exact duplicates collapse, conflicting IDs or links fail, and ties sort by
ID as text. Gaps over 30 days warn (adjust with --gap-days). A quiet period
alone cannot prove a post is missing. The [WordPress importer](https://developer.wordpress.org/rest-api/reference/posts/)
requests only public metadata, waits two seconds between pages and stops on
denial, changing totals or missing rows. Respect any retry delay. Use a manual
export if blocked. Refresh explicitly and preserve published IDs and URLs.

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
