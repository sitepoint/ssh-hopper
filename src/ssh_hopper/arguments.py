# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""The command line's parser, kept clear of the AWS libraries

Shell completion builds this parser on every press of Tab, so it must
not import boto3, which takes longer to load than the rest of the
answer does.
"""

import argparse
from pathlib import Path

import argcomplete

from ssh_hopper import __version__
from ssh_hopper.config import default_directory, load
from ssh_hopper.errors import HopperError

COMMANDS = {
    "refresh": "Write the SSH configuration for every EC2 instance",
    "list": "Print a table of EC2 instances",
    "export-keys": "Write the host keys refresh has found, for others to use",
}


def source_names(parsed_args: argparse.Namespace, **_: object) -> list[str]:
    """Complete -S with the names of the sources in -d's config"""
    directory = parsed_args.directory or default_directory()
    try:
        return [source.name for source in load(directory).sources]
    except HopperError:
        return []


def add_shared_arguments(parser: argparse.ArgumentParser, verb: str) -> None:
    """Add -d and -S, which every command has"""
    directory = parser.add_argument(
        "-d",
        "--directory",
        type=Path,
        default=None,
        help=(
            "the config directory, holding config.toml "
            "(default: ~/.config/ssh-hopper)"
        ),
    )
    # Read by argcomplete, which looks for this attribute on the action.
    setattr(directory, "completer", argcomplete.DirectoriesCompleter())
    source = parser.add_argument(
        "-S",
        "--source",
        action="append",
        dest="sources",
        metavar="NAME",
        help=(
            f"{verb} only this source; may be given more than once "
            "(default: $SSH_HOPPER_SOURCE, a comma-separated list, or "
            "else every source)"
        ),
    )
    setattr(source, "completer", source_names)


def add_list_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the list command's own arguments"""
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


def add_export_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the export-keys command's own arguments"""
    parser.add_argument(
        "--format",
        choices=("json", "toml"),
        default="json",
        help="the file format (default: %(default)s)",
    )
    parser.add_argument(
        "-o",
        "--output",
        metavar="FILE",
        help="where to write the keys (default: standard output)",
    )


def build_parser() -> argparse.ArgumentParser:
    """Return the parser for the whole command line"""
    top = argparse.ArgumentParser(prog="ssh-hopper")
    top.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    commands = top.add_subparsers(dest="command", title="commands")
    for name, help_text in COMMANDS.items():
        command = commands.add_parser(
            name, help=help_text, description=help_text
        )
        add_shared_arguments(command, name.removesuffix("-keys"))
        if name == "list":
            add_list_arguments(command)
        elif name == "export-keys":
            add_export_arguments(command)
    return top
