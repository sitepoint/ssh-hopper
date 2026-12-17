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
import configparser
import os
import sys
from pathlib import Path

import botocore.exceptions

from ssh_hopper.actions import generate_host_ssh_configs, write_ssh_config
from ssh_hopper.addendum_config import AddendumConfig
from ssh_hopper.ec2_instance import EC2Instance
from ssh_hopper.host_keys import (
    parse_console_host_keys,
    read_known_hosts,
    write_known_hosts,
)

CONFIG_FILES = {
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


def add_arguments(parser):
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


def check_readable(path, optional=False):
    """Check a given path is readable, and return whether it exists"""
    if not path.exists():
        if optional:
            return False
        raise argparse.ArgumentTypeError(f"Cannot find `{path}`.")
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"`{path}` is not a file.")
    if not os.access(path, os.R_OK):
        raise argparse.ArgumentTypeError(f"Cannot open `{path}`.")
    return True


def resolve_paths(args):
    """Expand the file arguments, and check the ones to be read"""
    for arg, arg_opts in CONFIG_FILES.items():
        path = getattr(args, arg).expanduser()
        setattr(args, arg, path)
        if "r" in arg_opts["mode"]:
            try:
                if not check_readable(path, arg_opts.get("optional")):
                    setattr(args, arg, None)
            except argparse.ArgumentTypeError as error:
                print(
                    f"argument -{arg_opts['short_opt']}/"
                    f"--{arg.replace('_', '-')}: {error}",
                    file=sys.stderr,
                )
                sys.exit(2)


def parse_config(path):
    """Parse the configuration file"""
    config = configparser.ConfigParser(interpolation=None)
    # Override the optionxform function to avoid automatic downcase
    # conversion.
    config.optionxform = lambda option: option
    config.read(path)
    return config


def add_host_keys(
    ec2_instances, host_ip_map, known_host_keys, host_keys, known_hosts_path
):
    """Collect each host's keys into host_keys, and point SSH at them

    An instance's host keys never change, and cloud-init prints them to
    the console only on the instance's first boot, so keys already in
    known_host_keys are kept rather than read again.
    """
    console_readable = True
    for settings in host_ip_map.values():
        instance_id = settings["_instance_id"]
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


def run(args):
    """Write the SSH configuration and known hosts files"""
    ignore_list = {"state": "terminated"}

    resolve_paths(args)
    config = parse_config(args.config)

    host_ssh_configs = {}
    known_host_keys = read_known_hosts(args.known_hosts)
    # Instance IDs do not say which account they belong to, so only a run
    # covering every account can tell which instances have gone.
    host_keys = dict(known_host_keys) if args.profile else {}
    sections = config.sections()
    if args.profile and args.profile not in sections:
        print(
            "Error: Specified profile has no configuration.",
            file=sys.stderr,
        )
        sys.exit(1)
    for section in sections:
        if args.profile and args.profile != section:
            continue
        try:
            ec2_instances = EC2Instance(profile=section)
            host_ip_map = ec2_instances.get_name_ip_map(
                ignore_list=ignore_list
            )
        except (
            botocore.exceptions.EndpointConnectionError,
            botocore.exceptions.NoCredentialsError,
            botocore.exceptions.NoRegionError,
        ) as err:
            print(err, file=sys.stderr)
            sys.exit(1)
        add_host_keys(
            ec2_instances,
            host_ip_map,
            known_host_keys,
            host_keys,
            args.known_hosts,
        )
        host_ssh_configs.update(
            generate_host_ssh_configs(config[section], host_ip_map)
        )

    if args.addendum:
        AddendumConfig(args.addendum).add_addendum_to_host_map(
            host_ssh_configs
        )
    write_known_hosts(args.known_hosts, host_keys)
    write_ssh_config(host_ssh_configs, args.ssh_config)
