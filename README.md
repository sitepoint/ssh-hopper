# ssh-hopper

ssh-hopper writes your SSH client configuration for you: a `Host` entry
for each of your EC2 instances, named after its `Name` tag, with the
bastion to reach it through and the host keys to trust it by. After
`ssh-hopper refresh`, `ssh web0` works for every instance in every
account you configure, even those with only private addresses, and
without SSH asking you to trust a key you have no way to check.

```
$ ssh-hopper refresh
$ ssh web0
admin@web0:~$
```

- **One entry per instance**, from `DescribeInstances`, in as many
  accounts and regions as you like, each with SSH directives of its own
  (a `ProxyJump` through that account's bastion, say).
- **Host keys you can trust.** cloud-init prints each new instance's host
  keys to its serial console. ssh-hopper reads them through the EC2 API,
  with your own credentials, so nothing between you and the instance can
  change them, and SSH trusts them without asking.
- **No warnings when addresses are reused.** Keys are filed under the
  instance ID, which AWS never reuses, so a new instance on an old one's
  private IP is a new host, and a changed key really is a changed key.
- **Name tags are treated as untrusted.** Anyone who can tag an instance
  chooses its name, so names are checked before they reach your SSH
  configuration (see [Security](docs/security.md)).
- **Keys can be published** by someone with console access, for users
  whose credentials can't read consoles, signed with SSH or OpenPGP.

It is free software, under the GNU GPL, version 3 or later.

## Installation

From PyPI, once released, with [pipx](https://pipx.pypa.io/) or
[uv](https://docs.astral.sh/uv/):

```bash
pipx install ssh-hopper        # or: uv tool install ssh-hopper
```

From a checkout, `pipx install .`. With Nix, the flake provides the
package, for `nix run github:sitepoint/ssh-hopper -- refresh` or as an
input to a NixOS or home-manager configuration.

ssh-hopper needs Python 3.11 or newer, boto3 and argcomplete. Checking
signed keys needs OpenSSH's `ssh-keygen`, or GnuPG's `gpgv`.

### Shell completion

Tab completes commands, options, and the sources in your config for
`-S`. The Nix package installs completion for bash, zsh and fish, so
it needs nothing more. Otherwise, write
[argcomplete](https://kislyuk.github.io/argcomplete/)'s script for your
shell once, where the shell looks for completions. The script runs
`ssh-hopper` by name, so it keeps working across upgrades:

```bash
# bash, with the bash-completion package
pipx run --spec argcomplete register-python-argcomplete ssh-hopper \
    > ~/.local/share/bash-completion/completions/ssh-hopper

# zsh, into a directory on $fpath, before compinit runs
pipx run --spec argcomplete register-python-argcomplete --shell zsh \
    ssh-hopper > ~/.zfunc/_ssh-hopper

# fish
pipx run --spec argcomplete register-python-argcomplete --shell fish \
    ssh-hopper > ~/.config/fish/completions/ssh-hopper.fish
```

With uv, use `uvx --from argcomplete register-python-argcomplete` in
place of `pipx run --spec argcomplete register-python-argcomplete`.

## Quick start

1. Make sure the AWS CLI works for each account, through a profile in
   `~/.aws/config` (`aws --profile prod ec2 describe-instances`). See
   [IAM permissions](docs/iam.md) for what the credentials need.
2. Write `~/.config/ssh-hopper/config.toml`:

   ```toml
   [ssh]                    # directives for every host
   User = "admin"

   [[source]]
   name = "prod"
   aws_profile = "prod"
   regions = ["us-east-1"]  # default: the profile's own region

   [source.ssh]             # directives for this source's hosts
   ProxyJump = "bastion.example.com"
   ```

3. Add one line to the top of `~/.ssh/config`:

   ```
   Include ~/.config/ssh-hopper/hosts/*.conf
   ```

4. Run `ssh-hopper refresh`, and again whenever instances come and go:
   by hand, or from a systemd timer or cron job.

`ssh-hopper list` prints a table of every source's instances.

## Use cases

- **Private instances behind a bastion or VPN.** Each source's
  `ProxyJump`, or any other directive, applies to all of its hosts, so
  reaching a private instance is `ssh name`, with no addresses to look
  up.
- **Many accounts.** One source per account, each with its own
  credentials, bastion and settings, in `config.d/` if you like one file
  per account. Removing a source removes its hosts.
- **Fleets that change.** Auto Scaling groups and rebuilt instances get
  entries at the next refresh, and their keys from their consoles, so
  SSH never asks you to trust a key on faith, nor warns that one has
  changed because an address was reused.
- **Teams where few can read consoles.** One person or a scheduled job
  with `ec2:GetConsoleOutput` publishes the keys (to S3, a web server or
  a shared file); everyone else's ssh-hopper reads them, checking a
  signature where the file travels over plain HTTP.

## Limitations

- **EC2 only, for now.** Sources come from providers, and EC2 is the only
  one. The interface is small (list instances, read a console), so
  others can be added.
- **Host keys come from the first boot.** The console keeps only the
  latest boot's output, so keys must be read before an instance's first
  reboot. Run `refresh` soon after launching instances, or publish keys
  from something that does. Instances launched from images with baked-in
  keys, or without cloud-init, show none.
- **It needs a working SSH path.** ssh-hopper writes configuration; it
  doesn't open tunnels, run agents or manage users and authorized keys.
  You still need a bastion, VPN or other route, and an account on the
  instance.
- **Names come from tags.** Instances without a usable `Name` are left
  out, unless a `fallback_template` or `[[override]]` names them.
- **Refreshing is up to you.** Nothing runs in the background; an entry
  is as current as the last `refresh`.

## Similar tools

- **[ec2ssh](https://github.com/mirakui/ec2ssh)** (Ruby), the
  **aws-ssh-config** scripts (for example
  [avpines/aws-ssh-config](https://github.com/avpines/aws-ssh-config)),
  [aws-ssh-sync](https://github.com/sjednac/aws-ssh-sync) and
  [generate-ssh-configs](https://pkg.go.dev/github.com/danihodovic/generate-ssh-configs)
  (Go, several clouds) also write `Host` entries from EC2 tags. What
  ssh-hopper adds is the host-key side: keys read from the console and
  filed by instance ID, published keys with signatures, and treating tag
  values as untrusted input.
- **[AWS Systems Manager Session Manager](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-getting-started-enable-ssh-connections.html)**
  carries SSH through an agent on the instance, with no inbound port or
  bastion, and can log sessions. It needs the agent, an instance role
  and the AWS CLI's plugin on each client.
- **[EC2 Instance Connect Endpoint](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/connect-using-eice.html)**
  opens a tunnel to a private instance through an endpoint in the VPC,
  with `aws ec2-instance-connect open-tunnel` as a `ProxyCommand`.

These complement ssh-hopper rather than replace it: either can be the
`ProxyCommand` in a source's `[source.ssh]`, with ssh-hopper still
naming the hosts and finding their keys. Teleport, Tailscale SSH and
similar products replace SSH access management altogether.

## Documentation

Using it:

- [Configuration](docs/configuration.md): every setting of
  `config.toml`: sources, matches, overrides, names and templates
- [Listing instances](docs/list.md): `ssh-hopper list`, and its pager
- [IAM permissions](docs/iam.md): what users and publishers need

How it works:

- [Host keys](docs/host-keys.md): where keys come from, the
  `host_keys` policies, and what is kept
- [Publishing host keys](docs/publishing-keys.md): `export-keys`,
  hosting the file, and signing it with SSH or OpenPGP
- [Security](docs/security.md): who can affect your SSH configuration,
  and how far

Extras: [contrib/](contrib/), with an AWS Lambda publisher
([contrib/aws-lambda](contrib/aws-lambda/README.md)) and a systemd user
timer that refreshes hourly ([contrib/systemd](contrib/systemd/)).

Working on it: [CONTRIBUTING.md](CONTRIBUTING.md), and
[SECURITY.md](SECURITY.md) to report a vulnerability.

## History

ssh-hopper was written by Adam Bolte in June 2022 as an internal tool at
SitePoint, and published as free software in 2026.

## Licence

Copyright 2022-2026 SitePoint Pty Ltd.

ssh-hopper is free software: you can redistribute it and/or modify it
under the terms of the GNU General Public License as published by the
Free Software Foundation, either version 3 of the License, or (at your
option) any later version. See [COPYING](COPYING).
