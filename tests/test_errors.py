# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for how ssh-hopper reports failures it knows the cause of."""

import botocore.exceptions
import pytest
from conftest import Hop
from fakes import WEB0


def test_an_aws_error_is_reported_without_a_traceback(
    prod: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """The user sees what AWS said, and a failing exit status"""
    prod.aws.account("prod").fail_describe = botocore.exceptions.ClientError(
        {
            "Error": {
                "Code": "RequestExpired",
                "Message": "Request has expired.",
            }
        },
        "DescribeInstances",
    )

    assert prod.run(WEB0) == 1

    assert capsys.readouterr().err == (
        "ssh-hopper: An error occurred (RequestExpired) when calling the "
        "DescribeInstances operation: Request has expired.\n"
    )


def test_a_missing_aws_profile_is_named(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """A source naming a profile AWS doesn't know says which"""
    hop.write('[[source]]\nname = "prod"\naws_profile = "missing"\n')

    assert hop.refresh() == 1

    assert capsys.readouterr().err == (
        "ssh-hopper: The config profile (missing) could not be found\n"
    )


def test_a_missing_config_file_is_named(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without a config file there is nothing to do"""
    assert hop.refresh() == 1

    assert capsys.readouterr().err == (
        f"ssh-hopper: cannot find {hop.config}\n"
    )
