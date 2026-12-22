"""
Collect last month's AWS spend and the resources that commonly cost money while idle, and write them to the AWS Costs
spreadsheet for the monthly cost cutting agent (agents/cost-cutting/PROMPT.md).

Every tab the script writes is replaced on each run:
  Summary    - the month reported, its total, the month before's, and this month's spend and forecast so far
  Spend      - each service's cost for the last three full months
  Usage      - last month's 30 most expensive usage types
  Resources  - resources worth reviewing, with an estimated monthly cost where one can be estimated

Author: Andrew Jarombek
Date: 12/22/2026
"""

import argparse
import datetime
import json
import sys
from collections import defaultdict

SPREADSHEET_ID = "1uv0fERPP4w-3eYm9ml9gnrfE3gadUOXPBKPG0tmK01w"
GLOBAL_REGION = "us-east-1"

# Rough us-east-1 prices, in USD per month, for estimates only.  Cost Explorer has the actual spend.
EBS_GB_MONTH = {"gp3": 0.08, "gp2": 0.10, "io1": 0.125, "io2": 0.125, "st1": 0.045, "sc1": 0.015, "standard": 0.05}
SNAPSHOT_GB_MONTH = 0.05
PUBLIC_IPV4_MONTH = 3.65
NAT_GATEWAY_MONTH = 32.85
LOAD_BALANCER_MONTH = 16.43
SECRET_MONTH = 0.40
KMS_KEY_MONTH = 1.00
HOSTED_ZONE_MONTH = 0.50
LOG_GB_MONTH = 0.03
ECR_GB_MONTH = 0.10

RESOURCE_HEADER = ["Region", "Service", "Resource", "Detail", "Estimated Monthly Cost", "Why It's Listed"]


def month_bounds(today: datetime.date) -> list[tuple[datetime.date, datetime.date]]:
    """The last three full months, oldest first, as [start, end) date pairs."""
    first = today.replace(day=1)
    bounds = []
    for _ in range(3):
        end = first
        first = (first - datetime.timedelta(days=1)).replace(day=1)
        bounds.append((first, end))
    return list(reversed(bounds))


def spend_rows(responses: list[dict], months: list[tuple[datetime.date, datetime.date]]) -> list[list]:
    """
    Rows of each service's cost per month, most expensive last month first.
    :param responses: One Cost Explorer get_cost_and_usage response per month, grouped by SERVICE.
    """
    costs: dict[str, list[float]] = defaultdict(lambda: [0.0] * len(months))
    for i, response in enumerate(responses):
        for result in response["ResultsByTime"]:
            for group in result["Groups"]:
                costs[group["Keys"][0]][i] += float(group["Metrics"]["UnblendedCost"]["Amount"])

    header = ["Service"] + [start.strftime("%Y-%m") for start, _ in months] + ["Change From Last Month"]
    rows = []
    for service, amounts in sorted(costs.items(), key=lambda item: -item[1][-1]):
        if not any(round(amount, 2) for amount in amounts):
            continue
        rows.append([service] + [round(amount, 2) for amount in amounts] + [round(amounts[-1] - amounts[-2], 2)])
    return [header] + rows


def usage_rows(response: dict, limit: int = 30) -> list[list]:
    """Rows of last month's most expensive usage types, from a get_cost_and_usage response grouped by USAGE_TYPE."""
    usage = []
    for result in response["ResultsByTime"]:
        for group in result["Groups"]:
            cost = float(group["Metrics"]["UnblendedCost"]["Amount"])
            quantity = float(group["Metrics"]["UsageQuantity"]["Amount"])
            if round(cost, 2):
                usage.append([group["Keys"][0], round(cost, 2), round(quantity, 2)])
    return [["Usage Type", "Cost", "Quantity"]] + sorted(usage, key=lambda row: -row[1])[:limit]


def regions_with_spend(response: dict) -> list[str]:
    """Regions with spend last month, from a get_cost_and_usage response grouped by REGION, plus us-east-1."""
    regions = {GLOBAL_REGION}
    for result in response["ResultsByTime"]:
        for group in result["Groups"]:
            region = group["Keys"][0]
            if region not in ("global", "NoRegion") and float(group["Metrics"]["UnblendedCost"]["Amount"]) >= 0.01:
                regions.add(region)
    return sorted(regions)


def paginate(client, operation: str, key: str, **kwargs) -> list:
    if client.can_paginate(operation):
        return [item for page in client.get_paginator(operation).paginate(**kwargs) for item in page.get(key, [])]
    return getattr(client, operation)(**kwargs).get(key, [])


def money(amount: float | None):
    return "" if amount is None else round(amount, 2)


def ec2_resources(ec2, region: str, today: datetime.date) -> list[list]:
    rows = []
    for volume in paginate(ec2, "describe_volumes", "Volumes", Filters=[{"Name": "status", "Values": ["available"]}]):
        price = EBS_GB_MONTH.get(volume["VolumeType"], 0.08)
        rows.append(
            [
                region,
                "EBS",
                volume["VolumeId"],
                f"{volume['Size']} GB {volume['VolumeType']}",
                money(volume["Size"] * price),
                "Not attached to an instance",
            ]
        )
    for address in ec2.describe_addresses().get("Addresses", []):
        if "AssociationId" not in address:
            rows.append(
                [
                    region,
                    "EC2",
                    address.get("AllocationId", address.get("PublicIp")),
                    address.get("PublicIp", ""),
                    money(PUBLIC_IPV4_MONTH),
                    "Elastic IP not associated with anything",
                ]
            )
    for gateway in paginate(ec2, "describe_nat_gateways", "NatGateways"):
        if gateway["State"] in ("available", "pending"):
            rows.append(
                [
                    region,
                    "VPC",
                    gateway["NatGatewayId"],
                    f"VPC {gateway['VpcId']}",
                    money(NAT_GATEWAY_MONTH),
                    "NAT gateways cost about $33 a month plus data, even when unused",
                ]
            )
    for reservation in paginate(ec2, "describe_instances", "Reservations"):
        for instance in reservation["Instances"]:
            state = instance["State"]["Name"]
            if state == "terminated":
                continue
            name = next((tag["Value"] for tag in instance.get("Tags", []) if tag["Key"] == "Name"), "")
            why = "Stopped, but its EBS volumes are still billed" if state == "stopped" else "Running instance"
            rows.append(
                [region, "EC2", instance["InstanceId"], f"{instance['InstanceType']} {state} {name}".strip(), "", why]
            )

    cutoff = today - datetime.timedelta(days=90)
    snapshots = [
        snapshot
        for snapshot in paginate(ec2, "describe_snapshots", "Snapshots", OwnerIds=["self"])
        if snapshot["StartTime"].date() < cutoff
    ]
    if snapshots:
        size = sum(snapshot["VolumeSize"] for snapshot in snapshots)
        rows.append(
            [
                region,
                "EBS",
                f"{len(snapshots)} snapshots",
                f"{size} GB of volumes, older than 90 days",
                money(size * SNAPSHOT_GB_MONTH),
                "Old snapshots; the estimate is an upper bound, since they're incremental",
            ]
        )
    return rows


def load_balancer_resources(elbv2, region: str) -> list[list]:
    rows = []
    for balancer in paginate(elbv2, "describe_load_balancers", "LoadBalancers"):
        groups = elbv2.describe_target_groups(LoadBalancerArn=balancer["LoadBalancerArn"]).get("TargetGroups", [])
        healthy = sum(
            1
            for group in groups
            for target in elbv2.describe_target_health(TargetGroupArn=group["TargetGroupArn"])[
                "TargetHealthDescriptions"
            ]
            if target["TargetHealth"]["State"] == "healthy"
        )
        why = "No healthy targets" if healthy == 0 else f"{healthy} healthy targets"
        rows.append(
            [
                region,
                "ELB",
                balancer["LoadBalancerName"],
                f"{balancer['Type']} {balancer['Scheme']}",
                money(LOAD_BALANCER_MONTH),
                why,
            ]
        )
    return rows


def rds_resources(rds, region: str) -> list[list]:
    rows = []
    for instance in paginate(rds, "describe_db_instances", "DBInstances"):
        detail = (
            f"{instance['DBInstanceClass']} {instance['Engine']} {instance['EngineVersion']}, "
            f"{instance['AllocatedStorage']} GB {instance.get('StorageType', '')}"
            f"{', Multi-AZ' if instance.get('MultiAZ') else ''}, {instance['DBInstanceStatus']}"
        )
        rows.append([region, "RDS", instance["DBInstanceIdentifier"], detail, "", "Database instance"])
    snapshots = paginate(rds, "describe_db_snapshots", "DBSnapshots", SnapshotType="manual")
    if snapshots:
        size = sum(snapshot["AllocatedStorage"] for snapshot in snapshots)
        rows.append(
            [
                region,
                "RDS",
                f"{len(snapshots)} manual snapshots",
                f"{size} GB allocated",
                money(size * SNAPSHOT_GB_MONTH * 1.9),
                "Manual snapshots are kept until deleted",
            ]
        )
    return rows


def ecs_resources(ecs, region: str) -> list[list]:
    rows = []
    for cluster in paginate(ecs, "list_clusters", "clusterArns"):
        service_arns = paginate(ecs, "list_services", "serviceArns", cluster=cluster)
        for i in range(0, len(service_arns), 10):
            for service in ecs.describe_services(cluster=cluster, services=service_arns[i : i + 10])["services"]:
                task = ecs.describe_task_definition(taskDefinition=service["taskDefinition"])["taskDefinition"]
                detail = (
                    f"{service['runningCount']}/{service['desiredCount']} tasks, {task.get('cpu', '?')} CPU, "
                    f"{task.get('memory', '?')} MB, {service.get('launchType', 'capacity provider')}"
                )
                rows.append(
                    [region, "ECS", f"{cluster.split('/')[-1]}/{service['serviceName']}", detail, "", "Running service"]
                )
    return rows


def ecr_resources(ecr, region: str) -> list[list]:
    rows = []
    for repository in paginate(ecr, "describe_repositories", "repositories"):
        name = repository["repositoryName"]
        images = paginate(ecr, "describe_images", "imageDetails", repositoryName=name)
        size = sum(image.get("imageSizeInBytes", 0) for image in images) / 1e9
        try:
            ecr.get_lifecycle_policy(repositoryName=name)
            policy = True
        except ecr.exceptions.LifecyclePolicyNotFoundException:
            policy = False
        if not policy and images:
            rows.append(
                [
                    region,
                    "ECR",
                    name,
                    f"{len(images)} images, {size:.2f} GB",
                    money(size * ECR_GB_MONTH),
                    "No lifecycle policy, so old images are kept forever",
                ]
            )
    return rows


def log_resources(logs, region: str) -> list[list]:
    rows = []
    for group in paginate(logs, "describe_log_groups", "logGroups"):
        size = group.get("storedBytes", 0) / 1e9
        if "retentionInDays" not in group and size >= 0.1:
            rows.append(
                [
                    region,
                    "CloudWatch Logs",
                    group["logGroupName"],
                    f"{size:.2f} GB stored",
                    money(size * LOG_GB_MONTH),
                    "Never expires",
                ]
            )
    return rows


def lambda_resources(lambda_client, region: str) -> list[list]:
    return [
        [
            region,
            "Lambda",
            function["FunctionName"],
            (
                f"{function.get('Runtime', 'container')}, "
                f"{function['MemorySize']} MB, last modified {function['LastModified'][:10]}"
            ),
            "",
            "Function",
        ]
        for function in paginate(lambda_client, "list_functions", "Functions")
    ]


def flat_fee_resources(session, region: str) -> list[list]:
    rows = []
    secrets = paginate(session.client("secretsmanager", region_name=region), "list_secrets", "SecretList")
    if secrets:
        rows.append(
            [
                region,
                "Secrets Manager",
                f"{len(secrets)} secrets",
                ", ".join(s["Name"] for s in secrets),
                money(len(secrets) * SECRET_MONTH),
                "$0.40 a month each",
            ]
        )
    kms = session.client("kms", region_name=region)
    keys = []
    for key in paginate(kms, "list_keys", "Keys"):
        metadata = kms.describe_key(KeyId=key["KeyId"])["KeyMetadata"]
        if metadata["KeyManager"] == "CUSTOMER" and metadata["KeyState"] == "Enabled":
            keys.append(key["KeyId"])
    if keys:
        rows.append(
            [
                region,
                "KMS",
                f"{len(keys)} customer managed keys",
                ", ".join(keys),
                money(len(keys) * KMS_KEY_MONTH),
                "$1 a month each",
            ]
        )
    return rows


def global_resources(session) -> list[list]:
    zones = paginate(session.client("route53"), "list_hosted_zones", "HostedZones")
    rows = [
        [
            "global",
            "Route 53",
            zone["Name"],
            f"{zone['ResourceRecordSetCount']} records{', private' if zone['Config'].get('PrivateZone') else ''}",
            money(HOSTED_ZONE_MONTH),
            "$0.50 a month each",
        ]
        for zone in zones
    ]
    distributions = session.client("cloudfront").list_distributions()["DistributionList"].get("Items", [])
    rows += [
        [
            "global",
            "CloudFront",
            distribution["Id"],
            (
                f"{', '.join(distribution['Aliases'].get('Items', []))} "
                f"({'enabled' if distribution['Enabled'] else 'disabled'}, {distribution['PriceClass']})"
            ),
            "",
            "Distribution",
        ]
        for distribution in distributions
    ]
    s3 = session.client("s3")
    rows += [
        ["global", "S3", bucket["Name"], f"created {bucket['CreationDate'].date()}", "", "Bucket"]
        for bucket in s3.list_buckets()["Buckets"]
    ]
    return rows


def checked(region: str, service: str, check, *args) -> list[list]:
    """Run one check, turning an AWS error (such as a missing permission) into a row instead of failing the report."""
    from botocore.exceptions import ClientError

    try:
        return check(*args)
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "Error")
        return [[region, service, "", "", "", f"Couldn't check: {code}"]]


def month_forecast(ce, today: datetime.date, month_to_date: float) -> float | None:
    """
    This month's spend so far plus Cost Explorer's forecast for its remaining days, or None if it can't forecast.
    The forecast is summed by day: with MONTHLY granularity, Cost Explorer forecasts the whole month, including the
    spend so far.
    """
    from botocore.exceptions import ClientError

    next_month = (today.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
    try:
        response = ce.get_cost_forecast(
            TimePeriod={"Start": today.isoformat(), "End": next_month.isoformat()},
            Metric="UNBLENDED_COST",
            Granularity="DAILY",
        )
    except ClientError:  # Cost Explorer can't forecast without enough history.
        return None
    return month_to_date + sum(float(day["MeanValue"]) for day in response["ForecastResultsByTime"])


def collect(session, today: datetime.date) -> dict[str, list[list]]:
    """Every tab's rows."""
    ce = session.client("ce", region_name=GLOBAL_REGION)
    months = month_bounds(today)

    def costs(start, end, group_by, metrics=("UnblendedCost",)):
        return ce.get_cost_and_usage(
            TimePeriod={"Start": start.isoformat(), "End": end.isoformat()},
            Granularity="MONTHLY",
            Metrics=list(metrics),
            GroupBy=[{"Type": "DIMENSION", "Key": group_by}],
        )

    def total(start, end) -> float:
        response = ce.get_cost_and_usage(
            TimePeriod={"Start": start.isoformat(), "End": end.isoformat()},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
        )
        return sum(float(result["Total"]["UnblendedCost"]["Amount"]) for result in response["ResultsByTime"])

    spend = spend_rows([costs(start, end, "SERVICE") for start, end in months], months)
    last_start, last_end = months[-1]
    usage = usage_rows(costs(last_start, last_end, "USAGE_TYPE", ("UnblendedCost", "UsageQuantity")))
    regions = regions_with_spend(costs(last_start, last_end, "REGION"))

    this_month = today.replace(day=1)
    month_to_date = total(this_month, today) if today > this_month else 0.0
    forecast = month_forecast(ce, today, month_to_date)

    resources = []
    for region in regions:
        resources += checked(region, "EC2", ec2_resources, session.client("ec2", region_name=region), region, today)
        resources += checked(
            region, "ELB", load_balancer_resources, session.client("elbv2", region_name=region), region
        )
        resources += checked(region, "RDS", rds_resources, session.client("rds", region_name=region), region)
        resources += checked(region, "ECS", ecs_resources, session.client("ecs", region_name=region), region)
        resources += checked(region, "ECR", ecr_resources, session.client("ecr", region_name=region), region)
        resources += checked(
            region, "CloudWatch Logs", log_resources, session.client("logs", region_name=region), region
        )
        resources += checked(region, "Lambda", lambda_resources, session.client("lambda", region_name=region), region)
        resources += checked(region, "Secrets Manager and KMS", flat_fee_resources, session, region)
    resources += checked("global", "Route 53, CloudFront and S3", global_resources, session)

    summary = [
        ["Field", "Value"],
        ["Generated", datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")],
        ["Month Reported", last_start.strftime("%Y-%m")],
        ["Total", round(sum(row[-2] for row in spend[1:]), 2)],
        ["Month Before", round(sum(row[-3] for row in spend[1:]), 2)],
        [f"{this_month.strftime('%Y-%m')} So Far", round(month_to_date, 2)],
        [f"{this_month.strftime('%Y-%m')} Forecast", money(forecast)],
        ["Regions Checked", ", ".join(regions)],
    ]
    return {"Summary": summary, "Spend": spend, "Usage": usage, "Resources": [RESOURCE_HEADER] + resources}


def write_tabs(tabs: dict[str, list[list]], spreadsheet_id: str = SPREADSHEET_ID) -> None:
    """Replace each tab's contents, creating tabs that don't exist and removing the default Sheet1."""
    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/spreadsheets"])
    session = AuthorizedSession(credentials)
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}"

    response = session.get(url, params={"fields": "sheets.properties"})
    response.raise_for_status()
    existing = {sheet["properties"]["title"]: sheet["properties"]["sheetId"] for sheet in response.json()["sheets"]}

    requests = [{"addSheet": {"properties": {"title": title}}} for title in tabs if title not in existing]
    if "Sheet1" in existing and "Sheet1" not in tabs:
        requests.append({"deleteSheet": {"sheetId": existing["Sheet1"]}})
    if requests:
        session.post(f"{url}:batchUpdate", json={"requests": requests}).raise_for_status()

    session.post(f"{url}/values:batchClear", json={"ranges": [f"'{title}'" for title in tabs]}).raise_for_status()
    session.post(
        f"{url}/values:batchUpdate",
        json={
            "valueInputOption": "RAW",
            "data": [{"range": f"'{title}'!A1", "values": rows} for title, rows in tabs.items()],
        },
    ).raise_for_status()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    parser.add_argument("--dry-run", action="store_true", help="Print the tabs as JSON instead of writing them")
    args = parser.parse_args()

    import boto3

    tabs = collect(boto3.Session(), datetime.date.today())
    # This repository is public, and so are its workflow logs, so only counts are printed.
    month = tabs["Summary"][2][1]
    print(f"Collected {month}: {len(tabs['Spend']) - 1} services, {len(tabs['Resources']) - 1} resources.")
    if args.dry_run:
        print(json.dumps(tabs, indent=2, default=str))
        return 0

    write_tabs(tabs)
    print("Updated the AWS Costs spreadsheet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
