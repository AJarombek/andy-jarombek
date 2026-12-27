### Overview

A Claude Code routine that runs daily at 6:30 AM Eastern (11:30 UTC), half an hour after Repo Health. It audits my
non-archived repositories, except `morning-programs`, and `Ifcher/Daily-Herd` with [ponytail](../../vendor/ponytail)'s `ponytail-audit` for code
that can be simpler: dead code, duplication, antipatterns, and places a design pattern, class or functional style would
make the code shorter or clearer.

1. Creates a GitHub issue for each simplification, labeled `simplify`.
2. Emails the new issues to andrew@jarombek.com.
3. Starts up to five agents in parallel, each refactoring one open `simplify` issue under `ponytail`'s rules, reviewing
   its diff with `ponytail-review`, and opening a pull request for my review. Daily-Herd pull requests are assigned to
   me; once I approve one, the next run merges and deploys it.
4. Emails the pull requests.

The [routine](https://claude.ai/code/routines/trig_01RtMj5KRjcVM6jbQ3fUmwHR) (`trig_01RtMj5KRjcVM6jbQ3fUmwHR`, model
`claude-opus-5-6`) only says to follow [PROMPT.md](PROMPT.md).

### Setup

| What | Where |
|------|-------|
| GitHub | Connected to my Claude account, with the `workflow` scope, so fixes can change workflow files. |
| Gmail | Attached to the routine, for the two emails. |
| Repositories | Listed as the routine's sources, like Repo Health. |

### Files

| Filename    | Description                                  |
|-------------|----------------------------------------------|
| `PROMPT.md` | The agent's instructions, read on every run. |
