"""The files a search holds its works in, and how to read them.

A search writes one file of works per stage, in the order of STAGE_FILES. The searches of a
review share one set of work IDs (docs/adr/0002), so reading a search means reading the
`search-*` folders beside it too.

Reading is all this module does. It never writes a file, and it never decides which row of a
work speaks for it: that is `doxo kept_rows`.
`doxo check` does not use this (docs/adr/0001).
"""
import glob
import json
import os


def searches(search):
    """This search folder and the search-* folders beside it, in order of their names."""
    here = os.path.abspath(search)
    beside = glob.glob(os.path.join(glob.escape(os.path.dirname(here)), "search-*", ""))
    others = [p.rstrip(os.sep) for p in beside if p.rstrip(os.sep) != here]
    return sorted([search, *others], key=lambda p: os.path.basename(os.path.abspath(p)))


# The files of works in one search, in the order of the stages that write them.
STAGE_FILES = ("works", "snowball-", "hand", "expand")


def file_order(path):
    """Sort key of a search's files, in the order of the stages that write them."""
    name = os.path.basename(path)
    return next((i for i, s in enumerate(STAGE_FILES) if name.startswith(s)), len(STAGE_FILES)), name


def rows_with_ids(search):
    """(file, row) for every row of the search's files that has an ID."""
    for path in sorted(glob.glob(f"{glob.escape(search)}/*.jsonl"), key=file_order):
        with open(path) as f:
            for r in map(json.loads, f):
                if r.get("id"):
                    yield path, r
