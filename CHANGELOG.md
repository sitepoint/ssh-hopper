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

- Every instance of a reservation is found, not only the first.
- Every page of `DescribeInstances` is read, not only the first.
- An instance with no private DNS name is reached by its private IP
  address.
