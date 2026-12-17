# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Fixtures shared by the tests, and the runner they use"""

import sys
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from aws import FakeAWS
from fakes import FakeEC2Client, host_block

from ssh_hopper import cli
from ssh_hopper.ec2_instance import EC2Instance
from ssh_hopper.providers import ec2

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


class Hop:
    """Runs ssh-hopper on a config directory, against a fake AWS"""

    def __init__(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.monkeypatch = monkeypatch
        self.directory = tmp_path / "ssh-hopper"
        self.directory.mkdir()
        self.config = self.directory / "config.toml"
        self.aws = FakeAWS()
        monkeypatch.setattr(ec2, "make_session", self.aws.session)
        monkeypatch.delenv("SSH_HOPPER_SOURCE", raising=False)

    def write(self, text: str, name: str = "config.toml") -> None:
        """Write a config file in the directory, or in config.d/"""
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")

    def refresh(self, *args: str) -> int | str | None:
        """Run "ssh-hopper refresh", and return its exit status"""
        return self.cli("refresh", "-d", str(self.directory), *args)

    def cli(self, *args: str) -> int | str | None:
        """Run ssh-hopper with args, and return its exit status"""
        self.monkeypatch.setattr(sys, "argv", ["ssh-hopper", *args])
        try:
            cli.main()
        except SystemExit as exit_:
            return exit_.code
        return 0

    def run(self, *instances: dict[str, Any]) -> int | str | None:
        """Give the prod account these instances, and refresh"""
        account = self.aws.profiles.get("prod") or self.aws.account("prod")
        account.instances = {}
        account.add(*instances)
        return self.refresh()

    def hosts_file(self, source: str) -> Path:
        """Return the path of a source's generated SSH configuration"""
        return self.directory / "hosts" / f"{source}.conf"

    def known_hosts_file(self, source: str) -> Path:
        """Return the path of a source's known hosts file"""
        return self.directory / "known_hosts" / source

    def hosts(self, source: str) -> list[str]:
        """Return the hosts in a source's generated SSH configuration"""
        return [
            line.removeprefix("Host ")
            for line in self.hosts_file(source)
            .read_text(encoding="utf-8")
            .splitlines()
            if line.startswith("Host ")
        ]

    def host_block(self, source: str, host: str) -> list[str]:
        """Return the directives in a generated Host block"""
        return host_block(
            self.hosts_file(source).read_text(encoding="utf-8"), host
        )

    def known_host_lines(self, source: str) -> list[str]:
        """Return the entries in a source's known hosts file"""
        path = self.known_hosts_file(source)
        if not path.exists():
            return []
        return [
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")
        ]


@pytest.fixture(name="hop")
def fixture_hop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Hop:
    """Return a runner for ssh-hopper with an empty config directory"""
    return Hop(tmp_path, monkeypatch)


@pytest.fixture(name="prod")
def fixture_prod(hop: Hop) -> Hop:
    """Return a runner whose config has one source, prod"""
    hop.write('[[source]]\nname = "prod"\naws_profile = "prod"\n')
    return hop
