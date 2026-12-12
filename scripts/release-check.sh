#!/usr/bin/env bash
# Check that a release tag can be installed by a research project holding no credentials for this repository,
# which is the situation a consumer's CI is in. Run it before pushing a tag; CI runs it on every tag push.
# Usage: bash scripts/release-check.sh [tag, default $GITHUB_REF_NAME] [repository URL]
# Kept out of check.sh on purpose: README.md defines that file as every offline check, and this one asks GitHub.
# Exits 1 when the tag cannot be pinned as published, 2 when the check could not decide.
set -euo pipefail
cd "$(dirname "$0")/.."

repo=${2:-https://github.com/bautheac/doxo.git}
tag=${1:-${GITHUB_REF_NAME:-}}
if [[ -z $tag ]]; then
  echo "No tag to check. Pass one: bash scripts/release-check.sh v0.1.2" >&2
  exit 2
fi

# The empty credential.helper is the whole check: without it this machine's own helper signs the request, and
# a repository a consumer cannot read answers as though it could. GIT_TERMINAL_PROMPT=0 turns a credential
# demand into the failure below instead of a prompt, which is what a consumer's runner reports.
if ! listing=$(GIT_TERMINAL_PROMPT=0 git -c credential.helper= ls-remote --tags "$repo" \
  "refs/tags/$tag" "refs/tags/$tag^{}" 2>&1); then
  if [[ $listing == *"could not read Username"* || $listing == *"could not read Password"* ||
    $listing == *"Authentication failed"* || $listing == *"terminal prompts disabled"* ]]; then
    printf '%s cannot be read without credentials, so a project that pins %s cannot install it.\n' \
      "$repo" "$tag" >&2
    echo 'Make the repository readable without a login, then re-run this script.' >&2
    printf '%s\n' "$listing" >&2
    exit 1
  fi
  printf 'Cannot decide about %s at %s: the repository did not answer.\n%s\n' "$tag" "$repo" "$listing" >&2
  exit 2
fi

# Exact ref names, not a `v0.1.1*` glob: a glob lets v0.1.10 stand in for a v0.1.1 nobody pushed.
tag_sha=$(printf '%s\n' "$listing" | awk -v ref="refs/tags/$tag" '$2 == ref { print $1 }')
peeled=$(printf '%s\n' "$listing" | awk -v ref="refs/tags/$tag^{}" '$2 == ref { print $1 }')
if [[ -z $tag_sha ]]; then
  printf '%s is not on %s. Push it: git push origin %s\n' "$tag" "$repo" "$tag" >&2
  exit 1
fi
commit=${peeled:-$tag_sha} # a lightweight tag has no peeled line, so its own object is the commit

main_ref=
for candidate in refs/remotes/origin/main refs/heads/main; do
  if git show-ref --verify -q "$candidate" 2>/dev/null; then
    main_ref=$candidate
    break
  fi
done
if [[ -z $main_ref ]]; then
  echo "This clone has no main to check $tag against. Fetch it: git fetch origin main" >&2
  echo 'In CI, actions/checkout needs fetch-depth: 0 to have refs/remotes/origin/main.' >&2
  exit 2
fi
if ! git cat-file -e "$commit^{commit}" 2>/dev/null; then
  printf '%s resolves to %s, which this clone does not have.\n' "$tag" "$commit" >&2
  echo "Fetch it: git fetch origin $tag" >&2
  exit 2
fi

if ! git merge-base --is-ancestor "$commit" "$main_ref"; then
  printf '%s points at %s, which %s does not contain.\n' "$tag" "$commit" "$main_ref" >&2
  echo 'Merge that commit into main, or move the tag to a commit main has, then re-run this script.' >&2
  exit 1
fi

echo "release check ${tag}: what it proved"
echo "  anonymous read: ls-remote with no credential helper lists ${repo}"
echo "  tag pushed:     refs/tags/${tag} -> ${tag_sha}"
echo "  resolves to:    ${commit}"
echo "  on main:        ${commit} is contained in ${main_ref} ($(git rev-parse --short "$main_ref"))"
