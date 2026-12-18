# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Where the ssh-hopper command starts, answering shell completion first

A shell runs ssh-hopper on every press of Tab to ask what can come next.
That answer needs only the parser, so it is given before the commands,
and the AWS libraries they import, are loaded at all.
"""

import importlib

import argcomplete

from ssh_hopper import arguments


def main() -> None:
    """Answer a shell's completion request, or else run the command"""
    # Returns at once unless a shell is asking, and exits if it is.
    argcomplete.autocomplete(arguments.build_parser())
    # Loaded by name, so that this module does not import it: importing
    # it would load boto3, the cost completion avoids.
    importlib.import_module("ssh_hopper.cli").main()
