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
from collections import Counter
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
    # The name to use instead, from the source's fallback_template, if
    # this one is refused.
    fallback: str | None = None


def problem(
    candidate: Candidate,
    owners: Mapping[str, int],
    reserved: Mapping[str, str],
) -> str | None:
    """Return why a candidate's name can't be used, if it can't"""
    if not SAFE_NAME.fullmatch(candidate.name):
        return f"its name {candidate.name!r} is not a safe host name"
    if candidate.allowed and not candidate.allowed.fullmatch(candidate.name):
        return (
            f"source {candidate.source}'s allowed_names does not allow "
            f"the name {candidate.name!r}"
        )
    if owners[candidate.name] > 1:
        return f"another instance has the name {candidate.name!r} too"
    if candidate.name in reserved:
        return (
            f"source {reserved[candidate.name]} already has a host named "
            f"{candidate.name!r}"
        )
    return None


def skipped(candidate: Candidate, reason: str) -> str:
    """Return the warning for a candidate left out, with the cure"""
    instance_id = candidate.instance.instance_id
    return (
        f"skipping instance {instance_id} of source {candidate.source}: "
        f"{reason}.\n"
        "  To name it, add to the config:\n"
        "    [[override]]\n"
        f'    instance_id = "{instance_id}"\n'
        '    host = "..."'
    )


def select_hosts(
    candidates: list[Candidate], reserved: Mapping[str, str] | None = None
) -> tuple[list[Candidate], list[str]]:
    """Return the hosts safe to write, and a warning for each left out

    When instances share a name, none of them can be told to be the one
    the user means, and any one of them could have been named to take
    another's place, so all of them are left out.  So is an instance
    named as a host in reserved (by name, the source it belongs to): one
    written by an earlier refresh of a source not refreshed this time.

    A candidate left out is tried again under its fallback name, if its
    source has one, and that name is checked in the same way.
    """
    reserved = reserved or {}
    selected: list[Candidate] = []
    warnings: list[str] = []
    retries: list[Candidate] = []
    owners = Counter(candidate.name for candidate in candidates)
    for candidate in candidates:
        reason = problem(candidate, owners, reserved)
        if reason is None:
            selected.append(candidate)
        elif candidate.fallback:
            retries.append(
                candidate._replace(name=candidate.fallback, fallback=None)
            )
        else:
            warnings.append(skipped(candidate, reason))

    # Fallback names must not clash with each other, nor with the names
    # already chosen.
    owners = Counter(candidate.name for candidate in retries + selected)
    for candidate in retries:
        reason = problem(candidate, owners, reserved)
        if reason is None:
            selected.append(candidate)
        else:
            warnings.append(skipped(candidate, reason))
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
        fields = {
            "name": instance.name or "",
            "instance_id": instance.instance_id,
            "source": source.name,
        }
        fallback = None
        if source.fallback_template:
            fallback = source.fallback_template.format(**fields)
        name = source.host_template.format(**fields)
        if not instance.name and "name" in template_fields(
            source.host_template
        ):
            # Without its Name tag the template makes no sense: use the
            # fallback, if there is one.
            if fallback is None:
                continue
            name, fallback = fallback, None
        candidates.append(
            Candidate(
                name,
                instance,
                source.name,
                source.allowed_names,
                extra,
                fallback,
            )
        )
    return candidates
