# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for how instances are named: allowed names, templates, overrides."""

import pytest
from conftest import Hop
from fakes import make_instance

WEB0 = make_instance("i-0aaaaaaaaaaaaaaa1", "web0")
GITHUB = make_instance("i-0ccccccccccccccc3", "github.com")


def test_by_default_a_name_may_not_hold_a_dot(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """So a Name tag can never pose as a real domain, such as github.com"""
    hop.write('[[source]]\nname = "prod"\naws_profile = "prod"\n')

    hop.run(WEB0, GITHUB)

    assert hop.hosts("prod") == ["web0"]
    warning = capsys.readouterr().err
    assert "skipping instance i-0ccccccccccccccc3" in warning
    assert "allowed_names" in warning


def test_a_source_can_allow_names_of_its_own(prod: Hop) -> None:
    """Fleets named like domains allow them, as narrowly as they can"""
    prod.write("""
        [[source]]
        name = "prod"
        aws_profile = "prod"
        allowed_names = '[a-z0-9-]+\\.corp\\.internal'
        """)

    prod.run(
        make_instance("i-0aaaaaaaaaaaaaaa1", "web0.corp.internal"),
        GITHUB,
    )

    assert prod.hosts("prod") == ["web0.corp.internal"]


def test_a_template_builds_each_host_name(prod: Hop) -> None:
    """{name}, {instance_id} and {source} are filled in"""
    prod.write("""
        [[source]]
        name = "prod"
        aws_profile = "prod"
        host_template = "{name}-{source}"
        """)

    prod.run(WEB0)

    assert prod.hosts("prod") == ["web0-prod"]


def test_the_name_a_template_builds_is_checked(prod: Hop) -> None:
    """allowed_names applies to the result, not to the Name tag"""
    prod.write("""
        [[source]]
        name = "prod"
        aws_profile = "prod"
        host_template = "{name}.prod"
        allowed_names = '[a-z0-9]+\\.prod'
        """)

    prod.run(WEB0, GITHUB)

    assert prod.hosts("prod") == ["web0.prod"]


def test_a_template_with_an_unknown_field_is_an_error(
    prod: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Caught when the config is read, not when it is first used"""
    prod.write(
        '[[source]]\nname = "prod"\naws_profile = "prod"\n'
        'host_template = "{nmae}"\n'
    )

    assert prod.run(WEB0) == 1

    assert "host_template" in capsys.readouterr().err
