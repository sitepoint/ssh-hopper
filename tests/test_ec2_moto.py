# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests of the EC2 provider against moto, an imitation of AWS itself.

The other tests use a small fake of their own; these check that the
provider and that fake agree with how AWS behaves.
"""

from collections.abc import Iterator

import boto3
import pytest
from moto import mock_aws

from ssh_hopper.config import Source
from ssh_hopper.providers import SkipSource
from ssh_hopper.providers.ec2 import EC2Provider

# moto's own account.
ACCOUNT = "123456789012"


@pytest.fixture(name="moto_aws", autouse=True)
def fixture_moto_aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Start moto, with credentials of its own in the environment"""
    for name in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_CONFIG_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with mock_aws():
        yield


def launch(count: int, **tags: str) -> list[str]:
    """Launch instances together, in one reservation, and tag them"""
    client = boto3.client("ec2", region_name="us-east-1")
    image = client.describe_images()["Images"][0]["ImageId"]
    reservation = client.run_instances(
        ImageId=image,
        MinCount=count,
        MaxCount=count,
        TagSpecifications=[
            {
                "ResourceType": "instance",
                "Tags": [{"Key": k, "Value": v} for k, v in tags.items()],
            }
        ],
    )
    return [i["InstanceId"] for i in reservation["Instances"]]


def test_instances_launched_together_are_all_found() -> None:
    """One RunInstances call makes one reservation of several instances"""
    launched = launch(3, Name="web.example")

    provider = EC2Provider(Source("prod", aws_account_id=ACCOUNT))

    found = provider.instances()
    assert sorted(i.instance_id for i in found) == sorted(launched)
    assert {i.name for i in found} == {"web.example"}
    assert all(i.address for i in found)


def test_tag_filters_are_applied_by_ec2() -> None:
    """Filters go to DescribeInstances as AWS expects them"""
    wanted = launch(1, Name="app.example", ssh="enabled")
    launch(1, Name="other.example")

    provider = EC2Provider(
        Source(
            "prod",
            aws_account_id=ACCOUNT,
            filters={"tag:ssh": ("enabled",)},
        )
    )

    assert [i.instance_id for i in provider.instances()] == wanted


def test_credentials_for_another_account_skip_the_source() -> None:
    """GetCallerIdentity says which account the credentials are for"""
    provider = EC2Provider(Source("prod", aws_account_id="999999999999"))

    with pytest.raises(SkipSource, match=f"for account {ACCOUNT}"):
        provider.instances()
