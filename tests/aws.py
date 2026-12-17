# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""A fake AWS: accounts reached through profiles, each with instances

It serves the parts of the EC2 and STS APIs ssh-hopper calls, as boto3
clients do, so the tests can control what AWS reports.
"""

from dataclasses import dataclass, field
from typing import Any

import botocore.exceptions


@dataclass
class FakeAccount:
    """An AWS account, and what its EC2 API reports"""

    account_id: str = "123456789012"
    region: str | None = "us-east-1"
    instances: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    consoles: dict[str, str] = field(default_factory=dict)
    deny_console: bool = False
    # An error DescribeInstances raises, when set.
    fail_describe: Exception | None = None
    # How many instances share each reservation, as instances launched
    # by one RunInstances call do.
    instances_per_reservation: int = 1
    # S3 objects, by bucket and key.
    objects: dict[tuple[str, str], bytes] = field(default_factory=dict)
    # Every request made, as (operation, region, parameters).
    requests: list[tuple[str, str, dict[str, Any]]] = field(
        default_factory=list
    )

    def add(self, *instances: dict[str, Any], region: str = "") -> None:
        """Add instances in a region, the account's own by default"""
        region = region or self.region or "us-east-1"
        self.instances.setdefault(region, []).extend(instances)

    def calls(self, operation: str) -> list[dict[str, Any]]:
        """Return the parameters of each request for one operation"""
        return [
            parameters
            for name, _region, parameters in self.requests
            if name == operation
        ]


def matches(instance: dict[str, Any], filters: list[dict[str, Any]]) -> bool:
    """Whether an instance passes DescribeInstances filters"""
    for filter_ in filters:
        name, values = filter_["Name"], filter_["Values"]
        if name == "instance-state-name":
            value = instance["State"]["Name"]
        elif name.startswith("tag:"):
            tags = {t["Key"]: t["Value"] for t in instance.get("Tags", [])}
            value = tags.get(name.removeprefix("tag:"))
        else:
            raise NotImplementedError(f"filter {name}")
        if value not in values:
            return False
    return True


class FakeEC2:
    """An EC2 client for one region of an account"""

    def __init__(self, account: FakeAccount, region: str) -> None:
        self.account = account
        self.region = region

    def describe_instances(self, **request: Any) -> dict[str, Any]:
        """Report the region's instances, two reservations to a page"""
        self.account.requests.append(
            ("DescribeInstances", self.region, request)
        )
        if self.account.fail_describe is not None:
            raise self.account.fail_describe
        instances = [
            instance
            for instance in self.account.instances.get(self.region, [])
            if matches(instance, request.get("Filters", []))
        ]
        size = self.account.instances_per_reservation
        reservations = [
            {"Instances": instances[start : start + size]}
            for start in range(0, len(instances), size)
        ]
        start = int(request.get("NextToken", "0"))
        response: dict[str, Any] = {
            "Reservations": reservations[start : start + 2]
        }
        if start + 2 < len(reservations):
            response["NextToken"] = str(start + 2)
        return response

    def get_console_output(self, **request: Any) -> dict[str, Any]:
        """Report an instance's console output, if it has any"""
        self.account.requests.append(
            ("GetConsoleOutput", self.region, request)
        )
        instance_id = request["InstanceId"]
        if self.account.deny_console:
            raise botocore.exceptions.ClientError(
                {
                    "Error": {
                        "Code": "UnauthorizedOperation",
                        "Message": (
                            "You are not authorized to perform this "
                            "operation."
                        ),
                    }
                },
                "GetConsoleOutput",
            )
        result = {"InstanceId": instance_id}
        if instance_id in self.account.consoles:
            result["Output"] = self.account.consoles[instance_id]
        return result


class FakeBody:
    """An S3 object's body, as get_object returns it"""

    def __init__(self, data: bytes) -> None:
        self.data = data

    def read(self, size: int = -1) -> bytes:
        """Return the body, or as much of it as asked for"""
        return self.data if size < 0 else self.data[:size]


class FakeS3:
    """An S3 client for an account"""

    def __init__(self, account: FakeAccount) -> None:
        self.account = account

    def get_object(self, **request: Any) -> dict[str, Any]:
        """Return an object, or fail as S3 does when there is none"""
        self.account.requests.append(("GetObject", "", request))
        key = (request["Bucket"], request["Key"])
        if key not in self.account.objects:
            raise botocore.exceptions.ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "No such key"}},
                "GetObject",
            )
        return {"Body": FakeBody(self.account.objects[key])}


class FakeSTS:
    """An STS client for an account"""

    def __init__(self, account: FakeAccount) -> None:
        self.account = account

    def get_caller_identity(self) -> dict[str, Any]:
        """Report which account the credentials belong to"""
        self.account.requests.append(("GetCallerIdentity", "", {}))
        return {
            "Account": self.account.account_id,
            "Arn": f"arn:aws:iam::{self.account.account_id}:user/test",
            "UserId": "AIDAEXAMPLE",
        }


class FakeSession:
    """A boto3 session for one profile"""

    def __init__(self, account: FakeAccount) -> None:
        self.account = account
        self.region_name = account.region

    def client(self, service: str, region_name: str | None = None) -> Any:
        """Return a client for EC2 in a region, or for STS"""
        if service == "sts":
            return FakeSTS(self.account)
        if service == "s3":
            return FakeS3(self.account)
        if service == "ec2":
            region = region_name or self.region_name
            if region is None:
                raise botocore.exceptions.NoRegionError()
            return FakeEC2(self.account, region)
        raise NotImplementedError(service)


class FakeAWS:
    """Accounts by the profile that reaches them

    The account under None is the one the default credential chain
    finds: environment variables, SSO, an instance role and so on.
    """

    def __init__(self) -> None:
        self.profiles: dict[str | None, FakeAccount] = {}

    def account(
        self,
        profile: str | None,
        account_id: str = "123456789012",
        region: str | None = "us-east-1",
    ) -> FakeAccount:
        """Add an account, reached through profile"""
        account = FakeAccount(account_id=account_id, region=region)
        self.profiles[profile] = account
        return account

    def session(self, profile: str | None) -> FakeSession:
        """Return a session as boto3.Session(profile_name=...) would"""
        if profile not in self.profiles:
            if profile is None:
                raise botocore.exceptions.NoCredentialsError()
            raise botocore.exceptions.ProfileNotFound(profile=profile)
        return FakeSession(self.profiles[profile])
