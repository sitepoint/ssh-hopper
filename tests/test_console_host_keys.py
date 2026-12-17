# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for host keys ssh-hopper reads from EC2 console output."""

import pytest
from conftest import Hopper
from fakes import (
    DB0,
    DSA,
    ECDSA,
    ED25519,
    WEB0,
    DeniedConsoleEC2Client,
    console_with_keys,
)


def test_host_keys_from_the_console_are_trusted(hopper: Hopper) -> None:
    """Keys cloud-init printed are written out, and SSH pointed at them"""
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert f"GlobalKnownHostsFile {hopper.known_hosts}" in hopper.host_block(
        "web0.example.internal"
    )


def test_a_host_without_keys_on_its_console_is_left_to_ssh(
    hopper: Hopper,
) -> None:
    """With nothing to trust, SSH asks the user as usual"""
    hopper.run([DB0], {DB0["InstanceId"]: "Debian GNU/Linux 12 db0\n"})

    assert not hopper.known_host_lines()
    assert not any(
        line.startswith("GlobalKnownHostsFile")
        for line in hopper.host_block("db0.example.internal")
    )


def test_known_keys_survive_a_reboot_without_asking_aws_again(
    hopper: Hopper,
) -> None:
    """The console loses the keys on reboot, so they are kept from before"""
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

    # After a reboot, the console no longer shows cloud-init's keys.
    client = hopper.run([WEB0], {WEB0["InstanceId"]: "rebooted\n"})

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert f"GlobalKnownHostsFile {hopper.known_hosts}" in hopper.host_block(
        "web0.example.internal"
    )
    assert not client.console_requests


def test_keys_of_instances_that_are_gone_are_dropped(hopper: Hopper) -> None:
    """A full run forgets the keys of instances that no longer exist"""
    hopper.run(
        [WEB0, DB0],
        {
            WEB0["InstanceId"]: console_with_keys(ED25519),
            DB0["InstanceId"]: console_with_keys(ECDSA, host="db0"),
        },
    )

    hopper.run([DB0])

    assert hopper.known_host_lines() == [f"i-0bbbbbbbbbbbbbbb2 {ECDSA}"]


def test_a_single_profile_run_keeps_other_accounts_keys(
    hopper: Hopper,
) -> None:
    """A run limited to one account can't tell what is gone in others"""
    hopper.config.write_text(
        hopper.config.read_text(encoding="utf-8")
        + "\n[staging]\nProxyJump: 192.0.2.20\n",
        encoding="utf-8",
    )
    hopper.run(
        [WEB0],
        {WEB0["InstanceId"]: console_with_keys(ED25519)},
        profile="prod",
    )

    hopper.run([DB0], profile="staging")

    assert f"i-0aaaaaaaaaaaaaaa1 {ED25519}" in hopper.known_host_lines()


def test_dsa_keys_are_not_trusted(hopper: Hopper) -> None:
    """OpenSSH no longer accepts DSA keys"""
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(DSA, ED25519)})

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


def test_conflicting_key_blocks_are_not_trusted(hopper: Hopper) -> None:
    """Something other than cloud-init could write to the console

    So a second block naming different keys makes both untrustworthy.
    """
    console = console_with_keys(ED25519) + console_with_keys(ECDSA)

    hopper.run([WEB0], {WEB0["InstanceId"]: console})

    assert not hopper.known_host_lines()


def test_a_repeated_identical_key_block_is_trusted_once(
    hopper: Hopper,
) -> None:
    """Blocks that agree are trusted, and their keys written once"""
    console = console_with_keys(ED25519) + console_with_keys(ED25519)

    hopper.run([WEB0], {WEB0["InstanceId"]: console})

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


def test_without_console_access_it_warns_and_carries_on(
    hopper: Hopper, capsys: pytest.CaptureFixture[str]
) -> None:
    """Missing ec2:GetConsoleOutput costs new keys, not the whole run"""
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

    client = hopper.run([WEB0, DB0], client_class=DeniedConsoleEC2Client)

    assert hopper.known_host_lines() == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert "Host db0.example.internal" in (
        hopper.ssh_config.read_text(encoding="utf-8")
    )
    assert client.console_requests == ["i-0bbbbbbbbbbbbbbb2"]
    assert "UnauthorizedOperation" in capsys.readouterr().err
