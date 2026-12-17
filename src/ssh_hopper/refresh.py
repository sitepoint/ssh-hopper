# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""ssh-hopper refresh: write an SSH configuration for every EC2 instance

Writes to `~/.config/ssh-hopper/ssh_config` by default, which can be
referenced by adding the following line to the top of your usual
~/.ssh/config file:

Include ~/.config/ssh-hopper/ssh_config
"""

import argparse
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

import botocore.exceptions

from ssh_hopper.actions import write_ssh_config
from ssh_hopper.addendum_config import AddendumConfig
from ssh_hopper.ec2_instance import EC2Instance
from ssh_hopper.errors import HopperError
from ssh_hopper.host_keys import (
    parse_console_host_keys,
    read_known_hosts,
    write_known_hosts,
)
from ssh_hopper.host_map import (
    CaseSensitiveConfigParser,
    HostMap,
    HostSettings,
)
from ssh_hopper.host_names import select_hosts


class Candidate(NamedTuple):
    """A host that may be written, and the account it was found in"""

    name: str
    settings: HostSettings
    source: EC2Instance


# Instances in other states can't be connected to, and a stopped one can
# at least be started.
REFRESH_STATES = ("running", "stopped")

CONFIG_FILES: dict[str, dict[str, Any]] = {
    "config": {
        "mode": "r",
        "short_opt": "c",
        "path": "~/.config/ssh-hopper/config",
        "help": "ssh-hopper configuration file (default: %(default)s)",
    },
    "addendum": {
        "mode": "r",
        "short_opt": "a",
        "path": "~/.config/ssh-hopper/addendum",
        "help": (
            "Additional host-specific configuration to include "
            "(default: %(default)s)"
        ),
        "optional": True,
    },
    "ssh_config": {
        "mode": "w",
        "short_opt": "s",
        "path": "~/.config/ssh-hopper/ssh_config",
        "help": "SSH configuration file to write to (default %(default)s)",
    },
    "known_hosts": {
        "mode": "w",
        "short_opt": "k",
        "path": "~/.config/ssh-hopper/known_hosts",
        "help": (
            "File to write host keys read from EC2 console output to "
            "(default %(default)s)"
        ),
    },
}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the refresh subcommand's arguments to parser"""
    parser.add_argument(
        "-P",
        "--profile",
        default=None,
        help="AWS session profile name",
    )
    for arg, arg_opts in CONFIG_FILES.items():
        parser.add_argument(
            f"-{arg_opts['short_opt']}",
            f"--{arg.replace('_', '-')}",
            type=Path,
            default=Path(arg_opts["path"]),
            help=arg_opts["help"],
        )


def check_readable(path: Path, optional: bool = False) -> bool:
    """Check a given path is readable, and return whether it exists"""
    if not path.exists():
        if optional:
            return False
        raise HopperError(f"cannot find {path}")
    if not path.is_file():
        raise HopperError(f"{path} is not a file")
    if not os.access(path, os.R_OK):
        raise HopperError(f"cannot read {path}")
    return True


def resolve_paths(args: argparse.Namespace) -> None:
    """Expand the file arguments, and check the ones to be read"""
    for arg, arg_opts in CONFIG_FILES.items():
        path = getattr(args, arg).expanduser()
        setattr(args, arg, path)
        if "r" in arg_opts["mode"]:
            if not check_readable(path, bool(arg_opts.get("optional"))):
                setattr(args, arg, None)


def parse_config(path: Path) -> CaseSensitiveConfigParser:
    """Parse the configuration file"""
    config = CaseSensitiveConfigParser()
    config.read(path)
    config.check_values()
    return config


def add_host_keys(
    ec2_instances: EC2Instance,
    host_ip_map: HostMap,
    known_host_keys: Mapping[str, list[str]],
    host_keys: dict[str, list[str]],
    known_hosts_path: Path,
) -> None:
    """Collect each host's keys into host_keys, and point SSH at them

    An instance's host keys never change, and cloud-init prints them to
    the console only on the instance's first boot, so keys already in
    known_host_keys are kept rather than read again.
    """
    console_readable = True
    for settings in host_ip_map.values():
        instance_id = str(settings["_instance_id"])
        keys = known_host_keys.get(instance_id)
        if not keys and console_readable:
            try:
                keys = parse_console_host_keys(
                    ec2_instances.get_console_output(instance_id)
                )
            except botocore.exceptions.ClientError as err:
                print(
                    f"Warning: cannot read host keys from the console: {err}",
                    file=sys.stderr,
                )
                console_readable = False
        if keys:
            host_keys[instance_id] = keys
            settings["GlobalKnownHostsFile"] = known_hosts_path


def gather_candidates(
    config: CaseSensitiveConfigParser, profile: str | None
) -> list[Candidate]:
    """Return the hosts of every profile, or of the one named"""
    candidates: list[Candidate] = []
    for section in config.sections():
        if profile and profile != section:
            continue
        ec2_instances = EC2Instance(profile=section)
        for name, settings in ec2_instances.get_hosts(states=REFRESH_STATES):
            settings.update(config[section])
            candidates.append(Candidate(name, settings, ec2_instances))
    return candidates


def by_source(
    candidates: list[Candidate], hosts: HostMap
) -> dict[EC2Instance, HostMap]:
    """Group the selected hosts by the account each was found in"""
    grouped: dict[EC2Instance, HostMap] = {}
    for candidate in candidates:
        if hosts.get(candidate.name) is candidate.settings:
            grouped.setdefault(candidate.source, {})[
                candidate.name
            ] = candidate.settings
    return grouped


def run(args: argparse.Namespace) -> None:
    """Write the SSH configuration and known hosts files"""

    resolve_paths(args)
    config = parse_config(args.config)
    if args.profile and args.profile not in config.sections():
        raise HopperError(
            f"{args.config} has no section for profile '{args.profile}'"
        )

    # Every profile's hosts are gathered first, so that names can be
    # checked across all of them before anything more is asked of AWS.
    candidates = gather_candidates(config, args.profile)
    host_ssh_configs, warnings = select_hosts(
        (candidate.name, candidate.settings) for candidate in candidates
    )
    for warning in warnings:
        print(f"ssh-hopper: warning: {warning}", file=sys.stderr)

    known_host_keys = read_known_hosts(args.known_hosts)
    # Instance IDs do not say which account they belong to, so only a run
    # covering every account can tell which instances have gone.
    host_keys = dict(known_host_keys) if args.profile else {}
    # Keys are read only for the hosts selected.
    for ec2_instances, hosts in by_source(
        candidates, host_ssh_configs
    ).items():
        add_host_keys(
            ec2_instances,
            hosts,
            known_host_keys,
            host_keys,
            args.known_hosts,
        )

    if args.addendum:
        AddendumConfig(args.addendum).add_addendum_to_host_map(
            host_ssh_configs
        )
    write_known_hosts(args.known_hosts, host_keys)
    write_ssh_config(host_ssh_configs, args.ssh_config)
