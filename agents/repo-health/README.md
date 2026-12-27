### Overview

A Claude Code routine (a scheduled cloud agent) that runs daily at 6 AM Eastern (11:00 UTC). It looks for security
problems and outdated dependencies, languages and runtimes in my non-archived repositories, except `morning-programs`, and in
`Ifcher/Daily-Herd`.

1. Creates a GitHub issue for each problem, labeled `repo-health` and `security` or `dependencies`.
2. Emails the new issues to andrew@jarombek.com.
3. Starts up to ten agents in parallel, one per open Critical, High or Medium `repo-health` issue. Each opens a pull
   request, merges it once its checks pass, deploys it with the repository's own deploy workflow (planning Terraform
   first, and never destroying stateful resources), and verifies the deploy, reverting if it breaks something. A change
   that only a manual step could deploy stays open, labeled `needs-deploy`. Daily-Herd pull requests are assigned
   to me and wait for my approval before they're merged and deployed.
4. Emails what was merged and deployed, and what needs me.

The [routine](https://claude.ai/code/routines/trig_01CBZ8kE91ypv6SQP3F3duNQ) (`trig_01CBZ8kE91ypv6SQP3F3duNQ`, model
`claude-opus-5-6`) only says to follow [PROMPT.md](PROMPT.md), so changes to the agent's behavior are made there.  Its
only connector is Gmail.

### Setup

| What | Where |
|------|-------|
| GitHub | Connected to my Claude account (`/web-setup`), so the routine can clone the repositories and open issues and pull requests. |
| Gmail | Connected at claude.ai/customize/connectors and attached to the routine, for the two emails. |
| Repositories | Listed as the routine's sources.  A new repository needs adding there; the emails list any that aren't covered. |

### Files

| Filename    | Description                                  |
|-------------|----------------------------------------------|
| `PROMPT.md` | The agent's instructions, read on every run. |
