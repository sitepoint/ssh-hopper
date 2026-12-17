# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""The ssh-hopper command line"""

import argparse
import sys

from ssh_hopper import __version__, listing, refresh

COMMANDS = {
    "refresh": (
        refresh,
        "Write the SSH configuration for every EC2 instance",
    ),
    "list": (listing, "Print a table of EC2 instances"),
}


def main():
    """Begin execution"""
    parser = argparse.ArgumentParser(prog="ssh-hopper")
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    subparsers = parser.add_subparsers(dest="command", title="commands")
    for name, (module, help_text) in COMMANDS.items():
        module.add_arguments(
            subparsers.add_parser(name, help=help_text, description=help_text)
        )
    args = parser.parse_args()
    if args.command is None:
        # As git does: a bare command shows what it can do, and fails.
        parser.print_help()
        sys.exit(1)
    COMMANDS[args.command][0].run(args)
