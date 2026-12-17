# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Tests for config.toml's sources, and the files refresh writes."""

import pytest
from conftest import Hop
from fakes import DB0, PROD, STAGING, WEB0, make_instance


def test_a_source_writes_its_hosts_with_its_settings(hop: Hop) -> None:
    """Each host gets the global and the source's own SSH directives"""
    hop.aws.account("prod").add(WEB0)
    hop.write("""
        [ssh]
        User = "admin"

        [[source]]
        name = "prod"
        aws_profile = "prod"
        allowed_names = '.+'

        [source.ssh]
        ProxyJump = "192.0.2.10"
        """)

    assert hop.refresh() == 0

    assert hop.hosts("prod") == ["web0.example.internal"]
    block = hop.host_block("prod", "web0.example.internal")
    assert "Hostname ip-10-0-1-10.ec2.internal" in block
    assert "HostKeyAlias i-0aaaaaaaaaaaaaaa1" in block
    assert "User admin" in block
    assert "ProxyJump 192.0.2.10" in block


def test_each_source_writes_files_of_its_own(hop: Hop) -> None:
    """A source in config.d/ is read too, and kept apart from the rest"""
    hop.aws.account("prod").add(WEB0)
    hop.aws.account("staging", account_id="210987654321").add(DB0)
    hop.write(PROD)
    hop.write(STAGING, "config.d/staging.toml")

    assert hop.refresh() == 0

    assert hop.hosts("prod") == ["web0.example.internal"]
    assert hop.hosts("staging") == ["db0.example.internal"]


def test_a_source_can_be_chosen(hop: Hop) -> None:
    """-S refreshes only the sources it names"""
    hop.aws.account("prod").add(WEB0)
    hop.aws.account("staging").add(DB0)
    hop.write(PROD + STAGING)

    assert hop.refresh("-S", "staging") == 0

    assert not hop.hosts_file("prod").exists()
    assert hop.hosts("staging") == ["db0.example.internal"]


def test_sources_can_be_chosen_from_the_environment(
    hop: Hop, monkeypatch: pytest.MonkeyPatch
) -> None:
    """$SSH_HOPPER_SOURCE stands in for -S"""
    hop.aws.account("prod").add(WEB0)
    hop.aws.account("staging").add(DB0)
    hop.write(PROD + STAGING)
    monkeypatch.setenv("SSH_HOPPER_SOURCE", "staging")

    assert hop.refresh() == 0

    assert not hop.hosts_file("prod").exists()
    assert hop.hosts("staging") == ["db0.example.internal"]


def test_an_unknown_source_is_an_error(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """A misspelt -S is reported rather than refreshing nothing"""
    hop.write(PROD)

    assert hop.refresh("-S", "prdo") == 1

    assert capsys.readouterr().err == (
        "ssh-hopper: no source is named 'prdo'\n"
    )


def test_a_source_for_another_account_is_skipped_and_kept(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Default credentials select one account; the others keep theirs

    This is how sources work with credentials switched in the
    environment, one account at a time.
    """
    account = hop.aws.account(None, account_id="111111111111")
    account.add(WEB0)
    hop.write("""
        [[source]]
        name = "prod"
        aws_account_id = "111111111111"
        allowed_names = '.+'

        [[source]]
        name = "staging"
        aws_account_id = "222222222222"
        allowed_names = '.+'
        """)
    hop.refresh()
    account.account_id = "222222222222"
    account.instances = {}
    account.add(DB0)

    assert hop.refresh() == 0

    assert hop.hosts("prod") == ["web0.example.internal"]
    assert hop.hosts("staging") == ["db0.example.internal"]
    assert "skipping source prod: the credentials are for account " in (
        capsys.readouterr().err
    )


def test_a_source_without_a_profile_must_name_its_account(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Default credentials could belong to any account"""
    hop.write('[[source]]\nname = "prod"\n')

    assert hop.refresh() == 1

    assert "aws_account_id is required" in capsys.readouterr().err


def test_a_removed_source_s_files_are_deleted(hop: Hop) -> None:
    """Retiring an account is a matter of deleting its source"""
    hop.aws.account("prod").add(WEB0)
    hop.aws.account("staging").add(DB0)
    hop.write(PROD)
    hop.write(STAGING, "config.d/staging.toml")
    hop.refresh()

    (hop.directory / "config.d" / "staging.toml").unlink()
    assert hop.refresh() == 0

    assert hop.hosts_file("prod").exists()
    assert not hop.hosts_file("staging").exists()
    assert not hop.known_hosts_file("staging").exists()


def test_a_name_kept_from_a_skipped_source_is_not_reused(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """A host from an earlier refresh still owns its name"""
    hop.aws.account("prod").add(WEB0)
    hop.aws.account("staging").add(
        make_instance("i-0ccccccccccccccc3", "web0.example.internal")
    )
    hop.write(PROD + STAGING)
    hop.refresh("-S", "prod")

    assert hop.refresh("-S", "staging") == 0

    assert hop.hosts("prod") == ["web0.example.internal"]
    assert not hop.hosts("staging")
    assert "source prod already has a host named" in capsys.readouterr().err


def test_every_region_of_a_source_is_read(hop: Hop) -> None:
    """A source can span regions; each has instances of its own"""
    account = hop.aws.account("prod")
    account.add(WEB0, region="us-east-1")
    account.add(DB0, region="eu-west-1")
    hop.write(PROD + 'regions = ["us-east-1", "eu-west-1"]\n')

    assert hop.refresh() == 0

    assert hop.hosts("prod") == [
        "web0.example.internal",
        "db0.example.internal",
    ]


def test_a_source_without_a_region_is_an_error(
    hop: Hop, capsys: pytest.CaptureFixture[str]
) -> None:
    """Neither the source nor its profile says where to look"""
    hop.aws.account("prod", region=None)
    hop.write(PROD)

    assert hop.refresh() == 1

    assert "source prod: no region is set" in capsys.readouterr().err


def test_filters_and_states_narrow_the_instances(hop: Hop) -> None:
    """Both are passed to EC2, which does the filtering"""
    tagged = make_instance("i-0ccccccccccccccc3", "app0.example", "x")
    tagged["Tags"].append({"Key": "ssh", "Value": "enabled"})
    stopped = make_instance(
        "i-0ddddddddddddddd4", "app1.example", "y", state="stopped"
    )
    stopped["Tags"].append({"Key": "ssh", "Value": "enabled"})
    account = hop.aws.account("prod")
    account.add(WEB0, tagged, stopped)
    hop.write(
        PROD + 'states = ["running"]\nfilters = { "tag:ssh" = "enabled" }\n'
    )

    assert hop.refresh() == 0

    assert hop.hosts("prod") == ["app0.example"]
    assert account.calls("DescribeInstances")[0]["Filters"] == [
        {"Name": "instance-state-name", "Values": ["running"]},
        {"Name": "tag:ssh", "Values": ["enabled"]},
    ]


def test_instances_on_every_page_are_found(hop: Hop) -> None:
    """EC2 splits a long list of instances into pages"""
    hop.aws.account("prod").add(
        *(
            make_instance(f"i-0aaaaaaaaaaaaaa{n:02}", f"web{n}.example")
            for n in range(5)
        )
    )
    hop.write(PROD)

    assert hop.refresh() == 0

    assert hop.hosts("prod") == [f"web{n}.example" for n in range(5)]


def test_matches_add_directives_by_host_name_in_order(hop: Hop) -> None:
    """Later matches, and directives within one, win"""
    hop.aws.account("prod").add(WEB0, DB0)
    hop.write(PROD + """
        [[match]]
        pattern = '.*\\.example\\.internal'
        ssh = { User = "admin", ForwardAgent = false }

        [[match]]
        pattern = 'db[0-9]+\\..*'
        ssh = { User = "dba" }
        """)

    assert hop.refresh() == 0

    web0 = hop.host_block("prod", "web0.example.internal")
    db0 = hop.host_block("prod", "db0.example.internal")
    assert "User admin" in web0
    assert "ForwardAgent no" in web0
    assert "User dba" in db0
    assert "User admin" not in db0


@pytest.mark.parametrize(
    ("config", "message"),
    [
        (PROD + "regoins = []\n", "unknown setting 'regoins'"),
        (PROD + PROD, "more than one source is named 'prod'"),
        (PROD + 'provider = "gcp"\n', "unknown provider 'gcp'"),
        ('[[source]]\nname = "a b"\n', "name must be letters"),
        ("[source]\n", "source must be written [[source]]"),
        ('[ssh]\nUser = "a\\nProxyCommand x"\n', "line break"),
        ("[[match]]\npattern = '('\n", "pattern '('"),
        ("[ssh\n", "config.toml"),
    ],
)
def test_config_mistakes_are_reported(
    hop: Hop, capsys: pytest.CaptureFixture[str], config: str, message: str
) -> None:
    """Each names the file and what is wrong, and nothing is written"""
    hop.write(config)

    assert hop.refresh() == 1

    assert message in capsys.readouterr().err
    assert not (hop.directory / "hosts").exists()


def test_a_match_can_override_the_host_key_alias(hop: Hop) -> None:
    """A user's own HostKeyAlias wins over the instance ID"""
    hop.aws.account("prod").add(WEB0)
    hop.write(PROD + """
        [[match]]
        pattern = 'web0\\..*'
        ssh = { HostKeyAlias = "web0-pinned" }
        """)

    hop.refresh()

    block = hop.host_block("prod", "web0.example.internal")
    assert "HostKeyAlias web0-pinned" in block
    assert "HostKeyAlias i-0aaaaaaaaaaaaaaa1" not in block


def test_running_and_stopped_instances_are_written_by_default(
    prod: Hop,
) -> None:
    """A stopped instance can be started and reached; others can't"""
    states = [
        "pending",
        "running",
        "shutting-down",
        "terminated",
        "stopping",
        "stopped",
    ]

    prod.run(
        *(
            make_instance(f"i-0aaaaaaaaaaaaaa{n:02}", f"{s}.example", state=s)
            for n, s in enumerate(states)
        )
    )

    assert prod.hosts("prod") == ["running.example", "stopped.example"]


def test_every_instance_in_a_reservation_is_found(prod: Hop) -> None:
    """Instances launched together share one reservation"""
    prod.aws.account("prod").instances_per_reservation = 3

    prod.run(
        *(
            make_instance(f"i-0aaaaaaaaaaaaaa{n:02}", f"web{n}.example")
            for n in range(4)
        )
    )

    assert prod.hosts("prod") == [f"web{n}.example" for n in range(4)]


def test_an_instance_without_private_dns_is_reached_by_its_ip(
    prod: Hop,
) -> None:
    """Some VPCs give instances no DNS names, only addresses"""
    instance = make_instance("i-0aaaaaaaaaaaaaaa1", "web0.example", "")
    instance["PrivateIpAddress"] = "10.0.1.99"

    prod.run(instance)

    assert "Hostname 10.0.1.99" in prod.host_block("prod", "web0.example")
