# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Reading config.toml, and the files in config.d/

Every file has the same form, and they are read in order: config.toml,
then config.d/*.toml by name.  Their [ssh] tables are merged, later
files winning, and their [[source]] and [[match]] entries joined.

A key ssh-hopper does not know is an error rather than ignored, so a
misspelt setting is noticed.
"""

import os
import re
import string
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ssh_hopper.errors import HopperError

# What a host name may hold: no whitespace, no SSH pattern characters
# (* ? ! ,), and no leading - that ssh could read as an option.
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

# Source names become file names, so they are kept plain.
SOURCE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")

DEFAULT_STATES = ("running", "stopped")

# By default a host name may not hold a dot, so that no Name tag can pose
# as a real domain: an instance named github.com would otherwise take
# over the user's git connections.
DEFAULT_ALLOWED_NAMES = re.compile(r"[^.]+")

PROVIDERS = ("ec2",)

# How each source's host keys are found: from the console, falling back
# to asking the user; from the console, refusing hosts whose keys are
# not known; or not from the console at all.
HOST_KEY_POLICIES = ("console", "console-strict", "off")

# What a host_template may use.
TEMPLATE_FIELDS = ("name", "instance_id", "source")


@dataclass(frozen=True)
class PublishedKeys:
    """Where a source's published host keys are, and how to check them"""

    url: str
    # "ssh" or "openpgp", or None for an unsigned file.
    signature: str | None = None
    # The keys allowed to sign it: an allowed_signers file for SSH, an
    # OpenPGP keyring (as gpg --export writes one) for OpenPGP.
    signers: Path | None = None
    # How old, in days, a file may be before it is refused.
    max_age_days: int | None = None


@dataclass(frozen=True)
class Source:
    """Where to find instances, and how to write their hosts"""

    name: str
    provider: str = "ec2"
    aws_profile: str | None = None
    aws_account_id: str | None = None
    regions: tuple[str, ...] = ()
    filters: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    states: tuple[str, ...] = DEFAULT_STATES
    allowed_names: re.Pattern[str] = DEFAULT_ALLOWED_NAMES
    host_template: str = "{name}"
    fallback_template: str | None = None
    host_keys: str = "console"
    # Where to find published keys for its instances, if anywhere.
    published: PublishedKeys | None = None
    ssh: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Match:
    """SSH directives for every host whose name matches a pattern"""

    pattern: re.Pattern[str]
    ssh: Mapping[str, str]


@dataclass(frozen=True)
class Override:
    """The user's own choice for one instance, or one Name in a source"""

    instance_id: str | None = None
    source: str | None = None
    name: str | None = None
    host: str | None = None
    skip: bool = False
    ssh: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
    """Everything read from the config files"""

    directory: Path
    ssh: Mapping[str, str] = field(default_factory=dict)
    sources: tuple[Source, ...] = ()
    matches: tuple[Match, ...] = ()
    overrides: tuple[Override, ...] = ()

    @property
    def hosts_directory(self) -> Path:
        """Where each source's SSH configuration is written"""
        return self.directory / "hosts"

    @property
    def known_hosts_directory(self) -> Path:
        """Where each source's host keys are written"""
        return self.directory / "known_hosts"


def default_directory() -> Path:
    """Return ~/.config/ssh-hopper, or its place under $XDG_CONFIG_HOME"""
    base = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(base).expanduser() / "ssh-hopper"


def template_fields(template: str) -> set[str]:
    """Return the fields a template uses, such as {"name"}"""
    return {
        field_name
        for _, field_name, _, _ in string.Formatter().parse(template)
        if field_name is not None
    }


class Reader:
    """Checks the values of one table, naming where a problem is"""

    def __init__(self, table: Mapping[str, Any], where: str) -> None:
        self.table = table
        self.where = where

    def error(self, message: str) -> HopperError:
        """Return an error about this table"""
        return HopperError(f"{self.where}: {message}")

    def only(self, *keys: str) -> None:
        """Refuse any key not among keys"""
        unknown = sorted(set(self.table) - set(keys))
        if unknown:
            raise self.error(f"unknown setting {unknown[0]!r}")

    def string(self, key: str, default: str | None = None) -> str | None:
        """Return a string setting"""
        value = self.table.get(key, default)
        if value is not None and not isinstance(value, str):
            raise self.error(f"{key} must be a string")
        return value

    def required(self, key: str) -> str:
        """Return a string setting that must be given"""
        value = self.string(key)
        if value is None:
            raise self.error(f"{key} is required")
        return value

    def strings(self, key: str) -> tuple[str, ...] | None:
        """Return a list of strings, or None when not given"""
        if key not in self.table:
            return None
        return self.as_strings(self.table[key], key)

    def as_strings(self, value: Any, key: str) -> tuple[str, ...]:
        """Return value as strings: a list of them, or just one"""
        if isinstance(value, str):
            return (value,)
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            return tuple(value)
        raise self.error(f"{key} must be a string or a list of strings")

    def pattern(self, key: str, default: re.Pattern[str]) -> re.Pattern[str]:
        """Return a regular expression setting"""
        value = self.string(key)
        if value is None:
            return default
        try:
            return re.compile(value)
        except re.error as error:
            raise self.error(f"{key} {value!r}: {error}") from error

    def template(self, key: str, default: str) -> str:
        """Return a template for a host name, its fields checked"""
        value = self.string(key, default) or default
        try:
            fields = template_fields(value)
        except ValueError as error:
            raise self.error(f"{key} {value!r}: {error}") from error
        unknown = sorted(fields - set(TEMPLATE_FIELDS))
        if unknown:
            raise self.error(
                f"{key} {value!r}: unknown field {{{unknown[0]}}}; it may "
                f"use " + ", ".join(f"{{{f}}}" for f in TEMPLATE_FIELDS)
            )
        return value

    def ssh(self) -> dict[str, str]:
        """Return the [ssh] table: SSH directives and their values"""
        table = self.table.get("ssh", {})
        if not isinstance(table, dict):
            raise self.error("ssh must be a table")
        directives = {}
        for key, value in table.items():
            if isinstance(value, bool):
                value = "yes" if value else "no"
            elif isinstance(value, int):
                value = str(value)
            if not isinstance(value, str):
                raise self.error(f"ssh.{key} must be a string")
            if not re.fullmatch(r"[A-Za-z]+", key):
                raise self.error(f"ssh.{key} is not an SSH directive")
            if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
                # Written out, a line break would start a directive of
                # its own.
                raise self.error(
                    f"ssh.{key} holds a line break or other control "
                    "character"
                )
            directives[key] = value
        return directives


def read_published(reader: Reader) -> PublishedKeys | None:
    """Return a source's published keys settings, if it has any"""
    url = reader.string("host_keys_url")
    if url is None:
        return None
    scheme = url.split("://", 1)[0] if "://" in url else "file"
    if scheme not in ("file", "https", "http", "s3"):
        raise reader.error(
            "host_keys_url must be a file, or a file://, https://, http:// "
            "or s3:// URL"
        )
    signature = reader.string("host_keys_signature")
    if signature not in (None, "ssh", "openpgp"):
        raise reader.error("host_keys_signature must be 'ssh' or 'openpgp'")
    signers = reader.string("host_keys_signers")
    if (signature is None) != (signers is None):
        raise reader.error(
            "host_keys_signature and host_keys_signers go together"
        )
    if scheme == "http" and signature is None:
        # Anyone on the network path could change what it serves.
        raise reader.error(
            "an http:// URL needs host_keys_signature and host_keys_signers;"
            " or use https://"
        )
    max_age = reader.table.get("host_keys_max_age_days")
    if max_age is not None and (
        not isinstance(max_age, int)
        or isinstance(max_age, bool)
        or max_age < 1
    ):
        raise reader.error("host_keys_max_age_days must be a whole number")
    return PublishedKeys(
        url=url,
        signature=signature,
        signers=Path(signers).expanduser() if signers else None,
        max_age_days=max_age,
    )


def read_source(table: Any, where: str) -> Source:
    """Return a [[source]] entry"""
    if not isinstance(table, dict):
        raise HopperError(f"{where}: source must be a table")
    reader = Reader(table, where)
    reader.only(
        "name",
        "provider",
        "aws_profile",
        "aws_account_id",
        "regions",
        "filters",
        "states",
        "allowed_names",
        "host_template",
        "fallback_template",
        "host_keys",
        "host_keys_url",
        "host_keys_signature",
        "host_keys_signers",
        "host_keys_max_age_days",
        "ssh",
    )
    name = reader.required("name")
    reader.where = f"{where} ({name})"
    if not SOURCE_NAME.fullmatch(name):
        raise reader.error(
            "name must be letters, digits, hyphens and underscores"
        )
    provider = reader.string("provider", "ec2") or "ec2"
    if provider not in PROVIDERS:
        raise reader.error(f"unknown provider {provider!r}")
    filters = table.get("filters", {})
    if not isinstance(filters, dict):
        raise reader.error("filters must be a table")
    host_keys = reader.string("host_keys", "console") or "console"
    if host_keys not in HOST_KEY_POLICIES:
        raise reader.error(
            "host_keys must be " + ", ".join(map(repr, HOST_KEY_POLICIES))
        )
    source = Source(
        name=name,
        provider=provider,
        aws_profile=reader.string("aws_profile"),
        aws_account_id=reader.string("aws_account_id"),
        regions=reader.strings("regions") or (),
        filters={
            key: reader.as_strings(value, f"filters.{key}")
            for key, value in filters.items()
        },
        states=reader.strings("states") or DEFAULT_STATES,
        allowed_names=reader.pattern("allowed_names", DEFAULT_ALLOWED_NAMES),
        host_template=reader.template("host_template", "{name}"),
        fallback_template=(
            reader.template("fallback_template", "")
            if "fallback_template" in table
            else None
        ),
        host_keys=host_keys,
        published=read_published(reader),
        ssh=reader.ssh(),
    )
    if source.aws_profile is None and source.aws_account_id is None:
        # The default credentials could be for any account, so without a
        # profile the source must say which account it expects.
        raise reader.error(
            "without aws_profile, aws_account_id is required, so that "
            "credentials for another account are never mistaken for "
            "this one's"
        )
    return source


def read_match(table: Any, where: str) -> Match:
    """Return a [[match]] entry"""
    if not isinstance(table, dict):
        raise HopperError(f"{where}: match must be a table")
    reader = Reader(table, where)
    reader.only("pattern", "ssh")
    reader.required("pattern")
    return Match(reader.pattern("pattern", re.compile("")), reader.ssh())


def read_override(table: Any, where: str) -> Override:
    """Return an [[override]] entry"""
    if not isinstance(table, dict):
        raise HopperError(f"{where}: override must be a table")
    reader = Reader(table, where)
    reader.only("instance_id", "source", "name", "host", "skip", "ssh")
    skip = table.get("skip", False)
    if not isinstance(skip, bool):
        raise reader.error("skip must be true or false")
    override = Override(
        instance_id=reader.string("instance_id"),
        source=reader.string("source"),
        name=reader.string("name"),
        host=reader.string("host"),
        skip=skip,
        ssh=reader.ssh(),
    )
    by_name = override.source is not None and override.name is not None
    if (override.instance_id is None) == (not by_name):
        raise reader.error("give either instance_id, or both source and name")
    if override.instance_id is not None and (
        override.source is not None or override.name is not None
    ):
        raise reader.error("give either instance_id, or both source and name")
    if not (override.host or override.skip or override.ssh):
        raise reader.error("give host, skip or ssh")
    if override.host is not None and not SAFE_NAME.fullmatch(override.host):
        raise reader.error(
            f"host {override.host!r} must be letters, digits, dots, "
            "hyphens and underscores"
        )
    return override


def read_file(path: Path) -> dict[str, Any]:
    """Return one TOML file's contents"""
    try:
        with open(path, "rb") as file_handler:
            return tomllib.load(file_handler)
    except tomllib.TOMLDecodeError as error:
        raise HopperError(f"{path}: {error}") from error
    except OSError as error:
        raise HopperError(f"cannot read {path}: {error.strerror}") from error


def entries(value: Any, path: Path, key: str) -> list[Any]:
    """Return an array of tables, such as [[source]]"""
    if value is None:
        return []
    if not isinstance(value, list):
        raise HopperError(f"{path}: {key} must be written [[{key}]]")
    return value


def load(directory: Path) -> Config:
    """Read the config files in directory"""
    main = directory / "config.toml"
    if not main.exists():
        raise HopperError(f"cannot find {main}")
    paths = [main, *sorted((directory / "config.d").glob("*.toml"))]
    ssh: dict[str, str] = {}
    sources: list[Source] = []
    matches: list[Match] = []
    overrides: list[Override] = []
    for path in paths:
        document = read_file(path)
        reader = Reader(document, str(path))
        reader.only("ssh", "source", "match", "override")
        ssh.update(reader.ssh())
        for number, table in enumerate(
            entries(document.get("source"), path, "source"), 1
        ):
            sources.append(read_source(table, f"{path}: source {number}"))
        for number, table in enumerate(
            entries(document.get("match"), path, "match"), 1
        ):
            matches.append(read_match(table, f"{path}: match {number}"))
        for number, table in enumerate(
            entries(document.get("override"), path, "override"), 1
        ):
            overrides.append(
                read_override(table, f"{path}: override {number}")
            )
    names = [source.name for source in sources]
    for name in names:
        if names.count(name) > 1:
            raise HopperError(f"more than one source is named {name!r}")
    for override in overrides:
        if override.source is not None and override.source not in names:
            raise HopperError(
                f"an override names source {override.source!r}, which is "
                "not configured"
            )
    return Config(
        directory=directory,
        ssh=ssh,
        sources=tuple(sources),
        matches=tuple(matches),
        overrides=tuple(overrides),
    )
