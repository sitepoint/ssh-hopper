# Changelog

All notable changes to ssh-hopper are recorded here.

## Unreleased

The first published version, made from SitePoint's internal spsc and
geti tools. Changes from those:

### Changed

- One `ssh-hopper` command, with `refresh` (spsc) and `list` (geti)
  subcommands. Files live in `~/.config/ssh-hopper/`.
- `refresh` writes entries for running and stopped instances only.
- Failures with a known cause are reported in one line, without a
  traceback.

### Fixed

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
