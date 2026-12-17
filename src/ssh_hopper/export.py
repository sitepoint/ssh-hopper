# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""ssh-hopper export-keys: publish the host keys a refresh has found

For someone with console access to share keys with users without it:
run refresh, then export-keys, and serve the file it writes (as a local
file, over HTTPS or from S3), signed if it is to go over plain HTTP.
"""

import argparse
import json
import sys

from ssh_hopper import clock, options
from ssh_hopper.files import write_private
from ssh_hopper.host_keys import read_known_hosts
from ssh_hopper.publishing import FORMAT_VERSION


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the export-keys subcommand's arguments to parser"""
    options.add_arguments(parser, "export")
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


def toml_string(value: str) -> str:
    """Return value as a TOML string: JSON's quoting is TOML's too"""
    return json.dumps(value, ensure_ascii=True)


def render(hosts: dict[str, list[str]], generated: str, form: str) -> str:
    """Return the published document, in JSON or TOML"""
    if form == "json":
        document = {
            "version": FORMAT_VERSION,
            "generated": generated,
            "hosts": hosts,
        }
        return json.dumps(document, indent=2, sort_keys=True) + "\n"
    lines = [
        f"version = {FORMAT_VERSION}",
        f"generated = {toml_string(generated)}",
        "",
        "[hosts]",
    ]
    lines.extend(
        f"{toml_string(instance_id)} = ["
        + ", ".join(toml_string(key) for key in keys)
        + "]"
        for instance_id, keys in hosts.items()
    )
    return "\n".join(lines) + "\n"


def run(args: argparse.Namespace) -> None:
    """Write every chosen source's known host keys"""
    config = options.load_config(args)
    hosts: dict[str, list[str]] = {}
    for source in options.chosen_sources(args, config):
        hosts.update(
            read_known_hosts(config.known_hosts_directory / source.name)
        )
    generated = clock.now().strftime("%Y-%m-%dT%H:%M:%SZ")
    text = render(dict(sorted(hosts.items())), generated, args.format)
    if args.output:
        write_private(args.output, text)
    else:
        sys.stdout.write(text)
