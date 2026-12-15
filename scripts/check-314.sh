#!/usr/bin/env bash
# Run scripts/check.sh on the interpreter CI tests, which is not any interpreter on this box.
# Usage: bash scripts/check-314.sh [image, default python:3.14]
# docs/development.md keeps the reason: check.yml asks for no Python, so CI takes the runner's, while this
# machine answers 3.13 for python3 and 3.12 for `uv run` (bautheac/doxo#192). A green local gate is then one
# interpreter's opinion, and the merge wants the other one too.
# Inside the image, three settings are not defaults. It ships no shellcheck, so the gate's last step would
# not run at all and the log would still read green two lines earlier. UV_PROJECT_ENVIRONMENT points uv at a
# venv in the container: left at .venv, uv replaces the checkout's own with files the host user cannot delete.
# And the run drops to the host uid with setpriv, because a permission test cannot make a file unreadable for
# root, so root turns those tests into no-ops that pass.
set -euo pipefail
cd "$(dirname "$0")/.."
image=${1:-python:3.14}
uid=$(id -u)
gid=$(id -g)
command -v docker >/dev/null || { echo "check-314.sh cannot run: docker is not on PATH." >&2; exit 2; }
[[ $uid != 0 ]] || { echo "check-314.sh cannot run as root: a permission test passes for no reason there." >&2; exit 2; }
echo "image ${image}: $(docker run --rm "$image" python -V 2>&1)"
timeout 1800 docker run --rm -v "$PWD":/w -w /w "$image" sh -c "apt-get update -qq >/dev/null 2>&1 && apt-get install -y -qq shellcheck util-linux >/dev/null 2>&1 && pip install -q --no-warn-script-location uv >/dev/null 2>&1 && mkdir -p /venv /gatehome && chown $uid:$gid /venv /gatehome && setpriv --reuid=$uid --regid=$gid --clear-groups env HOME=/gatehome UV_PROJECT_ENVIRONMENT=/venv COLUMNS=80 bash scripts/check.sh"
echo "check-314.sh clean: every gate ran on ${image}"
