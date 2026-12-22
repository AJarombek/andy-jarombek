### Overview

A Claude Code routine that runs on the 1st of every month at 7 AM Eastern (12:00 UTC). It reads last month's AWS spend
from the AWS Costs spreadsheet, which the [AWS Cost Report workflow](../../cost-report) fills an hour earlier, and my
repositories' infrastructure code. It creates a GitHub issue, labeled `cost`, for each way to spend less, and emails the
report to andrew@jarombek.com. It doesn't change anything itself.

The [routine](https://claude.ai/code/routines/trig_015ZvgWF6bj41Vc6s5xSM6gt) (`trig_015ZvgWF6bj41Vc6s5xSM6gt`, model
`claude-opus-5-6`) only says to follow [PROMPT.md](PROMPT.md).

### Setup

| What | Where |
|------|-------|
| GitHub | Connected to my Claude account, so the routine can read the repositories and create issues. |
| Google Drive | Attached to the routine, to read the AWS Costs spreadsheet. |
| Gmail | Attached to the routine, for the report. |

### Files

| Filename    | Description                                  |
|-------------|----------------------------------------------|
| `PROMPT.md` | The agent's instructions, read on every run. |
