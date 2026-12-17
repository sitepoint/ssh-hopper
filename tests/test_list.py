# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for ssh-hopper list."""

import sys
from pathlib import Path

import pytest
from conftest import Hop
from fakes import DB0, PROD, STAGING, WEB0, make_instance


def rows(output: str) -> list[list[str]]:
    """Return the table's rows, each split into its columns"""
    _header, _rule, *lines = output.splitlines()
    return [line.split() for line in lines]


def test_list_shows_every_source_s_instances(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """With the source each was found in"""
    hop.aws.account("prod").add(WEB0)
    hop.aws.account("staging").add(DB0)
    hop.write(PROD + STAGING)

    assert hop.cli("list", "-d", str(hop.directory), "--no-pager") == 0

    assert [row[:3] for row in rows(capsys.readouterr().out)] == [
        ["prod", "web0.example.internal", "i-0aaaaaaaaaaaaaaa1"],
        ["staging", "db0.example.internal", "i-0bbbbbbbbbbbbbbb2"],
    ]


GONE = make_instance("i-0ccccccccccccccc3", "gone", state="terminated")


def test_terminated_instances_are_left_out_unless_asked_for(
    prod: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every other state is listed, stopped and pending included"""
    prod.aws.account("prod").add(WEB0, GONE)
    listing = ["list", "-d", str(prod.directory), "--no-pager"]

    prod.cli(*listing)
    without = rows(capsys.readouterr().out)
    prod.cli(*listing, "--all-states")
    with_all = rows(capsys.readouterr().out)

    assert [row[1] for row in without] == ["web0.example.internal"]
    assert [row[1] for row in with_all] == ["gone", "web0.example.internal"]


def test_a_source_for_another_account_is_noted_and_skipped(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """As refresh does"""
    hop.aws.account(None, account_id="111111111111").add(WEB0)
    hop.write('[[source]]\nname = "prod"\naws_account_id = "222222222222"\n')

    assert hop.cli("list", "-d", str(hop.directory), "--no-pager") == 0

    output = capsys.readouterr()
    assert not rows(output.out)
    assert "skipping source prod" in output.err


@pytest.fixture(name="terminal")
def fixture_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make standard output look like a terminal"""
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)


@pytest.mark.usefixtures("terminal")
def test_on_a_terminal_the_table_goes_through_a_pager(
    prod: Hop, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """$SSH_HOPPER_PAGER first, run by the shell as git runs its pager"""
    paged = tmp_path / "paged"
    monkeypatch.setenv("SSH_HOPPER_PAGER", f"cat > '{paged}'")
    monkeypatch.setenv("PAGER", "false")
    prod.aws.account("prod").add(WEB0)

    assert prod.cli("list", "-d", str(prod.directory)) == 0

    assert "web0.example.internal" in paged.read_text(encoding="utf-8")


@pytest.mark.usefixtures("terminal")
def test_no_pager_prints_straight_to_the_terminal(
    prod: Hop,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """For when the user would rather scroll"""
    paged = tmp_path / "paged"
    monkeypatch.setenv("SSH_HOPPER_PAGER", f"cat > '{paged}'")
    prod.aws.account("prod").add(WEB0)

    assert prod.cli("list", "-d", str(prod.directory), "--no-pager") == 0

    assert not paged.exists()
    assert "web0.example.internal" in capsys.readouterr().out


def test_no_pager_is_used_when_output_is_not_a_terminal(
    prod: Hop, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Piped into another command, the table is printed as it is"""
    paged = tmp_path / "paged"
    monkeypatch.setenv("SSH_HOPPER_PAGER", f"cat > '{paged}'")
    prod.aws.account("prod").add(WEB0)

    assert prod.cli("list", "-d", str(prod.directory)) == 0

    assert not paged.exists()


@pytest.mark.usefixtures("terminal")
def test_less_quits_at_once_when_the_table_fits_the_screen(
    prod: Hop, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """$PAGER=less is told -FRSX through $LESS, as git tells it -FRX"""
    seen = tmp_path / "less"
    monkeypatch.setenv(
        "PAGER", f"printf %s \"$LESS\" > '{seen}'; cat >/dev/null"
    )
    monkeypatch.delenv("SSH_HOPPER_PAGER", raising=False)
    monkeypatch.delenv("LESS", raising=False)
    prod.aws.account("prod").add(WEB0)

    assert prod.cli("list", "-d", str(prod.directory)) == 0

    assert seen.read_text(encoding="utf-8") == "FRSX"


@pytest.mark.usefixtures("terminal")
def test_the_user_s_own_less_options_are_kept(
    prod: Hop, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whoever sets $LESS has chosen how less should behave"""
    seen = tmp_path / "less"
    monkeypatch.setenv(
        "PAGER", f"printf %s \"$LESS\" > '{seen}'; cat >/dev/null"
    )
    monkeypatch.delenv("SSH_HOPPER_PAGER", raising=False)
    monkeypatch.setenv("LESS", "-i")
    prod.aws.account("prod").add(WEB0)

    assert prod.cli("list", "-d", str(prod.directory)) == 0

    assert seen.read_text(encoding="utf-8") == "-i"
