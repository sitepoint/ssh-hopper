# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for shell completion, asked of ssh-hopper as a shell asks it."""

import os
import subprocess
import sys
from pathlib import Path

from fakes import PROD, STAGING


def complete(line: str, tmp_path: Path, **environment: str) -> list[str]:
    """Return what ssh-hopper offers for the end of a command line

    As the scripts argcomplete generates ask it: the line and cursor in
    the environment, and the answers written to a file.  Without the
    space a shell adds after a word that is complete.
    """
    answers = tmp_path / "answers"
    subprocess.run(
        [sys.executable, "-m", "ssh_hopper"],
        env={
            **os.environ,
            **environment,
            "_ARGCOMPLETE": "1",
            "_ARGCOMPLETE_IFS": "\n",
            "_ARGCOMPLETE_STDOUT_FILENAME": str(answers),
            "COMP_LINE": line,
            "COMP_POINT": str(len(line)),
        },
        check=True,
        capture_output=True,
    )
    text = answers.read_text(encoding="utf-8")
    return [answer.rstrip(" ") for answer in text.split("\n") if text]


def test_commands_are_completed(tmp_path: Path) -> None:
    """The first word after ssh-hopper is a command"""
    assert complete("ssh-hopper li", tmp_path) == ["list"]


def test_completing_does_not_load_the_aws_libraries(tmp_path: Path) -> None:
    """A shell asks on every press of Tab, and boto3 is slow to load"""
    shadows = tmp_path / "shadows"
    for package in ("boto3", "botocore"):
        (shadows / package).mkdir(parents=True)
        (shadows / package / "__init__.py").write_text(
            f"raise ImportError('{package} was loaded')\n", encoding="utf-8"
        )

    # In front of any path already given, which may be where the
    # dependencies are, as it is in a Nix build.
    path = os.pathsep.join(
        filter(None, [str(shadows), os.environ.get("PYTHONPATH")])
    )

    answers = complete("ssh-hopper list --no", tmp_path, PYTHONPATH=path)

    assert answers == ["--no-pager"]


def test_sources_are_completed_from_the_config(tmp_path: Path) -> None:
    """-S offers the sources config.toml names"""
    directory = tmp_path / "config" / "ssh-hopper"
    directory.mkdir(parents=True)
    (directory / "config.toml").write_text(PROD + STAGING, encoding="utf-8")

    answers = complete(
        "ssh-hopper refresh -S ",
        tmp_path,
        XDG_CONFIG_HOME=str(tmp_path / "config"),
    )

    assert sorted(answers) == ["prod", "staging"]


def test_sources_come_from_the_directory_d_names(tmp_path: Path) -> None:
    """As the command itself would read them"""
    directory = tmp_path / "elsewhere"
    directory.mkdir()
    (directory / "config.toml").write_text(STAGING, encoding="utf-8")

    answers = complete(
        f"ssh-hopper list -d {directory} -S ",
        tmp_path,
        XDG_CONFIG_HOME=str(tmp_path / "empty"),
    )

    assert answers == ["staging"]


def test_a_broken_config_offers_no_sources(tmp_path: Path) -> None:
    """Completion is no place for the error; running the command says it"""
    directory = tmp_path / "config" / "ssh-hopper"
    directory.mkdir(parents=True)
    (directory / "config.toml").write_text("[[source]\n", encoding="utf-8")

    answers = complete(
        "ssh-hopper refresh -S ",
        tmp_path,
        XDG_CONFIG_HOME=str(tmp_path / "config"),
    )

    assert not answers


def test_d_offers_directories_only(tmp_path: Path) -> None:
    """It names the config directory, never a file"""
    (tmp_path / "hopper").mkdir()
    (tmp_path / "hopper.toml").write_text("", encoding="utf-8")

    answers = complete(f"ssh-hopper list -d {tmp_path}/hop", tmp_path)

    assert answers == [f"{tmp_path}/hopper/"]
