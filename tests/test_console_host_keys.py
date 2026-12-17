# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for host keys ssh-hopper reads from EC2 console output."""

import pytest
from conftest import Hop
from fakes import (
    DB0,
    DSA,
    ECDSA,
    ED25519,
    PROD,
    STAGING,
    WEB0,
    console_with_keys,
)


def test_host_keys_from_the_console_are_trusted(prod: Hop) -> None:
    """Keys cloud-init printed are written out, and SSH pointed at them"""
    account = prod.aws.account("prod")
    account.add(WEB0)
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)

    prod.refresh()

    assert prod.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert (
        f"GlobalKnownHostsFile {prod.known_hosts_file('prod')}"
        in prod.host_block("prod", "web0.example.internal")
    )


def test_a_host_without_keys_on_its_console_is_left_to_ssh(
    prod: Hop,
) -> None:
    """With nothing to trust, SSH asks the user as usual"""
    account = prod.aws.account("prod")
    account.add(DB0)
    account.consoles[DB0["InstanceId"]] = "Debian GNU/Linux 12 db0\n"

    prod.refresh()

    assert not prod.known_host_lines("prod")
    assert not any(
        line.startswith("GlobalKnownHostsFile")
        for line in prod.host_block("prod", "db0.example.internal")
    )


def test_known_keys_survive_a_reboot_without_asking_aws_again(
    prod: Hop,
) -> None:
    """The console loses the keys on reboot, so they are kept from before"""
    account = prod.aws.account("prod")
    account.add(WEB0)
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    prod.refresh()

    # After a reboot, the console no longer shows cloud-init's keys.
    account.consoles[WEB0["InstanceId"]] = "rebooted\n"
    account.requests.clear()
    prod.refresh()

    assert prod.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert (
        f"GlobalKnownHostsFile {prod.known_hosts_file('prod')}"
        in prod.host_block("prod", "web0.example.internal")
    )
    assert not account.calls("GetConsoleOutput")


def test_keys_of_instances_that_are_gone_are_dropped(prod: Hop) -> None:
    """A refresh forgets the keys of its source's departed instances"""
    account = prod.aws.account("prod")
    account.add(WEB0, DB0)
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    account.consoles[DB0["InstanceId"]] = console_with_keys(ECDSA, host="db0")
    prod.refresh()

    account.instances = {}
    account.add(DB0)
    prod.refresh()

    assert prod.known_host_lines("prod") == [f"i-0bbbbbbbbbbbbbbb2 {ECDSA}"]


def test_refreshing_one_source_keeps_another_s_keys(hop: Hop) -> None:
    """Each source's keys are in a file of its own"""
    prod = hop.aws.account("prod")
    prod.add(WEB0)
    prod.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    hop.aws.account("staging").add(DB0)
    hop.write(PROD + STAGING)
    hop.refresh()

    hop.refresh("-S", "staging")

    assert hop.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


def test_dsa_keys_are_not_trusted(prod: Hop) -> None:
    """OpenSSH no longer accepts DSA keys"""
    account = prod.aws.account("prod")
    account.add(WEB0)
    account.consoles[WEB0["InstanceId"]] = console_with_keys(DSA, ED25519)

    prod.refresh()

    assert prod.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


def test_conflicting_key_blocks_are_not_trusted(prod: Hop) -> None:
    """Something other than cloud-init could write to the console

    So a second block naming different keys makes both untrustworthy.
    """
    account = prod.aws.account("prod")
    account.add(WEB0)
    account.consoles[WEB0["InstanceId"]] = console_with_keys(
        ED25519
    ) + console_with_keys(ECDSA)

    prod.refresh()

    assert not prod.known_host_lines("prod")


def test_a_repeated_identical_key_block_is_trusted_once(prod: Hop) -> None:
    """Blocks that agree are trusted, and their keys written once"""
    account = prod.aws.account("prod")
    account.add(WEB0)
    account.consoles[WEB0["InstanceId"]] = console_with_keys(
        ED25519
    ) + console_with_keys(ED25519)

    prod.refresh()

    assert prod.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


def test_without_console_access_it_warns_and_carries_on(
    prod: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Missing ec2:GetConsoleOutput costs new keys, not the whole run"""
    account = prod.aws.account("prod")
    account.add(WEB0)
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    prod.refresh()

    account.add(DB0)
    account.deny_console = True
    account.requests.clear()
    assert prod.refresh() == 0

    assert prod.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert prod.hosts("prod") == [
        "web0.example.internal",
        "db0.example.internal",
    ]
    assert [c["InstanceId"] for c in account.calls("GetConsoleOutput")] == [
        "i-0bbbbbbbbbbbbbbb2"
    ]
    assert "UnauthorizedOperation" in capsys.readouterr().err
