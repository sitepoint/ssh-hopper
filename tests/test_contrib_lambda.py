# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for the AWS Lambda publisher in contrib/, against moto."""

import importlib.util
import json
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import boto3
import pytest
from moto import mock_aws

HANDLER = (
    Path(__file__).parent.parent / "contrib" / "aws-lambda" / "handler.py"
)


def load_handler() -> ModuleType:
    """Import contrib/aws-lambda/handler.py, which is not in the package"""
    spec = importlib.util.spec_from_file_location("handler", HANDLER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="aws", autouse=True)
def fixture_aws(
    moto_environment: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[None]:
    """moto, with a bucket, and the handler's settings"""
    del moto_environment
    monkeypatch.setenv("SSH_HOPPER_BUCKET", "example-keys")
    monkeypatch.setenv("SSH_HOPPER_KEY", "prod/keys.json")
    monkeypatch.setenv("SSH_HOPPER_REGIONS", "us-east-1")
    monkeypatch.setenv("SSH_HOPPER_WORK_DIRECTORY", str(tmp_path / "work"))
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket="example-keys")
        yield


def launch(name: str) -> str:
    """Launch an instance with a Name tag, and return its ID"""
    ec2 = boto3.client("ec2", region_name="us-east-1")
    image = ec2.describe_images()["Images"][0]["ImageId"]
    reservation = ec2.run_instances(
        ImageId=image,
        MinCount=1,
        MaxCount=1,
        TagSpecifications=[
            {
                "ResourceType": "instance",
                "Tags": [{"Key": "Name", "Value": name}],
            }
        ],
    )
    instance_id: str = reservation["Instances"][0]["InstanceId"]
    return instance_id


def published() -> dict[str, Any]:
    """Return the published file the handler wrote to S3"""
    body = boto3.client("s3").get_object(
        Bucket="example-keys", Key="prod/keys.json"
    )["Body"]
    document: dict[str, Any] = json.loads(body.read())
    return document


def test_the_handler_publishes_a_keys_file_to_s3() -> None:
    """In the format export-keys writes"""
    launch("web0")

    result = load_handler().handler({}, None)

    document = published()
    assert document["version"] == 1
    assert isinstance(document["hosts"], dict)
    assert result == {"published": "s3://example-keys/prod/keys.json"}


ED25519 = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOutyFiaa3P0O7F5yKCJXSi2RbJEwc6"


def test_keys_found_by_earlier_runs_are_kept_in_s3() -> None:
    """Lambda forgets everything between runs; S3 remembers for it"""
    instance_id = launch("web0")
    handler = load_handler()
    handler.handler({}, None)
    s3 = boto3.client("s3")
    # As if an earlier run had found the instance's keys on its console.
    s3.put_object(
        Bucket="example-keys",
        Key="prod/keys.json.state",
        Body=f"{instance_id} {ED25519}\n".encode("utf-8"),
    )

    handler.handler({}, None)

    assert published()["hosts"] == {instance_id: [ED25519]}
