# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for the credentials each source uses, with boto3 itself."""

from pathlib import Path

import pytest

from ssh_hopper.providers.ec2 import make_session


@pytest.fixture(name="aws_files")
def fixture_aws_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point boto3 at an AWS config file of the test's own"""
    config = tmp_path / "aws-config"
    config.write_text(
        "[profile prod]\n"
        "aws_access_key_id = AKIAPRODEXAMPLE00000\n"
        "aws_secret_access_key = prod-secret\n"
        "region = eu-west-1\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("AWS_CONFIG_FILE", str(config))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAENVIRONMENT00000")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "environment-secret")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    return config


@pytest.mark.usefixtures("aws_files")
def test_a_source_s_profile_wins_over_the_environment() -> None:
    """Credentials in the environment are another account's, perhaps"""
    credentials = make_session("prod").get_credentials()

    assert credentials.access_key == "AKIAPRODEXAMPLE00000"


@pytest.mark.usefixtures("aws_files")
def test_without_a_profile_the_environment_is_used() -> None:
    """The default credential chain starts with the environment"""
    credentials = make_session(None).get_credentials()

    assert credentials.access_key == "AKIAENVIRONMENT00000"


@pytest.mark.usefixtures("aws_files")
def test_a_profile_brings_its_region() -> None:
    """A source without regions uses its profile's"""
    assert make_session("prod").region_name == "eu-west-1"
