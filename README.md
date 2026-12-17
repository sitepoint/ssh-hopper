# ssh-hopper

ssh-hopper writes an SSH client configuration with a `Host` entry for
each of your EC2 instances, named after its `Name` tag, so you can
`ssh web0.example.internal` to any instance, including those reachable
only through a bastion host. It sets each entry's `HostKeyAlias` to the
instance ID, so a new instance that reuses an old one's private IP
address never trips SSH's "remote host identification has changed"
warning. It also reads each instance's host keys from its EC2 console
output at first boot, so SSH can trust them without asking.

It is early in development: the configuration format and command line
will change before the first release.

## Installation

```
pipx install .
```

## Usage

```
ssh-hopper refresh    # write ~/.config/ssh-hopper/hosts/<source>.conf for each source
ssh-hopper list       # print a table of instances
```

`refresh` reads `~/.config/ssh-hopper/config.toml` (or under
`$XDG_CONFIG_HOME`), and any `config.d/*.toml` beside it. Each
`[[source]]` is somewhere to find instances: an AWS account, reached
through a profile, in one or more regions.

```toml
[ssh]                       # directives for every host
User = "admin"

[[source]]
name = "prod"
aws_profile = "prod"
regions = ["us-east-1", "eu-west-1"]   # default: the profile's region

[source.ssh]                # directives for this source's hosts
ProxyJump = "192.0.2.10"

[[match]]                   # directives for hosts matching a pattern
pattern = 'db[0-9]+\..*'
ssh = { ForwardAgent = false }
```

Then add this line to the top of `~/.ssh/config`:

```
Include ~/.config/ssh-hopper/hosts/*.conf
```

Deleting a source from the config deletes its files at the next
refresh. `-S NAME`, or `$SSH_HOPPER_SOURCE`, refreshes only some
sources; the others keep their hosts from before.

## History

ssh-hopper was written by Adam Bolte in June 2022 as an internal tool at
SitePoint, and published as free software in 2026.

## Licence

Copyright 2022-2026 SitePoint Pty Ltd.

ssh-hopper is free software: you can redistribute it and/or modify it
under the terms of the GNU General Public License as published by the
Free Software Foundation, either version 3 of the License, or (at your
option) any later version. See [COPYING](COPYING).
