# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for the instances ssh-hopper finds through the EC2 API."""

from conftest import Hopper, UseEC2
from fakes import FakeEC2Client, make_instance

from ssh_hopper import EC2Instance


def test_every_instance_in_a_reservation_is_found(use_ec2: UseEC2) -> None:
    """Instances launched together share one reservation"""
    use_ec2(
        FakeEC2Client(
            [
                make_instance("i-0aaaaaaaaaaaaaaa1", "web0.example.internal"),
                make_instance("i-0aaaaaaaaaaaaaaa2", "web1.example.internal"),
            ],
            instances_per_reservation=2,
        )
    )

    hosts = EC2Instance(profile="prod").get_hosts()

    assert [name for name, _ in hosts] == [
        "web0.example.internal",
        "web1.example.internal",
    ]


def test_instances_on_later_pages_are_found(use_ec2: UseEC2) -> None:
    """EC2 splits a long list of instances into pages"""
    use_ec2(
        FakeEC2Client(
            [
                make_instance(f"i-0aaaaaaaaaaaaaa{n:02}", f"web{n}.example")
                for n in range(5)
            ],
            reservations_per_page=2,
        )
    )

    hosts = EC2Instance(profile="prod").get_hosts()

    assert [name for name, _ in hosts] == [f"web{n}.example" for n in range(5)]


def test_an_instance_without_private_dns_is_reached_by_its_ip(
    use_ec2: UseEC2,
) -> None:
    """Some VPCs give instances no DNS names, only addresses"""
    instance = make_instance("i-0aaaaaaaaaaaaaaa1", "web0.example", "")
    instance["PrivateIpAddress"] = "10.0.1.99"
    use_ec2(FakeEC2Client([instance]))

    hosts = EC2Instance(profile="prod").get_hosts()

    assert dict(hosts)["web0.example"]["Hostname"] == "10.0.1.99"


def test_refresh_covers_running_and_stopped_instances_only(
    hopper: Hopper,
) -> None:
    """A stopped instance can be started and reached; others can't"""
    states = [
        "pending",
        "running",
        "shutting-down",
        "terminated",
        "stopping",
        "stopped",
    ]
    hopper.run(
        [
            make_instance(
                f"i-0aaaaaaaaaaaaaa{n:02}", f"{state}.example", state=state
            )
            for n, state in enumerate(states)
        ]
    )

    assert hopper.hosts() == ["running.example", "stopped.example"]
