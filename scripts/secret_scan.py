#!/usr/bin/env python3
"""Look for research credential values in git content. Prints variable names and paths, never values.

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml 'python3 scripts/secret_scan.py <sops file>'
      scans the staged content of every added or changed file (the pre-commit hook does this)
  ... 'python3 scripts/secret_scan.py <sops file> --history'
      scans every blob and commit message reachable from any ref

The variable names are read from the SOPS file, so a new secret is covered at once.
Exits 1 on a hit, 2 if it cannot check.
"""
import os, re, subprocess, sys

SHORT = 6  # shorter values (the Altero user ID) would match by chance


def git(*args, **kw):
    return subprocess.run(["git", *args], check=True, capture_output=True, **kw).stdout


def secrets(sops_file):
    with open(sops_file, encoding="utf-8") as f:
        names = [n for n in re.findall(r"^([A-Za-z_]\w*):", f.read(), re.M) if n != "sops"]
    unset = [n for n in names if n not in os.environ]
    if not names or unset:
        print(f"secret scan cannot run: not set in the environment: {unset or 'no names in ' + sops_file}")
        sys.exit(2)
    return {n: os.environ[n].encode() for n in names if len(os.environ[n]) >= SHORT}


def staged():
    """(label, content) for each file about to be committed."""
    paths = git("diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z").split(b"\0")
    for path in filter(None, paths):
        yield path.decode(errors="replace"), git("show", b":" + path)


def history():
    """(label, content) for each blob and commit reachable from any ref."""
    listed = git("rev-list", "--objects", "--all").splitlines()
    names = dict(line.partition(b" ")[::2] for line in listed)
    out = git("cat-file", "--batch", input=b"".join(sha + b"\n" for sha in names))
    at = 0
    while at < len(out):
        end = out.index(b"\n", at)
        sha, kind, size = out[at:end].split()
        body = out[end + 1:end + 1 + int(size)]
        at = end + int(size) + 2
        if kind == b"blob":
            yield f"{sha[:10].decode()} {names[sha].decode(errors='replace')}", body
        elif kind == b"commit":  # the message only: author lines hold addresses by design
            yield f"{sha[:10].decode()} commit message", body.partition(b"\n\n")[2]


def main():
    wanted = secrets(sys.argv[1])
    count, hits = 0, []
    for label, content in history() if "--history" in sys.argv else staged():
        count += 1
        hits += [f"{name} found in {label}" for name, value in wanted.items() if value in content]
    print("\n".join(hits) if hits else f"secret scan clean: {len(wanted)} values, {count} objects")
    sys.exit(1 if hits else 0)


if __name__ == "__main__":
    main()
