# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for host keys ssh-hopper reads from EC2 console output."""

import sys
from pathlib import Path
from typing import Any

import pytest
from conftest import UseEC2
from fakes import (
    DB0,
    DSA,
    ECDSA,
    ED25519,
    WEB0,
    DeniedConsoleEC2Client,
    FakeEC2Client,
    console_with_keys,
    host_block,
)

from ssh_hopper import cli


class Hopper:
    """Runs the ssh-hopper command line against a fake EC2 API"""

    def __init__(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_ec2: UseEC2
    ) -> None:
        self.tmp_path = tmp_path
        self.monkeypatch = monkeypatch
        self.use_ec2 = use_ec2
        self.config = tmp_path / "config"
        self.config.write_text(
            "[DEFAULT]\nUser: admin\n\n[prod]\nProxyJump: 192.0.2.10\n",
            encoding="utf-8",
        )
        self.ssh_config = tmp_path / "ssh_config"
        self.known_hosts = tmp_path / "known_hosts"

    def run(
        self,
        instances: list[dict[str, Any]],
        consoles: dict[str, str] | None = None,
        profile: str | None = None,
        client_class: type[FakeEC2Client] = FakeEC2Client,
    ) -> FakeEC2Client:
        """Run "ssh-hopper refresh" and return the fake client it used"""
        client = self.use_ec2(client_class(list(instances), consoles))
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
        return client

    def known_host_lines(self) -> list[str]:
        """Return the entries in the known hosts file ssh-hopper wrote"""
        if not self.known_hosts.exists():
            return []
        return [
            line
            for line in self.known_hosts.read_text(
                encoding="utf-8"
            ).splitlines()
            if line and not line.startswith("#")
        ]

    def host_block(self, host: str) -> list[str]:
        """Return the directives in the generated Host block for host"""
        return host_block(self.ssh_config.read_text(encoding="utf-8"), host)


@pytest.fixture(name="hopper")
def fixture_hopper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_ec2: UseEC2
) -> Hopper:
    """Return a runner for "ssh-hopper refresh" in a temporary directory"""
    return Hopper(tmp_path, monkeypatch, use_ec2)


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
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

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
