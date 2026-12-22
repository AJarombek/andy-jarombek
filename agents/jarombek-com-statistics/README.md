### Overview

A Claude Code routine that runs weekly on Sundays at 7 AM Eastern (12:00 UTC). It exports the Language Use tab of my
CodeHub spreadsheet with the Google Drive connector, updates the statistics on jarombek.com with
`website/scripts/updateStatistics.js`, then merges the change and runs the **Deploy Website** workflow.

The [routine](https://claude.ai/code/routines/trig_016xU5Z9VyYVi3ZWhA3PvAxg) (`trig_016xU5Z9VyYVi3ZWhA3PvAxg`, model
`claude-opus-5-6`) only says to follow [PROMPT.md](PROMPT.md). The script does every calculation; the agent runs it,
checks the result, and publishes it.

### Setup

| What | Where |
|------|-------|
| GitHub | Connected to my Claude account, so the routine can push a branch, merge it and run the deploy workflow. |
| Google Drive | Connected and attached to the routine, to export CodeHub. |

### Files

| Filename    | Description                                  |
|-------------|----------------------------------------------|
| `PROMPT.md` | The agent's instructions, read on every run. |
