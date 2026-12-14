"""`doxo status`: where each **Search** of the **Review** stands, and the one step to run next.

A researcher or their agent reads this instead of memorising the stage order. `doxo --help` lists the stages;
docs/reference.md's "Starting a new Search" is the order they run in, which is not quite the list order
because `doxo add` runs before `doxo expand`. The report follows that order, so its `next:` line is the step
the flow says is owed rather than the next row of the help.

Every answer comes from a file: the **Search**'s own folder, and the bibliography the **Review** config names.
Nothing here asks a **Source** and nothing here is written, which is what makes the command safe at any moment,
including inside CI beside `doxo check`. It says what the files are, not whether they agree with each other:
`doxo check` is the gate for that.

`Standing` is the whole report shape, and it is what `--json` (bautheac/doxo#175) will serialise and what the
missing-credentials section (bautheac/doxo#176) will add a field to: `todo` names the step `next` recommends --
a stage, or one of the two steps a person does by hand -- so a reader that needs the step rather than its
sentence does not derive it a second time.
"""
import argparse
import glob
import os
from typing import NamedTuple

from doxo import search_files, shortlist
from doxo.kept_rows import work_id
from doxo.review import find
from doxo.work_ids import WorkIds

# What a **Review** with no **Search** in it is told to run. No stage writes a Search definition: `doxo
# new-search` is the setup command that does, and it is the next ticket after this one (bautheac/doxo#160).
NEW_SEARCH = "doxo new-search <query>"

# The screen the count is taken from and the file the next step names: the authoritative one, which `doxo add`
# trusts and `doxo screen --accept` appends an agent's decisions into (bautheac/doxo#178, bautheac/doxo#179).
# A Search whose only decisions sit in screening-snowball-*.txt or the rescreen files still owes every line of
# this one, and this command says so rather than hiding it.
DECISIONS = "screening_decisions.txt"

# The seed list a snowball round reads, written by hand from the decisions above (docs/reference.md,
# "Starting a new Search", step 3). Only the first round is a step of the flow, so only it is asked for.
SEEDS = "seeds-1.txt"

# The one file of the report that does not sit in the Search's folder: `doxo bibliography` writes the
# bibliography the Review config names, for every Search of the Review at once.
REVIEW = "<the file doxo.toml names as bibliography>"

# Each stage of the flow, and the file in the Search's folder that shows it produced its output, in the order
# docs/reference.md's "Starting a new Search" runs them -- which is not `doxo --help`'s order, because `doxo add`
# runs before `doxo expand`. A `*` is a set of files rather than one: the rounds of `doxo snowball`.
#
# Five stages are absent, for want of a file that shows them: `doxo access` adds its two fields to the file
# `doxo add` writes, `doxo inbox` files PDFs where `doxo versions` files PDFs, `doxo sync` writes to the library
# rather than to the Review, and `doxo agreement` and `doxo check` write nothing at all. Those five are never
# listed as run, and the report ends by pointing at `doxo sync --dry-run`. A ticket that adds a stage adds its
# output file here too, and its row to the flow in `standing` below.
OUTPUT = (
    ("search", "records.jsonl"),
    ("dedupe", "works.jsonl"),
    ("snowball", "snowball-*.jsonl"),
    ("add", "included.jsonl"),
    ("expand", "expand.jsonl"),
    ("versions", "versions.tsv"),
    ("bibliography", REVIEW),
)

# The PDFs `doxo versions` ends by telling the researcher to download by hand, which `doxo inbox` files under
# their work IDs. While one of these is still lying there, `doxo inbox` is the step owed.
WAITING = "fulltext/inbox/*.pdf"

# The table above, asked by stage name.
FILES = dict(OUTPUT)


class Standing(NamedTuple):
    """One **Search**, as its files state where it stands.

    `done` names the stages of it whose output file is there, in the order the flow runs them; `unscreened`
    holds the First ID of every **Work** with no line in `screening_decisions.txt`; `todo` is the step `next`
    recommends and `next` the sentence printed after `next: `. `todo` is a stage name -- one `doxo --help` lists
    -- for a step a command answers, and `screen` or `seeds` for one of the two steps a person does by hand,
    which have no command to run and so no credential to wait on.
    """

    name: str  # the Search's folder name, which is exactly what a stage takes on the command line
    done: tuple
    unscreened: tuple
    todo: str
    next: str


class Step(NamedTuple):
    """One step of the flow: what to call it, whether it is still owed, and what to tell a reader to run."""

    name: str
    owed: bool
    next: str


def ran(stage, search, review):
    """Whether the file OUTPUT names for this stage is where that file sits.

    A stage the table leaves out has no file that shows it ran, so the answer for it is never yes. A pattern here
    is matched below a folder `doxo.toml` names, so the folder is escaped first: a **Review** cloned into a path
    with brackets would otherwise have its own **Search** read as pattern syntax.
    """
    output = FILES.get(stage)
    if output is None:
        return False
    if output == REVIEW:
        return review.bibliography.exists()
    return bool(glob.glob(os.path.join(glob.escape(search), output)))


def decisions(search):
    """{work ID: decision} for each line of the **Search**'s own `screening_decisions.txt`.

    The same reading `doxo add` makes of the same file: a line needs two words, a `#` line decides nothing, the
    last line for an ID is the one that counts, and an unresolved **Work** may be spelled "unc". A file with no
    lines -- and one that is not there -- says nothing about anything.
    """
    path = os.path.join(search, DECISIONS)
    said = {}
    if not os.path.exists(path):
        return said
    with open(path, encoding="utf-8") as f:
        for line in f:
            words = line.split()
            if len(words) < 2 or line.startswith("#"):
                continue
            said[work_id(words[0])] = "unres" if words[1] in ("unc", "unres") else words[1]
    return said


def held_works(search, ids):
    """The First ID of every **Work** the **Search**'s files hold.

    `doxo search_files`'s four works files, and no others: the **Records** are not **Works**, and neither is
    the **Shortlist**. `doxo work_ids` settles which IDs are one **Work**, since a **Work** given a second ID by
    a later stage is still the one Work its screen was written for.
    """
    return {ids.first(row["id"]) for row in ids.one_per_work(list(search_files.work_rows(search)))}


def rows_of(search):
    """Every row of the **Search**'s **Shortlist**, as `doxo add` wrote it. A new **Search** has no file."""
    return shortlist.read(search) if os.path.exists(shortlist.path(search)) else []


def standing(search, review):
    """Where one **Search** stands, in the order docs/reference.md runs the stages.

    `search` is the folder `doxo.review.Review.all_searches` hands back and `review` the **Review** holding it.
    A file the researcher writes is named by the whole path doxo finds it at, as a stop line names a file: the
    recommendation reaches the right folder whichever folder the command was run from.
    """
    name = os.path.basename(os.path.abspath(search))
    ids = WorkIds.of(search)
    said = decisions(search)
    # A screen may name any one of a Work's IDs, and `doxo add` counts its decision for the whole Work, so the
    # difference below is settled on First IDs on both sides.
    unscreened = tuple(sorted(held_works(search, ids) - {ids.first(wid) for wid in said}))
    listed = rows_of(search)
    waiting = glob.glob(os.path.join(glob.escape(search), WAITING))
    snowballed = ran("snowball", search, review)

    # The Works the screen marks "inc" or "unres" are the ones `doxo add` owes a row for, so a row missing from
    # the Shortlist puts `doxo add` back as the next step: that is how the second screening round after
    # `doxo expand` reaches a researcher (docs/reference.md, "Starting a new Search", step 5).
    owed = {ids.first(wid) for wid, decision in said.items() if decision in ("inc", "unres")}
    have = {ids.first(row["id"]) for row in listed}
    # `doxo access` looks at one row per Work of the Shortlist and at no excluded one, so only those rows can
    # leave it owed. A row answered "none found" is settled: that is a real answer, and asking again costs a
    # request on every run for the same sentence.
    unlooked = (row for row in ids.one_per_work(listed) if not shortlist.excluded(row))
    steps = (
        Step("search", not ran("search", search, review), f"doxo search {name}"),
        Step("dedupe", not ran("dedupe", search, review), f"doxo dedupe {name}"),
        Step("screen", bool(unscreened), f"screen {len(unscreened)} works into {os.path.join(search, DECISIONS)}"),
        Step("seeds", not snowballed and not os.path.exists(os.path.join(search, SEEDS)),
             f"write the included ids of {name} into {os.path.join(search, SEEDS)}"),
        Step("snowball", not snowballed, f"doxo snowball {name} 1 {os.path.join(search, SEEDS)}"),
        Step("add", not owed <= have, f"doxo add {name}"),
        Step("expand", not ran("expand", search, review), f"doxo expand {name}"),
        Step("access", any(not row.get("access_route") for row in unlooked), f"doxo access {name}"),
        Step("versions", not ran("versions", search, review), f"doxo versions {name}"),
        Step("inbox", bool(waiting), f"doxo inbox {name}"),
        Step("bibliography", not ran("bibliography", search, review), "doxo bibliography"),
        Step("sync", True, "doxo sync --dry-run"),  # no file of the Review shows the library, so this is always owed
    )
    todo = next(step for step in steps if step.owed)
    done = tuple(stage for stage, _ in OUTPUT if ran(stage, search, review))
    return Standing(name, done, unscreened, todo.name, todo.next)


def report(review):
    """Where each **Search** of the **Review** stands, earliest first, as its own files state it."""
    for search in review.all_searches():
        yield standing(search, review)


def main(argv):
    """Print where each **Search** of the **Review** of the current folder stands. Asks nothing, writes nothing."""
    parser = argparse.ArgumentParser(
        prog="doxo status",
        description="Report where each Search of the Review stands: the stages whose output files are there, the "
                    "works with no line in screening_decisions.txt, and the one step to run next. Reads this "
                    "folder's files and nothing else: it asks no source and writes no file, so it is always safe "
                    "to run. With no Search yet it points at doxo new-search.",
    )
    parser.parse_args(argv)  # the Review and its Searches come from doxo.toml, never from the command line
    review = find()
    review.stop_if_unusable("searches", "bibliography")  # the two places every line below is read from
    searches = list(report(review))
    if not searches:
        print(f"no Search in {review.searches}: run {NEW_SEARCH} to start one, then doxo status again")
        return
    for one in searches:
        if one is not searches[0]:
            print()
        print(f"{one.name}:")
        print(f"  stages run: {', '.join(one.done) if one.done else 'none'}")
        print(f"  unscreened: {len(one.unscreened)} works with no line in {DECISIONS}")
        print(f"  next: {one.next}")
