#!/usr/bin/env bash
# Check that a release tag can be installed by a research project holding no credentials for this repository,
# which is the situation a consumer's CI is in. Run it before pushing a tag; CI runs it on every tag push.
# Usage: bash scripts/release-check.sh [tag, default $GITHUB_REF_NAME] [repository URL]
# Kept out of check.sh on purpose: docs/development.md defines that file as every offline check, and this one asks GitHub.
# Exits 1 when the tag cannot be pinned as published or declares another version, 2 when the check could not decide.
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

repo=${2:-https://github.com/bautheac/doxo.git}
tag=${1:-${GITHUB_REF_NAME:-}}
if [[ -z $tag ]]; then
  echo "No tag to check. Pass one: bash scripts/release-check.sh v0.1.2" >&2
  exit 2
fi

# Seven sources of authority have to be excluded for this to be the read a consumer makes, and clearing the
# obvious one is not enough on its own. `credential.helper` signs the request with this machine's login.
# `http.<url>.extraheader` is a header rather than a credential, and it is what `actions/checkout` writes into
# `.git/config` when it persists the job token, so clearing the helper leaves that header attached -- and
# GIT_CONFIG_NOSYSTEM or GIT_CONFIG_GLOBAL cannot reach it, because that file is local to the clone; `ls-remote`
# on a URL needs no repository, so asking from a folder outside the clone drops it. `GIT_ASKPASS` and
# `SSH_ASKPASS` are what git falls back to once the helper is empty, and GIT_TERMINAL_PROMPT=0 only stops it
# asking on a terminal. Git also reads config from the environment (GIT_CONFIG_COUNT with its
# GIT_CONFIG_KEY_n/GIT_CONFIG_VALUE_n pairs, and GIT_CONFIG_PARAMETERS, which `git -c` exports to children), and
# a GIT_DIR points it back at the clone's own config from any folder, so those are unset too. libcurl reads
# $HOME/.netrc on its own and answers a 401 with it whatever git's settings say, so HOME is the empty scratch
# folder. The scratch folder may sit inside a repository when TMPDIR points into one, so GIT_CEILING_DIRECTORIES
# stops git walking up to that repository's config. A private repository then answers the way it answers to
# nobody, instead of opening for a token a consumer's runner does not have.
probe_repo() {
  ( cd "$scratch" && env -u GIT_DIR -u GIT_CONFIG_COUNT -u GIT_CONFIG_PARAMETERS HOME="$scratch" \
      GIT_CEILING_DIRECTORIES="$(dirname "$scratch")" GIT_TERMINAL_PROMPT=0 GIT_ASKPASS= SSH_ASKPASS= \
      GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
      git -c credential.helper= ls-remote --tags "$@" )
}

if ! listing=$(probe_repo "$repo" "refs/tags/$tag" "refs/tags/$tag^{}" 2>&1); then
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

# PyPI takes the version from pyproject.toml, not from the tag, and never takes a version twice. A tag
# whose commit declares another version would publish under the wrong number, so the two must agree.
declared=$(git show "$commit:pyproject.toml" | sed -n 's/^version = "\(.*\)"$/\1/p' | head -1)
if [[ $declared != "${tag#v}" ]]; then
  printf '%s declares version %s in pyproject.toml, not %s.\n' "$tag" "${declared:-none}" "${tag#v}" >&2
  echo 'Release the version first (pyproject.toml, uv.lock, README), then tag that commit.' >&2
  exit 1
fi

# The probe above never reads these, so naming them here is what makes an inherited token visible in the log
# rather than silently deciding whether the check meant anything.
inherited=$(git config --get-regexp '^http\..*\.extraheader' 2>/dev/null | head -1 || true)

echo "release check ${tag}: what it proved"
echo "  anonymous read: ls-remote with no credential helper, no extraheader, no config files or config env, no netrc, no askpass lists ${repo}"
[[ -z $inherited ]] || echo "                (this clone carries ${inherited%% *} on its own, which the probe excluded)"
echo "  tag pushed:     refs/tags/${tag} -> ${tag_sha}"
echo "  resolves to:    ${commit}"
echo "  on main:        ${commit} is contained in ${main_ref} ($(git rev-parse --short "$main_ref"))"
echo "  version:        pyproject.toml at ${commit:0:7} declares ${declared}"
