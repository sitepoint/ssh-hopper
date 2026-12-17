# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for each source's host key policy, and for asking AWS no more
than needed."""

import datetime
from typing import Any

import pytest
from conftest import Hop
from fakes import ED25519, PROD, WEB0, console_with_keys

from ssh_hopper import clock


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


NOW = datetime.datetime(2026, 12, 17, 3, 0, tzinfo=datetime.timezone.utc)


def launched(minutes_ago: int) -> dict[str, Any]:
    """Return WEB0, launched some minutes before NOW"""
    instance = dict(WEB0)
    instance["LaunchTime"] = NOW - datetime.timedelta(minutes=minutes_ago)
    return instance


@pytest.fixture(name="clock")
def fixture_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make NOW the time"""
    monkeypatch.setattr(clock, "now", lambda: NOW)


@pytest.mark.usefixtures("clock")
def test_a_console_long_without_keys_is_not_asked_again(prod: Hop) -> None:
    """cloud-init prints keys within minutes of launch, or never will"""
    account = prod.aws.account("prod")
    prod.run(launched(minutes_ago=60))

    prod.run(launched(minutes_ago=60))

    assert len(account.calls("GetConsoleOutput")) == 1


@pytest.mark.usefixtures("clock")
def test_a_console_just_launched_is_asked_again(prod: Hop) -> None:
    """Its keys may not have been printed yet"""
    account = prod.aws.account("prod")
    prod.run(launched(minutes_ago=5))

    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    prod.run(launched(minutes_ago=5))

    assert len(account.calls("GetConsoleOutput")) == 2
    assert prod.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


@pytest.mark.usefixtures("clock")
def test_a_restarted_instance_s_console_is_asked_once_more(
    prod: Hop,
) -> None:
    """A new launch time is a new boot, which may print keys"""
    account = prod.aws.account("prod")
    prod.run(launched(minutes_ago=600))

    prod.run(launched(minutes_ago=60))
    prod.run(launched(minutes_ago=60))

    assert len(account.calls("GetConsoleOutput")) == 2
