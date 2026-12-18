# Listing instances

`ssh-hopper list` prints a table of every configured source's instances,
or those `-S` or `$SSH_HOPPER_SOURCE` name, with the same credentials
and account checks as `refresh`:

```
$ ssh-hopper list
Source  Name (tag)  Instance ID          State    Address                    Launch Time          Size       Zone        Public IP
------- ----------- -------------------- -------- -------------------------- -------------------- ---------- ----------- ---------
prod    web0        i-0123456789abcdef0  running  ip-10-0-1-10.ec2.internal  2026-12-01 09:14:02  t4g.small  us-east-1a  -
prod    web1        i-0fedcba9876543210  stopped  ip-10-0-1-11.ec2.internal  2026-11-20 16:40:55  t4g.small  us-east-1b  -
```

Rows are sorted by source, then naturally by name, so `web2` comes
before `web10`. Launch times are local.

Every state but terminated is shown, whatever the source's `states`;
`-t` or `--all-states` shows terminated instances too. The `Name (tag)`
column is the tag as it is, before any template, check or override:
`list` shows what AWS reports, `refresh` what is safe to write.

## The pager

On a terminal, the table goes through a pager, as git's and systemd's
output does: `$SSH_HOPPER_PAGER`, else `$PAGER`, else `less`, else
`more`. It is run by the shell, so it may have arguments.

Unless `$LESS` is set, the pager is given `LESS=FRSX`, as git gives it
`LESS=FRX`, so `less` quits at once when the table fits the screen,
keeps colours, cuts long lines rather than wrapping them, and leaves
the table on the screen when it quits. Set `$LESS` to choose otherwise;
`more` quits at once when the table fits whatever it is given. Setting either variable to
`cat`, or to nothing, turns the pager off, as does `--no-pager`. Output
to anything but a terminal, such as a pipe, never goes through one.
