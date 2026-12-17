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


ODD = make_instance("i-0ddddddddddddddd4", "web server (old)")
DEFAULT_PROD = '[[source]]\nname = "prod"\naws_profile = "prod"\n'


def test_an_override_names_an_instance_by_its_id(prod: Hop) -> None:
    """The user's choice of name needs no allowed_names to permit it"""
    prod.write(DEFAULT_PROD + """
        [[override]]
        instance_id = "i-0ddddddddddddddd4"
        host = "old.web"
        """)

    prod.run(WEB0, ODD)

    assert prod.hosts("prod") == ["web0", "old.web"]


def test_an_override_can_leave_an_instance_out(
    prod: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Quietly: the user asked for it"""
    prod.write(
        DEFAULT_PROD
        + '[[override]]\ninstance_id = "i-0ddddddddddddddd4"\nskip = true\n'
    )

    prod.run(WEB0, ODD)

    assert prod.hosts("prod") == ["web0"]
    assert not capsys.readouterr().err


def test_an_override_can_name_instances_by_their_name_tag(prod: Hop) -> None:
    """For instances launched often, by someone else, with an odd name"""
    prod.write(DEFAULT_PROD + """
        [[override]]
        source = "prod"
        name = "web server (old)"
        host = "web-old"
        """)

    prod.run(WEB0, ODD)

    assert prod.hosts("prod") == ["web0", "web-old"]


def test_an_override_by_id_wins_over_one_by_name(prod: Hop) -> None:
    """The narrower choice is the one meant"""
    prod.write(DEFAULT_PROD + """
        [[override]]
        source = "prod"
        name = "web server (old)"
        host = "web-old"

        [[override]]
        instance_id = "i-0ddddddddddddddd4"
        host = "web-older"
        """)

    prod.run(WEB0, ODD)

    assert prod.hosts("prod") == ["web0", "web-older"]


def test_an_override_can_add_directives_for_one_instance(prod: Hop) -> None:
    """They win over every other source of directives"""
    prod.write(DEFAULT_PROD + """
        [ssh]
        User = "admin"

        [[override]]
        instance_id = "i-0aaaaaaaaaaaaaaa1"
        ssh = { User = "root" }
        """)

    prod.run(WEB0)

    assert "User root" in prod.host_block("prod", "web0")
    assert "User admin" not in prod.host_block("prod", "web0")


def test_a_name_override_matching_two_instances_names_neither(
    prod: Hop,
) -> None:
    """They can't both have the one name"""
    prod.write(DEFAULT_PROD + """
        [[override]]
        source = "prod"
        name = "web server (old)"
        host = "web-old"
        """)
    twin = make_instance("i-0eeeeeeeeeeeeeee5", "web server (old)")

    prod.run(WEB0, ODD, twin)

    assert prod.hosts("prod") == ["web0"]


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ('host = "x"\n', "give either instance_id, or both source and name"),
        (
            'instance_id = "i-1"\nsource = "prod"\nname = "x"\nhost = "y"\n',
            "give either instance_id, or both source and name",
        ),
        ('instance_id = "i-1"\n', "give host, skip or ssh"),
        ('instance_id = "i-1"\nhost = "a b"\n', "host 'a b' must be"),
        (
            'source = "staging"\nname = "x"\nhost = "y"\n',
            "names source 'staging', which is not configured",
        ),
        ('instance_id = "i-1"\nskip = "yes"\n', "skip must be true or false"),
    ],
)
def test_override_mistakes_are_reported(
    prod: Hop, capsys: pytest.CaptureFixture[str], override: str, message: str
) -> None:
    """Each names what is wrong, and nothing is written"""
    prod.write(DEFAULT_PROD + "[[override]]\n" + override)

    assert prod.run(WEB0) == 1

    assert message in capsys.readouterr().err


FALLBACK_PROD = DEFAULT_PROD + 'fallback_template = "{source}-{instance_id}"\n'


def test_a_fallback_names_an_instance_whose_name_is_refused(
    prod: Hop,
) -> None:
    """Nobody loses access to a host over a space in its Name tag"""
    prod.write(FALLBACK_PROD)

    prod.run(WEB0, ODD)

    assert prod.hosts("prod") == ["web0", "prod-i-0ddddddddddddddd4"]


def test_a_fallback_names_instances_whose_names_clash(prod: Hop) -> None:
    """Each gets a name of its own, rather than none"""
    prod.write(FALLBACK_PROD)
    twin = make_instance("i-0eeeeeeeeeeeeeee5", "web0")

    prod.run(WEB0, twin)

    assert prod.hosts("prod") == [
        "prod-i-0aaaaaaaaaaaaaaa1",
        "prod-i-0eeeeeeeeeeeeeee5",
    ]


def test_a_fallback_must_be_allowed_too(prod: Hop) -> None:
    """The fallback is a name like any other"""
    prod.write(DEFAULT_PROD + 'fallback_template = "{instance_id}.x"\n')

    prod.run(WEB0, ODD)

    assert prod.hosts("prod") == ["web0"]


def test_a_skipped_instance_s_warning_shows_how_to_name_it(
    prod: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """An override, ready to paste into the config"""
    prod.write(DEFAULT_PROD)

    prod.run(WEB0, ODD)

    assert capsys.readouterr().err.endswith(
        "  To name it, add to the config:\n"
        "    [[override]]\n"
        '    instance_id = "i-0ddddddddddddddd4"\n'
        '    host = "..."\n'
    )


def test_a_fallback_names_an_instance_without_a_name_tag(prod: Hop) -> None:
    """Unnamed instances are reachable too, when there is a fallback"""
    prod.write(FALLBACK_PROD)
    unnamed = make_instance("i-0ffffffffffffff6", "")
    unnamed["Tags"] = []

    prod.run(WEB0, unnamed)

    assert prod.hosts("prod") == ["web0", "prod-i-0ffffffffffffff6"]
