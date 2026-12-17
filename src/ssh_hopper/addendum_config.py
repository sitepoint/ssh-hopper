# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

import configparser
import re


class AddendumConfig:
    """Import and utilise host-specific addendum from a config"""

    def __init__(self, path):
        """Initialise variables"""
        config = configparser.ConfigParser(interpolation=None)
        # Override the optionxform function to avoid automatic downcase
        # conversion.
        pattern_addendum_map = {}
        config.optionxform = lambda option: option
        config.read(path)
        for section in config.sections():
            pattern_addendum_map.update({re.compile(section): config[section]})
        self.pattern_addendum_map = pattern_addendum_map

    def get_addendum(self, host):
        """Get addendum config for host"""
        results = {}
        for section, settings in self.pattern_addendum_map.items():
            match_result = section.fullmatch(host)
            if match_result:
                results.update(settings)
        return results

    def add_addendum_to_host_map(self, host_ssh_configs):
        """Add addendum to a config"""
        for host, values in host_ssh_configs.items():
            if results := self.get_addendum(host):
                values.update(results)
