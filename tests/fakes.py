# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""A fake EC2 API, and instances for it to report"""

import datetime
from typing import Any

ED25519 = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOutyFiaa3P0O7F5yKCJXSi2RbJEwc6"
ECDSA = "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYA"
DSA = "ssh-dss AAAAB3NzaC1kc3MAAACBAO1vwR3bVo0KpQnD3a9Zk2fZqvLwA3xY"


def make_instance(
    instance_id: str,
    name: str,
    private_dns: str = "ip-10-0-1-10.ec2.internal",
    state: str = "running",
) -> dict[str, Any]:
    """Return an instance as describe_instances reports it"""
    return {
        "InstanceId": instance_id,
        "Tags": [{"Key": "Name", "Value": name}],
        "ImageId": "ami-0123456789abcdef0",
        "LaunchTime": datetime.datetime(
            2026, 10, 22, 5, 4, tzinfo=datetime.timezone.utc
        ),
        "PrivateDnsName": private_dns,
        "PrivateIpAddress": "10.0.1.10",
        "State": {"Name": state},
        "InstanceType": "t4g.medium",
        "Placement": {"AvailabilityZone": "us-east-1a"},
    }


WEB0 = make_instance(
    "i-0aaaaaaaaaaaaaaa1",
    "web0.example.internal",
    "ip-10-0-1-10.ec2.internal",
)
DB0 = make_instance(
    "i-0bbbbbbbbbbbbbbb2",
    "db0.example.internal",
    "ip-10-0-1-20.ec2.internal",
)


def console_with_keys(*keys: str, host: str = "web0") -> str:
    """Return console output with cloud-init's host key block"""
    lines = "\n".join(f"{key} root@{host}" for key in keys)
    return (
        "[   11.7] cloud-init[435]: Generating public/private ed25519 key\n"
        "-----BEGIN SSH HOST KEY KEYS-----\n"
        f"{lines}\n"
        "-----END SSH HOST KEY KEYS-----\n"
        f"Debian GNU/Linux 12 {host} ttyS0\n"
    )


def host_block(ssh_config: str, host: str) -> list[str]:
    """Return the directives in a generated SSH config's Host block"""
    lines = ssh_config.splitlines()
    start = lines.index(f"Host {host}") + 1
    block = []
    for line in lines[start:]:
        if not line.startswith("  "):
            break
        block.append(line.strip())
    return block


# Config for a source per account, each reached through a profile.
PROD = """
    [[source]]
    name = "prod"
    aws_profile = "prod"
    allowed_names = '.+'
    """
STAGING = """
    [[source]]
    name = "staging"
    aws_profile = "staging"
    allowed_names = '.+'
    """
