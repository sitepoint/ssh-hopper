# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""The ssh-hopper command line"""

import sys

import botocore.exceptions

from ssh_hopper import arguments, export, listing, refresh
from ssh_hopper.errors import HopperError

COMMANDS = {"refresh": refresh, "list": listing, "export-keys": export}


def main() -> None:
    """Begin execution"""
    parser = arguments.build_parser()
    args = parser.parse_args()
    if args.command is None:
        # As git does: a bare command shows what it can do, and fails.
        parser.print_help()
        sys.exit(1)
    try:
        COMMANDS[args.command].run(args)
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
