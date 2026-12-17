# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Fixtures shared by the tests, and the runner they use"""

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeEC2Client, host_block

from ssh_hopper import cli
from ssh_hopper.ec2_instance import EC2Instance

UseEC2 = Callable[[FakeEC2Client], FakeEC2Client]


@pytest.fixture(name="use_ec2")
def fixture_use_ec2(monkeypatch: pytest.MonkeyPatch) -> UseEC2:
    """Return a function that makes ssh-hopper talk to a fake EC2 API"""

    def use(client: FakeEC2Client) -> FakeEC2Client:
        monkeypatch.setattr(
            EC2Instance, "ec2_connect", lambda *_args, **_kwargs: client
        )
        return client

    return use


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
        # Optional: refresh runs without one until a test writes it.
        self.addendum = tmp_path / "addendum"

    def run(
        self,
        instances: list[dict[str, Any]],
        consoles: dict[str, str] | None = None,
        profile: str | None = None,
        client_class: type[FakeEC2Client] = FakeEC2Client,
    ) -> FakeEC2Client:
        """Run "ssh-hopper refresh" and return the fake client it used"""
        client = self.use_ec2(client_class(list(instances), consoles))
        self.refresh(profile)
        return client

    def refresh(self, profile: str | None = None) -> None:
        """Run "ssh-hopper refresh", against whatever EC2 API is set up"""
        self.monkeypatch.setattr(
            sys,
            "argv",
            [
                "ssh-hopper",
                "refresh",
                "-c",
                str(self.config),
                "-a",
                str(self.addendum),
                "-s",
                str(self.ssh_config),
                "-k",
                str(self.known_hosts),
            ]
            + (["-P", profile] if profile else []),
        )
        cli.main()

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

    def hosts(self) -> list[str]:
        """Return the names of the hosts in the generated SSH config"""
        return [
            line.removeprefix("Host ")
            for line in self.ssh_config.read_text(
                encoding="utf-8"
            ).splitlines()
            if line.startswith("Host ")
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
