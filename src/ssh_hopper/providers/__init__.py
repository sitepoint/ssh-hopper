# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Where instances come from

A provider lists one source's instances, and reads the console output
their host keys are found in.  EC2 is the only provider so far; another
needs only a class offering base.Provider's methods, and an entry in
PROVIDERS here and in config.PROVIDERS.
"""

from collections.abc import Callable

from ssh_hopper.config import Source
from ssh_hopper.providers.base import Instance, Provider, SkipSource
from ssh_hopper.providers.ec2 import EC2Provider

PROVIDERS: dict[str, Callable[[Source], Provider]] = {"ec2": EC2Provider}

__all__ = ["Instance", "Provider", "SkipSource", "for_source"]


def for_source(source: Source) -> Provider:
    """Return the provider a source names"""
    return PROVIDERS[source.provider](source)
