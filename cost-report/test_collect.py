"""
Tests for collect.py, with fake AWS clients.
Author: Andrew Jarombek
Date: 12/22/2026
"""

import datetime
import types
import unittest
from unittest import mock

import collect
from botocore.exceptions import ClientError


def cost_response(groups: dict[str, float], quantity: float = 0.0) -> dict:
    return {
        "ResultsByTime": [
            {
                "Groups": [
                    {
                        "Keys": [key],
                        "Metrics": {
                            "UnblendedCost": {"Amount": str(amount)},
                            "UsageQuantity": {"Amount": str(quantity)},
                        },
                    }
                    for key, amount in groups.items()
                ]
            }
        ]
    }


class FakeClient:
    """
    Answers AWS calls from canned responses: a response, or a function of the call's arguments.  When paginated, a
    response can be a list of pages.
    """

    def __init__(self, paginated: bool = False, **responses):
        self.paginated = paginated
        self.responses = responses
        self.calls = []

    def can_paginate(self, operation: str) -> bool:
        return self.paginated

    def get_paginator(self, operation: str):
        client = self

        class Paginator:
            def paginate(self, **kwargs):
                pages = client.call(operation, kwargs)
                return pages if isinstance(pages, list) else [pages]

        return Paginator()

    def call(self, operation: str, kwargs: dict):
        self.calls.append((operation, kwargs))
        response = self.responses.get(operation, {})
        return response(**kwargs) if callable(response) else response

    def __getattr__(self, operation: str):
        if operation.startswith("_"):
            raise AttributeError(operation)
        return lambda **kwargs: self.call(operation, kwargs)


class FakeSession:
    """A boto3 session whose clients are FakeClients, by service name."""

    def __init__(self, **clients):
        self.clients = clients

    def client(self, service: str, region_name: str | None = None):
        return self.clients.get(service, FakeClient())


def client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, "Operation")


class TestMonths(unittest.TestCase):
    def test_last_three_full_months(self) -> None:
        self.assertEqual(
            [
                (datetime.date(2026, 10, 1), datetime.date(2026, 11, 1)),
                (datetime.date(2026, 11, 1), datetime.date(2026, 12, 1)),
                (datetime.date(2026, 12, 1), datetime.date(2027, 1, 1)),
            ],
            collect.month_bounds(datetime.date(2027, 1, 1)),
        )


class TestSpend(unittest.TestCase):
    def test_sorts_by_last_month_and_skips_zero_services(self) -> None:
        months = collect.month_bounds(datetime.date(2026, 12, 1))
        responses = [
            cost_response({"Amazon ECS": 70, "AWS Lambda": 30, "Tax": 0.001}),
            cost_response({"Amazon ECS": 73, "AWS Lambda": 20}),
            cost_response({"Amazon ECS": 71.004, "AWS Lambda": 80, "Amazon Bedrock": 5}),
        ]
        rows = collect.spend_rows(responses, months)

        self.assertEqual(["Service", "2026-09", "2026-10", "2026-11", "Change From Last Month"], rows[0])
        self.assertEqual(["AWS Lambda", 30, 20, 80, 60], rows[1])
        self.assertEqual(["Amazon ECS", 70, 73, 71.0, -2.0], rows[2])
        self.assertEqual(["Amazon Bedrock", 0, 0, 5, 5], rows[3])
        self.assertEqual(4, len(rows))

    def test_usage_types_are_ranked_and_limited(self) -> None:
        rows = collect.usage_rows(cost_response({"USE1-PublicIPv4:InUseAddress": 40, "BoxUsage": 2, "Free": 0}, 9), 1)
        self.assertEqual([["Usage Type", "Cost", "Quantity"], ["USE1-PublicIPv4:InUseAddress", 40, 9]], rows)

    def test_regions_with_spend_always_include_us_east_1(self) -> None:
        response = cost_response({"us-west-2": 1.5, "global": 9, "NoRegion": 3, "eu-west-1": 0.001})
        self.assertEqual(["us-east-1", "us-west-2"], collect.regions_with_spend(response))


class FakeCostExplorer:
    def __init__(self, daily: list[float]):
        self.daily = daily
        self.request = None

    def get_cost_forecast(self, **request):
        self.request = request
        return {"ForecastResultsByTime": [{"MeanValue": str(amount)} for amount in self.daily]}


class TestForecast(unittest.TestCase):
    def test_adds_the_remaining_days_to_the_spend_so_far(self) -> None:
        ce = FakeCostExplorer([8.82, 8.83, 8.9])
        self.assertAlmostEqual(187.51 + 26.55, collect.month_forecast(ce, datetime.date(2026, 12, 29), 187.51))
        self.assertEqual({"Start": "2026-12-29", "End": "2027-01-01"}, ce.request["TimePeriod"])
        self.assertEqual("DAILY", ce.request["Granularity"])


class TestEc2Resources(unittest.TestCase):
    def test_lists_idle_resources(self) -> None:
        old = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
        recent = datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC)
        ec2 = FakeClient(
            describe_volumes={"Volumes": [{"VolumeId": "vol-1", "Size": 100, "VolumeType": "gp2"}]},
            describe_addresses={
                "Addresses": [
                    {"AllocationId": "eipalloc-1", "PublicIp": "1.2.3.4"},
                    {"AllocationId": "eipalloc-2", "PublicIp": "5.6.7.8", "AssociationId": "a-1"},
                ]
            },
            describe_nat_gateways={"NatGateways": [{"NatGatewayId": "nat-1", "VpcId": "vpc-1", "State": "deleted"}]},
            describe_instances={
                "Reservations": [
                    {
                        "Instances": [
                            {"InstanceId": "i-1", "InstanceType": "t3.micro", "State": {"Name": "stopped"}},
                            {"InstanceId": "i-2", "InstanceType": "t3.micro", "State": {"Name": "terminated"}},
                        ]
                    }
                ]
            },
            describe_snapshots={
                "Snapshots": [{"VolumeSize": 8, "StartTime": old}, {"VolumeSize": 30, "StartTime": recent}]
            },
        )
        rows = collect.ec2_resources(ec2, "us-east-1", datetime.date(2026, 12, 22))

        self.assertEqual(["vol-1", "eipalloc-1", "i-1", "1 snapshots"], [row[2] for row in rows])
        self.assertEqual(10.0, rows[0][4])
        self.assertEqual(collect.PUBLIC_IPV4_MONTH, rows[1][4])
        self.assertIn("Stopped", rows[2][5])
        self.assertEqual(0.4, rows[3][4])
        self.assertTrue(all(len(row) == len(collect.RESOURCE_HEADER) for row in rows))


class TestLogResources(unittest.TestCase):
    def test_only_large_log_groups_without_retention(self) -> None:
        logs = FakeClient(
            describe_log_groups={
                "logGroups": [
                    {"logGroupName": "/aws/lambda/big", "storedBytes": 2e9},
                    {"logGroupName": "/aws/lambda/kept", "storedBytes": 2e9, "retentionInDays": 14},
                    {"logGroupName": "/aws/lambda/small", "storedBytes": 1e6},
                ]
            }
        )
        rows = collect.log_resources(logs, "us-east-1")
        self.assertEqual(
            [["us-east-1", "CloudWatch Logs", "/aws/lambda/big", "2.00 GB stored", 0.06, "Never expires"]], rows
        )


class TestLoadBalancerResources(unittest.TestCase):
    def test_counts_healthy_targets_across_target_groups(self) -> None:
        elbv2 = FakeClient(
            describe_load_balancers={
                "LoadBalancers": [
                    {"LoadBalancerArn": "arn:idle", "LoadBalancerName": "idle", "Type": "application", "Scheme": "x"},
                    {"LoadBalancerArn": "arn:busy", "LoadBalancerName": "busy", "Type": "network", "Scheme": "y"},
                ]
            },
            describe_target_groups=lambda LoadBalancerArn: {
                "TargetGroups": {
                    "arn:idle": [{"TargetGroupArn": "tg:idle"}],
                    "arn:busy": [{"TargetGroupArn": "tg:a"}, {"TargetGroupArn": "tg:b"}],
                }[LoadBalancerArn]
            },
            describe_target_health=lambda TargetGroupArn: {
                "TargetHealthDescriptions": [
                    {"TargetHealth": {"State": state}}
                    for state in {"tg:idle": ["unhealthy", "draining"], "tg:a": ["healthy"], "tg:b": ["healthy"]}[
                        TargetGroupArn
                    ]
                ]
            },
        )
        rows = collect.load_balancer_resources(elbv2, "us-east-1")

        self.assertEqual(
            [
                ["us-east-1", "ELB", "idle", "application x", collect.LOAD_BALANCER_MONTH, "No healthy targets"],
                ["us-east-1", "ELB", "busy", "network y", collect.LOAD_BALANCER_MONTH, "2 healthy targets"],
            ],
            rows,
        )


class TestRdsResources(unittest.TestCase):
    def test_lists_instances_and_totals_manual_snapshots(self) -> None:
        rds = FakeClient(
            describe_db_instances={
                "DBInstances": [
                    {
                        "DBInstanceIdentifier": "db",
                        "DBInstanceClass": "db.t4g.micro",
                        "Engine": "mysql",
                        "EngineVersion": "8.4.7",
                        "AllocatedStorage": 20,
                        "StorageType": "gp3",
                        "MultiAZ": True,
                        "DBInstanceStatus": "available",
                    }
                ]
            },
            describe_db_snapshots=lambda SnapshotType: {
                "DBSnapshots": [{"AllocatedStorage": 20}, {"AllocatedStorage": 30}] if SnapshotType == "manual" else []
            },
        )
        rows = collect.rds_resources(rds, "us-east-1")

        self.assertEqual("db.t4g.micro mysql 8.4.7, 20 GB gp3, Multi-AZ, available", rows[0][3])
        self.assertEqual(["us-east-1", "RDS", "2 manual snapshots", "50 GB allocated", 4.75], rows[1][:5])


class TestEcsResources(unittest.TestCase):
    def test_describes_services_in_groups_of_ten(self) -> None:
        arns = [f"arn:aws:ecs:us-east-1:1:service/web/svc{i}" for i in range(23)]
        ecs = FakeClient(
            list_clusters={"clusterArns": ["arn:aws:ecs:us-east-1:1:cluster/web"]},
            list_services={"serviceArns": arns},
            describe_services=lambda cluster, services: {
                "services": [
                    {
                        "serviceName": arn.split("/")[-1],
                        "taskDefinition": "task:1",
                        "runningCount": 1,
                        "desiredCount": 1,
                        "launchType": "FARGATE",
                    }
                    for arn in services
                ]
            },
            describe_task_definition={"taskDefinition": {"cpu": "256", "memory": "512"}},
        )
        rows = collect.ecs_resources(ecs, "us-east-1")

        groups = [len(kwargs["services"]) for operation, kwargs in ecs.calls if operation == "describe_services"]
        self.assertEqual([10, 10, 3], groups)
        self.assertEqual(23, len(rows))
        self.assertEqual(["us-east-1", "ECS", "web/svc0", "1/1 tasks, 256 CPU, 512 MB, FARGATE"], rows[0][:4])


class TestEcrResources(unittest.TestCase):
    def test_lists_only_repositories_with_images_and_no_lifecycle_policy(self) -> None:
        class LifecyclePolicyNotFoundException(Exception):
            pass

        def lifecycle_policy(repositoryName):
            if repositoryName != "kept":
                raise LifecyclePolicyNotFoundException()
            return {"lifecyclePolicyText": "{}"}

        ecr = FakeClient(
            describe_repositories={
                "repositories": [{"repositoryName": "kept"}, {"repositoryName": "growing"}, {"repositoryName": "empty"}]
            },
            describe_images=lambda repositoryName: {
                "imageDetails": [] if repositoryName == "empty" else [{"imageSizeInBytes": 1.5e9}, {}]
            },
            get_lifecycle_policy=lifecycle_policy,
        )
        ecr.exceptions = types.SimpleNamespace(LifecyclePolicyNotFoundException=LifecyclePolicyNotFoundException)

        self.assertEqual(
            [
                [
                    "us-east-1",
                    "ECR",
                    "growing",
                    "2 images, 1.50 GB",
                    0.15,
                    "No lifecycle policy, so old images are kept forever",
                ]
            ],
            collect.ecr_resources(ecr, "us-east-1"),
        )


LAMBDA_FUNCTIONS = [
    {"FunctionName": "a", "Runtime": "python3.14", "MemorySize": 128, "LastModified": "2026-12-01T00:00:00Z"},
    {"FunctionName": "b", "MemorySize": 512, "LastModified": "2026-11-02T10:00:00Z"},
]


class TestLambdaResources(unittest.TestCase):
    def test_paginated_and_unpaginated_responses_give_the_same_rows(self) -> None:
        unpaginated = FakeClient(list_functions={"Functions": LAMBDA_FUNCTIONS})
        paginated = FakeClient(
            paginated=True,
            list_functions=[{"Functions": LAMBDA_FUNCTIONS[:1]}, {"Functions": LAMBDA_FUNCTIONS[1:]}],
        )
        rows = collect.lambda_resources(unpaginated, "us-east-1")

        self.assertEqual(rows, collect.lambda_resources(paginated, "us-east-1"))
        self.assertEqual("python3.14, 128 MB, last modified 2026-12-01", rows[0][3])
        self.assertEqual("container, 512 MB, last modified 2026-11-02", rows[1][3])


class TestFlatFeeResources(unittest.TestCase):
    def test_counts_secrets_and_only_enabled_customer_managed_keys(self) -> None:
        metadata = {
            "mine": {"KeyManager": "CUSTOMER", "KeyState": "Enabled"},
            "aws": {"KeyManager": "AWS", "KeyState": "Enabled"},
            "deleting": {"KeyManager": "CUSTOMER", "KeyState": "PendingDeletion"},
            "off": {"KeyManager": "CUSTOMER", "KeyState": "Disabled"},
        }
        session = FakeSession(
            secretsmanager=FakeClient(list_secrets={"SecretList": [{"Name": "one"}, {"Name": "two"}]}),
            kms=FakeClient(
                list_keys={"Keys": [{"KeyId": key} for key in metadata]},
                describe_key=lambda KeyId: {"KeyMetadata": metadata[KeyId]},
            ),
        )
        rows = collect.flat_fee_resources(session, "us-east-1")

        self.assertEqual(["us-east-1", "Secrets Manager", "2 secrets", "one, two", 0.8], rows[0][:5])
        self.assertEqual(["us-east-1", "KMS", "1 customer managed keys", "mine", 1.0], rows[1][:5])

    def test_nothing_to_list(self) -> None:
        self.assertEqual([], collect.flat_fee_resources(FakeSession(), "us-east-1"))


def global_clients() -> dict:
    return {
        "route53": FakeClient(
            list_hosted_zones={
                "HostedZones": [
                    {"Name": "jarombek.com.", "ResourceRecordSetCount": 12, "Config": {}},
                    {"Name": "internal.", "ResourceRecordSetCount": 3, "Config": {"PrivateZone": True}},
                ]
            }
        ),
        "cloudfront": FakeClient(
            list_distributions={
                "DistributionList": {
                    "Items": [
                        {"Id": "E1", "Aliases": {"Items": ["jarombek.com"]}, "Enabled": True, "PriceClass": "All"},
                        {"Id": "E2", "Aliases": {}, "Enabled": False, "PriceClass": "PriceClass_100"},
                    ]
                }
            }
        ),
        "s3": FakeClient(
            list_buckets={"Buckets": [{"Name": "bucket", "CreationDate": datetime.datetime(2020, 5, 1, 12)}]}
        ),
    }


class TestGlobalResources(unittest.TestCase):
    def test_lists_zones_distributions_and_buckets(self) -> None:
        rows = collect.global_resources(FakeSession(**global_clients()))

        self.assertEqual(
            [
                ["global", "Route 53", "jarombek.com.", "12 records", 0.5, "$0.50 a month each"],
                ["global", "Route 53", "internal.", "3 records, private", 0.5, "$0.50 a month each"],
                ["global", "CloudFront", "E1", "jarombek.com (enabled, All)", "", "Distribution"],
                ["global", "CloudFront", "E2", " (disabled, PriceClass_100)", "", "Distribution"],
                ["global", "S3", "bucket", "created 2020-05-01", "", "Bucket"],
            ],
            rows,
        )


class TestChecked(unittest.TestCase):
    def test_an_aws_error_becomes_a_row(self) -> None:
        def denied(*args):
            raise client_error("AccessDeniedException")

        self.assertEqual(
            [["us-west-2", "ECR", "", "", "", "Couldn't check: AccessDeniedException"]],
            collect.checked("us-west-2", "ECR", denied, "unused"),
        )

    def test_other_errors_are_raised(self) -> None:
        def broken():
            raise KeyError("Functions")

        with self.assertRaises(KeyError):
            collect.checked("us-east-1", "Lambda", broken)


class FakeCostAndUsage(FakeClient):
    """Cost Explorer with three months of service spend, one usage type, and one region."""

    def __init__(self, month_to_date: float = 12.5, forecast: list[float] | Exception | None = None):
        def costs(TimePeriod, Granularity, Metrics, GroupBy=None):
            if GroupBy is None:
                return {"ResultsByTime": [{"Total": {"UnblendedCost": {"Amount": str(month_to_date)}}}]}
            key = GroupBy[0]["Key"]
            if key == "SERVICE":
                month = TimePeriod["Start"][:7]
                return cost_response({"AWS Lambda": {"2026-09": 1, "2026-10": 2, "2026-11": 3}.get(month, 4)})
            return cost_response({"USAGE_TYPE": {"BoxUsage": 3}, "REGION": {"us-east-1": 3}}[key])

        def cost_forecast(**request):
            if isinstance(forecast, Exception):
                raise forecast
            return {"ForecastResultsByTime": [{"MeanValue": str(amount)} for amount in forecast or []]}

        super().__init__(get_cost_and_usage=costs, get_cost_forecast=cost_forecast)


class TestCollect(unittest.TestCase):
    def summary(self, tabs: dict) -> dict:
        return dict(tabs["Summary"][1:])

    def test_summary_on_the_first_day_of_a_month_without_a_forecast(self) -> None:
        ce = FakeCostAndUsage(forecast=client_error("DataUnavailableException"))
        tabs = collect.collect(FakeSession(ce=ce, **global_clients()), datetime.date(2026, 12, 1))
        summary = self.summary(tabs)

        self.assertEqual(["Summary", "Spend", "Usage", "Resources"], list(tabs))
        self.assertEqual("2026-11", summary["Month Reported"])
        self.assertEqual(3.0, summary["Total"])
        self.assertEqual(2.0, summary["Month Before"])
        self.assertEqual(0.0, summary["2026-12 So Far"], "no spend is looked up for a month with no days yet")
        self.assertEqual("", summary["2026-12 Forecast"])
        self.assertEqual("us-east-1", summary["Regions Checked"])
        totals = [
            kwargs for operation, kwargs in ce.calls if operation == "get_cost_and_usage" and "GroupBy" not in kwargs
        ]
        self.assertEqual([], totals)

    def test_summary_mid_month_adds_the_forecast_to_the_spend_so_far(self) -> None:
        ce = FakeCostAndUsage(month_to_date=12.5, forecast=[1.25, 1.25])
        summary = self.summary(collect.collect(FakeSession(ce=ce, **global_clients()), datetime.date(2026, 12, 30)))

        self.assertEqual(12.5, summary["2026-12 So Far"])
        self.assertEqual(15.0, summary["2026-12 Forecast"])

    def test_one_check_without_permission_adds_a_row_and_the_others_still_run(self) -> None:
        def denied(**kwargs):
            raise client_error("AccessDenied")

        session = FakeSession(
            ce=FakeCostAndUsage(forecast=[]),
            elbv2=FakeClient(describe_load_balancers=denied),
            **{"lambda": FakeClient(list_functions={"Functions": LAMBDA_FUNCTIONS})},
            **global_clients(),
        )
        resources = collect.collect(session, datetime.date(2026, 12, 15))["Resources"]

        self.assertEqual(collect.RESOURCE_HEADER, resources[0])
        self.assertIn(["us-east-1", "ELB", "", "", "", "Couldn't check: AccessDenied"], resources)
        self.assertEqual(["a", "b"], [row[2] for row in resources if row[1] == "Lambda"])
        self.assertEqual(3, sum(1 for row in resources if row[1] == "S3" or row[1] == "CloudFront"))


class FakeSheetsSession:
    """An AuthorizedSession for the Sheets API that records each request."""

    def __init__(self, titles: list[str]):
        self.titles = titles
        self.requests = []

    def response(self, body: dict | None = None):
        return mock.Mock(json=lambda: body or {}, raise_for_status=lambda: None)

    def get(self, url, params=None):
        self.requests.append(("GET", url.rsplit("/", 1)[-1], None))
        return self.response(
            {"sheets": [{"properties": {"title": t, "sheetId": i}} for i, t in enumerate(self.titles)]}
        )

    def post(self, url, json=None):
        self.requests.append(("POST", url.rsplit("/", 1)[-1], json))
        return self.response()


class TestWriteTabs(unittest.TestCase):
    def write(self, titles: list[str], tabs: dict) -> list:
        sheets = FakeSheetsSession(titles)
        with (
            mock.patch("google.auth.default", return_value=(object(), "project")),
            mock.patch("google.auth.transport.requests.AuthorizedSession", return_value=sheets),
        ):
            collect.write_tabs(tabs, "sheet-id")
        return sheets.requests

    def test_adds_missing_tabs_removes_sheet1_and_clears_before_writing(self) -> None:
        tabs = {"Summary": [["Field", "Value"]], "Spend": [["Service"]]}
        requests = self.write(["Sheet1", "Summary"], tabs)

        self.assertEqual(
            ["sheet-id", "sheet-id:batchUpdate", "values:batchClear", "values:batchUpdate"],
            [name for _, name, _ in requests],
        )
        self.assertEqual(
            [{"addSheet": {"properties": {"title": "Spend"}}}, {"deleteSheet": {"sheetId": 0}}],
            requests[1][2]["requests"],
        )
        self.assertEqual(["'Summary'", "'Spend'"], requests[2][2]["ranges"])
        self.assertEqual(
            [
                {"range": "'Summary'!A1", "values": [["Field", "Value"]]},
                {"range": "'Spend'!A1", "values": [["Service"]]},
            ],
            requests[3][2]["data"],
        )

    def test_skips_the_structure_update_when_every_tab_exists(self) -> None:
        requests = self.write(["Summary"], {"Summary": [["Field", "Value"]]})
        self.assertEqual(["sheet-id", "values:batchClear", "values:batchUpdate"], [name for _, name, _ in requests])


if __name__ == "__main__":
    unittest.main()
