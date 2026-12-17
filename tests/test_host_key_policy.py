# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for each source's host key policy, and for asking AWS no more
than needed."""

import pytest
from conftest import Hop
from fakes import ED25519, PROD, WEB0, console_with_keys


def test_with_host_keys_off_no_console_is_read(prod: Hop) -> None:
    """For credentials without ec2:GetConsoleOutput, or by choice"""
    prod.write(PROD + 'host_keys = "off"\n')
    account = prod.aws.account("prod")
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)

    assert prod.run(WEB0) == 0

    assert not account.calls("GetConsoleOutput")
    assert not prod.known_host_lines("prod")


def test_console_strict_refuses_hosts_with_unknown_keys(prod: Hop) -> None:
    """SSH won't ask the user to trust a key ssh-hopper couldn't find"""
    prod.write(PROD + 'host_keys = "console-strict"\n')

    assert prod.run(WEB0) == 0

    assert "StrictHostKeyChecking yes" in prod.host_block(
        "prod", "web0.example.internal"
    )


def test_by_default_ssh_asks_about_unknown_keys(prod: Hop) -> None:
    """console falls back to SSH's usual question"""
    assert prod.run(WEB0) == 0

    assert not any(
        line.startswith("StrictHostKeyChecking")
        for line in prod.host_block("prod", "web0.example.internal")
    )


def test_an_unknown_policy_is_an_error(
    prod: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """A misspelt policy must not silently trust less, or more"""
    prod.write(PROD + 'host_keys = "strict"\n')

    assert prod.run(WEB0) == 1

    assert "host_keys must be 'console', 'console-strict', 'off'" in (
        capsys.readouterr().err
    )
