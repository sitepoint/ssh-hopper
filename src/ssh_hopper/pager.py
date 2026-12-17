# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Showing long output a page at a time, as git and systemd do"""

import os
import shutil
import subprocess
import sys


def pager_command() -> str | None:
    """Return the pager to use, or None if there is none

    $SSH_HOPPER_PAGER, else $PAGER, else less, else more.  An empty
    $SSH_HOPPER_PAGER or $PAGER, or "cat", means no pager.
    """
    for name in ("SSH_HOPPER_PAGER", "PAGER"):
        if name in os.environ:
            command = os.environ[name].strip()
            return None if command in ("", "cat") else command
    if shutil.which("less"):
        # Quit when it fits on one screen, keep colours, don't wrap, and
        # leave the output on the screen.
        return "less -FRSX"
    if shutil.which("more"):
        return "more"
    return None


def show(text: str, use_pager: bool = True) -> None:
    """Print text, through a pager when writing to a terminal"""
    command = pager_command() if use_pager and sys.stdout.isatty() else None
    if command is None:
        sys.stdout.write(text)
        return
    sys.stdout.flush()
    # Run through the shell, as git does, so a pager with arguments
    # works as it would at the prompt.
    with subprocess.Popen(
        command, shell=True, stdin=subprocess.PIPE, text=True
    ) as process:
        assert process.stdin is not None
        try:
            process.stdin.write(text)
            process.stdin.close()
        except BrokenPipeError:
            # The user quit the pager before reading everything.
            pass
