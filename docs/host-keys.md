# Host keys

Contents:

- [The problem](#the-problem)
- [Keys filed by instance ID](#keys-filed-by-instance-id)
- [Keys from the console](#keys-from-the-console)
- [Policies](#policies)
- [Asking AWS no more than needed](#asking-aws-no-more-than-needed)
- [What is kept](#what-is-kept)

## The problem

The first time you connect to a host, SSH shows you its key's
fingerprint and asks whether to trust it. Few people check, and for a
new cloud instance there is usually nothing to check it against. After
that, SSH files the key under the host's name or address, and when the
two no longer agree it stops with:

```
@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@
@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @
@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@
```

In a cloud, that happens all the time for innocent reasons: a private
address is handed to a new instance when the old one goes, and
accounts often share address ranges. People learn to delete the old key
and carry on, which is exactly what an attacker would want them to do.

## Keys filed by instance ID

Every entry ssh-hopper writes sets `HostKeyAlias` to the instance ID,
so SSH files and looks up the host's keys under that instead of its
address. AWS never reuses an instance ID, in any account, so:

- a replacement instance is a new host, with no stored key, and a
  reused address means nothing;
- a changed key for an instance ID means the key on that very instance
  changed, which is worth stopping for.

A `[[match]]` or `[[override]]` may set its own `HostKeyAlias`, which
wins.

## Keys from the console

On an instance's first boot, cloud-init prints its host keys to the
serial console, between `-----BEGIN SSH HOST KEY KEYS-----` and
`-----END SSH HOST KEY KEYS-----`. ssh-hopper reads that output with
`ec2:GetConsoleOutput`, an API call made with your own credentials, so
nothing between you and the instance can change what it says. It writes
the keys to the source's known hosts file and adds
`GlobalKnownHostsFile` to the host's entry, so SSH trusts them on the
first connection without asking. SSH never writes to that file itself.

Some rules keep that trustworthy:

- DSA keys are ignored: OpenSSH no longer accepts them.
- If the console shows more than one block of keys and they disagree,
  none are trusted: something other than cloud-init has written to it.
- Only the keys are taken from the console. Its output can hold secrets
  from user data or boot logs, so none of it is stored or printed.
- If your credentials may not call `ec2:GetConsoleOutput`, `refresh`
  warns once per source and carries on without new keys.

The console keeps only the latest boot's output, so the keys are there
until the instance's first reboot. Run `refresh` soon after launching
instances, or have someone [publish](publishing-keys.md) the keys from
a scheduled job. An instance's keys don't change, so once read they are
kept, and not read again.

## Policies

Each source chooses with `host_keys`:

| `host_keys` | |
| --- | --- |
| `"console"` (default) | Keys from the console or a published file. For a host whose keys weren't found, SSH asks you, as usual. |
| `"console-strict"` | The same, but each entry gets `StrictHostKeyChecking yes`, so a host whose keys weren't found is refused. Add its key to a known hosts file of your own to connect. |
| `"off"` | Never read a console; for credentials without `ec2:GetConsoleOutput`, or by choice. Published keys and keys already known are still used. |

## Asking AWS no more than needed

`refresh` makes, per source:

- one `sts:GetCallerIdentity`, if the source gives `aws_account_id`;
- one `DescribeInstances` per region, following its pages, with the
  source's states and filters applied by EC2;
- one `GetConsoleOutput` for each instance whose keys aren't yet known
  and whose console might still show them.

An instance's console isn't asked again when its keys are known, or
when it was asked 15 minutes or more after the instance launched and
showed no keys: cloud-init would have printed them by then. That record
lasts while the instance's launch time is unchanged, so an instance
stopped and started is asked once more. A console asked sooner after
launch is asked again at the next refresh.

## What is kept

`known_hosts/<source>` is an ordinary known hosts file, whose hosts are
instance IDs:

```
# Written by ssh-hopper from EC2 console output, and rewritten on
# each run.  Hosts are named by instance ID, which ssh-hopper sets
# as HostKeyAlias.
i-0123456789abcdef0 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA...
# no-keys i-0fedcba9876543210 2026-11-02T04:31:00+00:00
# published-generated 2026-12-17T02:00:00Z
```

The comments, which SSH ignores, record consoles found without keys and
when the published keys last used were made. Keys and records of
instances the source no longer has are dropped at each refresh. Both
generated files have mode `0600`, and each is written to a new file and
moved into place, so an interrupted refresh leaves the previous one
whole.
