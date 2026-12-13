"""The files a search holds its works in, and how to read them.

A search writes one file of works per stage, in the order of STAGE_FILES. The searches of a
review share one set of work IDs (docs/adr/0002), so reading a search means reading the other
Searches in the same searches folder too: which folders those are is `doxo search_name`'s rule.

Reading is all this module does. It never writes a file, and it never decides which row of a
work speaks for it: that is `doxo work_ids`.
`doxo check` does not use this (docs/adr/0001).
"""
import glob
import json
import os
import pathlib

from doxo import search_name


def searches(search):
    """This **Search** and the Searches beside it in the same searches folder, in order of their names.

    Which folders are Searches is `doxo search_name`'s rule, the one a stage uses to find the folder a
    name says, so a stage never reads a folder no command will agree to name (bautheac/doxo#113). The
    given Search comes back as it was passed, because `doxo kept_rows` and `doxo shortlist` take it out
    of the list by comparing it with `==`, and a normalised copy of it never matches.
    """
    here = os.path.abspath(search)
    parent, own = os.path.dirname(here), os.path.basename(here)
    beside = [os.path.join(parent, name) for name in search_name.names(pathlib.Path(parent)) if name != own]
    return sorted([search, *beside], key=lambda p: os.path.basename(os.path.abspath(p)))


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
