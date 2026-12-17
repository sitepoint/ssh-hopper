# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Published host keys: their format, and fetching and checking them

A published file maps instance IDs to host keys, as export-keys writes
it.  Whoever can change it can tell users' SSH to trust any key for
those instances, so it is fetched only from where tampering is hard (a
local file, HTTPS, or S3 under the user's own credentials), or checked
against a signature.
"""

import json
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ssh_hopper.config import PublishedKeys
from ssh_hopper.errors import HopperError

# The version of the published format, which readers check.
FORMAT_VERSION = 1


@dataclass(frozen=True)
class Published:
    """A published file's keys, and when it was made"""

    generated: str
    hosts: dict[str, list[str]]


def read_url(url: str) -> bytes:
    """Return the contents of a published file"""
    path = Path(url.removeprefix("file://")).expanduser()
    try:
        return path.read_bytes()
    except OSError as error:
        raise HopperError(f"cannot read {url}: {error.strerror}") from error


def parse(data: bytes, url: str) -> Published:
    """Return a published file's contents, from JSON or TOML"""
    try:
        text = data.decode("utf-8")
        document: Any = (
            tomllib.loads(text) if url.endswith(".toml") else json.loads(text)
        )
    except (UnicodeDecodeError, ValueError) as error:
        raise HopperError(
            f"{url}: not a published keys file: {error}"
        ) from error
    if not isinstance(document, dict) or document.get("version") != 1:
        raise HopperError(f"{url}: not a version 1 published keys file")
    generated = document.get("generated")
    hosts = document.get("hosts")
    if not isinstance(generated, str) or not isinstance(hosts, dict):
        raise HopperError(f"{url}: needs generated and hosts")
    for instance_id, keys in hosts.items():
        if not isinstance(keys, list) or not all(
            isinstance(key, str) and len(key.split()) == 2 for key in keys
        ):
            raise HopperError(
                f"{url}: the keys of {instance_id} must be a list of "
                '"<type> <base64>" strings'
            )
    return Published(generated, hosts)


def fetch(settings: PublishedKeys) -> Published:
    """Fetch, check and return a published file"""
    return parse(read_url(settings.url), settings.url)
