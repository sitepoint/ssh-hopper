# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

import os
import re
import sys
from pathlib import Path

try:
    import boto3
    import botocore
except ImportError:
    print("Error: Failed to load the boto3 library.", file=sys.stderr)
    sys.exit(1)


class EC2Instance:
    """Facilitate connecting to the AWS EC2 API to retrieve instance data"""

    def __init__(self, **argv):
        """Initialise variables"""
        self.ec2 = self.ec2_connect(**argv)
        self.reservations = None

    @staticmethod
    def _natural_sort_key(str_for_sort):
        """Return a key for a natrually-sorted list (aka. version sort)

        Based on the implementation documented here:
        https://stackoverflow.com/questions/4836710/does-python-have-a-built-in-function-for-string-natural-sort
        """

        def convert(text):
            """Return a digit"""
            return int(text) if text.isdigit() else text.lower()

        return [convert(c) for c in re.split("([0-9]+)", str_for_sort)]

    @staticmethod
    def _get_local_time(utc_datetime, ts_format="%Y-%m-%d %H:%M:%S"):
        """Return a localtime string from a UTC time string"""
        return utc_datetime.astimezone().strftime(ts_format)

    @staticmethod
    def _tag_value_lookup(tag_name, tags):
        """Lookup the value of a given tag

        tags is a list of dicts in the following format:
        [{'Key': 'string', 'Value': 'string'},]
        """
        if tags:
            for tag in tags:
                if tag["Key"] == tag_name:
                    return tag["Value"]
        return None

    def _update_reservations(self, instance_ids=None):
        """Update EC2 reservation cache"""
        if instance_ids is None:
            instance_ids = ()
        self.reservations = self.ec2.describe_instances(
            InstanceIds=instance_ids
        ).get("Reservations", [])

    def _get_reservations(self, instance_ids=None, refresh=False):
        """Return EC2 reservations, from cache if possible"""
        if refresh or not self.reservations:
            self._update_reservations()
        result = []
        if instance_ids:
            result.extend(
                [
                    i
                    for i in self.reservations
                    if i["Instances"][0]["InstanceId"] in instance_ids
                ]
            )
        else:
            result.extend(self.reservations)
        return result

    def _get_instance_results(
        self, instance_ids=None, ignore_list=None, refresh=False
    ):
        """Return printable data for requested instances

        Defaults to returning all instances if no filter specified.
        """
        results = {}
        result = {}
        if ignore_list is None:
            ignore_list = {}
        if instance_ids is None:
            instance_ids = ()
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
                "public_dns": instance.get("PublicDnsName"),
                "private_dns": instance["PrivateDnsName"],
                "state": instance["State"]["Name"],
                "ssh_key": instance.get("KeyName"),
                "instance_type": instance["InstanceType"],
                "az": instance["Placement"]["AvailabilityZone"],
                "public_ip": instance.get("PublicIpAddress", ""),
                "private_ip": instance.get("PrivateIpAddress"),
            }
            for key, value in list(ignore_list.items()):
                if key in result and result[key].lower() == value.lower():
                    break
            else:
                instance_id = instance["InstanceId"]
                results[instance_id] = result
        return results

    def ec2_connect(self, profile=None, **argv):
        """Establish a connection to the EC2 API"""
        env_creds = (
            "AWS_ACCESS_KEY_ID" in os.environ
            and "AWS_SECRET_ACCESS_KEY" in os.environ
        )
        session = None

        # Get session
        if env_creds:
            session = botocore.session.Session()
        elif (
            profile
            and profile in botocore.session.Session().available_profiles
        ):
            session = botocore.session.Session(profile=profile, **argv)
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
        region = session.get_config_variable("region")
        if region is None:
            region = os.environ.get("AWS_DEFAULT_REGION")
        if region is None:
            raise botocore.exceptions.NoRegionError()
        session.set_config_variable("region", region)

        try:
            session_cache_dir = str(Path("~/.aws/cli/cache").expanduser())
            json_cache = botocore.credentials.JSONFileCache(session_cache_dir)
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
        self.ec2 = boto3_session.client("ec2")
        if not self.ec2:
            print(
                "Error: Unknown failure connecting to endpoint.",
                file=sys.stderr,
            )
            sys.exit(1)
        return self.ec2

    def get_name_ip_map(self, instance_ids=None, ignore_list=None):
        """Return a dict of hosts with IP address mappings"""
        results = {}

        if ignore_list is None:
            ignore_list = {}

        instances = self._get_instance_results(instance_ids, ignore_list)

        for i_id, i_details in sorted(
            list(instances.items()),
            key=lambda kv: (self._natural_sort_key(kv[1]["name"]), kv[0]),
        ):
            name = i_details.get("name")
            address = i_details.get("private_dns", i_details.get("private_ip"))
            if name and address:
                results.update(
                    {
                        i_details.get("name"): {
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

    def get_console_output(self, instance_id):
        """Return an instance's console output, or "" if there is none"""
        return self.ec2.get_console_output(InstanceId=instance_id).get(
            "Output", ""
        )
