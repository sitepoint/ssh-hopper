# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for host keys published by someone with console access."""

import json
import tomllib
from pathlib import Path

import pytest
from conftest import Hop
from fakes import DB0, ECDSA, ED25519, PROD, WEB0, console_with_keys


@pytest.fixture(name="publisher")
def fixture_publisher(prod: Hop) -> Hop:
    """A refresh that has found WEB0's keys on its console"""
    account = prod.aws.account("prod")
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    prod.run(WEB0, DB0)
    return prod


def test_export_keys_writes_every_known_key_as_json(
    publisher: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """By instance ID, with when the file was made"""
    assert publisher.cli("export-keys", "-d", str(publisher.directory)) == 0

    published = json.loads(capsys.readouterr().out)
    assert published["version"] == 1
    assert published["hosts"] == {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    assert published["generated"].endswith("Z")


def test_export_keys_can_write_toml_to_a_file(publisher: Hop) -> None:
    """For publishers who prefer TOML"""
    output = publisher.directory / "keys.toml"

    assert (
        publisher.cli(
            "export-keys",
            "-d",
            str(publisher.directory),
            "--format",
            "toml",
            "-o",
            str(output),
        )
        == 0
    )

    published = tomllib.loads(output.read_text(encoding="utf-8"))
    assert published["hosts"] == {"i-0aaaaaaaaaaaaaaa1": [ED25519]}


def publish(
    path: Path, hosts: dict[str, list[str]], generated: str = ""
) -> Path:
    """Write a published keys file, as export-keys does"""
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "generated": generated or "2026-12-17T02:00:00Z",
                "hosts": hosts,
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture(name="user")
def fixture_user(hop: Hop) -> Hop:
    """A user whose credentials can't read consoles"""
    account = hop.aws.account("prod")
    account.deny_console = True
    account.add(WEB0, DB0)
    return hop


def test_published_keys_are_trusted_for_known_instances(
    user: Hop, tmp_path: Path
) -> None:
    """Keys for instances the user's own credentials can't see are not"""
    published = publish(
        tmp_path / "keys.json",
        {
            "i-0aaaaaaaaaaaaaaa1": [ED25519],
            "i-0fffffffffffffff9": [ECDSA],
        },
    )
    user.write(PROD + f"host_keys_url = '{published}'\n")

    assert user.refresh() == 0

    assert user.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert any(
        line.startswith("GlobalKnownHostsFile")
        for line in user.host_block("prod", "web0.example.internal")
    )
    # Only the instance without published keys has its console asked.
    assert user.aws.profiles["prod"].calls("GetConsoleOutput") == [
        {"InstanceId": "i-0bbbbbbbbbbbbbbb2"}
    ]


def test_keys_that_disagree_with_the_console_s_are_not_trusted(
    prod: Hop, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One of the two is wrong, and nothing says which"""
    account = prod.aws.account("prod")
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    prod.run(WEB0)
    published = publish(
        tmp_path / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ECDSA]}
    )
    prod.write(PROD + f"host_keys_url = '{published}'\n")

    assert prod.run(WEB0) == 0

    assert not prod.known_host_lines("prod")
    assert "disagree" in capsys.readouterr().err
