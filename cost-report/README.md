### Overview

Writes last month's AWS spend, and the resources that commonly cost money while idle, to my private **AWS Costs**
spreadsheet, for the monthly Cost Cutting routine ([agents/cost-cutting](../agents/cost-cutting)).

The [AWS Cost Report workflow](../.github/workflows/aws-cost-report.yml) runs on the 1st of every month at 6 AM Eastern,
an hour before the routine. It replaces these tabs on every run:

| Tab | Contents |
|-----|----------|
| **Summary** | The month reported, its total, the month before's, and this month's spend and forecast so far. |
| **Spend** | Each service's cost for the last three full months. |
| **Usage** | Last month's 30 most expensive usage types. |
| **Resources** | Resources worth reviewing in every region with spend: unattached volumes, unused Elastic IPs, NAT gateways, load balancers and their healthy targets, old snapshots, RDS instances, ECS services, ECR repositories without lifecycle policies, log groups that never expire, Lambda functions, and flat-fee resources like secrets, KMS keys and hosted zones. Estimates are rough us-east-1 prices. |

This repository is public, so the workflow only logs counts, never costs or resource names.

### Setup

| What | Where |
|------|-------|
| AWS | The `andy-jarombek-cost-report` role in [infra/aws-cost-report](../infra/aws-cost-report): AWS's view-only access plus Cost Explorer, assumable only by this repository's `main` branch. |
| Google Cloud | The `cost-report@andy-jarombek.iam.gserviceaccount.com` service account (repository variable `COST_REPORT_SERVICE_ACCOUNT`), through the same Workload Identity provider as CodeHub. The AWS Costs spreadsheet is shared with it as an editor. |

### Commands

```bash
# Run the tests
cd cost-report && uv run --group cost-report python -m unittest -v

# Check the AWS side without writing the spreadsheet
gh workflow run aws-cost-report.yml -f dry_run=true
```
