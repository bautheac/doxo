#!/usr/bin/env python3
"""Read the tickets' file citations back from the tree and name the ones that no longer resolve.

Usage:
  python3 scripts/ticket_check.py [--state open] [--rev origin/main] [--limit 300]
      asks GitHub for the ticket bodies, so it stays out of scripts/check.sh: docs/development.md keeps
      every offline check free of the network. Run it after a merge wave, and before filing a new ticket.
Exits 1 when a citation names a path its revision does not hold, a line past a file's end, or a blank line,
2 when the tracker or the tree could not be read, which includes a list that came back at `--limit`: a
check over a truncated backlog prints no verdict, because the ticket it never read may be the stale one.

Two shapes are read as written rather than as broken. A path qualified with a revision, which is the form
CODING_STANDARDS.md recommends, is resolved at that revision instead of at `--rev`, so a citation to a file this
repository deleted stays true and a wrong one still gets named. A path inside a fenced code block is a quotation
and not a claim, because a ticket about citation rot has to print the dead path it is about. Inline code spans stay
citations: a check that skipped them would read almost nothing. A path held by another repository must carry that
repository's name, since a bare path is read against this tree and this repository has deleted files another
project still holds.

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
QUALIFIED = re.compile(r"([\w][\w.^~/@-]*):$")
FENCE_LINE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*(\S[^\n]*)?$")
UNRESOLVED = object()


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


def unquoted(body):
    """The prose of a ticket body, with every fenced block cut out.

    Delimiters are read line by line rather than counted: a run of three or more backticks or tildes opens a block
    that only a run of the same character, at least as long and carrying no info string, closes. A ticket quoting
    Markdown that itself contains a fence is the reason. Counting occurrences instead leaves prose after the closing
    fence unchecked, and a citation the tool never read is the defect this script exists to name. Space or a tab
    after a delimiter belongs to the fence rather than to an info string, and line endings are dropped before
    matching, so a body saved with CRLF still closes its blocks. A backtick opener takes no backtick inside its info
    string, so a line that begins with an inline span stays prose rather than opening a block that never closes. An
    indented code block is not recognized, so a dead path indented four spaces reads as a citation: that reports too
    much, which is the safe direction for a check whose silence is the failure it was written against. So is the last
    rule: a block still open at the end of the body means the pair was never a quotation, because a delimiter riding
    inside a list marker or a blockquote prefix is invisible here, and the whole body is read rather than the tail
    dropped.
    """
    prose = []
    block = None
    for line in body.splitlines():
        mark = FENCE_LINE.match(line)
        if mark is None:
            if block is None:
                prose.append(line)
            continue
        delimiter, info = mark.group(1), mark.group(2)
        if block is not None:
            if info is None and delimiter[0] == block[0] and len(delimiter) >= block[1]:
                block = None
        elif delimiter[0] == "`" and info is not None and "`" in info:
            prose.append(line)
        else:
            block = (delimiter[0], len(delimiter))
    if block is not None:
        return [body]
    return ["\n".join(prose)]


def revision_before(segment, start):
    """The revision a `git show <rev>:<path>` citation names, or None when the path stands alone."""
    named = QUALIFIED.search(segment[:start])
    return named.group(1) if named else None


def rev_reader():
    """A reader for revision-qualified citations, asking git once per revision and once per path.

    It answers UNRESOLVED for a token that names no commit here, which sends the citation back to `--rev`. The
    lookbehind in CITED lets any colon through, so `note:src/x.py` is prose about a path, not a claim about a
    revision, and treating a stray colon as a revision would invent findings the reader cannot act on.
    """
    commits = {}
    content = {}

    def at(revision, path):
        if revision not in commits:
            checked = run("git", "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}")
            commits[revision] = not checked.returncode
        if not commits[revision]:
            return UNRESOLVED
        if (revision, path) not in content:
            shown = run("git", "show", f"{revision}:{path}")
            content[(revision, path)] = shown.stdout.splitlines() if not shown.returncode else None
        return content[(revision, path)]

    return at


def citations(rows):
    """Every citation in those bodies as (number, the unquoted segment it sits in, the match)."""
    for number, body in rows:
        for segment in unquoted(body):
            for match in CITED.finditer(segment):
                yield number, segment, match


def stale_citations(rows, held, content, rev, at=None):
    """One line per citation that a reader cannot open at the revision it names."""
    found = []
    for number, segment, match in citations(rows):
        path, line = match.group(1), match.group(2)
        revision = revision_before(segment, match.start())
        lines = at(revision, path) if revision and at else UNRESOLVED
        if lines is UNRESOLVED:
            where, shown = rev, path
            if path not in held:
                found.append(f"#{number}: {path} is not a file on {rev}")
                continue
            lines = content.get(path)
        else:
            where, shown = revision, f"{revision}:{path}"
            if lines is None:
                found.append(f"#{number}: {shown} is not a file at {revision}")
                continue
        if line is None:
            continue
        if lines is None:
            found.append(f"#{number}: {shown} is listed on {where} but unreadable there")
        elif int(line) > len(lines):
            found.append(f"#{number}: {shown}:{line} is past the end of {len(lines)} lines")
        elif not lines[int(line) - 1].strip():
            found.append(f"#{number}: {shown}:{line} is a blank line on {where}")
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

    claims = list(citations(rows))
    held, content = read_tree(args.rev, {match.group(1) for _, _, match in claims})
    stale = stale_citations(rows, held, content, args.rev, rev_reader())
    cited = len(claims)

    for line_out in stale:
        print(line_out)
    if stale:
        print(f"ticket check: {len(stale)} stale citations across {len(rows)} {args.state} tickets")
    else:
        print(f"ticket check clean: {cited} citations in {len(rows)} {args.state} tickets resolve on {args.rev}")
    sys.exit(1 if stale else 0)


if __name__ == "__main__":
    main()
