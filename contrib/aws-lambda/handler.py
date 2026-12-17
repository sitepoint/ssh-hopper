# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""An AWS Lambda function that publishes an account's host keys to S3

Run on a schedule (every ten minutes, say), it reads new instances'
host keys from their consoles, with the function's own role, and writes
them to s3://$SSH_HOPPER_BUCKET/$SSH_HOPPER_KEY, as `ssh-hopper
export-keys` does, for users' sources to read with host_keys_url.

Lambda keeps nothing between runs, so the known hosts file, which
records the keys already found and the consoles not worth asking again,
is kept in S3 too, beside the published file with .state added, and
read back at the start of each run.  Without it, every run would ask
every console again.

Settings, from the environment:

    SSH_HOPPER_BUCKET    the bucket to publish to (required)
    SSH_HOPPER_KEY       the object to publish as (default: keys.json)
    SSH_HOPPER_REGIONS   comma-separated regions (default: the
                         function's own)
"""

import argparse
import os
from pathlib import Path
from typing import Any

import boto3
import botocore.exceptions

from ssh_hopper import export, refresh

SOURCE = "published"


def settings() -> tuple[str, str, list[str], Path]:
    """Return the bucket, key, regions and working directory"""
    bucket = os.environ["SSH_HOPPER_BUCKET"]
    key = os.environ.get("SSH_HOPPER_KEY", "keys.json")
    regions = [
        region.strip()
        for region in os.environ.get(
            "SSH_HOPPER_REGIONS", os.environ.get("AWS_REGION", "")
        ).split(",")
        if region.strip()
    ]
    work = Path(os.environ.get("SSH_HOPPER_WORK_DIRECTORY", "/tmp/ssh-hopper"))
    return bucket, key, regions, work


def write_config(work: Path, regions: list[str]) -> None:
    """Write a config with one source: the function's own account

    Every instance is named by its ID, which is always a safe and unique
    host name, so that every instance's keys are published, whatever its
    Name tag; users' own sources name their hosts as they please.
    """
    account = boto3.client("sts").get_caller_identity()["Account"]
    region_list = ", ".join(f'"{region}"' for region in regions)
    (work / "config.toml").write_text(
        "[[source]]\n"
        f'name = "{SOURCE}"\n'
        f'aws_account_id = "{account}"\n'
        f"regions = [{region_list}]\n"
        'host_template = "{instance_id}"\n'
        "allowed_names = '.+'\n",
        encoding="utf-8",
    )


def handler(event: Any, context: Any) -> dict[str, str]:
    """Publish the host keys of the function's own account"""
    del event, context
    bucket, key, regions, work = settings()
    s3 = boto3.client("s3")
    (work / "known_hosts").mkdir(parents=True, exist_ok=True)
    write_config(work, regions)

    state = work / "known_hosts" / SOURCE
    try:
        s3.download_file(bucket, f"{key}.state", str(state))
    except botocore.exceptions.ClientError:
        # The first run: no state yet.
        state.unlink(missing_ok=True)

    refresh.run(argparse.Namespace(directory=work, sources=None))
    output = work / "keys.json"
    export.run(
        argparse.Namespace(
            directory=work, sources=None, format="json", output=str(output)
        )
    )
    s3.upload_file(str(output), bucket, key)
    s3.upload_file(str(state), bucket, f"{key}.state")
    return {"published": f"s3://{bucket}/{key}"}
