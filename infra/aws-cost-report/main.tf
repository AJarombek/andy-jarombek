/**
 * Read-only AWS role for the monthly AWS cost report workflow in .github/workflows/aws-cost-report.yml.
 * Author: Andrew Jarombek
 * Date: 12/22/2026
 */

provider "aws" {
  region = "us-east-1"
}

terraform {
  required_version = "~> 1.17.3"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75.0"
    }
  }

  backend "s3" {
    bucket  = "andrew-jarombek-terraform-state"
    encrypt = true
    key     = "andy-jarombek/infra/aws-cost-report"
    region  = "us-east-1"
  }
}

locals {
  tags = {
    Application = "andy-jarombek"
    Terraform   = "andy-jarombek/infra/aws-cost-report"
  }
}

# Created manually in the AWS console.
data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

# Only workflow runs on this repository's main branch can assume the role.  GitHub's immutable subject includes the
# owner and repository IDs, so a recreated repository with the same name can't.
resource "aws_iam_role" "cost_report" {
  name = "andy-jarombek-cost-report"
  tags = local.tags

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = "repo:AJarombek@12420525/andy-jarombek@1507662500:ref:refs/heads/main"
          }
        }
      }
    ]
  })
}

# List and describe resources, without reading data like S3 objects or secret values.
resource "aws_iam_role_policy_attachment" "view_only" {
  role       = aws_iam_role.cost_report.name
  policy_arn = "arn:aws:iam::aws:policy/job-function/ViewOnlyAccess"
}

resource "aws_iam_role_policy" "costs" {
  name = "andy-jarombek-cost-report"
  role = aws_iam_role.cost_report.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "ce:GetCostAndUsage",
          "ce:GetCostForecast",
          "cloudwatch:GetMetricData",
          "cloudwatch:GetMetricStatistics",
          "ecr:DescribeImages",
          "ecr:GetLifecyclePolicy",
          "ec2:DescribeRegions",
          "kms:DescribeKey",
          "kms:ListKeys",
          "s3:GetBucketLocation",
          # Names and metadata only; GetSecretValue isn't allowed.
          "secretsmanager:ListSecrets"
        ]
        Resource = "*"
      }
    ]
  })
}

output "role_arn" {
  value = aws_iam_role.cost_report.arn
}
