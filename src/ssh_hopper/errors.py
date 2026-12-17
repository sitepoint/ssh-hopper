# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Failures ssh-hopper knows the cause of"""


class HopperError(Exception):
    """A failure to report to the user as it is, without a traceback"""
