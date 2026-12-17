# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Building SSH client configuration, and writing it out"""

from collections.abc import Mapping
from os import PathLike

from ssh_hopper.host_map import HostMap


def generate_host_ssh_configs(
    config: Mapping[str, str], host_ip_map: HostMap
) -> HostMap:
    """Generate host-specific SSH configurations"""
    results: HostMap = {}
    for host_name_tag, host_settings in host_ip_map.items():
        host_settings.update(config)
        results.update({host_name_tag: host_settings})
    return results


def write_ssh_config(
    host_ssh_configs: HostMap, outfile: str | PathLike[str]
) -> None:
    """Write hosts configuration in SSH config file format"""
    with open(outfile, "w", encoding="utf-8") as file_handler:
        for host, settings in host_ssh_configs.items():
            if "_comment" in settings:
                file_handler.write(f"# {settings['_comment']}\n")
            file_handler.write(f"Host {host}\n")
            for key, value in [
                (x, y) for x, y in settings.items() if not x.startswith("_")
            ]:
                file_handler.write(f"  {key} {value}\n")
            file_handler.write("\n")
