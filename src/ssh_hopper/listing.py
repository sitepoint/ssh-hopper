# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""ssh-hopper list: print a table of EC2 instances

Prints a counter, Name (tag), Instance ID, AMI, Launch Time, Public DNS,
Private DNS, State, SSH key, Size, Availability Zone, Public IP and
Private IP for each instance.
"""

import argparse
from collections.abc import Collection, Mapping

from ssh_hopper.ec2_instance import EC2Instance, InstanceDetails

# The instance states listed without -t: all but terminated.
LISTED_STATES = (
    "pending",
    "running",
    "shutting-down",
    "stopping",
    "stopped",
)

# Column keys and their titles, in the order they are printed.
COLUMNS = {
    "counter": "Number",
    "name": "Name (tag)",
    "instance_id": "Instance ID",
    "ami": "AMI",
    "launch_time": "Launch Time",
    "public_dns": "Public DNS",
    "private_dns": "Private DNS",
    "state": "State",
    "ssh_key": "SSH Key",
    "instance_type": "Size",
    "az": "Region",
    "public_ip": "Public IP",
    "private_ip": "Private IP",
}


def column_widths(instances: Mapping[str, InstanceDetails]) -> list[int]:
    """Return the width of each column, wide enough for every value"""
    widths = {key: len(title) for key, title in COLUMNS.items()}
    widths["counter"] = max(widths["counter"], len(str(len(instances))))
    for instance_id, details in instances.items():
        widths["instance_id"] = max(widths["instance_id"], len(instance_id))
        for key, value in details.items():
            widths[key] = max(widths[key], len(value))
    return list(widths.values())


def print_table(
    ec2_instances: EC2Instance,
    instance_ids: Collection[str] | None = None,
    states: Collection[str] | None = None,
) -> None:
    """Print nicely formatted results to stdout"""
    instances = ec2_instances.get_instances(instance_ids, states)
    if not instances:
        return
    widths = column_widths(instances)
    out_format = ("{{:>{}}} " + "{{:<{}}} " * (len(widths) - 1)).format(
        *widths
    )

    print(out_format.format(*COLUMNS.values()))
    print("".join(f"{'-' * width}+" for width in widths))

    for counter, (i_id, i_details) in enumerate(
        sorted(
            instances.items(),
            key=lambda kv: (
                EC2Instance.natural_sort_key(kv[1]["name"]),
                kv[0],
            ),
        )
    ):
        values = [str(counter)]
        for key in COLUMNS:
            if key in i_details:
                values.append(i_details[key])
            # Print 'Instance ID' after the 'Name (tag)' column.
            if key == "name":
                values.append(i_id)
        print(out_format.format(*values))


def add_arguments(parser: argparse.ArgumentParser) -> None:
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


def run(args: argparse.Namespace) -> None:
    """Print the instance table"""
    # Every state but terminated, or every state with -t.
    states = None if args.terminated else LISTED_STATES

    ec2_instances = EC2Instance(profile=args.profile, region=args.region)
    print_table(ec2_instances, args.instance_ids, states)
