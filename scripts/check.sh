#!/usr/bin/env bash
# Every offline check on this repo. CI and the pre-commit hook both run this file.
# Usage: bash scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."
# One gate per working tree, before anything that writes. The mutation step below rewrites a file under src/
# and restores it, so two gates sharing a checkout are two processes editing the sources the other is
# judging, and both can print the clean verdict while neither measured the tree it names. That happened: a
# run measured three interpreters by starting three gates in one tree, and the only trustworthy numbers were
# the rerun in three separate worktrees (bautheac/doxo#259). The lock is a folder in the tree rather than one
# in the git directory, because a tree reaches its gate through more than one door: `scripts/check-314.sh`
# mounts the working tree alone into a container, where a linked worktree's git directory is not on the other
# side of that mount, so a lock stored beside the metadata would be two different locks for one tree. A name
# in the tree is the same folder to the host, to the container and to every worktree of it, and it is ignored,
# so an interrupted run leaves no dirty-looking checkout behind beyond the lock it says to remove.
lock=.doxo-check.lock
if ! mkdir "$lock" 2>/dev/null; then
    echo "check.sh: a gate is already running for this tree ($lock)." >&2
    echo "Wait for it, or run this one in a worktree of its own; a tree two gates share answers neither." >&2
    echo "If no gate is running, the lock is left over from one that died: rmdir '$lock'" >&2
    exit 1
fi
trap 'rmdir "$lock" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM

# Before the tests, since `uv run` installs what uv.lock resolved: with a stale lock, a green suite is
# green for packages the declaration does not name, and the installed version is not the declared one,
# which is what a research project's tag is meant to name.
uv lock --check
# The package is installed by `uv run`, which is how the tests reach the doxo command.
PYTHONDONTWRITEBYTECODE=1 uv run -q python -W ignore::ResourceWarning -m unittest discover -q -s tests
# The unit tests of sync's decisions fail when a branch they name is removed (bautheac/doxo#137).
uv run -q python scripts/mutation_check.py
# The library credentials are Zotero's. The old Altero names may be written down in three places only: the
# rename map in credentials.py -- a line of it names the replacement beside the old name, and a stale lookup
# without one is what this catches -- the test that runs the refusal, and the ADR that records the decision.
# `--exclude=check.sh`: this file hunts the names, so it is the only other place they appear.
# A hit anywhere else is a name this rename did not reach (bautheac/doxo#164).
if grep -rIn --exclude-dir=adr --exclude=check.sh -e altero_api_url -e altero_api_key -e altero_user_id src tests docs README.md scripts | grep -v -e '^tests/test_library_sync.py:' -e '^src/doxo/credentials\.py:.*zotero_'; then
    echo "an old Altero variable name survived above: rename it to its zotero_* name." >&2
    echo "A refusal that names it on purpose belongs in credentials.py's RENAMED map or in tests/test_library_sync.py." >&2
    exit 1
fi
# The package, its tests and this repository's own tooling, over their named folders. Not a glob over
# the whole tree: a checkout can sit beside other checkouts of the same repository, which are not
# this one's to lint.
uvx ruff@0.17.7 check --no-cache --isolated --select E9,F src tests scripts
shellcheck scripts/*.sh .githooks/*
# The verdict is this script's own line, printed after every gate. Each tool above prints a success string of
# its own, and ruff's `All checks passed!` sits two gates from the end: a run in a container missing the last
# tool prints it and exits 127, so a log read for a familiar string looks green on a gate that never ran.
# Judge a run by this line and the exit code.
echo "check.sh clean: lock, tests, mutations, renames, lint, shellcheck"
