# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Which host names are safe to write into an SSH configuration

A host's name comes from its Name tag, which anyone allowed to tag the
instance can set.  Written into the SSH configuration as it stands, a
newline would start directives of its own (a ProxyCommand runs a
command on the user's machine), and a pattern such as `*` would apply
the entry to every host the user connects to.
"""

import re
from collections.abc import Iterable

from ssh_hopper.host_map import HostMap, HostSettings

# What a host name may hold: no whitespace, no SSH pattern characters
# (* ? ! ,), and no leading - that ssh could read as an option.
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def select_hosts(
    candidates: Iterable[tuple[str, HostSettings]],
) -> tuple[HostMap, list[str]]:
    """Return the hosts safe to write, and a warning for each left out

    When instances share a name, none of them can be told to be the one
    the user means, and any one of them could have been named to take
    another's place, so all of them are left out.
    """
    hosts: HostMap = {}
    warnings = []
    candidates = list(candidates)
    owners: dict[str, list[str]] = {}
    for name, settings in candidates:
        owners.setdefault(name, []).append(str(settings["_instance_id"]))
    for name, settings in candidates:
        if len(owners[name]) > 1:
            others = ", ".join(
                owner
                for owner in owners[name]
                if owner != settings["_instance_id"]
            )
            warnings.append(
                f"skipping instance {settings['_instance_id']}: "
                f"{others} has the name {name!r} too"
            )
            continue
        if not SAFE_NAME.fullmatch(name):
            warnings.append(
                f"skipping instance {settings['_instance_id']}: its name "
                f"{name!r} is not a safe host name"
            )
            continue
        hosts[name] = settings
    return hosts, warnings
