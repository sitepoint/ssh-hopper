# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for the SSH configuration ssh-hopper writes, from EC2 data to file."""

from conftest import Hopper
from fakes import DB0, WEB0


def test_each_host_key_is_filed_under_its_instance_id(hopper: Hopper) -> None:
    """Instance IDs, unlike private DNS names, are never reused"""
    hopper.run([WEB0, DB0])

    assert "HostKeyAlias i-0aaaaaaaaaaaaaaa1" in hopper.host_block(
        "web0.example.internal"
    )
    assert "HostKeyAlias i-0bbbbbbbbbbbbbbb2" in hopper.host_block(
        "db0.example.internal"
    )


def test_profile_settings_apply_to_its_hosts(hopper: Hopper) -> None:
    """A config section's directives go into each of its hosts' blocks"""
    hopper.run([WEB0])

    block = hopper.host_block("web0.example.internal")
    assert "User admin" in block
    assert "ProxyJump 192.0.2.10" in block


def test_addendum_can_override_the_host_key_alias(hopper: Hopper) -> None:
    """A user's own HostKeyAlias wins over the instance ID"""
    hopper.addendum.write_text(
        "[web0\\..*]\nHostKeyAlias: web0-pinned\n", encoding="utf-8"
    )

    hopper.run([WEB0])

    block = hopper.host_block("web0.example.internal")
    assert "HostKeyAlias web0-pinned" in block
    assert "HostKeyAlias i-0aaaaaaaaaaaaaaa1" not in block
