# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Host-specific SSH directives, matched by host name"""

import re
from configparser import SectionProxy
from os import PathLike

from ssh_hopper.host_map import CaseSensitiveConfigParser, HostMap


class AddendumConfig:
    """Import and utilise host-specific addendum from a config"""

    def __init__(self, path: str | PathLike[str]) -> None:
        """Initialise variables"""
        config = CaseSensitiveConfigParser()
        pattern_addendum_map: dict[re.Pattern[str], SectionProxy] = {}
        config.read(path)
        config.check_values()
        for section in config.sections():
            pattern_addendum_map.update({re.compile(section): config[section]})
        self.pattern_addendum_map = pattern_addendum_map

    def get_addendum(self, host: str) -> dict[str, str]:
        """Get addendum config for host"""
        results: dict[str, str] = {}
        for section, settings in self.pattern_addendum_map.items():
            match_result = section.fullmatch(host)
            if match_result:
                results.update(settings)
        return results

    def add_addendum_to_host_map(self, host_ssh_configs: HostMap) -> None:
        """Add addendum to a config"""
        for host, values in host_ssh_configs.items():
            if results := self.get_addendum(host):
                values.update(results)
