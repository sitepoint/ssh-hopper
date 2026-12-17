# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""The settings of each host, as they are built up"""

import configparser
from pathlib import Path

from ssh_hopper.errors import HopperError

# A host's SSH directives, by directive name.  Keys starting with an
# underscore are ssh-hopper's own, and are not written out as directives.
HostSettings = dict[str, str | Path]

# Each host's settings, by the name SSH knows it by.
HostMap = dict[str, HostSettings]


class CaseSensitiveConfigParser(configparser.ConfigParser):
    """An INI parser that keeps option names as written

    ConfigParser lowercases them by default, and SSH directives are
    written out in the case the user gave.
    """

    def __init__(self) -> None:
        super().__init__(interpolation=None)

    def optionxform(self, optionstr: str) -> str:
        return optionstr

    def check_values(self) -> None:
        """Refuse any name or value holding a control character

        A line break in a value, which INI allows by indenting the next
        line, would otherwise start a new SSH directive when written out.
        """
        for section in [self.default_section, *self.sections()]:
            for key, value in self[section].items():
                if any(
                    ord(char) < 0x20 or ord(char) == 0x7F
                    for char in key + value
                ):
                    raise HopperError(
                        f"the value of {key} in [{section}] holds a line "
                        "break or other control character"
                    )
