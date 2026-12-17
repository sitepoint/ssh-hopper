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
import datetime
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import botocore.exceptions

from ssh_hopper import clock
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
    read_no_keys,
    write_known_hosts,
)
from ssh_hopper.host_names import Candidate, name_candidates, select_hosts
from ssh_hopper.providers import Instance, Provider, SkipSource, for_source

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


# How long after launch cloud-init has surely printed an instance's keys,
# if it is going to.
KEYS_PRINTED_WITHIN = datetime.timedelta(minutes=15)


class KeyFinder:
    """Finds the host keys of one source's hosts

    Keys already known are kept: cloud-init prints them to the console
    only on an instance's first boot.  A console asked long enough after
    launch to have printed its keys, which had none, is not asked again
    until the instance is started anew.  Keys and records of instances
    the source no longer has are dropped.
    """

    def __init__(self, refresh: Refresh, known_hosts: Path) -> None:
        self.refresh = refresh
        self.known = read_known_hosts(known_hosts)
        self.no_keys_before = read_no_keys(known_hosts)
        self.keys: dict[str, list[str]] = {}
        self.no_keys: dict[str, str] = {}
        self.console_readable = refresh.source.host_keys != "off"

    def find(self, instance: Instance) -> None:
        """Find one instance's keys, from before or from its console"""
        instance_id = instance.instance_id
        if instance_id in self.known:
            self.keys[instance_id] = self.known[instance_id]
            return
        launched = instance.launched.isoformat() if instance.launched else ""
        if launched and self.no_keys_before.get(instance_id) == launched:
            self.no_keys[instance_id] = launched
            return
        if not self.console_readable:
            return
        try:
            found = parse_console_host_keys(
                self.refresh.provider.console_output(instance)
            )
        except botocore.exceptions.ClientError as error:
            warn(
                f"cannot read host keys from source "
                f"{self.refresh.source.name}'s consoles: {error}"
            )
            self.console_readable = False
            return
        if found:
            self.keys[instance_id] = found
        elif (
            instance.launched
            and clock.now() - instance.launched >= KEYS_PRINTED_WITHIN
        ):
            self.no_keys[instance_id] = launched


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
    finder = KeyFinder(refresh, known_hosts)
    for candidate in selected:
        finder.find(candidate.instance)
    keys = finder.keys
    config.known_hosts_directory.mkdir(parents=True, exist_ok=True)
    write_known_hosts(known_hosts, keys, finder.no_keys)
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
