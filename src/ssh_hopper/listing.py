# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""ssh-hopper list: print a table of EC2 instances

Prints a counter, Name (tag), Instance ID, AMI, Launch Time, Public DNS,
Private DNS, State, SSH key, Size, Availability Zone, Public IP and
Private IP for each instance.
"""

import re
import sys
from collections import OrderedDict
from pathlib import Path

import boto3
import botocore.credentials
import botocore.exceptions
import botocore.session


class EC2Instance:
    """Facilitate connecting to the AWS EC2 API to retrieve instance data"""

    def __init__(
        self,
        region: str | None = None,
        profile_name: str | None = None,
    ) -> None:
        """Initialise variables"""
        self.region = region
        session_args = {}
        if profile_name:
            session_args["profile_name"] = profile_name
        self.session = self.get_session(session_args)
        self.ec2 = self.ec2_connect()
        self.reservations = None

    @staticmethod
    def _natural_sort_key(str_for_sort):
        """Return a key for a natrually-sorted list (aka. version sort)

        Based on the implementation documented here:
        https://stackoverflow.com/questions/4836710/does-python-have-a-built-in-function-for-string-natural-sort
        """

        def convert(text):
            if text.isdigit():
                return int(text)
            return text.lower()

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

    @staticmethod
    def _calculate_column_width(columns, instances):
        """Calculate column width and populate into 'widths' key"""
        counter = 0
        for i_id, i_details in list(instances.items()):
            counter += 1
            # Update the instance ID column width.
            if len(i_id) > columns["widths"]["instance_id"]:
                columns["widths"]["instance_id"] = len(i_id)
            # Update other instance attribute column widths.
            for i_detail_k, i_detail_v in list(i_details.items()):
                if len(str(i_detail_v)) > columns["widths"][i_detail_k]:
                    columns["widths"][i_detail_k] = len(str(i_detail_v))
        # Update the counter column width.
        if len(str(counter)) > columns["widths"]["counter"]:
            columns["widths"].update({"counter": len(str(counter))})

    def _update_reservations(self, instance_ids=None):
        """Update EC2 reservation cache"""
        if instance_ids is None:
            instance_ids = ()
        try:
            self.reservations = self.ec2.describe_instances(
                InstanceIds=instance_ids
            ).get("Reservations", [])
        except botocore.exceptions.ClientError as error:
            print(
                f"Could not fetch EC2 instance information.\n{error}",
                file=sys.stderr,
            )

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
        elif self.reservations:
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

    def get_session(self, session_args: dict[str, str] | None = None) -> None:
        """Set up a session

        Make sure to use the local session cache if available.
        """
        if not session_args:
            session_args = {}
        if not session_args.get("region_name"):
            session_args["region_name"] = self.region
        session_cache_dir = str(Path("~/.aws/cli/cache").expanduser())
        session = botocore.session.Session(
            profile=session_args.get("profile_name")
        )
        session.get_component("credential_provider").get_provider(
            "assume-role"
        ).cache = botocore.credentials.JSONFileCache(session_cache_dir)
        return boto3.Session(botocore_session=session, **session_args)

    def ec2_connect(self):
        """Establish a connection to the EC2 API"""
        self.ec2 = self.session.client("ec2", region_name=self.region)
        if not self.ec2:
            print(
                "Error: Unknown failure connecting to endpoint.",
                file=sys.stderr,
            )
            sys.exit(1)
        return self.ec2

    def print(self, instance_ids=None, ignore_list=None):
        """Print nicely formatted results to stdout"""
        counter = 0
        if ignore_list is None:
            ignore_list = {}

        if instances := self._get_instance_results(instance_ids, ignore_list):
            # Initialise column titles and widths.
            columns = {"names": OrderedDict()}
            for key, value in (
                ("counter", "Number"),
                ("name", "Name (tag)"),
                ("instance_id", "Instance ID"),
                ("ami", "AMI"),
                ("launch_time", "Launch Time"),
                ("public_dns", "Public DNS"),
                ("private_dns", "Private DNS"),
                ("state", "State"),
                ("ssh_key", "SSH Key"),
                ("instance_type", "Size"),
                ("az", "Region"),
                ("public_ip", "Public IP"),
                ("private_ip", "Private IP"),
            ):
                columns["names"].update({key: value})

            columns["widths"] = OrderedDict()
            for c_name, c_value in list(columns["names"].items()):
                columns["widths"].update({c_name: len(c_value)})

            self._calculate_column_width(columns, instances)

            out_format = (
                "{{:>{}}} " + "{{:<{}}} " * (len(columns["widths"]) - 1)
            ).format(*list(columns["widths"].values()))

            # Output header.
            print(out_format.format(*list(columns["names"].values())))
            for i in columns["names"]:
                print(f"{'-' * columns['widths'][i]}+", end="")
            print()

            # Print results.
            for i_id, i_details in sorted(
                list(instances.items()),
                key=lambda kv: (self._natural_sort_key(kv[1]["name"]), kv[0]),
            ):
                values = [counter]
                for value in columns["names"]:
                    if value in i_details:
                        values.append(str(instances[i_id][value]))
                    # Print 'Instance ID' after the 'Name (tag)' column.
                    if value == "name":
                        values.append(i_id)
                print(out_format.format(*values))
                counter += 1


def add_arguments(parser):
    """Add the list subcommand's arguments to parser"""
    parser.epilog = "Arguments are used to create a whitelist filter."
    parser.add_argument(
        "-r",
        "--region",
        default=None,
        help="EC2 region to use. (default: %(default)s)",
    )
    parser.add_argument(
        "-i",
        "--instance-ids",
        metavar="ID",
        nargs="+",
        help="Filter by instance IDs.",
    )
    parser.add_argument(
        "-p",
        "--profile",
        help="Specify an AWS session profile to use.",
    )
    parser.add_argument(
        "-t",
        "--terminated",
        action="store_true",
        help="Include terminated instances.",
    )


def run(args):
    """Print the instance table"""
    ignore_list = {"state": "terminated"}
    if args.terminated:
        ignore_list.pop("state", None)

    try:
        try:
            ec2_instances = EC2Instance(
                region=args.region,
                profile_name=args.profile,
            )
            ec2_instances.print(args.instance_ids, ignore_list)
        except (
            botocore.exceptions.EndpointConnectionError,
            botocore.exceptions.NoCredentialsError,
            botocore.exceptions.NoRegionError,
        ) as err:
            print(err, file=sys.stderr)
            sys.exit(1)
    except KeyboardInterrupt:
        print("\nAborting.", file=sys.stderr)
        sys.exit(130)
