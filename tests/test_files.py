# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for how ssh-hopper writes its files."""

import os
import stat
import sys

import pytest
from conftest import Hopper
from fakes import ED25519, WEB0, console_with_keys


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_generated_files_are_readable_by_their_owner_only(
    hopper: Hopper,
) -> None:
    """They describe the user's infrastructure, so are kept private"""
    old_umask = os.umask(0o022)
    try:
        hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})
    finally:
        os.umask(old_umask)

    for path in (hopper.ssh_config, hopper.known_hosts):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, path


def test_no_temporary_files_are_left_behind(hopper: Hopper) -> None:
    """Each file is written beside its final name, then moved into place"""
    hopper.run([WEB0], {WEB0["InstanceId"]: console_with_keys(ED25519)})

    assert sorted(p.name for p in hopper.tmp_path.iterdir()) == [
        "config",
        "known_hosts",
        "ssh_config",
    ]
