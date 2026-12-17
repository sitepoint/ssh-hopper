# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""ssh-hopper list: print a table of each source's instances"""

import argparse
import dataclasses
import re
import sys
from collections.abc import Callable

from ssh_hopper import options, pager
from ssh_hopper.providers import Instance, SkipSource, for_source

# The instance states listed without --all-states: all but terminated.
LISTED_STATES = (
    "pending",
    "running",
    "shutting-down",
    "stopping",
    "stopped",
)

# Column titles, and how to find each instance's value.
COLUMNS: dict[str, Callable[[str, Instance], str]] = {
    "Source": lambda source, i: source,
    "Name (tag)": lambda source, i: i.name or "",
    "Instance ID": lambda source, i: i.instance_id,
    "State": lambda source, i: i.state,
    "Address": lambda source, i: i.address,
    "Launch Time": lambda source, i: i.details.get("launch_time", ""),
    "Size": lambda source, i: i.details.get("instance_type", ""),
    "Zone": lambda source, i: i.details.get("az", ""),
    "Public IP": lambda source, i: i.details.get("public_ip", ""),
}


def natural_key(text: str) -> list[int | str]:
    """Sort key putting web2 before web10"""
    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split("([0-9]+)", text)
    ]


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the list subcommand's arguments to parser"""
    options.add_arguments(parser, "list")
    parser.add_argument(
        "-t",
        "--all-states",
        action="store_true",
        help="include terminated instances",
    )
    parser.add_argument(
        "--no-pager",
        action="store_true",
        help="print straight to the terminal, without a pager",
    )


def table(found: list[tuple[str, Instance]]) -> str:
    """Return the instances as a table, its columns aligned"""
    found = sorted(
        found,
        key=lambda pair: (
            natural_key(pair[0]),
            natural_key(pair[1].name or ""),
            pair[1].instance_id,
        ),
    )
    cells = [
        [str(value(source, instance)) or "-" for value in COLUMNS.values()]
        for source, instance in found
    ]
    widths = [
        max([len(title), *(len(row[n]) for row in cells)])
        for n, title in enumerate(COLUMNS)
    ]
    lines = [
        " ".join(title.ljust(w) for title, w in zip(COLUMNS, widths)),
        " ".join("-" * w for w in widths),
    ]
    lines.extend(
        " ".join(cell.ljust(w) for cell, w in zip(row, widths))
        for row in cells
    )
    return "".join(f"{line.rstrip()}\n" for line in lines)


def run(args: argparse.Namespace) -> None:
    """Print the chosen sources' instances"""
    config = options.load_config(args)
    states = () if args.all_states else LISTED_STATES
    found: list[tuple[str, Instance]] = []
    for source in options.chosen_sources(args, config):
        provider = for_source(dataclasses.replace(source, states=states))
        try:
            found.extend((source.name, i) for i in provider.instances())
        except SkipSource as reason:
            print(
                f"ssh-hopper: skipping source {source.name}: {reason}",
                file=sys.stderr,
            )
    pager.show(table(found), use_pager=not args.no_pager)
