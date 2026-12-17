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
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import NamedTuple

from ssh_hopper.config import SAFE_NAME, Override, Source, template_fields
from ssh_hopper.providers import Instance


class Candidate(NamedTuple):
    """A host that may be written: its name, instance and source"""

    name: str
    instance: Instance
    source: str
    # The names its source allows; None when the user chose the name.
    allowed: re.Pattern[str] | None = None
    # SSH directives an override gives this host alone.
    ssh: Mapping[str, str] = MappingProxyType({})


def select_hosts(
    candidates: list[Candidate], reserved: Mapping[str, str] | None = None
) -> tuple[list[Candidate], list[str]]:
    """Return the hosts safe to write, and a warning for each left out

    When instances share a name, none of them can be told to be the one
    the user means, and any one of them could have been named to take
    another's place, so all of them are left out.  So is an instance
    named as a host in reserved (by name, the source it belongs to): one
    written by an earlier refresh of a source not refreshed this time.
    """
    reserved = reserved or {}
    owners: dict[str, list[str]] = {}
    for candidate in candidates:
        owners.setdefault(candidate.name, []).append(
            candidate.instance.instance_id
        )
    selected = []
    warnings = []
    for candidate in candidates:
        instance_id = candidate.instance.instance_id
        if not SAFE_NAME.fullmatch(candidate.name):
            warnings.append(
                f"skipping instance {instance_id}: its name "
                f"{candidate.name!r} is not a safe host name"
            )
        elif candidate.allowed and not candidate.allowed.fullmatch(
            candidate.name
        ):
            warnings.append(
                f"skipping instance {instance_id}: source "
                f"{candidate.source}'s allowed_names does not allow the "
                f"name {candidate.name!r}"
            )
        elif len(owners[candidate.name]) > 1:
            others = ", ".join(
                owner
                for owner in owners[candidate.name]
                if owner != instance_id
            )
            warnings.append(
                f"skipping instance {instance_id}: {others} has the name "
                f"{candidate.name!r} too"
            )
        elif candidate.name in reserved:
            warnings.append(
                f"skipping instance {instance_id}: source "
                f"{reserved[candidate.name]} already has a host named "
                f"{candidate.name!r}"
            )
        else:
            selected.append(candidate)
    return selected, warnings


def find_override(
    overrides: Iterable[Override], source: Source, instance: Instance
) -> Override | None:
    """Return the override for an instance: by its ID, else by its Name"""
    overrides = list(overrides)
    for override in overrides:
        if override.instance_id == instance.instance_id:
            return override
    for override in overrides:
        if override.source == source.name and override.name == instance.name:
            return override
    return None


def name_candidates(
    source: Source,
    instances: list[Instance],
    overrides: Iterable[Override] = (),
) -> list[Candidate]:
    """Name each of a source's instances

    By an override's host, when there is one, or else by the source's
    host_template.  An instance without a Name tag, or without an
    address to connect to, gets no host unless an override names it.
    """
    candidates = []
    for instance in instances:
        if not instance.address:
            continue
        override = find_override(overrides, source, instance)
        if override is not None and override.skip:
            continue
        extra = dict(override.ssh) if override is not None else {}
        if override is not None and override.host:
            candidates.append(
                Candidate(override.host, instance, source.name, None, extra)
            )
            continue
        uses_name = "name" in template_fields(source.host_template)
        if uses_name and not instance.name:
            continue
        name = source.host_template.format(
            name=instance.name or "",
            instance_id=instance.instance_id,
            source=source.name,
        )
        candidates.append(
            Candidate(name, instance, source.name, source.allowed_names, extra)
        )
    return candidates
