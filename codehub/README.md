### Overview

Keeps the **Language Use** tab of my CodeHub spreadsheet up to date.  When one of my pull requests merges, the lines
coded in its description's **Lines Coded** table (printed by `scripts/pr-lines.sh` in each repository) are added to
CodeHub, in that language's row and the year the pull request merged.

The [CodeHub workflow](../.github/workflows/codehub.yml) searches GitHub for pull requests I authored that merged in the
last week, in any repository, and handles each one it hasn't seen.  The [CodeHub routine](../agents/codehub) runs it
daily at 1 AM Eastern: it previews the run, corrects missing or wrong Lines Coded tables, skips pull requests that would
double count, and emails the result.

### Rules

* **Other** and **Total** are ignored.
* Negative counts are subtracted, so a pull request that mostly deletes code lowers that language's total.  A language's
  count for a year never goes below 0.
* `pr-lines.sh` names that CodeHub spells differently are renamed: **Shell** → **Bash**, **Makefile** → **Make**.
* The year is the year the pull request merged in Eastern Time.
* Pull requests in [skips.txt](skips.txt) are recorded as skipped without adding their lines.
* [corrections.txt](corrections.txt) fixes lines that went to the wrong language or year, as
  `NAME | YEAR | LANGUAGE +LINES, LANGUAGE -LINES | REASON`.  The next run applies a new correction once, like a pull
  request, and records it in **Merged PRs** as `correction:NAME` with the status `Correction: <reason>`.  It never takes
  a year below 0 either.  A line that can't be read stops the run before anything changes.
* Every pull request handled is recorded in CodeHub's **Merged PRs** tab, with its status (`Added`, `Skipped: <reason>`
  or `No Lines Coded table`).  A pull request in that tab is never counted again, and its description isn't re-read
  if it's edited later.  The counts and the log are written in one Sheets API batch update, so either both change or
  neither does.
* A language CodeHub doesn't have yet gets a new row after the last language.  The first pull request of a new year
  adds that year's column before **Total**.  Rows are never re-sorted.

### Setup

| What | Where |
|------|-------|
| `CODEHUB_WORKLOAD_IDENTITY_PROVIDER` | Repository variable: the Google Cloud Workload Identity provider this workflow authenticates with. |
| `CODEHUB_SERVICE_ACCOUNT` | Repository variable: the service account the workflow acts as.  CodeHub is shared with it as an editor. |
| `CODEHUB_GITHUB_TOKEN` | Repository secret: a classic token with the `repo` scope, so the search also finds my pull requests in `Ifcher/Daily-Herd`, a private repository I contribute to.  A fine-grained token can only reach repositories of one owner, which leaves Daily-Herd out.  Without any token, the search only finds pull requests in public repositories. |

The Workload Identity provider only accepts this repository's `main` branch, so no Google key is stored anywhere.

### Commands

```bash
# Run the tests
cd codehub && uv run python -m unittest -v

# Preview what the next run would change
gh workflow run codehub.yml -f dry_run=true

# Look further back, recording some pull requests without adding their lines
gh workflow run codehub.yml -f since=2026-12-21 -f skip="https://github.com/AJarombek/family/pull/3=Entered by hand"
```

### History

**December 22nd, 2026** - Backfilled the pull requests merged that day.  `family` #3–#6 were already entered by hand,
and `jarombek-com` #103's table includes #93, #100 and #101, so [skips.txt](skips.txt) records them without adding
their lines.

**December 23rd, 2026** - The pull requests merged December 16th–21st, before this automation, were entered by hand,
so [skips.txt](skips.txt) records them without adding their lines.

**December 29th, 2026** - `pr-lines.sh` counted `.scss` files as CSS until #41, so six `jarombek-com` pull requests
added their 194 deleted lines of Sass to CSS.  [corrections.txt](corrections.txt) moves them back.  Sass 2026 stays at 0,
since a year never goes below 0.
