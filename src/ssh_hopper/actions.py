# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Building SSH client configuration, and writing it out"""

from os import PathLike

from ssh_hopper.files import write_private
from ssh_hopper.host_map import HostMap


def write_ssh_config(
    host_ssh_configs: HostMap, outfile: str | PathLike[str]
) -> None:
    """Write hosts configuration in SSH config file format"""
    lines = []
    for host, settings in host_ssh_configs.items():
        if "_comment" in settings:
            lines.append(f"# {settings['_comment']}")
        lines.append(f"Host {host}")
        lines.extend(
            f"  {key} {value}"
            for key, value in settings.items()
            if not key.startswith("_")
        )
        lines.append("")
    write_private(outfile, "".join(f"{line}\n" for line in lines))
