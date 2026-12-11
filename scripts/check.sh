#!/usr/bin/env bash
# Every offline check on this repo. CI and the pre-commit hook both run this file.
# Usage: bash scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHONDONTWRITEBYTECODE=1 python3 scripts/lit_check.py
PYTHONDONTWRITEBYTECODE=1 uv run -q --no-project --with python-dotenv==1.2.4 \
  python -W ignore::ResourceWarning -m unittest discover -q -s tests
uvx ruff@0.17.7 check --no-cache --isolated --select E9,F scripts tests
shellcheck scripts/*.sh .githooks/*
