# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Host keys that EC2 instances report on their console at first boot"""

import os
from collections.abc import Mapping
from os import PathLike
from pathlib import Path

BEGIN = "-----BEGIN SSH HOST KEY KEYS-----"
END = "-----END SSH HOST KEY KEYS-----"

HEADER = (
    "# Written by ssh-hopper from EC2 console output, and rewritten on\n"
    "# each run.  Hosts are named by instance ID, which ssh-hopper sets\n"
    "# as HostKeyAlias.\n"
)

# DSA keys are absent: OpenSSH no longer accepts them.
KEY_TYPES = {
    "ssh-ed25519",
    "ecdsa-sha2-nistp256",
    "ecdsa-sha2-nistp384",
    "ecdsa-sha2-nistp521",
    "ssh-rsa",
}


def parse_console_host_keys(output: str | None) -> list[str]:
    """Return the host keys cloud-init printed to an instance's console

    Each key is returned as "<type> <base64>", without its comment. If the
    console holds more than one key block and they disagree, none of them
    can be told apart from a forgery, so no keys are returned.
    """
    blocks: list[list[str]] = []
    keys: list[str] | None = None
    for line in (output or "").splitlines():
        if line == BEGIN:
            keys = []
        elif line == END and keys is not None:
            blocks.append(keys)
            keys = None
        elif keys is not None:
            fields = line.split()
            if len(fields) >= 2 and fields[0] in KEY_TYPES:
                keys.append(f"{fields[0]} {fields[1]}")
    if len({tuple(sorted(block)) for block in blocks}) != 1:
        return []
    return blocks[0]


def read_known_hosts(path: str | PathLike[str]) -> dict[str, list[str]]:
    """Return {instance ID: [keys]} from a file write_known_hosts wrote

    A missing file is the same as an empty one.
    """
    host_keys: dict[str, list[str]] = {}
    try:
        with open(path, encoding="utf-8") as file_handler:
            for line in file_handler:
                fields = line.split()
                if len(fields) == 3 and not fields[0].startswith("#"):
                    host_keys.setdefault(fields[0], []).append(
                        f"{fields[1]} {fields[2]}"
                    )
    except FileNotFoundError:
        pass
    return host_keys


def write_known_hosts(
    path: str | PathLike[str], host_keys: Mapping[str, list[str]]
) -> None:
    """Write {instance ID: [keys]} as a known_hosts file

    The file is replaced in one step, because keys an instance no longer
    shows on its console could not be read again if a partly written
    file lost them.
    """
    path = Path(path)
    temporary = path.with_name(f".{path.name}.tmp")
    with open(temporary, "w", encoding="utf-8") as file_handler:
        file_handler.write(HEADER)
        for instance_id, keys in sorted(host_keys.items()):
            for key in keys:
                file_handler.write(f"{instance_id} {key}\n")
    os.replace(temporary, path)
