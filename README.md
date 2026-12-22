# andy-jarombek

![Maintained Label](https://img.shields.io/badge/Maintained-Yes-brightgreen?style=for-the-badge)

### Overview

Centralized location for my agentic workflows and local coding setup.

### Commands

```bash
# Install uv (https://docs.astral.sh/uv/), then:
uv sync --all-groups

# Format, lint and test
uv run ruff format .
uv run ruff check .
(cd codehub && uv run python -m unittest)
(cd cost-report && uv run --group cost-report python -m unittest)
```

### Directories

| Directory Name | Description                                                                          |
|----------------|--------------------------------------------------------------------------------------|
| `.github`      | GitHub Actions workflows.                                                            |
| `agents`       | Instructions for my scheduled cloud agents.                                          |
| `codehub`      | Adds the lines coded in my merged pull requests to my CodeHub spreadsheet.           |
| `cost-report`  | Writes last month's AWS spend to my AWS Costs spreadsheet for the cost cutting agent. |
| `docs/agents`  | How the engineering skills use this repo's issue tracker, labels and domain docs.    |
| `infra`        | Terraform for the AWS resources this repository's workflows use.                     |
| `scripts`      | `pr-lines.sh`, which prints the Lines Coded table for pull request descriptions.     |
| `vendor`       | Third-party agent skills copied for cloud routines (ponytail).                       |
