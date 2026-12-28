### Overview

A Claude Code routine that runs daily at 7:30 AM Eastern (12:30 UTC), after Repo Health and Code Simplification. It
looks for code in my non-archived repositories, except `morning-programs`, and in `Ifcher/Daily-Herd` that lacks unit,
integration, end-to-end, smoke or soak tests, ranked by risk rather than coverage percentage.

1. Creates a GitHub issue for each gap, labeled `test-coverage`.
2. Starts up to five agents in parallel, at most two per repository, each writing the tests for one open
   `test-coverage` issue with the repository's own frameworks. They don't change production code, never test against
   production except read-only smoke tests (Locust soak tests run against the app started in CI, on a weekly
   schedule), and squash-merge their pull requests once the checks pass.
   Daily-Herd pull requests are assigned to me and wait for my approval before they're merged.
3. A new test that fails because the code is wrong is left out and becomes a `bug` issue instead.
4. Emails the new issues, the merged tests, and anything that needs me.

The [routine](https://claude.ai/code/routines/trig_01BoRyfXm5vvgFqPL2ymvX3C) (`trig_01BoRyfXm5vvgFqPL2ymvX3C`, model `claude-opus-5-6`) only says to follow
[PROMPT.md](PROMPT.md).

### Setup

| What | Where |
|------|-------|
| GitHub | Connected to my Claude account, with the `workflow` scope, so tests can be added to CI workflows. |
| Gmail | Attached to the routine, for the email. |
| Repositories | Listed as the routine's sources, like Repo Health. |

### Files

| Filename    | Description                                  |
|-------------|----------------------------------------------|
| `PROMPT.md` | The agent's instructions, read on every run. |
