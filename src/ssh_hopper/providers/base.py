# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""What every provider offers"""

import datetime
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Instance:
    """One instance, as ssh-hopper uses it"""

    # Unique, and never reused for another instance: keys are filed
    # under it.
    instance_id: str
    # The Name tag, which anyone allowed to tag the instance can set.
    name: str | None
    # What SSH connects to: a private DNS name or address.
    address: str
    state: str
    # When it last started, in UTC, if the provider knows.
    launched: datetime.datetime | None = None
    # Everything `list` prints, by column.
    details: dict[str, str] = field(default_factory=dict)


class SkipSource(Exception):
    """The source can't be refreshed this time, which is not an error

    Its hosts and keys from its last refresh are kept.
    """


class Provider(Protocol):
    """Lists a source's instances and reads their console output"""

    def instances(self) -> list[Instance]:
        """Return the source's instances in the states it asks for"""

    def read_object(self, url: str) -> bytes:
        """Return a file from the provider's own storage, by URL"""

    def console_output(self, instance: Instance) -> str:
        """Return an instance's console output, or "" if it has none"""
