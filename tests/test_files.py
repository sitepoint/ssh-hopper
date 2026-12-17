# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for how ssh-hopper writes its files."""

import os
import stat
import sys

import pytest
from conftest import Hop
from fakes import ED25519, WEB0, console_with_keys


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_generated_files_are_readable_by_their_owner_only(prod: Hop) -> None:
    """They describe the user's infrastructure, so are kept private"""
    prod.aws.account("prod").consoles[WEB0["InstanceId"]] = console_with_keys(
        ED25519
    )
    old_umask = os.umask(0o022)
    try:
        prod.run(WEB0)
    finally:
        os.umask(old_umask)

    for path in (prod.hosts_file("prod"), prod.known_hosts_file("prod")):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, path


def test_no_temporary_files_are_left_behind(prod: Hop) -> None:
    """Each file is written beside its final name, then moved into place"""
    prod.run(WEB0)

    assert sorted(
        str(path.relative_to(prod.directory))
        for path in prod.directory.rglob("*")
        if path.is_file()
    ) == ["config.toml", "hosts/prod.conf", "known_hosts/prod"]


def test_the_hosts_file_says_what_wrote_it(prod: Hop) -> None:
    """Someone reading it should know not to edit it"""
    prod.run(WEB0)

    first_line = prod.hosts_file("prod").read_text(encoding="utf-8")
    assert first_line.startswith("# Written by ssh-hopper for source prod")
