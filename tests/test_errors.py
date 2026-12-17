# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for how ssh-hopper reports failures it knows the cause of."""

import os
from pathlib import Path
from typing import Any

import botocore.exceptions
import pytest
from conftest import Hopper
from fakes import WEB0, FakeEC2Client


class ExpiredEC2Client(FakeEC2Client):
    """An EC2 client whose session credentials have expired"""

    def describe_instances(self, **request: Any) -> dict[str, Any]:
        """Refuse, as AWS does once a session token expires"""
        raise botocore.exceptions.ClientError(
            {
                "Error": {
                    "Code": "RequestExpired",
                    "Message": "Request has expired.",
                }
            },
            "DescribeInstances",
        )


def test_an_aws_error_is_reported_without_a_traceback(
    hopper: Hopper, capsys: pytest.CaptureFixture[str]
) -> None:
    """The user sees what AWS said, and a failing exit status"""
    with pytest.raises(SystemExit) as exit_:
        hopper.run([WEB0], client_class=ExpiredEC2Client)

    assert exit_.value.code == 1
    assert capsys.readouterr().err == (
        "ssh-hopper: An error occurred (RequestExpired) when calling the "
        "DescribeInstances operation: Request has expired.\n"
    )


@pytest.fixture(name="no_aws_config")
def fixture_no_aws_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hide the user's own AWS configuration and credentials"""
    for name in list(os.environ):
        if name.startswith("AWS_"):
            monkeypatch.delenv(name)
    empty = tmp_path / "empty"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(empty))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(empty))


@pytest.mark.usefixtures("no_aws_config")
def test_a_missing_aws_profile_is_named(
    hopper: Hopper, capsys: pytest.CaptureFixture[str]
) -> None:
    """A config section for a profile AWS doesn't know says which"""
    hopper.config.write_text("[missing]\n", encoding="utf-8")

    with pytest.raises(SystemExit) as exit_:
        hopper.refresh()

    assert exit_.value.code == 1
    assert capsys.readouterr().err == (
        "ssh-hopper: The config profile (missing) could not be found\n"
    )


def test_a_profile_missing_from_the_config_is_named(
    hopper: Hopper, capsys: pytest.CaptureFixture[str]
) -> None:
    """-P must name a section of ssh-hopper's own config file"""
    with pytest.raises(SystemExit) as exit_:
        hopper.run([WEB0], profile="nonesuch")

    assert exit_.value.code == 1
    assert capsys.readouterr().err == (
        f"ssh-hopper: {hopper.config} has no section for profile 'nonesuch'\n"
    )


def test_a_missing_config_file_is_named(
    hopper: Hopper, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without a config file there is nothing to do"""
    hopper.config.unlink()

    with pytest.raises(SystemExit) as exit_:
        hopper.run([WEB0])

    assert exit_.value.code == 1
    assert capsys.readouterr().err == (
        f"ssh-hopper: cannot find {hopper.config}\n"
    )


def test_a_config_value_spanning_lines_is_refused(
    hopper: Hopper, capsys: pytest.CaptureFixture[str]
) -> None:
    """An INI value can continue onto an indented line

    Written out, its second line would become a directive of its own.
    """
    hopper.config.write_text(
        "[prod]\nUser: admin\n  ProxyCommand nc %h %p\n", encoding="utf-8"
    )

    with pytest.raises(SystemExit) as exit_:
        hopper.run([WEB0])

    assert exit_.value.code == 1
    assert not hopper.ssh_config.exists()
    assert capsys.readouterr().err == (
        "ssh-hopper: the value of User in [prod] holds a line break or "
        "other control character\n"
    )


def test_an_addendum_value_spanning_lines_is_refused(
    hopper: Hopper, capsys: pytest.CaptureFixture[str]
) -> None:
    """The addendum is INI too, and written out the same way"""
    hopper.addendum.write_text(
        "[web0.*]\nForwardAgent: no\n  ProxyCommand nc %h %p\n",
        encoding="utf-8",
    )

    with pytest.raises(SystemExit) as exit_:
        hopper.run([WEB0])

    assert exit_.value.code == 1
    assert "ForwardAgent in [web0.*]" in capsys.readouterr().err
