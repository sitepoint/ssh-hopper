# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for the SSH configuration ssh-hopper writes, from EC2 data to file."""

import datetime

import pytest

from ssh_hopper import AddendumConfig, EC2Instance
from ssh_hopper.actions import generate_host_ssh_configs, write_ssh_config


def make_instance(instance_id, name, private_dns):
    """Return an instance as describe_instances reports it"""
    return {
        "InstanceId": instance_id,
        "Tags": [{"Key": "Name", "Value": name}],
        "ImageId": "ami-0123456789abcdef0",
        "LaunchTime": datetime.datetime(
            2026, 8, 6, 21, 38, tzinfo=datetime.timezone.utc
        ),
        "PrivateDnsName": private_dns,
        "PrivateIpAddress": "10.0.1.20",
        "State": {"Name": "running"},
        "InstanceType": "t4g.medium",
        "Placement": {"AvailabilityZone": "us-east-1a"},
    }


class FakeEC2Client:
    """Stands in for the boto3 EC2 client"""

    def __init__(self, instances):
        self.instances = instances

    def describe_instances(self, **_filters):
        return {"Reservations": [{"Instances": [i]} for i in self.instances]}


@pytest.fixture
def ec2_with(monkeypatch):
    """Return an EC2Instance whose API reports the given instances"""

    def build(*instances):
        monkeypatch.setattr(
            EC2Instance,
            "ec2_connect",
            lambda self, **argv: FakeEC2Client(list(instances)),
        )
        return EC2Instance(profile="prod")

    return build


def generated_config(tmp_path, ec2, addendum=None):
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


def host_block(config, host):
    """Return the lines of the Host block for host"""
    lines = config.splitlines()
    start = lines.index(f"Host {host}") + 1
    block = []
    for line in lines[start:]:
        if not line.startswith("  "):
            break
        block.append(line.strip())
    return block


def test_each_host_key_is_filed_under_its_instance_id(tmp_path, ec2_with):
    ec2 = ec2_with(
        make_instance(
            "i-0aaaaaaaaaaaaaaa1",
            "web0.example.internal",
            "ip-10-0-1-10.ec2.internal",
        ),
        make_instance(
            "i-0bbbbbbbbbbbbbbb2",
            "db0.example.internal",
            "ip-10-0-1-20.ec2.internal",
        ),
    )

    config = generated_config(tmp_path, ec2)

    assert "HostKeyAlias i-0aaaaaaaaaaaaaaa1" in host_block(
        config, "web0.example.internal"
    )
    assert "HostKeyAlias i-0bbbbbbbbbbbbbbb2" in host_block(
        config, "db0.example.internal"
    )


def test_addendum_can_override_the_host_key_alias(tmp_path, ec2_with):
    ec2 = ec2_with(
        make_instance(
            "i-0aaaaaaaaaaaaaaa1",
            "web0.example.internal",
            "ip-10-0-1-10.ec2.internal",
        ),
    )

    config = generated_config(
        tmp_path,
        ec2,
        addendum="[web0\\..*]\nHostKeyAlias: web0-pinned\n",
    )

    block = host_block(config, "web0.example.internal")
    assert "HostKeyAlias web0-pinned" in block
    assert "HostKeyAlias i-0aaaaaaaaaaaaaaa1" not in block
