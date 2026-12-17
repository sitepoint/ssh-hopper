# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for host keys published by someone with console access."""

import json
import tomllib

import pytest
from conftest import Hop
from fakes import DB0, ED25519, WEB0, console_with_keys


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
