"""
Tests for collect.py, with fake AWS clients.
Author: Andrew Jarombek
Date: 12/22/2026
"""

import datetime
import unittest

import collect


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


class FakeEc2:
    """Answers the EC2 calls ec2_resources makes, without pagination."""

    def __init__(self, **responses):
        self.responses = responses

    def can_paginate(self, operation: str) -> bool:
        return False

    def __getattr__(self, operation: str):
        return lambda **kwargs: self.responses.get(operation, {})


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
        old = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        recent = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
        ec2 = FakeEc2(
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
        logs = FakeEc2(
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


if __name__ == "__main__":
    unittest.main()
