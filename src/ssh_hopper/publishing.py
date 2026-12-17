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
import subprocess
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ssh_hopper.config import PublishedKeys
from ssh_hopper.errors import HopperError

# The version of the published format, which readers check.
FORMAT_VERSION = 1

# What an SSH signature is made for, so that a signature made for
# anything else can't be passed off as one over published keys.
NAMESPACE = "ssh-hopper-host-keys"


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


def run_tool(command: list[str], data: bytes | None = None) -> bytes:
    """Run a signature tool, and return what it printed"""
    try:
        result = subprocess.run(
            command, input=data, capture_output=True, check=False
        )
    except FileNotFoundError as error:
        raise HopperError(
            f"checking the signature needs {command[0]}, which is not "
            "installed"
        ) from error
    if result.returncode != 0:
        raise HopperError(
            "its signature is not valid, or not an allowed signer's"
        )
    return result.stdout


def verify_ssh(data: bytes, signature: Path, signers: Path) -> None:
    """Check an SSH signature, by any of the allowed signers"""
    principals = (
        run_tool(
            [
                "ssh-keygen",
                "-Y",
                "find-principals",
                "-s",
                str(signature),
                "-f",
                str(signers),
            ]
        )
        .decode("utf-8")
        .split()
    )
    for principal in principals:
        run_tool(
            [
                "ssh-keygen",
                "-Y",
                "verify",
                "-f",
                str(signers),
                "-I",
                principal,
                "-n",
                NAMESPACE,
                "-s",
                str(signature),
            ],
            data,
        )
        return
    raise HopperError("its signature is not an allowed signer's")


def verify_openpgp(data: bytes, signature: Path, signers: Path) -> None:
    """Check an OpenPGP signature against the signers' keyring only

    gpgv is given its own empty home, so no key the user happens to
    trust elsewhere can vouch for the file.
    """
    with tempfile.TemporaryDirectory() as home:
        document = Path(home) / "document"
        document.write_bytes(data)
        run_tool(
            [
                "gpgv",
                "--homedir",
                home,
                "--keyring",
                str(signers.resolve()),
                str(signature),
                str(document),
            ]
        )


def verify(settings: PublishedKeys, data: bytes) -> None:
    """Check a published file's signature, if it should have one"""
    if settings.signature is None or settings.signers is None:
        return
    suffix = ".sig" if settings.signature == "ssh" else ".asc"
    signature_data = read_url(settings.url + suffix)
    with tempfile.TemporaryDirectory() as directory:
        signature = Path(directory) / f"signature{suffix}"
        signature.write_bytes(signature_data)
        if settings.signature == "ssh":
            verify_ssh(data, signature, settings.signers)
        else:
            verify_openpgp(data, signature, settings.signers)


def fetch(settings: PublishedKeys) -> Published:
    """Fetch, check and return a published file"""
    data = read_url(settings.url)
    verify(settings, data)
    return parse(data, settings.url)
