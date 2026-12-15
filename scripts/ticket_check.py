#!/usr/bin/env python3
"""Read the tickets' file citations back from the tree and name the ones that no longer resolve.

Usage:
  python3 scripts/ticket_check.py [--state open] [--rev origin/main] [--limit 300]
      asks GitHub for the ticket bodies, so it stays out of scripts/check.sh: docs/development.md keeps
      every offline check free of the network. Run it after a merge wave, and before filing a new ticket.
Exits 1 when a citation names a path the revision does not hold, a line past a file's end, or a blank line,
2 when the tracker or the tree could not be read, which includes a list that came back at `--limit`: a
check over a truncated backlog prints no verdict, because the ticket it never read may be the stale one.

A merge wave moves lines, so a ticket filed in the morning can cite a blank line by the afternoon. The rule
in CODING_STANDARDS.md is to cite a symbol rather than a bare line; this finds the ones already filed by
number, and it is read-only, because a ticket body is the filer's record to edit.
"""
import argparse
import json
import re
import subprocess
import sys

CITED = re.compile(r"(?<![\w/.-])((?:src|tests|docs|scripts)/[\w./-]+?\.(?:py|md|sh|toml|txt))(?::(\d+))?")


def run(*args):
    return subprocess.run(args, capture_output=True, text=True)


def read_tickets(state, limit):
    """(number, body) for each issue in that state. Issues only, so a PR number cannot stand in."""
    asked = run("gh", "issue", "list", "--state", state, "--limit", str(limit), "--json", "number,body")
    if asked.returncode:
        print(f"ticket check cannot read the tracker: {asked.stderr.strip()}")
        sys.exit(2)
    return [(row["number"], row["body"] or "") for row in json.loads(asked.stdout)]


def read_tree(rev, paths):
    """The lines of each path at that revision, plus the set of files that revision holds."""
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


def stale_citations(rows, held, content, rev):
    """One line per citation that a reader cannot open on that revision."""
    found = []
    for number, body in rows:
        for match in CITED.finditer(body):
            path, line = match.group(1), match.group(2)
            if path not in held:
                found.append(f"#{number}: {path} is not a file on {rev}")
            elif line is None:
                continue
            elif content.get(path) is None:
                found.append(f"#{number}: {path} is listed on {rev} but unreadable there")
            elif int(line) > len(content[path]):
                found.append(f"#{number}: {path}:{line} is past the end of {len(content[path])} lines")
            elif not content[path][int(line) - 1].strip():
                found.append(f"#{number}: {path}:{line} is a blank line on {rev}")
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--state", default="open")
    parser.add_argument("--rev", default="origin/main")
    parser.add_argument("--limit", type=int, default=300)
    args = parser.parse_args()

    rows = read_tickets(args.state, args.limit)
    if len(rows) >= args.limit:
        print(f"ticket check cannot decide: {args.state} returned {len(rows)} tickets, which is --limit. "
              f"Raise --limit, because a ticket the list dropped may be the stale one.")
        sys.exit(2)

    held, content = read_tree(args.rev, {m.group(1) for _, body in rows for m in CITED.finditer(body)})
    stale = stale_citations(rows, held, content, args.rev)
    cited = sum(len(CITED.findall(body)) for _, body in rows)

    for line_out in stale:
        print(line_out)
    if stale:
        print(f"ticket check: {len(stale)} stale citations across {len(rows)} {args.state} tickets")
    else:
        print(f"ticket check clean: {cited} citations in {len(rows)} {args.state} tickets resolve on {args.rev}")
    sys.exit(1 if stale else 0)


if __name__ == "__main__":
    main()
