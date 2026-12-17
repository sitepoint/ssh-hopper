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
ssh-hopper refresh    # write ~/.config/ssh-hopper/ssh_config
ssh-hopper list       # print a table of instances
```

`refresh` reads `~/.config/ssh-hopper/config`, an INI file with a
section for each AWS profile to read instances from. Its keys are SSH
directives added to every host in that account:

```ini
[DEFAULT]
User = admin

[prod]
ProxyJump = 192.0.2.10

[staging]
ProxyJump = 192.0.2.20
```

Then add this line to the top of `~/.ssh/config`:

```
Include ~/.config/ssh-hopper/ssh_config
```

An optional `~/.config/ssh-hopper/addendum` adds directives to the hosts
whose names match each section's regular expression:

```ini
[db[0-9]+\..*]
ForwardAgent = no
```

## History

ssh-hopper was written by Adam Bolte in June 2022 as an internal tool at
SitePoint, and published as free software in 2026.

## Licence

Copyright 2022-2026 SitePoint Pty Ltd.

ssh-hopper is free software: you can redistribute it and/or modify it
under the terms of the GNU General Public License as published by the
Free Software Foundation, either version 3 of the License, or (at your
option) any later version. See [COPYING](COPYING).
