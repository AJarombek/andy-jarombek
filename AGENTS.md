## Contributing

Every change lands through a pull request:

1. Commit to a feature branch and open a PR against `main`, following `.github/pull_request_template.md`.
2. End the PR description with the table `scripts/pr-lines.sh` prints: lines coded per language (additions minus
   deletions). Merged PRs' tables are added to my CodeHub spreadsheet (see `codehub/`), so the table must cover only
   this PR's changes. Regenerate it whenever the branch changes.
3. Merge once every check on the PR passes (`gh pr checks <number> --watch`). `main` requires the **Test** workflow's
   `codehub`, `cost-report` and `lint` jobs.

## Agent skills

### Issue tracker

Issues live in this repo's GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels (needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
