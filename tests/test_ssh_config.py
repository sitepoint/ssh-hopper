# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for the SSH configuration ssh-hopper writes, from EC2 data to file."""

from pathlib import Path

from conftest import UseEC2
from fakes import DB0, WEB0, FakeEC2Client, host_block

from ssh_hopper import AddendumConfig, EC2Instance
from ssh_hopper.actions import generate_host_ssh_configs, write_ssh_config


def generated_config(
    tmp_path: Path, ec2: EC2Instance, addendum: str | None = None
) -> str:
    """Run the refresh pipeline and return the SSH config it writes"""
    host_ssh_configs = generate_host_ssh_configs(
        {"User": "admin"},
        ec2.get_name_ip_map(ignore_list={"state": "terminated"}),
    )
    if addendum is not None:
        addendum_path = tmp_path / "addendum"
        addendum_path.write_text(addendum, encoding="utf-8")
        AddendumConfig(addendum_path).add_addendum_to_host_map(
            host_ssh_configs
        )
    outfile = tmp_path / "ssh_config"
    write_ssh_config(host_ssh_configs, outfile)
    return outfile.read_text(encoding="utf-8")


def test_each_host_key_is_filed_under_its_instance_id(
    tmp_path: Path, use_ec2: UseEC2
) -> None:
    """Instance IDs, unlike private DNS names, are never reused"""
    use_ec2(FakeEC2Client([WEB0, DB0]))

    config = generated_config(tmp_path, EC2Instance(profile="prod"))

    assert "HostKeyAlias i-0aaaaaaaaaaaaaaa1" in host_block(
        config, "web0.example.internal"
    )
    assert "HostKeyAlias i-0bbbbbbbbbbbbbbb2" in host_block(
        config, "db0.example.internal"
    )


def test_addendum_can_override_the_host_key_alias(
    tmp_path: Path, use_ec2: UseEC2
) -> None:
    """A user's own HostKeyAlias wins over the instance ID"""
    use_ec2(FakeEC2Client([WEB0]))

    config = generated_config(
        tmp_path,
        EC2Instance(profile="prod"),
        addendum="[web0\\..*]\nHostKeyAlias: web0-pinned\n",
    )

    block = host_block(config, "web0.example.internal")
    assert "HostKeyAlias web0-pinned" in block
    assert "HostKeyAlias i-0aaaaaaaaaaaaaaa1" not in block
