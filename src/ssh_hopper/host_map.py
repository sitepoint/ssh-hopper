# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""The settings of each host, as they are built up"""

import configparser
from pathlib import Path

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
