# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Options every command shares: the config directory, and sources"""

import argparse
import os
from pathlib import Path

from ssh_hopper.config import Config, Source, default_directory, load
from ssh_hopper.errors import HopperError


def add_arguments(parser: argparse.ArgumentParser, verb: str) -> None:
    """Add -d and -S to a command's parser"""
    parser.add_argument(
        "-d",
        "--directory",
        type=Path,
        default=None,
        help=(
            "the config directory, holding config.toml "
            "(default: ~/.config/ssh-hopper)"
        ),
    )
    parser.add_argument(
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


def load_config(args: argparse.Namespace) -> Config:
    """Read the config in the directory -d names"""
    directory: Path = args.directory or default_directory()
    return load(directory)


def chosen_sources(args: argparse.Namespace, config: Config) -> list[Source]:
    """Return the sources -S or $SSH_HOPPER_SOURCE name, or else all"""
    if args.sources:
        names = list(args.sources)
    else:
        names = [
            name.strip()
            for name in os.environ.get("SSH_HOPPER_SOURCE", "").split(",")
            if name.strip()
        ]
    if not names:
        return list(config.sources)
    known = {source.name: source for source in config.sources}
    for name in names:
        if name not in known:
            raise HopperError(f"no source is named {name!r}")
    return [known[name] for name in dict.fromkeys(names)]
