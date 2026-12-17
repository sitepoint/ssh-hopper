# Changelog

All notable changes to ssh-hopper are recorded here.

## Unreleased

The first published version, made from SitePoint's internal spsc and
geti tools. Changes from those:

### Changed

- Tab completes commands, options, directories for `-d` and the
  configured sources for `-S`, through argcomplete, without loading
  boto3. The Nix package installs completion for bash, zsh and fish.
- `contrib/` holds an AWS Lambda function and CloudFormation template
  that publish an account's host keys to S3 on a schedule, and a
  systemd user timer that refreshes hourly.
- `list` shows the instances of every configured source (or those `-S`
  names), with the source each is in, through a pager on a terminal
  (`$SSH_HOPPER_PAGER`, `$PAGER`, `less` or `more`; `--no-pager` to
  skip it), which quits at once when the table fits the screen. Its `-r`, `-i` and `-p` options are gone.
- `export-keys` writes the host keys a refresh found, as JSON or TOML,
  for users without console access; a source's `host_keys_url` (a
  file, `https://`, signed `http://` or `s3://`) reads them, checked
  against an SSH or OpenPGP signature when `host_keys_signature` is set,
  and refused when older than the last used or than
  `host_keys_max_age_days`.
- Each source chooses how far to trust host keys: `host_keys =
  "console"` (the default), `"console-strict"` (refuse hosts whose keys
  are unknown) or `"off"`.
- A console found without keys long after launch is not asked again
  until the instance is restarted.
- Host names may not hold a dot unless a source's `allowed_names`
  allows it, so a Name tag can't pose as a real domain.
- `host_template` builds host names from `{name}`, `{instance_id}` and
  `{source}`; `fallback_template` names instances whose own name is
  refused, clashes or is missing.
- `[[override]]`, by instance ID or by source and exact Name, names an
  instance, leaves it out, or adds directives for it alone.
- One `ssh-hopper` command, with `refresh` (spsc) and `list` (geti)
  subcommands.
- A TOML configuration, `~/.config/ssh-hopper/config.toml` and
  `config.d/*.toml`, of sources: each an AWS account in one or more
  regions, with filters, instance states and SSH directives of its
  own. `[[match]]` replaces the addendum file. There is no migration
  from spsc's INI files.
- Each source writes `hosts/<source>.conf` and `known_hosts/<source>`,
  all included with one `Include ~/.config/ssh-hopper/hosts/*.conf`.
  Removing a source removes its files.
- `-S NAME` or `$SSH_HOPPER_SOURCE` refreshes only some sources.
- A source without `aws_profile` must give `aws_account_id`, and any
  source giving it is skipped, keeping its hosts, when the credentials
  are for another account.
- `refresh` writes entries for running and stopped instances only.
- Failures with a known cause are reported in one line, without a
  traceback.

### Fixed

- A source's AWS profile is used even when credentials are set in the
  environment, which used to override every profile.
- An instance's Name tag can no longer add SSH directives, patterns
  or options: a name that is not letters, digits, dots, hyphens and
  underscores is left out, with a warning.
- Instances that share a name, in one account or across accounts, are
  all left out, with a warning, where the last one used to win.
- A config or addendum value holding a line break is an error, rather
  than an extra SSH directive.
- The SSH configuration is written in one step, so an interrupted run
  leaves the previous one whole, and both generated files have mode
  0600.

- Every instance of a reservation is found, not only the first.
- Every page of `DescribeInstances` is read, not only the first.
- An instance with no private DNS name is reached by its private IP
  address.
