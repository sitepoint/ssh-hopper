# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""The time, in one place, so the tests can set it"""

import datetime


def now() -> datetime.datetime:
    """Return the time now, in UTC"""
    return datetime.datetime.now(datetime.timezone.utc)
