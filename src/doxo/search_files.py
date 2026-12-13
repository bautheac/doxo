"""The files a **Search** holds its works in, and how to read them.

A Search writes one file of works per stage, in the order of STAGE_FILES. The Searches of a
Review share one set of work IDs (docs/adr/0002), so reading a Search means reading the other
Searches in the same searches folder too: which folders those are is `doxo search_name`'s rule.

Reading is all this module does. It never writes a file, and it never decides which row of a
work speaks for it: that is `doxo work_ids`, which reads the order yielded here as the later stage
speaking for an ID's fields.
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


# The files of works in one Search, in the order of the stages that write them.
STAGE_FILES = ("works", "snowball-", "hand", "expand")


def file_order(path):
    """Sort key of a **Search**'s files, in the order of the stages that write them.

    A snowball file sorts by its round's number while that number fits the nine digits the key pads it
    to, so round 2 is read before round 10; a round of ten digits or more sorts as text, and a round that
    is not a number sorts by its name, after the numbered ones. The key stays a pair of stage and text,
    because `doxo kept_rows` compares it against the `(0, "")` it builds for the earliest. The whole name
    goes behind the padded number, which is what answers two names of one round (`snowball-1`,
    `snowball-01`) with two keys, sorted between themselves by name: `snowball-01` ahead of `snowball-1`.
    """
    name = os.path.basename(path)
    for stage, prefix in enumerate(STAGE_FILES):
        if not name.startswith(prefix):
            continue
        if prefix == "snowball-":
            number = name[len(prefix):].split(".", 1)[0]
            if number.isdecimal():
                return stage, f"{int(number):09d}{name}"
        return stage, name
    return len(STAGE_FILES), name


def works_file(path):
    """Whether this file of a **Search** holds its works: a file of one of the four kinds.

    The kind is what the name starts with, which is what `file_order` reads, so a name that only
    starts like one of them (`handwritten.jsonl`) answers yes. This is the one test both readers make.
    """
    return file_order(path)[0] < len(STAGE_FILES)


def rows_with_ids(search):
    """(file, row) for every row of the **Search**'s files that has an ID.

    The Search's files and not its works files only: `doxo shortlist` gathers a work's other rows this way,
    out of `included.jsonl` as out of the works, and hangs them on the row that work has in its Shortlist.
    """
    for path in sorted(glob.glob(f"{glob.escape(search)}/*.jsonl"), key=file_order):
        with open(path) as f:
            for r in map(json.loads, f):
                if r.get("id"):
                    yield path, r


def work_rows(search, before=None):
    """Every row of the **Search**'s works files, the file of each stage ahead of the file of the next.

    A file the Search does not hold gives no rows, and the records, lookups and shortlist files beside it are
    not works. Which are works is `works_file`, a prefix of the name, so a file that only starts like one of
    the four kinds (`handwritten.jsonl`) is read as that stage's. `before` names one of the four kinds without
    its extension and bounds the reading on `file_order`: the files that sort ahead of it are read whether or
    not it is on disk, so a stage about to write a file of its own can name it and read only what the earlier
    stages left. The bound is one of position and not of name, so a round written with a leading zero sorts
    ahead of the same round written plain and is read with it: `doxo snowball 1` now reads `snowball-01.jsonl`,
    which the rounds it used to name by number left out, along with `snowball-1.jsonl`.

    The order carries a rule, not only a reading: `doxo work_ids`'s `one_per_id` keeps the last row of each ID,
    so a row of a later stage speaks for that ID's fields, and a stage that hands those rows in another order
    asks the wrong one (bautheac/doxo#141).
    """
    limit = file_order(f"{before}.jsonl") if before is not None else None
    for path in sorted(glob.glob(f"{glob.escape(search)}/*.jsonl"), key=file_order):
        if not works_file(path):
            continue  # records, lookups, the shortlist: a Search's folder holds more than its works
        if limit is not None and file_order(path) >= limit:
            break
        with open(path) as f:
            yield from map(json.loads, f)
