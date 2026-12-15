#!/usr/bin/env bash
# Run scripts/check.sh on a second build of the pinned interpreter, taken from a container image.
# Usage: bash scripts/check-314.sh [image, default python:3.14]
# `.python-version` pins 3.14, so the everyday gate and CI already agree on the minor version, which is what
# bautheac/doxo#192 was about. This script answers the narrower question left over: whether a change depends on
# the patch level it happened to be tested at. Three builds of 3.14 are in play and none is another's copy --
# the image's 3.14.11, uv's managed 3.14.10, the runner's 3.14.4 -- so run it before merging anything that
# touches test ordering or a standard-library version.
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
