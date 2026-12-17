# Configuration

Contents:

- [Files](#files)
- [`[ssh]`](#ssh)
- [`[[source]]`](#source)
- [Host names](#host-names)
- [`[[match]]`](#match)
- [`[[override]]`](#override)
- [What a host's entry holds](#what-a-hosts-entry-holds)
- [Choosing sources](#choosing-sources)

## Files

ssh-hopper reads `~/.config/ssh-hopper/config.toml`, or
`$XDG_CONFIG_HOME/ssh-hopper/config.toml`, or the `config.toml` in the
directory `-d` names. It then reads every `config.d/*.toml` beside it,
in order of name. Every file has the same form; their `[ssh]` tables are
merged, later files winning, and their `[[source]]`, `[[match]]` and
`[[override]]` entries are joined. A file per account in `config.d/`
keeps each account's settings together, and removing the file removes
the account.

`refresh` writes, in the same directory:

```
hosts/<source>.conf      each source's Host entries
known_hosts/<source>     each source's host keys
```

and `~/.ssh/config` needs one line, at the top, to use them all:

```
Include ~/.config/ssh-hopper/hosts/*.conf
```

At the top, because SSH uses the first value it finds for each
directive. The generated files are rewritten on every refresh: don't
edit them. A source removed from the config has its files deleted at
the next refresh.

A setting ssh-hopper doesn't know is an error, not ignored, so a
misspelt one is noticed. So are duplicate source names, bad patterns,
and values holding a line break.

## `[ssh]`

SSH directives for every host, as `Directive = value`. `true` and
`false` become `yes` and `no`; numbers are written as they are.

```toml
[ssh]
User = "admin"
ServerAliveInterval = 60
ForwardAgent = false
```

## `[[source]]`

Each source is somewhere instances are found: an AWS account, through
a profile or the default credentials, in one or more regions.

| Setting | Default | |
| --- | --- | --- |
| `name` | (required) | Letters, digits, hyphens and underscores. Names the source's files. |
| `provider` | `"ec2"` | The only provider so far. |
| `aws_profile` | none | The profile in `~/.aws/config` to use. It wins over credentials in the environment. |
| `aws_account_id` | none | The account the credentials must be for. Required without `aws_profile`. |
| `regions` | the profile's region | A region or a list of them. |
| `filters` | none | `DescribeInstances` filters, such as `{ "tag:ssh" = "enabled" }`. A value may be a string or a list. |
| `states` | `["running", "stopped"]` | Which instance states get an entry. |
| `allowed_names` | no dots | A regular expression every host name must match. See [Host names](#host-names). |
| `host_template` | `"{name}"` | How each host is named. |
| `fallback_template` | none | How to name an instance whose own name is refused. |
| `host_keys` | `"console"` | `"console"`, `"console-strict"` or `"off"`. See [Host keys](host-keys.md). |
| `host_keys_url` | none | Where published keys are. See [Publishing host keys](publishing-keys.md). |
| `host_keys_signature` | none | `"ssh"` or `"openpgp"`. |
| `host_keys_signers` | none | The allowed signers file, or OpenPGP keyring. |
| `host_keys_max_age_days` | none | Refuse published keys older than this. |
| `[source.ssh]` | none | SSH directives for the source's hosts. |

```toml
[[source]]
name = "prod"
aws_profile = "prod"
regions = ["us-east-1", "eu-west-1"]
filters = { "tag:ssh" = "enabled" }
host_template = "{name}.prod"
allowed_names = '[a-z0-9-]+\.prod'

[source.ssh]
ProxyJump = "bastion.prod.example.com"
```

### Credentials

A source with `aws_profile` uses that profile, even when credentials
are set in the environment. Profiles can use anything the AWS CLI can:
access keys, SSO, roles assumed with MFA (whose sessions are cached
where the AWS CLI caches them), or a `credential_process`.

A source without `aws_profile` uses the default credential chain:
environment variables first, then the default profile, SSO, and an
instance role. Those could be for any account, so such a source must
give `aws_account_id`. Every source that gives one is checked with
`sts:GetCallerIdentity` and, when the credentials are another
account's, skipped: its files from the last refresh are kept as they
are. That makes switching accounts in the environment work, one at a
time:

```toml
[[source]]
name = "prod"
aws_account_id = "111111111111"

[[source]]
name = "staging"
aws_account_id = "222222222222"
```

With credentials for 111111111111 in the environment, `refresh` updates
`prod` and keeps `staging` as it was, and the other way round.

## Host names

A host is named by its source's `host_template`, from these fields:

| Field | |
| --- | --- |
| `{name}` | The instance's `Name` tag. |
| `{instance_id}` | Such as `i-0123456789abcdef0`. |
| `{source}` | The source's name. |

Anyone allowed to tag an instance chooses its `Name`, so the name a
template builds is checked before it is written, and left out, with a
warning, if:

- it holds anything but letters, digits, dots, hyphens and underscores,
  or starts with anything but a letter or digit;
- `allowed_names` doesn't match the whole of it (by default, it may not
  hold a dot, so no instance can be named `github.com`);
- another instance, in any source, has the same name;
- a source not refreshed this time already has a host of that name.

When two instances share a name, both are left out: either could have
been named to take the other's place.

A `fallback_template` names the instances left out instead, and the
fallback name is checked the same way:

```toml
fallback_template = "{source}-{instance_id}"
```

It also names instances with no `Name` tag at all.

## `[[match]]`

SSH directives for every host whose name matches a regular expression,
in order, later matches winning.

```toml
[[match]]
pattern = 'db[0-9]+'
ssh = { User = "dba", ForwardAgent = false }

[[match]]
pattern = 'build[0-9]+'
[match.ssh]
RemoteForward = "/home/admin/.gnupg/S.gpg-agent /run/user/1000/gnupg/S.gpg-agent.extra"
```

The pattern must match the whole host name.

## `[[override]]`

Your own choice for one instance, which wins over everything else. Pick
the instance by its ID, or by its source and exact `Name` tag:

```toml
[[override]]
instance_id = "i-0123456789abcdef0"
host = "legacy-web"

[[override]]
source = "prod"
name = "web server (old)"     # exactly as tagged
host = "web-old"

[[override]]
instance_id = "i-0fedcba9876543210"
skip = true

[[override]]
instance_id = "i-0aaaaaaaaaaaaaaa1"
ssh = { User = "root" }
```

- `host` names the instance. Since you chose it, `allowed_names` need
  not allow it, but it must still be a plain host name.
- `skip = true` leaves the instance out, quietly.
- `ssh` adds directives for that instance alone.

An override by ID wins over one by name. An override by name suits
instances someone else launches often under the same awkward name: it
needs no edit for each new instance. If it picks out several instances
at once, they would share the name, so none of them gets it.

Every warning about an instance left out ends with an `[[override]]`
ready to paste.

## What a host's entry holds

For each host, in this order, later values replacing earlier ones:

1. `Hostname` (the private DNS name, or the private IP address),
   `HostKeyAlias` (the instance ID), and, where its keys are known,
   `GlobalKnownHostsFile` (the source's known hosts file);
2. `StrictHostKeyChecking yes`, for `host_keys = "console-strict"`;
3. `[ssh]`;
4. the source's `[source.ssh]`;
5. each matching `[[match]]`, in order;
6. the instance's `[[override]]`.

## Choosing sources

`refresh`, `list` and `export-keys` work on every source, or only those
named with `-S` (as often as you like), or else in `$SSH_HOPPER_SOURCE`,
a comma-separated list. Sources not chosen keep their files as they
are.
