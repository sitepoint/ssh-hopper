# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Reading instance data from the AWS EC2 API"""

from __future__ import annotations

import datetime
import os
import re
import sys
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

import boto3
import botocore.exceptions
import botocore.session
from botocore.utils import JSONFileCache

from ssh_hopper.host_map import HostMap

if TYPE_CHECKING:
    from mypy_boto3_ec2 import EC2Client
    from mypy_boto3_ec2.type_defs import ReservationTypeDef, TagTypeDef

# An instance's details as `list` prints them, by column.
InstanceDetails = dict[str, str]


class EC2Instance:
    """Facilitate connecting to the AWS EC2 API to retrieve instance data"""

    def __init__(
        self, profile: str | None = None, region: str | None = None
    ) -> None:
        """Initialise variables"""
        self.ec2 = self.ec2_connect(profile=profile, region=region)
        self.reservations: list[ReservationTypeDef] | None = None

    @staticmethod
    def natural_sort_key(str_for_sort: str) -> list[int | str]:
        """Return a key for a naturally-sorted list (aka. version sort)

        Based on the implementation documented here:
        https://stackoverflow.com/questions/4836710/does-python-have-a-built-in-function-for-string-natural-sort
        """

        def convert(text: str) -> int | str:
            """Return a digit"""
            return int(text) if text.isdigit() else text.lower()

        return [convert(c) for c in re.split("([0-9]+)", str_for_sort)]

    @staticmethod
    def _get_local_time(
        utc_datetime: datetime.datetime, ts_format: str = "%Y-%m-%d %H:%M:%S"
    ) -> str:
        """Return a localtime string from a UTC time string"""
        return utc_datetime.astimezone().strftime(ts_format)

    @staticmethod
    def _tag_value_lookup(
        tag_name: str, tags: list[TagTypeDef] | None
    ) -> str | None:
        """Lookup the value of a given tag

        tags is a list of dicts in the following format:
        [{'Key': 'string', 'Value': 'string'},]
        """
        if tags:
            for tag in tags:
                if tag.get("Key") == tag_name:
                    return tag.get("Value")
        return None

    def _update_reservations(self) -> None:
        """Update EC2 reservation cache"""
        self.reservations = self.ec2.describe_instances().get(
            "Reservations", []
        )

    def _get_reservations(
        self,
        instance_ids: Collection[str] | None = None,
        refresh: bool = False,
    ) -> list[ReservationTypeDef]:
        """Return EC2 reservations, from cache if possible"""
        if refresh or not self.reservations:
            self._update_reservations()
        reservations = self.reservations or []
        if instance_ids:
            return [
                i
                for i in reservations
                if i["Instances"][0]["InstanceId"] in instance_ids
            ]
        return list(reservations)

    def get_instances(
        self,
        instance_ids: Collection[str] | None = None,
        ignore_list: Mapping[str, str] | None = None,
        refresh: bool = False,
    ) -> dict[str, InstanceDetails]:
        """Return printable data for requested instances, by instance ID

        Defaults to returning all instances if no filter specified.
        """
        results: dict[str, InstanceDetails] = {}
        if ignore_list is None:
            ignore_list = {}
        try:
            instances = [
                i["Instances"][0]
                for i in self._get_reservations(instance_ids, refresh=refresh)
            ]
        except (IndexError, KeyError):
            print(
                "Instance information absent from AWS reservations response",
                file=sys.stderr,
            )
            raise
        for instance in instances:
            result = {
                "name": self._tag_value_lookup("Name", instance.get("Tags"))
                or "",
                "ami": instance["ImageId"],
                "launch_time": self._get_local_time(instance["LaunchTime"]),
                "public_dns": str(instance.get("PublicDnsName")),
                "private_dns": instance["PrivateDnsName"],
                "state": instance["State"]["Name"],
                "ssh_key": str(instance.get("KeyName")),
                "instance_type": instance["InstanceType"],
                "az": instance["Placement"]["AvailabilityZone"],
                "public_ip": instance.get("PublicIpAddress", ""),
                "private_ip": str(instance.get("PrivateIpAddress")),
            }
            for key, value in list(ignore_list.items()):
                if key in result and result[key].lower() == value.lower():
                    break
            else:
                instance_id = instance["InstanceId"]
                results[instance_id] = result
        return results

    def ec2_connect(
        self, profile: str | None = None, region: str | None = None
    ) -> EC2Client:
        """Establish a connection to the EC2 API"""
        env_creds = (
            "AWS_ACCESS_KEY_ID" in os.environ
            and "AWS_SECRET_ACCESS_KEY" in os.environ
        )
        session = None

        # Get session.  With no profile named, as for `list` without -p,
        # boto3 finds credentials as it usually does.
        if env_creds or profile is None:
            session = botocore.session.Session()
        elif (
            profile
            and profile in botocore.session.Session().available_profiles
        ):
            session = botocore.session.Session(profile=profile)
        else:
            append_error = ""
            if profile:
                append_error = f" for profile {profile}"
            print(
                f"Error: No credentials found{append_error}.",
                file=sys.stderr,
            )
            sys.exit(1)

        # Set region
        if region is None:
            region = session.get_config_variable("region")
        if region is None:
            region = os.environ.get("AWS_DEFAULT_REGION")
        if region is None:
            raise botocore.exceptions.NoRegionError()
        session.set_config_variable("region", region)

        try:
            session_cache_dir = str(Path("~/.aws/cli/cache").expanduser())
            json_cache = JSONFileCache(session_cache_dir)
            session.get_component("credential_provider").get_provider(
                "assume-role"
            ).cache = json_cache
            boto3_session = boto3.Session(botocore_session=session)
        except botocore.exceptions.ProfileNotFound as error:
            print(
                (
                    f"{error}.\nPlease check your ~/.aws/config file (or "
                    "equivalent)."
                ),
                file=sys.stderr,
            )
            sys.exit(1)
        return boto3_session.client("ec2")

    def get_name_ip_map(
        self,
        instance_ids: Collection[str] | None = None,
        ignore_list: Mapping[str, str] | None = None,
    ) -> HostMap:
        """Return a dict of hosts with IP address mappings"""
        results: HostMap = {}

        instances = self.get_instances(instance_ids, ignore_list)

        for i_id, i_details in sorted(
            list(instances.items()),
            key=lambda kv: (self.natural_sort_key(kv[1]["name"]), kv[0]),
        ):
            name = i_details.get("name")
            address = i_details.get("private_dns", i_details.get("private_ip"))
            if name and address:
                results.update(
                    {
                        name: {
                            "Hostname": address,
                            # Private IPs, and so their DNS names, are
                            # reused when instances are replaced, but
                            # instance IDs never are.
                            "HostKeyAlias": i_id,
                            "_comment": i_id,
                            "_instance_id": i_id,
                        }
                    }
                )
        return results

    def get_console_output(self, instance_id: str) -> str:
        """Return an instance's console output, or "" if there is none"""
        return self.ec2.get_console_output(InstanceId=instance_id).get(
            "Output", ""
        )
