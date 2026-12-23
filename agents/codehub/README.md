### Overview

A Claude Code routine that runs daily at 1 AM Eastern (06:00 UTC). It adds the lines coded in my newly merged pull
requests to the Language Use tab of my CodeHub spreadsheet.

1. Previews the [CodeHub workflow](../../.github/workflows/codehub.yml) with a dry run, which lists the pull requests
   it hasn't handled yet.
2. Computes each pull request's own changes with `pr-lines.sh`.  It corrects missing or wrong Lines Coded tables in my
   repositories' descriptions, and skips pull requests merged into a branch other than the default, which another pull
   request counts.  Anything suspicious holds the whole update.
3. Runs the workflow with those skips.  The workflow writes CodeHub through Workload Identity, since the Google Drive
   connector can't edit sheets.
4. Emails what was added, held or failed.  Nothing is emailed on a day with no new pull requests.

The [routine](https://claude.ai/code/routines/trig_01MmwMbRtEDo7HA86prbr9hW) (`trig_01MmwMbRtEDo7HA86prbr9hW`, model `claude-opus-5-6`) only says to follow
[PROMPT.md](PROMPT.md).

### Setup

| What | Where |
|------|-------|
| GitHub | Connected to my Claude account, so the routine can run the workflow and edit pull request descriptions. |
| Repositories | Listed as the routine's sources, like Repo Health. |
| Google Drive | Attached to the routine, to read the Language Use tab. |
| Gmail | Attached to the routine, for the email. |
| CodeHub workflow | Set up as in [codehub/README.md](../../codehub/README.md). |

### Files

| Filename    | Description                                  |
|-------------|----------------------------------------------|
| `PROMPT.md` | The agent's instructions, read on every run. |
