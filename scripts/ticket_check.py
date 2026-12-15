#!/usr/bin/env python3
"""Read the tickets' file citations back from the tree and name the ones that no longer resolve.

Usage:
  python3 scripts/ticket_check.py [--state open] [--rev origin/main]
      asks GitHub for the ticket bodies, so it stays out of scripts/check.sh: docs/development.md keeps
      every offline check free of the network. Run it after a merge wave, and before filing a new ticket.
Exits 1 when a citation names a path the revision does not hold, a line past a file's end, or a blank line,
2 when the tracker or the tree could not be read.

A merge wave moves lines, so a ticket filed in the morning can cite a blank line by the afternoon. The rule
in CODING_STANDARDS.md is to cite a symbol rather than a bare line; this is what finds the ones already filed
by number, and it is read-only: it repairs nothing, because a ticket body is the filer's record to edit.
"""
import argparse
import json
import re
import subprocess
import sys

CITED = re.compile(r"(?<![\w/.-])((?:src|tests|docs|scripts)/[\w./-]+?\.(?:py|md|sh|toml|txt))(?::(\d+))?")


def run(*args):
    return subprocess.run(args, capture_output=True, text=True)


def titles(state):
    """(number, body) for each issue in that state, issues only, so a PR number cannot stand in."""
    asked = run("gh", "issue", "list", "--state", state, "--json", "number,body")
    if asked.returncode:
        print(f"ticket check cannot read the tracker: {asked.stderr.strip()}")
        sys.exit(2)
    return [(row["number"], row["body"] or "") for row in json.loads(asked.stdout)]


def at_revision(rev, paths):
    """The lines of each path at that revision, or None where the revision holds no such file."""
    listed = run("git", "ls-tree", "-r", "--name-only", rev)
    if listed.returncode:
        print(f"ticket check cannot read the tree at {rev}: fetch it first.")
        sys.exit(2)
    held = set(listed.stdout.splitlines())
    content = {}
    for path in paths:
        shown = run("git", "show", f"{rev}:{path}")
        content[path] = shown.stdout.splitlines() if not shown.returncode else None
    return held, content


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--state", default="open")
    parser.add_argument("--rev", default="origin/main")
    args = parser.parse_args()

    rows = titles(args.state)
    cited = [(num, match) for num, body in rows for match in CITED.finditer(body)]
    held, content = at_revision(args.rev, {m.group(1) for _, m in cited})

    stale = []
    for num, match in cited:
        path, line = match.group(1), match.group(2)
        if path not in held:
            stale.append(f"#{num}: {path} is not a file on {args.rev}")
        elif line is None:
            continue
        elif content[path] is None:
            stale.append(f"#{num}: {path} is on {args.rev} but unreadable there")
        elif int(line) > len(content[path]):
            stale.append(f"#{num}: {path}:{line} is past the end of {len(content[path])} lines")
        elif not content[path][int(line) - 1].strip():
            stale.append(f"#{num}: {path}:{line} is a blank line on {args.rev}")

    for line_out in stale:
        print(line_out)
    if stale:
        print(f"ticket check: {len(stale)} stale citations across {len(rows)} {args.state} tickets")
    else:
        print(f"ticket check clean: {len(cited)} citations in {len(rows)} {args.state} tickets resolve on {args.rev}")
    sys.exit(1 if stale else 0)


if __name__ == "__main__":
    main()
