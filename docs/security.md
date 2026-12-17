# Security

Contents:

- [What ssh-hopper trusts](#what-ssh-hopper-trusts)
- [Name tags](#name-tags)
- [Your own configuration](#your-own-configuration)
- [Host keys](#host-keys)
- [Published keys](#published-keys)
- [Files](#files)
- [What it does not protect against](#what-it-does-not-protect-against)
- [Reporting a vulnerability](#reporting-a-vulnerability)

ssh-hopper writes configuration that your SSH client acts on, so
whoever can influence what it writes can influence where your SSH
connections go and which keys they trust. This page sets out who that
is, and how far they can go.

## What ssh-hopper trusts

| Input | Who controls it | Trusted for |
| --- | --- | --- |
| `config.toml`, `config.d/` | You | Everything ssh-hopper writes |
| The AWS API, with your credentials | AWS, and your account's administrators | Which instances exist, their addresses, and their console output |
| `Name` tags | Anyone who may tag or launch instances in the account | A host name, once checked |
| A published keys file | Whoever can write it, or sign it | Keys for instances your credentials list |

The middle two matter most. In many accounts, far more people may tag or
launch instances than may administer the account, so a source is only
as trustworthy as the set of people who can tag its instances.
Configure only accounts whose tagging you'd trust that far.

## Name tags

A `Name` tag becomes a `Host` line in your SSH configuration. Without
checks, whoever chose the tag could:

- **run commands on your machine**: a newline in the tag starts a new
  directive, such as `ProxyCommand`, which runs when you next connect;
- **take over every connection you make**: a tag of `*` makes an entry
  that applies to every host;
- **impersonate another host**: a tag of `github.com` sends your git
  connections to their instance, whose key ssh-hopper would trust;
- **take over another instance's name**: by tagging their instance with
  it.

So every host name is checked before it is written
([details](configuration.md#host-names)):

- only letters, digits, dots, hyphens and underscores, starting with a
  letter or digit: no whitespace, no pattern characters, no leading
  `-`;
- `allowed_names` must match it, and by default it allows no dots, so
  no tag can pose as a domain. A fleet named like domains should allow
  only its own suffix, such as `'[a-z0-9-]+\.corp\.internal'`;
- names shared by two instances are given to neither, nor are names
  already held by a source not refreshed this time.

Names you choose yourself, with `[[override]]`, need not match
`allowed_names`, but must still be plain host names. Overrides pick
instances by ID, which no tag can change, or by exact `Name` within one
source.

## Your own configuration

Values in `config.toml` are written into SSH's configuration as they
are, so they are yours to get right, but a line break or other control
character in any value is refused, so a value can't start a directive
of its own by accident.

## Host keys

Keys from the console are read through the EC2 API with your own
credentials, so nobody on the network can change them. The instance
itself writes its console, though: anyone with root on it, or who
controls what it boots, can print other keys. That gains them nothing
they don't have already: they can only vouch for their own instance,
and its name is checked as above. If the console shows two different
sets of keys, none are trusted.

Keys are filed by instance ID, which AWS never reuses, so a key change
always means the instance's own key changed.

## Published keys

Whoever can change a published file can make SSH trust any key for the
instances in it, and so intercept your connections to them. So:

- it only supplies keys for instances your own credentials list; it
  can't add hosts or directives;
- plain `http://` is refused unless the file is signed;
- a signature must be by a key in your allowed signers file (SSH) or
  keyring (OpenPGP), and SSH signatures must be made for the
  `ssh-hopper-host-keys` namespace;
- OpenPGP signatures are checked against your keyring only, not
  everything your GnuPG trusts;
- a file older than the last one used, or than
  `host_keys_max_age_days`, is refused, so an old file can't be
  replayed;
- keys that disagree with keys found on the console are not trusted.

Keep the allowed signers file or keyring somewhere the publisher can't
change: if both came from one place, the signature would prove nothing.

## Files

Both generated files are written with mode `0600`, to a new file which
then replaces the old, so an interrupted refresh never leaves a
half-written configuration. Console output, which can hold secrets from
user data or boot logs, is never stored or printed: only the keys are
taken from it. ssh-hopper never reads or stores AWS credentials itself;
boto3 does, as for any AWS tool.

## What it does not protect against

- An administrator of a configured AWS account, who controls what the
  API reports.
- Someone who can change your `config.toml`, your AWS configuration or
  your `~/.ssh/config`.
- Keys you accept yourself, when SSH asks about a host whose keys
  weren't found. Use `host_keys = "console-strict"` to refuse those
  instead.
- Anything after the connection is made: ssh-hopper doesn't manage
  users, authorized keys or the bastion.

## Reporting a vulnerability

See [SECURITY.md](../SECURITY.md).
