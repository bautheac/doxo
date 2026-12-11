#!/usr/bin/env bash
# Every offline check on this repo. CI and the pre-commit hook both run this file.
# Usage: bash scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."

# The package is installed by `uv run`, which is how the tests reach the doxo command.
PYTHONDONTWRITEBYTECODE=1 uv run -q --with python-dotenv==1.2.4 \
  python -W ignore::ResourceWarning -m unittest discover -q -s tests
uvx ruff@0.17.7 check --no-cache --isolated --select E9,F scripts src tests
shellcheck scripts/*.sh .githooks/*
