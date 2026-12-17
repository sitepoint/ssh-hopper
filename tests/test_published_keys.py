# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for host keys published by someone with console access."""

import datetime
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import Hop
from fakes import DB0, ECDSA, ED25519, PROD, WEB0, console_with_keys

from ssh_hopper import clock


@pytest.fixture(name="publisher")
def fixture_publisher(prod: Hop) -> Hop:
    """A refresh that has found WEB0's keys on its console"""
    account = prod.aws.account("prod")
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    prod.run(WEB0, DB0)
    return prod


def test_export_keys_writes_every_known_key_as_json(
    publisher: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """By instance ID, with when the file was made"""
    assert publisher.cli("export-keys", "-d", str(publisher.directory)) == 0

    published = json.loads(capsys.readouterr().out)
    assert published["version"] == 1
    assert published["hosts"] == {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    assert published["generated"].endswith("Z")


def test_export_keys_can_write_toml_to_a_file(publisher: Hop) -> None:
    """For publishers who prefer TOML"""
    output = publisher.directory / "keys.toml"

    assert (
        publisher.cli(
            "export-keys",
            "-d",
            str(publisher.directory),
            "--format",
            "toml",
            "-o",
            str(output),
        )
        == 0
    )

    published = tomllib.loads(output.read_text(encoding="utf-8"))
    assert published["hosts"] == {"i-0aaaaaaaaaaaaaaa1": [ED25519]}


def publish(
    path: Path, hosts: dict[str, list[str]], generated: str = ""
) -> Path:
    """Write a published keys file, as export-keys does"""
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "generated": generated or "2026-12-17T02:00:00Z",
                "hosts": hosts,
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture(name="user")
def fixture_user(hop: Hop) -> Hop:
    """A user whose credentials can't read consoles"""
    account = hop.aws.account("prod")
    account.deny_console = True
    account.add(WEB0, DB0)
    return hop


def test_published_keys_are_trusted_for_known_instances(
    user: Hop, tmp_path: Path
) -> None:
    """Keys for instances the user's own credentials can't see are not"""
    published = publish(
        tmp_path / "keys.json",
        {
            "i-0aaaaaaaaaaaaaaa1": [ED25519],
            "i-0fffffffffffffff9": [ECDSA],
        },
    )
    user.write(PROD + f"host_keys_url = '{published}'\n")

    assert user.refresh() == 0

    assert user.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert any(
        line.startswith("GlobalKnownHostsFile")
        for line in user.host_block("prod", "web0.example.internal")
    )
    # Only the instance without published keys has its console asked.
    assert user.aws.profiles["prod"].calls("GetConsoleOutput") == [
        {"InstanceId": "i-0bbbbbbbbbbbbbbb2"}
    ]


def test_keys_that_disagree_with_the_console_s_are_not_trusted(
    prod: Hop, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One of the two is wrong, and nothing says which"""
    account = prod.aws.account("prod")
    account.consoles[WEB0["InstanceId"]] = console_with_keys(ED25519)
    prod.run(WEB0)
    published = publish(
        tmp_path / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ECDSA]}
    )
    prod.write(PROD + f"host_keys_url = '{published}'\n")

    assert prod.run(WEB0) == 0

    assert not prod.known_host_lines("prod")
    assert "disagree" in capsys.readouterr().err


def test_plain_http_is_refused_without_a_signature(
    user: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Anyone on the network path could change what it serves"""
    user.write(PROD + "host_keys_url = 'http://keys.example.com/k.json'\n")

    assert user.refresh() == 1

    assert "http:// URL needs host_keys_signature" in capsys.readouterr().err


def test_an_unknown_kind_of_url_is_refused(
    user: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Rather than guessed at"""
    user.write(PROD + "host_keys_url = 'ftp://keys.example.com/k.json'\n")

    assert user.refresh() == 1

    assert "host_keys_url must be" in capsys.readouterr().err


NAMESPACE = "ssh-hopper-host-keys"
needs_ssh_keygen = pytest.mark.skipif(
    shutil.which("ssh-keygen") is None, reason="needs OpenSSH's ssh-keygen"
)


def ssh_key(directory: Path, name: str) -> Path:
    """Make an SSH key to sign with, and return its private half"""
    key = directory / name
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
        check=True,
    )
    return key


def ssh_sign(key: Path, path: Path) -> None:
    """Sign a file as a publisher does, writing <file>.sig"""
    subprocess.run(
        ["ssh-keygen", "-q", "-Y", "sign", "-n", NAMESPACE, "-f", str(key)],
        input=path.read_bytes(),
        stdout=(path.parent / f"{path.name}.sig").open("wb"),
        check=True,
    )


def allowed_signers(directory: Path, key: Path) -> Path:
    """Write an allowed_signers file trusting key to sign published keys"""
    public = (directory / f"{key.name}.pub").read_text(encoding="utf-8")
    signers = directory / "allowed_signers"
    signers.write_text(
        f'publisher@example.com namespaces="{NAMESPACE}" {public}',
        encoding="utf-8",
    )
    return signers


def signed_source(url: Path, signers: Path) -> str:
    """Return config for a source whose published keys are signed"""
    return PROD + (
        f"host_keys_url = '{url}'\n"
        'host_keys_signature = "ssh"\n'
        f"host_keys_signers = '{signers}'\n"
    )


@needs_ssh_keygen
def test_keys_signed_by_an_allowed_signer_are_trusted(
    user: Hop, tmp_path: Path
) -> None:
    """The signature is checked against the signers the user trusts"""
    key = ssh_key(tmp_path, "publisher")
    published = publish(
        tmp_path / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    )
    ssh_sign(key, published)
    user.write(signed_source(published, allowed_signers(tmp_path, key)))

    assert user.refresh() == 0

    assert user.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


@needs_ssh_keygen
def test_a_file_changed_after_signing_is_refused(
    user: Hop, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its keys are ignored, and the user told why"""
    key = ssh_key(tmp_path, "publisher")
    published = publish(
        tmp_path / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    )
    ssh_sign(key, published)
    publish(published, {"i-0aaaaaaaaaaaaaaa1": [ECDSA]})
    user.write(signed_source(published, allowed_signers(tmp_path, key)))

    assert user.refresh() == 0

    assert not user.known_host_lines("prod")
    assert "signature" in capsys.readouterr().err


@needs_ssh_keygen
def test_a_file_signed_by_anyone_else_is_refused(
    user: Hop, tmp_path: Path
) -> None:
    """A valid signature isn't enough: it must be an allowed signer's"""
    trusted = ssh_key(tmp_path, "publisher")
    stranger = ssh_key(tmp_path, "stranger")
    published = publish(
        tmp_path / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    )
    ssh_sign(stranger, published)
    user.write(signed_source(published, allowed_signers(tmp_path, trusted)))

    assert user.refresh() == 0

    assert not user.known_host_lines("prod")


needs_gnupg = pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in ("gpg", "gpgv", "gpgconf")),
    reason="needs GnuPG",
)


@pytest.fixture(name="gnupg_homes")
def fixture_gnupg_homes() -> Iterator[Path]:
    """A short directory for GnuPG homes, their agents stopped afterwards

    gpg-agent puts its socket in the home, unless the system offers
    /run/user, and macOS caps socket paths at 104 bytes: too few for a
    home under pytest's temporary directory there.
    """
    directory = Path(tempfile.mkdtemp(prefix="gpg-", dir="/tmp"))
    try:
        yield directory
    finally:
        for home in directory.iterdir():
            subprocess.run(
                ["gpgconf", "--homedir", str(home), "--kill", "all"],
                check=False,
                capture_output=True,
            )
        shutil.rmtree(directory, ignore_errors=True)


def gpg(home: Path, *args: str) -> None:
    """Run gpg with a home of its own, showing what it said if it fails"""
    result = subprocess.run(
        ["gpg", "--batch", "--quiet", "--homedir", str(home), *args],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def openpgp_key(directory: Path, name: str) -> Path:
    """Make an OpenPGP signing key in a GnuPG home of its own"""
    home = directory / name
    home.mkdir(mode=0o700)
    gpg(
        home,
        "--passphrase",
        "",
        "--quick-gen-key",
        f"{name} <{name}@example.com>",
        "ed25519",
        "sign",
        "never",
    )
    return home


@needs_gnupg
def test_keys_signed_with_openpgp_are_trusted(
    user: Hop, tmp_path: Path, gnupg_homes: Path
) -> None:
    """For admins who already sign with GnuPG, by hand"""
    home = openpgp_key(gnupg_homes, "publisher")
    published = publish(
        tmp_path / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    )
    gpg(
        home,
        "--armor",
        "--detach-sign",
        "-o",
        f"{published}.asc",
        str(published),
    )
    keyring = tmp_path / "signers.gpg"
    gpg(home, "--export", "-o", str(keyring))
    user.write(
        PROD
        + f"host_keys_url = '{published}'\n"
        + 'host_keys_signature = "openpgp"\n'
        + f"host_keys_signers = '{keyring}'\n"
    )

    assert user.refresh() == 0

    assert user.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


@needs_gnupg
def test_an_openpgp_signature_by_anyone_else_is_refused(
    user: Hop, tmp_path: Path, gnupg_homes: Path
) -> None:
    """Only the keyring the source names can vouch for the file"""
    trusted = openpgp_key(gnupg_homes, "publisher")
    stranger = openpgp_key(gnupg_homes, "stranger")
    published = publish(
        tmp_path / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    )
    gpg(
        stranger,
        "--armor",
        "--detach-sign",
        "-o",
        f"{published}.asc",
        str(published),
    )
    keyring = tmp_path / "signers.gpg"
    gpg(trusted, "--export", "-o", str(keyring))
    user.write(
        PROD
        + f"host_keys_url = '{published}'\n"
        + 'host_keys_signature = "openpgp"\n'
        + f"host_keys_signers = '{keyring}'\n"
    )

    assert user.refresh() == 0

    assert not user.known_host_lines("prod")


class Server:
    """A local HTTP server, serving files from a directory"""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.redirects: dict[str, str] = {}
        redirects = self.redirects

        class Handler(http.server.SimpleHTTPRequestHandler):
            """Serves the directory, redirecting some paths elsewhere"""

            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, directory=str(directory), **kwargs)

            def do_GET(self) -> None:
                if self.path in redirects:
                    self.send_response(302)
                    self.send_header("Location", redirects[self.path])
                    self.end_headers()
                    return
                super().do_GET()

            def log_message(self, *args: Any) -> None:
                """Keep the test output quiet"""

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, path: str) -> str:
        """Return the URL of a path on the server"""
        return f"http://127.0.0.1:{self.httpd.server_port}/{path}"


@pytest.fixture(name="server")
def fixture_server(tmp_path: Path) -> Iterator[Server]:
    """Serve a directory of the test's own over HTTP"""
    directory = tmp_path / "www"
    directory.mkdir()
    server = Server(directory)
    yield server
    server.httpd.shutdown()


@needs_ssh_keygen
def test_signed_keys_can_be_fetched_over_http(
    user: Hop, tmp_path: Path, server: Server
) -> None:
    """Plain HTTP is safe enough when the signature is checked"""
    key = ssh_key(tmp_path, "publisher")
    published = publish(
        server.directory / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    )
    ssh_sign(key, published)
    user.write(
        signed_source(Path("unused"), allowed_signers(tmp_path, key)).replace(
            "'unused'", f"'{server.url('keys.json')}'"
        )
    )

    assert user.refresh() == 0

    assert user.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


@needs_ssh_keygen
def test_a_redirect_to_plain_http_is_not_followed(
    user: Hop,
    tmp_path: Path,
    server: Server,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Only to https://, which can't then be changed on the way"""
    key = ssh_key(tmp_path, "publisher")
    published = publish(
        server.directory / "keys.json", {"i-0aaaaaaaaaaaaaaa1": [ED25519]}
    )
    ssh_sign(key, published)
    server.redirects["/moved.json"] = server.url("keys.json")
    server.redirects["/moved.json.sig"] = server.url("keys.json.sig")
    user.write(
        signed_source(Path("unused"), allowed_signers(tmp_path, key)).replace(
            "'unused'", f"'{server.url('moved.json')}'"
        )
    )

    assert user.refresh() == 0

    assert not user.known_host_lines("prod")
    assert "which is not https" in capsys.readouterr().err


@needs_ssh_keygen
def test_a_file_too_large_is_not_fetched(
    user: Hop,
    tmp_path: Path,
    server: Server,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A published file of keys is small; a huge one is a mistake"""
    key = ssh_key(tmp_path, "publisher")
    published = server.directory / "keys.json"
    published.write_bytes(b" " * (1024 * 1024 + 1))
    ssh_sign(key, published)
    user.write(
        signed_source(Path("unused"), allowed_signers(tmp_path, key)).replace(
            "'unused'", f"'{server.url('keys.json')}'"
        )
    )

    assert user.refresh() == 0

    assert "is larger than" in capsys.readouterr().err


def test_keys_can_be_fetched_from_s3(user: Hop) -> None:
    """With the source's own credentials, so IAM decides who may read"""
    account = user.aws.profiles["prod"]
    account.objects[("keys-bucket", "ssh/keys.json")] = json.dumps(
        {
            "version": 1,
            "generated": "2026-12-17T02:00:00Z",
            "hosts": {"i-0aaaaaaaaaaaaaaa1": [ED25519]},
        }
    ).encode("utf-8")
    user.write(PROD + "host_keys_url = 's3://keys-bucket/ssh/keys.json'\n")

    assert user.refresh() == 0

    assert user.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]


@pytest.fixture(name="clock")
def fixture_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make 2026-12-17 03:00 UTC the time"""
    monkeypatch.setattr(
        clock,
        "now",
        lambda: datetime.datetime(
            2026, 12, 17, 3, 0, tzinfo=datetime.timezone.utc
        ),
    )


@pytest.mark.usefixtures("clock")
def test_a_file_older_than_one_already_used_is_refused(
    user: Hop, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An old copy, replayed, could bring back keys since replaced"""
    path = tmp_path / "keys.json"
    user.write(PROD + f"host_keys_url = '{path}'\n")
    publish(path, {"i-0aaaaaaaaaaaaaaa1": [ED25519]}, "2026-12-17T02:00:00Z")
    user.refresh()

    publish(path, {"i-0bbbbbbbbbbbbbbb2": [ECDSA]}, "2026-12-16T02:00:00Z")
    user.refresh()

    # web0's keys, from the first file, are kept; db0's, from the
    # replayed one, are not taken.
    assert user.known_host_lines("prod") == [f"i-0aaaaaaaaaaaaaaa1 {ED25519}"]
    assert "older than" in capsys.readouterr().err


@pytest.mark.usefixtures("clock")
def test_a_file_older_than_its_maximum_age_is_refused(
    user: Hop, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A publisher that stopped publishing is noticed"""
    path = publish(
        tmp_path / "keys.json",
        {"i-0aaaaaaaaaaaaaaa1": [ED25519]},
        "2026-12-09T02:00:00Z",
    )
    user.write(
        PROD + f"host_keys_url = '{path}'\nhost_keys_max_age_days = 7\n"
    )

    user.refresh()

    assert not user.known_host_lines("prod")
    assert "days old" in capsys.readouterr().err
