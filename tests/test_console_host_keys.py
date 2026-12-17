# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for host keys ssh-hopper reads from EC2 console output."""

import datetime
import sys

import botocore.exceptions
import pytest

from ssh_hopper import EC2Instance, cli

ED25519 = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOutyFiaa3P0O7F5yKCJXSi2RbJEwc6"
ECDSA = "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYA"
DSA = "ssh-dss AAAAB3NzaC1kc3MAAACBAO1vwR3bVo0KpQnD3a9Zk2fZqvLwA3xY"


def console_with_keys(*keys, host="web0"):
    """Return console output with cloud-init's host key block"""
    lines = "\n".join(f"{key} root@{host}" for key in keys)
    return (
        "[   11.7] cloud-init[435]: Generating public/private ed25519 key\n"
        "-----BEGIN SSH HOST KEY KEYS-----\n"
        f"{lines}\n"
        "-----END SSH HOST KEY KEYS-----\n"
        f"Debian GNU/Linux 12 {host} ttyS0\n"
    )


def make_instance(instance_id, name, private_dns):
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
        "State": {"Name": "running"},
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


class FakeEC2Client:
    """Stands in for the boto3 EC2 client"""

    def __init__(self, instances, consoles):
        self.instances = instances
        self.consoles = consoles
        self.console_requests = []

    def describe_instances(self, **_filters):
        return {"Reservations": [{"Instances": [i]} for i in self.instances]}

    def get_console_output(self, InstanceId, **_options):
        self.console_requests.append(InstanceId)
        result = {"InstanceId": InstanceId}
        if InstanceId in self.consoles:
            result["Output"] = self.consoles[InstanceId]
        return result


class Hopper:
    """Runs the ssh-hopper command line against a fake EC2 API"""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp_path = tmp_path
        self.monkeypatch = monkeypatch
        self.config = tmp_path / "config"
        self.config.write_text(
            "[DEFAULT]\nUser: admin\n\n[prod]\n"
            "ProxyJump: 192.0.2.10\n",
            encoding="utf-8",
        )
        self.ssh_config = tmp_path / "ssh_config"
        self.known_hosts = tmp_path / "known_hosts"
        self.client = None

    def run(
        self, instances, consoles=None, profile=None, client_class=None
    ):
        """Run "ssh-hopper refresh" and return the fake client it used"""
        client_class = client_class or FakeEC2Client
        self.client = client_class(list(instances), consoles or {})
        self.monkeypatch.setattr(
            EC2Instance, "ec2_connect", lambda _self, **argv: self.client
        )
        self.monkeypatch.setattr(
            sys,
            "argv",
            [
                "ssh-hopper",
                "refresh",
                "-c",
                str(self.config),
                "-a",
                str(self.tmp_path / "no-addendum"),
                "-s",
                str(self.ssh_config),
                "-k",
                str(self.known_hosts),
            ]
            + (["-P", profile] if profile else []),
        )
        cli.main()
        return self.client

    def known_host_lines(self):
        """Return the entries in the known hosts file ssh-hopper wrote"""
        if not self.known_hosts.exists():
            return []
        return [
            line
            for line in self.known_hosts.read_text(encoding="utf-8")
            .splitlines()
            if line and not line.startswith("#")
        ]

    def host_block(self, host):
        """Return the lines of the generated Host block for host"""
        lines = self.ssh_config.read_text(encoding="utf-8").splitlines()
        start = lines.index(f"Host {host}") + 1
        block = []
        for line in lines[start:]:
            if not line.startswith("  "):
                break
            block.append(line.strip())
        return block


@pytest.fixture
def hopper(tmp_path, monkeypatch):
    return Hopper(tmp_path, monkeypatch)


def test_host_keys_from_the_console_are_trusted(hopper):
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert f"GlobalKnownHostsFile {hopper.known_hosts}" in hopper.host_block(
        "web0.example.internal"
    )


def test_a_host_without_keys_on_its_console_is_left_to_ssh(hopper):
    hopper.run([DB0], {DB0["InstanceId"]: "Debian GNU/Linux 12 db0\n"})

    assert hopper.known_host_lines() == []
    assert not any(
        line.startswith("GlobalKnownHostsFile")
        for line in hopper.host_block("db0.example.internal")
    )


def test_known_keys_survive_a_reboot_without_asking_aws_again(hopper):
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

    # After a reboot, the console no longer shows cloud-init's keys.
    client = hopper.run([WEB0], {WEB0["InstanceId"]: "rebooted\n"})

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert f"GlobalKnownHostsFile {hopper.known_hosts}" in hopper.host_block(
        "web0.example.internal"
    )
    assert client.console_requests == []


def test_keys_of_instances_that_are_gone_are_dropped(hopper):
    hopper.run(
        [WEB0, DB0],
        {
            WEB0["InstanceId"]: console_with_keys(ED25519),
            DB0["InstanceId"]: console_with_keys(ECDSA, host="db0"),
        },
    )

    hopper.run([DB0])

    assert hopper.known_host_lines() == [f"i-0bbbbbbbbbbbbbbb2 {ECDSA}"]


def test_a_single_profile_run_keeps_other_accounts_keys(hopper):
    hopper.config.write_text(
        hopper.config.read_text(encoding="utf-8")
        + "\n[staging]\nProxyJump: 192.0.2.20\n",
        encoding="utf-8",
    )
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

    hopper.run([DB0], profile="staging")

    assert f"i-0aaaaaaaaaaaaaaa1 {ED25519}" in hopper.known_host_lines()


def test_dsa_keys_are_not_trusted(hopper):
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(DSA, ED25519)})

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


def test_conflicting_key_blocks_are_not_trusted(hopper):
    # Something other than cloud-init could write to the console, so a
    # second block naming different keys makes both untrustworthy.
    console = console_with_keys(ED25519) + console_with_keys(ECDSA)

    hopper.run([WEB0], {WEB0["InstanceId"]: console})

    assert hopper.known_host_lines() == []


def test_a_repeated_identical_key_block_is_trusted_once(hopper):
    console = console_with_keys(ED25519) + console_with_keys(ED25519)

    hopper.run([WEB0], {WEB0["InstanceId"]: console})

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


class DeniedConsoleEC2Client(FakeEC2Client):
    """An EC2 client for a role without ec2:GetConsoleOutput"""

    def get_console_output(self, InstanceId, **_options):
        self.console_requests.append(InstanceId)
        raise botocore.exceptions.ClientError(
            {
                "Error": {
                    "Code": "UnauthorizedOperation",
                    "Message": "You are not authorized to perform this "
                    "operation.",
                }
            },
            "GetConsoleOutput",
        )


def test_without_console_access_it_warns_and_carries_on(hopper, capsys):
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

    client = hopper.run([WEB0, DB0], client_class=DeniedConsoleEC2Client)

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert "Host db0.example.internal" in (
        hopper.ssh_config.read_text(encoding="utf-8")
    )
    assert client.console_requests == ["i-0bbbbbbbbbbbbbbb2"]
    assert "UnauthorizedOperation" in capsys.readouterr().err
