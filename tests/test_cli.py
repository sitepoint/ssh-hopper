# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for the ssh-hopper command line as a whole."""

import pytest
from conftest import Hop, UseEC2
from fakes import FakeEC2Client, make_instance

from ssh_hopper import __version__


def test_without_a_command_it_prints_usage_and_fails(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """As git does, a bare command shows what it can do"""
    status = hop.cli()

    assert status not in (0, None)
    output = capsys.readouterr()
    assert "usage: ssh-hopper" in output.out + output.err
    assert "refresh" in output.out + output.err


def test_version_prints_the_version(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """--version names the program and its version"""
    status = hop.cli("--version")

    assert status == 0
    assert capsys.readouterr().out == f"ssh-hopper {__version__}\n"


def test_list_prints_a_table_of_instances(
    hop: Hop,
    capsys: pytest.CaptureFixture[str],
    use_ec2: UseEC2,
) -> None:
    """list prints a row for each instance, leaving out terminated ones"""
    use_ec2(
        FakeEC2Client(
            [
                make_instance("i-0aaaaaaaaaaaaaaa1", "web0.example.internal"),
                make_instance(
                    "i-0bbbbbbbbbbbbbbb2",
                    "old0.example.internal",
                    state="terminated",
                ),
            ]
        )
    )

    status = hop.cli("list")

    assert status == 0
    header, _rule, *rows = capsys.readouterr().out.splitlines()
    assert header.split()[:4] == ["Number", "Name", "(tag)", "Instance"]
    assert len(rows) == 1
    assert rows[0].split()[:3] == [
        "0",
        "web0.example.internal",
        "i-0aaaaaaaaaaaaaaa1",
    ]
