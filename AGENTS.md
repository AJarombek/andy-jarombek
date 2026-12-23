## Contributing

Every change lands through a pull request:

1. Commit to a feature branch and open a PR against `main`, following `.github/pull_request_template.md`.
2. End the PR description with the table `scripts/pr-lines.sh` prints: lines coded per language (additions minus
   deletions). Merged PRs' tables are added to my CodeHub spreadsheet (see `codehub/`), so the table must cover only
   this PR's changes. Regenerate it whenever the branch changes.
3. Merge once every check on the PR passes (`gh pr checks <number> --watch`). `main` requires the **Test** workflow's
   `codehub`, `cost-report` and `lint` jobs.

### Merging into `main`

Squash and merge every pull request into `main` in all of my repositories (`gh pr merge <number> --squash
--delete-branch`), so each PR is one commit on `main`. Don't create merge commits or rebase-merge. To undo a PR, revert
its squashed commit (`git revert <commit>`) in a new PR.

## Cost increases

In all of my repositories, a change that increases what I pay needs my explicit approval before it's merged, deployed
or applied. Agents never merge, deploy or apply one on their own, even when every check passes; the change waits until
I approve it: an approving review or comment from me (`AJarombek`) on the pull request, or my say-so in the
conversation. After that, it merges and deploys like any other change.

Cost increases include:

- New or bigger cloud resources: instances, containers or tasks, databases, load balancers, NAT gateways, public IPs,
  KMS keys, secrets, storage, and higher instance classes, memory or replica counts.
- Usage that grows: longer log or backup retention, more frequent schedules, more invocations, and paid API or model
  calls (such as Bedrock).
- New paid services, plans or subscriptions.
- More GitHub Actions minutes in a private repository (`jarombek-capital`, `family`, `saints-xctf-database`): a new
  workflow, a more frequent schedule, or a longer job.

When a change increases cost, or might:

1. Label its pull request (and issue, if there is one) `cost-increase`, creating the label if it's missing.
2. Add a **Cost Increase** section to the description: what will cost more, the estimated monthly increase at list
   prices, and why it's worth it.
3. Leave the pull request open for me, and say that it's waiting for my approval wherever you report on the work.

Changes that lower or don't change costs don't need this.

## File headers

Every file whose format supports comments starts with a header comment: a one-line description of the file,
`Author: Andrew Jarombek`, and `Date: M/D/YYYY`, the date the file was created. Use the comment style and wording the
repository already uses for that file type:

- Python: a module docstring ending with `Author:` and `Date:` lines.
- JavaScript and TypeScript: a `/** */` block with `@author Andrew Jarombek` and `@since M/D/YYYY`.
- Terraform, Java, Go and CSS: a `/** */` block (`//` lines in Go) with `Author:` and `Date:` lines.
- Shell, YAML, Dockerfiles, Makefiles, TOML and other `#` formats: `#` lines, after the shebang in scripts.
- Swift: Xcode's `//` header block.

Date a new file today. When you edit a file that has no header, add one, dated with the file's first commit
(`git log --diff-filter=A --follow --format=%ad --date=format:%-m/%-d/%Y -- <file> | tail -1`). Don't change an
existing header's date. Skip files that can't hold a comment (JSON, lock files), generated and vendored files, and
Markdown.

## Python

Use uv and ruff. Dependencies are dependency groups in `pyproject.toml`, one per tool (`codehub`, `cost-report`), locked
in `uv.lock`; run code with `uv run --group <tool>`, and add dependencies with `uv add --group <tool>`. Format and lint
with `uv run ruff format .` and `uv run ruff check .`, which CI checks.

## Agent skills

### Issue tracker

Issues live in this repo's GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels (needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
