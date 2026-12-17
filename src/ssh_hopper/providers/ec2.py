# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Instances from the AWS EC2 API"""

from __future__ import annotations

import datetime
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any

import boto3
import botocore.exceptions
import botocore.session
from botocore.utils import JSONFileCache

from ssh_hopper.config import Source
from ssh_hopper.errors import HopperError
from ssh_hopper.providers.base import Instance, SkipSource

if TYPE_CHECKING:
    from mypy_boto3_ec2 import EC2Client
    from mypy_boto3_ec2.type_defs import FilterTypeDef, InstanceTypeDef


# The most of an S3 object read_object reads: published keys are small.
MAX_OBJECT_SIZE = 1024 * 1024


def make_session(profile: str | None) -> Any:
    """Return a boto3 session for a profile, or the default credentials

    Naming a profile makes boto3 use it even when credentials are set in
    the environment.  Roles assumed through a profile are cached where
    the AWS CLI caches them, so its MFA prompt is not repeated.
    """
    botocore_session = botocore.session.Session(profile=profile)
    cache = JSONFileCache(str(Path("~/.aws/cli/cache").expanduser()))
    botocore_session.get_component("credential_provider").get_provider(
        "assume-role"
    ).cache = cache
    return boto3.Session(botocore_session=botocore_session)


def tag(instance: InstanceTypeDef, key: str) -> str | None:
    """Return the value of one of an instance's tags"""
    for item in instance.get("Tags", []):
        if item.get("Key") == key:
            return item.get("Value")
    return None


def local_time(utc: datetime.datetime) -> str:
    """Return a time as the local time, to the second"""
    return utc.astimezone().strftime("%Y-%m-%d %H:%M:%S")


class EC2Provider:
    """A source's instances, in each of its regions"""

    def __init__(self, source: Source) -> None:
        self.source = source
        self.clients: dict[str, EC2Client] = {}
        # The region each instance was found in, to read its console.
        self.regions_of: dict[str, str] = {}

    @cached_property
    def session(self) -> Any:
        """The source's boto3 session, its account checked if required"""
        session = make_session(self.source.aws_profile)
        expected = self.source.aws_account_id
        if expected is not None:
            account = session.client("sts").get_caller_identity()["Account"]
            if account != expected:
                raise SkipSource(
                    f"the credentials are for account {account}, not "
                    f"{expected}"
                )
        return session

    def regions(self) -> tuple[str, ...]:
        """The source's regions, or else its profile's own"""
        if self.source.regions:
            return self.source.regions
        region = self.session.region_name
        if region is None:
            raise HopperError(
                f"source {self.source.name}: no region is set for it or "
                "its AWS profile; give it regions = [...]"
            )
        return (region,)

    def client(self, region: str) -> EC2Client:
        """Return an EC2 client for a region"""
        if region not in self.clients:
            self.clients[region] = self.session.client(
                "ec2", region_name=region
            )
        return self.clients[region]

    def filters(self) -> list[FilterTypeDef]:
        """The DescribeInstances filters for the source"""
        filters: list[FilterTypeDef] = []
        if self.source.states:
            filters.append(
                {
                    "Name": "instance-state-name",
                    "Values": list(self.source.states),
                }
            )
        filters.extend(
            {"Name": name, "Values": list(values)}
            for name, values in self.source.filters.items()
        )
        return filters

    def describe(self, region: str) -> list[InstanceTypeDef]:
        """Return every instance in a region, from every page"""
        found: list[InstanceTypeDef] = []
        request: dict[str, Any] = {"Filters": self.filters()}
        while True:
            response = self.client(region).describe_instances(**request)
            for reservation in response.get("Reservations", []):
                found.extend(reservation.get("Instances", []))
            next_token = response.get("NextToken")
            if not next_token:
                return found
            request["NextToken"] = next_token

    def instances(self) -> list[Instance]:
        """Return the source's instances in the states it asks for"""
        instances = []
        for region in self.regions():
            for found in self.describe(region):
                instance_id = found["InstanceId"]
                self.regions_of[instance_id] = region
                instances.append(
                    Instance(
                        instance_id=instance_id,
                        name=tag(found, "Name"),
                        address=found.get("PrivateDnsName")
                        or found.get("PrivateIpAddress", ""),
                        state=found["State"]["Name"],
                        launched=found.get("LaunchTime"),
                        details={
                            "ami": found.get("ImageId", ""),
                            "launch_time": local_time(found["LaunchTime"]),
                            "public_dns": found.get("PublicDnsName", ""),
                            "private_dns": found.get("PrivateDnsName", ""),
                            "ssh_key": found.get("KeyName", ""),
                            "instance_type": found.get("InstanceType", ""),
                            "az": found.get("Placement", {}).get(
                                "AvailabilityZone", ""
                            ),
                            "public_ip": found.get("PublicIpAddress", ""),
                            "private_ip": found.get("PrivateIpAddress", ""),
                        },
                    )
                )
        return instances

    def console_output(self, instance: Instance) -> str:
        """Return an instance's console output, or "" if it has none"""
        region = self.regions_of[instance.instance_id]
        return (
            self.client(region)
            .get_console_output(InstanceId=instance.instance_id)
            .get("Output", "")
        )

    def read_object(self, url: str) -> bytes:
        """Return an S3 object, s3://<bucket>/<key>, within limits"""
        bucket, _, key = url.removeprefix("s3://").partition("/")
        if not bucket or not key:
            raise HopperError(f"{url} is not an s3://<bucket>/<key> URL")
        try:
            body = self.session.client("s3").get_object(
                Bucket=bucket, Key=key
            )["Body"]
            data: bytes = body.read(MAX_OBJECT_SIZE + 1)
        except botocore.exceptions.ClientError as error:
            raise HopperError(f"cannot fetch {url}: {error}") from error
        if len(data) > MAX_OBJECT_SIZE:
            raise HopperError(f"{url} is larger than {MAX_OBJECT_SIZE} bytes")
        return data
