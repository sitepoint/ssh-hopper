# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for the ssh-hopper command line as a whole."""

import datetime
import sys

import pytest

from ssh_hopper import __version__, cli, listing


def run_cli(monkeypatch, *args):
    """Run ssh-hopper with args, and return its exit status"""
    monkeypatch.setattr(sys, "argv", ["ssh-hopper", *args])
    try:
        cli.main()
    except SystemExit as exit_:
        return exit_.code
    return 0


def test_without_a_command_it_prints_usage_and_fails(monkeypatch, capsys):
    status = run_cli(monkeypatch)

    assert status not in (0, None)
    output = capsys.readouterr()
    assert "usage: ssh-hopper" in output.out + output.err
    assert "refresh" in output.out + output.err


def test_version_prints_the_version(monkeypatch, capsys):
    status = run_cli(monkeypatch, "--version")

    assert status == 0
    assert capsys.readouterr().out == f"ssh-hopper {__version__}\n"


def make_instance(instance_id, name, state="running"):
    """Return an instance as describe_instances reports it"""
    return {
        "InstanceId": instance_id,
        "Tags": [{"Key": "Name", "Value": name}],
        "ImageId": "ami-0123456789abcdef0",
        "LaunchTime": datetime.datetime(
            2026, 10, 22, 5, 4, tzinfo=datetime.timezone.utc
        ),
        "PrivateDnsName": "ip-10-0-1-10.ec2.internal",
        "PrivateIpAddress": "10.0.1.10",
        "State": {"Name": state},
        "InstanceType": "t4g.medium",
        "Placement": {"AvailabilityZone": "us-east-1a"},
    }


class FakeEC2Client:
    """Stands in for the boto3 EC2 client"""

    def __init__(self, instances):
        self.instances = instances

    def describe_instances(self, **_filters):
        return {"Reservations": [{"Instances": [i]} for i in self.instances]}


def test_list_prints_a_table_of_instances(monkeypatch, capsys):
    client = FakeEC2Client(
        [
            make_instance("i-0aaaaaaaaaaaaaaa1", "web0.example.internal"),
            make_instance(
                "i-0bbbbbbbbbbbbbbb2", "old0.example.internal", "terminated"
            ),
        ]
    )
    monkeypatch.setattr(listing.EC2Instance, "get_session", lambda *_: None)
    monkeypatch.setattr(listing.EC2Instance, "ec2_connect", lambda _: client)

    status = run_cli(monkeypatch, "list")

    assert status == 0
    header, _rule, *rows = capsys.readouterr().out.splitlines()
    assert header.split()[:4] == ["Number", "Name", "(tag)", "Instance"]
    assert len(rows) == 1
    assert rows[0].split()[:3] == [
        "0",
        "web0.example.internal",
        "i-0aaaaaaaaaaaaaaa1",
    ]
