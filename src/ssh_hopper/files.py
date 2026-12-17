# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Writing ssh-hopper's files"""

import os
import tempfile
from os import PathLike
from pathlib import Path


def write_private(path: str | PathLike[str], text: str) -> None:
    """Replace the file at path with text, readable by its owner only

    The text is written to a new file beside it, then moved into place in
    one step, so a run that fails or is interrupted leaves the previous
    file whole: a half-written SSH configuration could break every SSH
    connection, and keys no longer on an instance's console could not be
    read again.  mkstemp creates the file with mode 0600.
    """
    path = Path(path)
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file_handler:
            file_handler.write(text)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
