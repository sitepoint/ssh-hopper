# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""ssh-hopper refresh: write an SSH configuration for each source

Each source's hosts are written to hosts/<source>.conf in the config
directory (~/.config/ssh-hopper by default), and the host keys read
from its instances' consoles to known_hosts/<source>.  One line at the
top of ~/.ssh/config includes them all:

    Include ~/.config/ssh-hopper/hosts/*.conf
"""

import argparse
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import botocore.exceptions

from ssh_hopper.config import (
    Config,
    Override,
    Source,
    default_directory,
    load,
)
from ssh_hopper.errors import HopperError
from ssh_hopper.files import write_private
from ssh_hopper.host_keys import (
    parse_console_host_keys,
    read_known_hosts,
    write_known_hosts,
)
from ssh_hopper.host_names import Candidate, name_candidates, select_hosts
from ssh_hopper.providers import Provider, SkipSource, for_source

HOST_LINE = re.compile(r"Host (\S+)$")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the refresh subcommand's arguments to parser"""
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
            "refresh only this source; may be given more than once "
            "(default: $SSH_HOPPER_SOURCE, a comma-separated list, or "
            "else every source)"
        ),
    )


def chosen_sources(config: Config, names: Iterable[str]) -> list[Source]:
    """Return the sources named, or every source when none are"""
    names = list(names)
    if not names:
        return list(config.sources)
    known = {source.name: source for source in config.sources}
    for name in names:
        if name not in known:
            raise HopperError(f"no source is named {name!r}")
    return [known[name] for name in dict.fromkeys(names)]


def source_names(args: argparse.Namespace) -> list[str]:
    """Return the sources asked for with -S, or $SSH_HOPPER_SOURCE"""
    if args.sources:
        return list(args.sources)
    from_environment = os.environ.get("SSH_HOPPER_SOURCE", "")
    return [
        name.strip() for name in from_environment.split(",") if name.strip()
    ]


def written_hosts(path: Path) -> list[str]:
    """Return the hosts in a hosts file an earlier refresh wrote"""
    if not path.exists():
        return []
    return [
        match.group(1)
        for line in path.read_text(encoding="utf-8").splitlines()
        if (match := HOST_LINE.match(line))
    ]


@dataclass
class Refresh:
    """One source being refreshed"""

    source: Source
    provider: Provider
    candidates: list[Candidate] = field(default_factory=list)


def warn(message: str) -> None:
    """Tell the user about something left out, and carry on"""
    print(f"ssh-hopper: warning: {message}", file=sys.stderr)


def gather(
    sources: list[Source], overrides: Iterable[Override]
) -> list[Refresh]:
    """Ask each source for its instances; leave out any that skip"""
    refreshes = []
    for source in sources:
        provider = for_source(source)
        try:
            instances = provider.instances()
        except SkipSource as reason:
            print(
                f"ssh-hopper: skipping source {source.name}: {reason}; "
                "keeping its hosts from before",
                file=sys.stderr,
            )
            continue
        refreshes.append(
            Refresh(
                source,
                provider,
                name_candidates(source, instances, overrides),
            )
        )
    return refreshes


def host_keys_for(
    refresh: Refresh, selected: list[Candidate], known_hosts: Path
) -> dict[str, list[str]]:
    """Return the host keys of a source's selected hosts

    Keys already known are kept: cloud-init prints them to the console
    only on an instance's first boot.  Keys of instances the source no
    longer has are dropped.
    """
    known = read_known_hosts(known_hosts)
    keys: dict[str, list[str]] = {}
    console_readable = True
    for candidate in selected:
        instance_id = candidate.instance.instance_id
        found = known.get(instance_id)
        if (
            not found
            and console_readable
            and refresh.source.host_keys != "off"
        ):
            try:
                found = parse_console_host_keys(
                    refresh.provider.console_output(candidate.instance)
                )
            except botocore.exceptions.ClientError as error:
                warn(
                    f"cannot read host keys from source "
                    f"{refresh.source.name}'s consoles: {error}"
                )
                console_readable = False
        if found:
            keys[instance_id] = found
    return keys


def host_entry(
    config: Config,
    source: Source,
    candidate: Candidate,
    known_hosts: Path | None,
) -> str:
    """Return the Host block for one host"""
    instance = candidate.instance
    directives = {
        "Hostname": instance.address,
        # Private IPs, and so their DNS names, are reused when instances
        # are replaced, but instance IDs never are.
        "HostKeyAlias": instance.instance_id,
    }
    if known_hosts is not None:
        directives["GlobalKnownHostsFile"] = str(known_hosts)
    if source.host_keys == "console-strict":
        directives["StrictHostKeyChecking"] = "yes"
    directives.update(config.ssh)
    directives.update(source.ssh)
    for match in config.matches:
        if match.pattern.fullmatch(candidate.name):
            directives.update(match.ssh)
    directives.update(candidate.ssh)
    lines = [f"# {instance.instance_id}", f"Host {candidate.name}"]
    lines.extend(f"  {key} {value}" for key, value in directives.items())
    return "".join(f"{line}\n" for line in lines)


def write_source(
    config: Config, refresh: Refresh, selected: list[Candidate]
) -> None:
    """Write a source's hosts file and known hosts file"""
    name = refresh.source.name
    known_hosts = config.known_hosts_directory / name
    keys = host_keys_for(refresh, selected, known_hosts)
    config.known_hosts_directory.mkdir(parents=True, exist_ok=True)
    write_known_hosts(known_hosts, keys)
    entries = [
        host_entry(
            config,
            refresh.source,
            candidate,
            known_hosts if candidate.instance.instance_id in keys else None,
        )
        for candidate in selected
    ]
    config.hosts_directory.mkdir(parents=True, exist_ok=True)
    write_private(
        config.hosts_directory / f"{name}.conf",
        f"# Written by ssh-hopper for source {name}, and rewritten on "
        "each refresh.\n\n" + "\n".join(entries),
    )


def remove_unconfigured(config: Config) -> None:
    """Delete the files of sources no longer in the config"""
    configured = {source.name for source in config.sources}
    if config.hosts_directory.is_dir():
        for path in config.hosts_directory.glob("*.conf"):
            if path.stem not in configured:
                path.unlink()
    if config.known_hosts_directory.is_dir():
        for path in config.known_hosts_directory.iterdir():
            if path.is_file() and path.name not in configured:
                path.unlink()


def run(args: argparse.Namespace) -> None:
    """Write each source's SSH configuration and known hosts file"""
    config = load(args.directory or default_directory())
    sources = chosen_sources(config, source_names(args))
    refreshes = gather(sources, config.overrides)

    # Names are checked across every source, including those not
    # refreshed this time, whose hosts from before are kept.
    refreshed = {refresh.source.name for refresh in refreshes}
    reserved = {
        host: source.name
        for source in config.sources
        if source.name not in refreshed
        for host in written_hosts(
            config.hosts_directory / f"{source.name}.conf"
        )
    }
    selected, warnings = select_hosts(
        [c for refresh in refreshes for c in refresh.candidates], reserved
    )
    for warning in warnings:
        warn(warning)

    for refresh in refreshes:
        write_source(
            config,
            refresh,
            [c for c in selected if c.source == refresh.source.name],
        )
    remove_unconfigured(config)
