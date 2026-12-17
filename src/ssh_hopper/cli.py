# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""The ssh-hopper command line"""

import argparse
import sys

import botocore.exceptions

from ssh_hopper import __version__, export, listing, refresh
from ssh_hopper.errors import HopperError

COMMANDS = {
    "refresh": (
        refresh,
        "Write the SSH configuration for every EC2 instance",
    ),
    "list": (listing, "Print a table of EC2 instances"),
    "export-keys": (
        export,
        "Write the host keys refresh has found, for others to use",
    ),
}


def main() -> None:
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
    try:
        COMMANDS[args.command][0].run(args)
    except (
        HopperError,
        botocore.exceptions.BotoCoreError,
        botocore.exceptions.ClientError,
    ) as err:
        # Failures with a known cause: AWS refusing a request, missing or
        # expired credentials, no region, no connection.  What botocore
        # says is clear enough without a traceback.
        print(f"ssh-hopper: {err}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nAborting.", file=sys.stderr)
        sys.exit(130)
