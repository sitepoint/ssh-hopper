# Contributing to ssh-hopper

Contents:

- [Setting up](#setting-up)
- [Tests](#tests)
- [Checks](#checks)
- [Dependencies and lock files](#dependencies-and-lock-files)
- [Nix](#nix)
- [Releasing](#releasing)

## Setting up

ssh-hopper is developed with [Hatch](https://hatch.pypa.io/), version
1.17 or newer. Older releases run, but silently ignore the lock files
described below. Hatch creates every environment it needs, and
downloads the Python interpreters the test matrix asks for.

```bash
hatch run ssh-hopper --help    # run the command from the checkout
```

## Tests

```bash
hatch test                 # the tests, on one Python
hatch test --all           # on every supported Python (3.11 to 3.14)
hatch test -- -n 0 -k list # one process, only tests matching "list"
```

The tests never contact AWS: they talk to a fake EC2 API
(`tests/fakes.py`) or to [moto](https://docs.getmoto.org/).

Changes are made test first. Write a test that fails for the reason
you expect, make it pass with as little code as it takes, then tidy up
with the tests still passing.

## Checks

```bash
hatch check            # all three, stopping at the first that fails
hatch check fmt        # isort and black
hatch check fmt --fix  # apply them
hatch check types      # mypy, in strict mode
hatch check code       # flake8 and pylint
```

CI runs each of them, and all must pass. Fix what a check reports
rather than silencing it: there are no `# noqa`, `# type: ignore` or
`# pylint: disable` comments in the code, and there should not be.

Judge a check by its exit status, not by the tail of its output:
pylint prints a score whether or not it found anything.

## Dependencies and lock files

`pyproject.toml` names dependencies without versions. The three
`hatch check` environments install the exact versions recorded in
their PEP 751 lock files (`pylock.hatch-check-fmt.toml` and so on), so
a new release of a checker cannot fail CI on code nobody touched. The
locks are resolved for every platform at once, by the uv release pinned
in the `hatch-uv` environment, so every machine writes identical files.

After changing a check environment's dependencies, relock and commit
the result with the change:

```bash
hatch env lock
```

CI relocks and fails if a lock file changes. After pulling a change
that only moved a lock, bring an existing environment up to date with
`hatch -e hatch-check-code dep sync` (and so on).

## Nix

`flake.nix` builds the package from nixpkgs' boto3 and argcomplete,
runs the tests as part of the build, and installs the completion
scripts for bash, zsh and fish:

```bash
nix build              # ./result/bin/ssh-hopper
nix flake check        # the same build, and bash completion tried out
nix develop            # a shell with hatch
nix flake update       # move to the latest nixpkgs on the release branch
```

## Releasing

1. Set `__version__` in `src/ssh_hopper/__init__.py`, and move the
   changes under "Unreleased" in `CHANGELOG.md` to a heading for the
   new version.
2. Commit, then tag the commit `v<version>` with a signed tag.
3. Build and upload:

   ```bash
   hatch build
   hatch publish
   ```

   `hatch publish` asks for a PyPI API token for the `ssh-hopper`
   project.
