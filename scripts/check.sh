#!/usr/bin/env bash
# Every offline check on this repo. CI and the pre-commit hook both run this file.
# Usage: bash scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."

# Before the tests, since `uv run` installs what uv.lock resolved: with a stale lock, a green suite is
# green for packages the declaration does not name, and the installed version is not the declared one,
# which is what a research project's tag is meant to name.
uv lock --check
# The package is installed by `uv run`, which is how the tests reach the doxo command.
PYTHONDONTWRITEBYTECODE=1 uv run -q python -W ignore::ResourceWarning -m unittest discover -q -s tests
# The unit tests of sync's decisions fail when a branch they name is removed (bautheac/doxo#137).
uv run -q python scripts/mutation_check.py
# The package, its tests and this repository's own tooling, over their named folders. Not a glob over
# the whole tree: a checkout can sit beside other checkouts of the same repository, which are not
# this one's to lint.
uvx ruff@0.17.7 check --no-cache --isolated --select E9,F src tests scripts
shellcheck scripts/*.sh .githooks/*
