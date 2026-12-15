"""`doxo status`: where each **Search** of the **Review** stands, and the one step to run next.

A researcher or their agent reads this instead of memorising the stage order. `doxo --help` lists the stages;
docs/reference.md's "Starting a new Search" is the order they run in, which is not quite the list order because
`doxo add` runs before `doxo expand`. The report follows that order, so its `next:` line is the step the flow
says is owed rather than the next row of the help.

Every answer comes from a file: the **Search**'s own folder, the bibliography the **Review** config names, and --
for which keys the next step still waits on -- the researcher's credentials file, read for names through
`doxo.credentials` and never printed. Nothing here asks a **Source** and nothing here is written, which is what
makes the command safe at any moment, including inside CI beside `doxo check`. It says what the files are, not
whether they agree with each other: `doxo check` is the gate for that.

The recommendation is bounded by what can actually run. An agent obeys this line, so a command that crashes on
the state reported, or that changes nothing and so comes back forever, defeats the command: hence the two rules
in `standing` below -- a step is offered only when the files it opens are there, and it is judged owed by what
the stage will read rather than by what one file holds. Each command step is held as the words of that command and
printed with `shlex.join`, so the line is one a researcher can paste back with a space anywhere in the path.
Because an agent obeys the line, the other half of the rule is which steps do **not** carry a command: three of
them belong to a person, and they are stated as sentences with `argv` left empty, so nothing running this report
takes a judgment call for a human being as a step of its own.

`Standing` is the whole report shape, and it is what `--json` (bautheac/doxo#175) serialises: `todo` names the
step `next` recommends -- a stage, or one of the three hand steps: the screening, the seed list, and the
acceptance of an agent's draft (bautheac/doxo#180) -- so a reader that needs the step rather than its sentence
does not derive it a second time, and `argv` is a command step's command as a list, which is what an agent should
be given: no shell, no quoting, no way to split a path in the wrong place. `argv` is empty for a hand step, which
is how the document says a step is not the reader's to run. Accepting a draft is the clearest case for it: the
agent that judged those **Works** is the one party that must not carry them into the file the run trusts, so the
words go in the sentence and no list, whatever else the reader is allowed to do with the rest. `missing_keys` is
the same step's answer to what it still waits on (bautheac/doxo#176), so a key is set before a run stops for it
rather than after. The text report prints nothing for both of its answers -- no command, and a command that needs
no key -- so `--json` is where `None` and `()` stay apart: `null` for a step with no command, `[]` for a command
that stops for nothing. `unaccepted` (bautheac/doxo#180) counts the agent lines `doxo screen --accept` brings
into the human file, which is nothing for a draft holding a line that command refuses, so a report never
recommends a run that changes no file. It is the one place a reader learns that count when it is zero.
"""
import argparse
import ast
import glob
import json
import os
import shlex
from importlib.resources import files
from typing import NamedTuple

from doxo import credentials, search_files, shortlist
from doxo.cli import command_module
from doxo.kept_rows import RANK, work_id
from doxo.review import find
from doxo.work_ids import WorkIds

# What a **Review** with no **Search** in it is told to run: the setup command that writes a Search definition
# and its folder (bautheac/doxo#160). No stage does that, and no search-* folder of its own makes a Search.
NEW_SEARCH = "doxo new-search <query>"

# The command a researcher runs to put one key where doxo reads it (bautheac/doxo#159), named with a placeholder
# the way `doxo --help` names an argument: the report names the keys it is missing, and this is what to do with
# each of them. No value is ever printed beside a name, and none is needed to say how to set it.
KEYS_TO_SET = "doxo keys set <name>"

# The version of the `--json` document (bautheac/doxo#175), printed first so a reader knows which shape it holds
# before it reads anything else. A field is added by raising this number, never by changing what one means: an
# agent acts on this output, and a silent change of shape is an action taken on the wrong field.
FORMAT = 2

# The screen the `unscreened` count is taken from, and the file the next step names: the authoritative one, which
# `doxo add` trusts and `doxo screen --accept` appends an agent's decisions into (bautheac/doxo#178). That count
# is against this file alone, as its line says. The next step and the `unaccepted` count below are decided over
# every file in the list instead, because that is what a run acts on, and the two differ.
DECISIONS = "screening_decisions.txt"

# The other screens `doxo add` reads, in the order it reads them: the rounds it globs between the first and the
# last two (add.py builds the same list from the same shapes). The last file naming a Work replaces the earlier
# line, and between the IDs of one Work `inc` beats `unres` beats `exc`, so the decision a run acts on is not
# always the one in the authoritative file. A test runs the real `doxo add` against such a disagreement, so the
# reading here cannot drift from the stage it describes without a gate going red.
ROUNDS = "screening-snowball-*.txt"
LATER = ("screening-rescreen.txt", "screening-extra.txt")

# The agent **Screener**'s own screen: a proposal no stage reads until a person takes it up with
# `doxo screen --accept` (bautheac/doxo#178). It is not one of the screens above, and never becomes one: `add`
# builds the **Shortlist** without it, so an agent's judgment reaches a **Work** only through the human file.
# The name is `doxo screen`'s own (`screen.AGENT`), written again here because this module is the one that file's
# reader imports, so it cannot import back. One test runs the stage against the count below, which is what stops
# the two spellings from drifting apart in peace.
AGENT = "screening-agent.txt"

# The token `doxo screen --accept` puts after a line it takes up, and never in its place: `screen.MARKER`,
# spelled again here for the same reason as the file above, and pinned the same way -- by running the command.
MARKER = "agent"

# The seed list a snowball round reads, written by hand from the decisions above (docs/reference.md,
# "Starting a new Search", step 3). Only the first round is a step of the flow, so only it is asked for.
SEEDS = "seeds-1.txt"

# The file a person writes entries into beside a **Search**, which `doxo bibliography` folds into the export: the
# only other input that bibliography reads besides the **Shortlist**s, and one no stage ever rewrites.
MANUAL = "manual.bib"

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
# listed as run. A ticket that adds a stage adds its output file here too, and its row to the flow in `standing`.
OUTPUT = (
    ("search", "records.jsonl"),
    ("dedupe", "works.jsonl"),
    ("snowball", "snowball-*.jsonl"),
    ("add", "included.jsonl"),
    ("expand", "expand.jsonl"),
    ("versions", "versions.tsv"),
    ("bibliography", REVIEW),
)

# The folder `doxo versions` ends by telling the researcher to download by hand into, and the marker every PDF
# starts with: `doxo inbox` files what it finds there under its work IDs, and an entry it cannot read stays.
INBOX = "fulltext/inbox/*"
PDF_MAGIC = b"%PDF"
PDF_TRAILER = b"%%EOF"

# The table above, asked by stage name.
FILES = dict(OUTPUT)


class Standing(NamedTuple):
    """One **Search**, as its files state where it stands.

    `done` names the stages of it whose output file is there, in the order the flow runs them; `unscreened`
    holds the First ID of every **Work** with no line in `screening_decisions.txt`; `todo` is the step `next`
    recommends, `next` the sentence printed after `next: `, and `argv` that step's command as words. `todo` is a
    stage name -- one `doxo --help` lists -- for a step a command answers, and `screen`, `seeds` or `accept` for
    one of the three steps a person does by hand, which have no command to run and so no credential to wait on: for
    those three, and for a **Review** with nothing runnable yet, `argv` is empty and only `next` says anything.
    `accept` is a hand step even though a command exists to do it (`doxo screen --accept`), because whose judgment
    it takes is the question, and an agent reading this document is not allowed to answer it for a person.
    `missing_keys` is what that command stops for and nothing sets -- `None` for a step with no command at all,
    which waits on no key, so a reader can tell it from a command that asked for keys and already has them.
    `unaccepted` counts the lines of the agent **Screener**'s draft that `doxo screen --accept` appends, and is the
    number the `accept` step is owed for: a draft holding a line that command will not mark counts as nothing
    waiting, because that run writes nothing at all.
    """

    name: str  # the Search's folder name, which is exactly what a stage takes on the command line
    done: tuple
    unscreened: tuple
    todo: str
    next: str
    argv: tuple = ()  # what `next` was made from, for a reader that should not have to split a shell line
    missing_keys: tuple | None = None  # the credentials `argv` stops without; None where it is no command at all
    unaccepted: int = 0  # lines of the agent screen `doxo screen --accept` appends, the count the accept step owes


class Step(NamedTuple):
    """One step of the flow: what to call it, whether it is owed, and whether the files on disk let its command
    run at all. A step that cannot run is passed over, never recommended.

    A step a command answers is held as `argv`, the words of that command, and printed as `shlex.join(argv)`: a
    **Review** folder may hold a space, and a path interpolated raw into a line splits into the wrong words when
    someone pastes the line back in. A step a person does by hand has no `argv`, only `prose`, whose path is quoted
    the same way so the file it asks for is one thing to copy. A hand step may still name a command in that
    sentence -- `doxo screen --accept` is one -- and then the command is words a reader shows a person rather than
    a list a reader runs: leaving `argv` empty is how this report says "not yours to do".
    """

    name: str
    owed: bool
    argv: tuple = ()
    prose: str = ""
    runs: bool = True

    @property
    def next(self):
        """The words to tell a reader to run, or the sentence to tell them to do."""
        return shlex.join(self.argv) if self.argv else self.prose


def read_screen(search, name):
    """{work ID: decision} for each line of one screen file of the **Search**.

    The reading `doxo add` makes of the same file: a line needs two words, a `#` line decides nothing, the last
    line for an ID replaces the earlier one, and an unresolved **Work** may be spelled "unc". A file that is not
    there says nothing about anything.
    """
    path = os.path.join(search, name)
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


def screens(search):
    """The screen files `doxo add` reads, in the order it reads them: the authoritative one, each round, the two
    written later. The rounds are a glob, and a folder `doxo.toml` names is escaped before it is one."""
    rounds = sorted(os.path.basename(p) for p in glob.glob(os.path.join(glob.escape(search), ROUNDS)))
    return (DECISIONS, *rounds, *LATER)


def judged(search, ids):
    """{First ID: decision} for every **Work** any screen names, as `doxo add` will settle it.

    `add`'s rule, mirrored rather than imported, because no module owns it: read the files in the order it reads
    them, the last line for an ID winning, then the highest of `inc`, `unres` and `exc` among the IDs of one
    **Work** (`kept_rows.RANK`). The next step is decided from this: a **Work** taken back out by
    `screening-rescreen.txt` is one `doxo add` will not add, and recommending the stage for it names a command
    that prints "nothing to add" and changes nothing, which is a report an agent runs in a circle.
    """
    every = {}
    for name in screens(search):
        every.update(read_screen(search, name))
    best = {}
    for wid, decision in every.items():
        first = ids.first(wid)
        if first not in best or RANK.get(decision, 0) >= RANK.get(best[first], 0):
            best[first] = decision
    return best


def unaccepted(search, ids, decided):
    """How many lines `doxo screen --accept` appends for this **Search**, which is what the report counts.

    The count the report prints (bautheac/doxo#178, story 71), and the number the stage itself says it added: a
    test runs the command and reads its tally back against this one, so the two cannot disagree about which lines
    still wait. Asked the way the stage asks it, from the two readings this module already owns -- `decided`, the
    **Works** every screen has a line for, and `doxo work_ids` for which IDs are one **Work**. Not
    `screening_decisions.txt` alone: `add` ranks the IDs of one **Work** by which decision is strongest rather
    than by which file came last, so a person's `exc` sitting in `screening-rescreen.txt` under another of that
    **Work**'s IDs settles it everywhere, and a count that missed it would tell a researcher to accept a decision
    the run has already overruled.

    Lines, not **Works**: two lines for one undecided **Work** are two lines the stage appends, and a researcher
    counting what a run will do counts lines. Blank and `#` lines decide nothing and are counted by neither this
    report nor the stage, and a screen-less draft says nothing, as a missing file does.

    A draft holding one undecided line the stage refuses counts as **nothing waiting**, because that is what the
    stage does with such a file: it stops at the line and appends nothing, naming the row (bautheac/doxo#178).
    Counting the line anyway made the report recommend a run that changes no file, and recommend it forever -- the
    class bautheac/doxo#174 spent seven review rounds on, "a recommendation that crashes or never converges". A
    researcher who runs the command is told which line to fix; one who reads this report is sent to the screening
    step, which does move the **Search** on. A decided line is never asked about, because the stage skips it
    before it asks.
    """
    path = os.path.join(search, AGENT)
    if not os.path.isfile(path):
        return 0
    with open(path, encoding="utf-8") as f:
        draft = f.readlines()
    waiting = 0
    for line in draft:
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        if ids.first(work_id(words[0])) in decided:
            continue
        if not markable(words):
            return 0  # the stage stops here and writes nothing, so nothing is waiting for acceptance
        waiting += 1
    return waiting


def markable(words):
    """Whether `doxo screen --accept` can put its mark after this line, as the stage asks it.

    Three words, and the third not the marker's own word: `screen.py` refuses anything else, because the token it
    appends would land in the inclusion code's place and become that **Work**'s code. The rule is the stage's,
    repeated here because this module is the one that stage imports -- the same reason `AGENT` and `MARKER` are
    spelled twice (bautheac/doxo#238 files the consolidation) -- and the tests run the real command against the
    count, which is what stops the two readings from drifting apart.
    """
    return len(words) >= 3 and words[2] != MARKER


def held_works(search, ids):
    """The First ID of every **Work** the **Search**'s files hold.

    `doxo search_files`'s four works files, and no others: the **Records** are not **Works**, and neither is
    the **Shortlist**. `doxo work_ids` settles which IDs are one **Work**, since a **Work** given a second ID by
    a later stage is still the one Work its screen was written for.
    """
    return {ids.first(row["id"]) for row in ids.one_per_work(list(search_files.work_rows(search)))}


def shortlisted(search):
    """Whether this **Search** has a **Shortlist** file. `doxo add` writes none when its screens include nothing,
    and every stage after it opens the file without looking first: `doxo expand`, `doxo access`, `doxo versions`
    and `doxo inbox` all die on a **Search** that has none, so none of them is a step to recommend there."""
    return os.path.exists(shortlist.path(search))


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


def shortlist_rows(search):
    """Every row of the **Search**'s **Shortlist**, as `doxo add` wrote it. A new **Search** has no file."""
    return shortlist.read(search) if shortlisted(search) else []


def needs_a_copy(search):
    """(the IDs of the **Works** still needing a copy, the line the selector stopped with, or an empty string).

    `shortlist.needing_copy` is the stages' own answer -- the works `doxo versions` hunts and `doxo inbox` files --
    so the next step cannot drift from what a run would do. It reads every **Shortlist** of the **Review** as one,
    and stops where one ID names two different **Works**. That is a fact about the data rather than a step of the
    flow, and `doxo status` is a report: the stop comes back as state, so the **Searches** beside it are still
    read, and the clashing one is sent to `doxo check`, which is the command that names the IDs and the files.
    """
    try:
        return [row["id"] for row in shortlist.needing_copy(search)], ""
    except SystemExit as stopped:
        return [], str(stopped.code)


def unhunted(search, needing, ids):
    """The **Works** needing a copy that `versions.tsv` has no settled row for.

    `doxo versions` records each work as it is attempted, so a file from an earlier run covers the works that run
    hunted and nothing else: a **Work** screened in afterwards, or one a run cut short never reached, has no row.
    A row reading `failed` is no hunt either -- the stage printed what failed and went on, and rerunning it is what
    settles those works (docs/reference.md, "Data traps") -- while `none` and `toolarge` are answers: the first
    says no open copy was found, the second sends the **Work** to the hand download `doxo inbox` files. Names are
    matched through `doxo work_ids`, because a hunt records a work by whichever of its IDs the row carried.
    """
    path = os.path.join(search, "versions.tsv")
    if not os.path.exists(path):
        return list(needing)
    with open(path, encoding="utf-8") as f:
        rows = f.read().splitlines()[1:]  # the header, as doxo versions writes it
    settled = {}
    for row in rows:
        fields = row.split("\t")
        if fields[0]:
            settled[ids.first(work_id(fields[0]))] = fields[1] if len(fields) > 1 else ""
    return [wid for wid in needing if settled.get(ids.first(wid), "") in ("", "failed")]


def export_inputs(review):
    """Every file `doxo bibliography` reads to write the **Review**'s one bibliography.

    The **Shortlist** of each **Search** that has one, and every `manual.bib` beside them: the entry made by hand
    is folded into the export, so writing or repairing one is as much a reason to re-export as screening a new
    **Work** in -- and `manual.bib` is one of the files a person writes, never a stage.
    """
    files = []
    for search in review.all_searches():
        files += [at for at in (shortlist.path(search), os.path.join(search, MANUAL)) if os.path.exists(at)]
    return files


def unfiled(search):
    """The PDFs lying in the **Search**'s `fulltext/inbox/` for `doxo inbox` to file.

    Every entry the reader would accept, not every name ending in `.pdf`: `inbox.main` walks the folder and hands
    each file to the reader, and a copy downloaded by hand arrives as `paper.PDF`, or as `paper`, as often as it
    arrives with the extension the stage's own message suggests. An entry the reader refuses is left there on
    purpose, so counting it would recommend a run that changes nothing -- and a run that changes nothing is the
    report stuck. So the bytes are read, not the name: the marker a PDF starts with, and the trailer a cut-off
    download lacks and `PdfReader` refuses. A whole PDF of some other work still counts: nothing short of the
    stage's own matching can tell the two apart, and asking the stage is what the line is for.
    """
    lying = []
    for name in glob.glob(os.path.join(glob.escape(search), INBOX)):
        try:
            with open(name, "rb") as f:
                blob = f.read()
        except OSError:  # a folder, or a file that cannot be opened: doxo inbox leaves it and moves on
            continue
        if blob.startswith(PDF_MAGIC) and PDF_TRAILER in blob:
            lying.append(name)
    return lying


def exported_since(review, paths):
    """Whether the **Review**'s bibliography is at least as new as every **Shortlist** it exports.

    `doxo bibliography` writes one file for the whole **Review**, so its presence alone says nothing about a
    **Search** screened into it afterwards: docs/reference.md ends "after changing `included.jsonl`, run
    `doxo bibliography` and `doxo sync`". Modification times are the only record the files leave of that.
    """
    if not review.bibliography.exists():
        return False
    written = review.bibliography.stat().st_mtime
    return all(os.path.getmtime(path) <= written for path in paths)


def stops_without(command):
    """The credentials `command` stops for, read out of the module that runs it.

    Not imported, and not restated here as a table of the flow. The command's own rule is that no module is
    imported unless its subcommand runs (`doxo/cli.py`), and a second list of these names would be a second owner
    of what each stage stops for, free to drift from the stage it describes. `ASKS_WITH` is a top-level literal of
    every stage exactly so that it can be read out of the file, which is how `tests/test_credentials.py` and
    `tests/test_readme_sources_table.py` get the same answer (bautheac/doxo#176).
    """
    module = files("doxo").joinpath(f"{command_module(command)}.py")
    for node in ast.iter_child_nodes(ast.parse(module.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "ASKS_WITH" for t in node.targets):
            return tuple(ast.literal_eval(node.value))
    return ()  # a module that declares no name stops for no key


# What a stage stops for only where the Review asks for it: the stage, the Review field that asks, and the name.
CONDITIONAL = {"snowball": ("scholar_cited_by", "serpapi_key")}


def missing_keys(argv, review):
    """The credentials the recommended command stops for and nothing sets: the names, never a value.

    None where the step is no command at all -- one of the three steps a person does by hand -- because such a step
    waits on no key, and an empty list would say a command was asked and came up clean. Whether a name is set is
    `credentials.state`'s answer rather than a reading of the environment here, because the two places are not
    alike: a name the environment holds empty is set to the value the researcher gave it, while a name the
    credentials file holds blank is a placeholder and still stops the stage (ADR 0007). Only the state says which
    is which, and only the two states beginning `not set` are ones a stage stops for.
    """
    if not argv:
        return None
    names = list(stops_without(argv[1]))
    field, name = CONDITIONAL.get(argv[1], (None, None))
    if field and getattr(review, field):
        names.append(name)
    return tuple(name for name in names if credentials.state(name).startswith(credentials.NOT_SET))


def standing(search, review):
    """Where one **Search** stands, in the order docs/reference.md runs the stages.

    `search` is the folder `doxo.review.Review.all_searches` hands back and `review` the **Review** holding it.
    A file the researcher writes is named by the whole path doxo finds it at, as a stop line names a file: the
    recommendation reaches the right folder whichever folder the command was run from.
    """
    name = os.path.basename(os.path.abspath(search))
    ids = WorkIds.of(search)
    unscreened = tuple(sorted(
        held_works(search, ids) - {ids.first(wid) for wid in read_screen(search, DECISIONS)}))
    screens = judged(search, ids)  # {First ID: decision} as `doxo add` will read it, across every screen file
    awaiting = unaccepted(search, ids, set(screens))
    owed = {wid for wid, decision in screens.items() if decision in ("inc", "unres")}
    rows = shortlist_rows(search)
    have = {ids.first(row["id"]) for row in rows}
    # `doxo access` looks at one row per Work of the Shortlist and at no excluded one, so only those rows can
    # leave it owed. A row answered "none found" is settled: that is a real answer, and asking again costs a
    # request on every run for the same sentence.
    unlooked = (row for row in ids.one_per_work(rows) if not shortlist.excluded(row))
    waiting = unfiled(search)
    snowballed = ran("snowball", search, review)
    short = shortlisted(search)
    to_hunt, clashing = needs_a_copy(search) if short else ([], "")
    unhunted_ids = unhunted(search, to_hunt, ids)
    # `doxo bibliography` and `doxo sync` take the whole Review and read the Shortlist of each Search that has
    # one, so one **Search** with rows is enough for them to run; a Review none has screened into stops on the
    # file that was never written. `doxo check` reads either state, so it is the step left when they are not.
    shortlists = [shortlist.path(s) for s in review.all_searches() if shortlisted(s)]
    seed_file, screen_file = os.path.join(search, SEEDS), os.path.join(search, DECISIONS)
    steps = (
        Step("search", not ran("search", search, review), ("doxo", "search", name)),
        Step("dedupe", not ran("dedupe", search, review), ("doxo", "dedupe", name)),
        # The agent's draft answers the same question the screening below does, at no cost to the researcher, so it
        # comes first: each line `doxo screen --accept` appends settles a **Work** in the authoritative file and so
        # shrinks `unscreened`. A draft with nothing left in it is not a step, which is what keeps this one from
        # naming a run that appends nothing and leaves the report saying it forever.
        #
        # It is the third step a person does by hand, not a command: the words to run are in the sentence, but
        # `argv` stays empty and `missing_keys` stays None, because `--json` is the protocol an agent acts on and
        # an agent that judged these **Works** must not carry its own draft into the file the run trusts. That is
        # the whole reason the draft is a separate file (bautheac/doxo#178, story 65).
        Step("accept", bool(awaiting),
             prose=f"a person accepts {awaiting} agent lines: doxo screen --accept {shlex.quote(name)}"),
        Step("screen", bool(unscreened), prose=f"screen {len(unscreened)} works into {shlex.quote(screen_file)}"),
        # A Search whose every Work was excluded has no included ids to put in a seed list and no seed to snowball
        # from, so those two steps are passed over rather than recommended for a run that finds nothing.
        Step("seeds", not snowballed and not os.path.exists(seed_file), runs=bool(owed),
             prose=f"write the included ids of {shlex.quote(name)} into {shlex.quote(seed_file)}"),
        Step("snowball", not snowballed, ("doxo", "snowball", name, "1", seed_file), runs=bool(owed)),
        # The Works a screen marks inc or unres are the ones `doxo add` owes a row for, so a row missing from the
        # Shortlist puts the stage back as the next step: that is how the second screening round after `doxo
        # expand` reaches a researcher (docs/reference.md, "Starting a new Search", step 5).
        Step("add", not owed <= have, ("doxo", "add", name)),
        Step("expand", not ran("expand", search, review), ("doxo", "expand", name), runs=short),
        # A row answered "none found" hands the work to `doxo versions` rather than back to `doxo access`: asking
        # the same question again settles no more than the answer on the row already did.
        Step("access", any(not row.get("access_route") for row in unlooked), ("doxo", "access", name), runs=short),
        # One ID naming two different Works is the state the copy question stops on, and no step past it can be
        # read from the files: `doxo check` names the ID, the two Searches and the rows, and writes nothing.
        Step("clash", bool(clashing), ("doxo", "check")),
        # `doxo versions` writes a row for every work it hunts, so the step is owed by the works needing a copy
        # that no row names yet -- a work screened in after the run, or one a cut-short run never reached. The
        # file's presence alone says nothing about either, and answering from it left a new work unhunted.
        Step("versions", bool(unhunted_ids), ("doxo", "versions", name), runs=short),
        # A PDF of a Work whose copy is already held is left in the inbox by design -- `doxo inbox` matches only
        # the works still needing one -- so an inbox that is not empty is not a step owed unless there is still a
        # Work for it to file. Otherwise the run prints "no match, left in inbox", changes nothing, and the report
        # names the same command for the rest of the Search's life.
        Step("inbox", bool(waiting) and to_hunt, ("doxo", "inbox", name), runs=short),
        # The bibliography is the Review's one file, so owing it is a Review-wide question: it is owed again once
        # any file it is written from is newer than it -- a Shortlist changed since, or a hand entry added to
        # manual.bib -- which is what "after changing included.jsonl, run doxo bibliography" means. Existence
        # still decides the `stages run:` line above.
        Step("bibliography", not exported_since(review, export_inputs(review)), ("doxo", "bibliography"),
             runs=bool(shortlists)),
        Step("sync", True, ("doxo", "sync", "--dry-run"), runs=shortlists),
        Step("check", True, ("doxo", "check")),  # the gate, always runnable: it reads the Review and writes nothing
    )
    todo = next(step for step in steps if step.runs and step.owed)
    return Standing(name, tuple(stage for stage, _ in OUTPUT if ran(stage, search, review)), unscreened,
                    todo.name, todo.next, todo.argv, missing_keys(todo.argv, review), awaiting)


def report(review):
    """Where each **Search** of the **Review** stands, earliest first, as its own files state it."""
    for search in review.all_searches():
        yield standing(search, review)


def entry(one):
    """One **Search** as the JSON object `--json` prints for it: every field of `Standing`, nothing derived.

    The names are the tuple's, except `argv`, which is printed as `next_argv` because that is the field a reader
    runs, and it goes out as the list of words the step was built from rather than as the shell line: an agent
    handed a list never quotes, splits, or parses one, so a **Review** under a folder with a space in it cannot be
    cut in the wrong place here (bautheac/doxo#174, CARRY.md C51). `unscreened` goes out as the First IDs the text
    report counts, so the reader has the works and the number. `missing_keys` goes out as it is held -- `null` for
    a step a person does by hand, `[]` for a command that stops for no key -- which is the one difference the text
    cannot show, since it prints nothing for either. `next_argv` is empty for each of those three hand steps, and
    that emptiness is the document's only way of saying a step is not the reader's to run: `doxo screen --accept`
    exists, and an agent that screened the **Works** is not the one that accepts them. `unaccepted` goes out as the
    number, and goes out at zero
    too: the text leaves its line off when there is nothing waiting, but a reader acting on this document needs
    the field to be there to learn that a **Search** has no draft at all rather than one that forgot to answer.
    """
    return {"name": one.name, "done": one.done, "unscreened": one.unscreened, "todo": one.todo,
            "next": one.next, "next_argv": one.argv, "missing_keys": one.missing_keys,
            "unaccepted": one.unaccepted}


def main(argv):
    """Print where each **Search** of the **Review** of the current folder stands. Asks nothing, writes nothing."""
    parser = argparse.ArgumentParser(
        prog="doxo status",
        description="Report where each Search of the Review stands: the stages whose output files are there, the "
                    "works with no line in screening_decisions.txt, the agent lines still awaiting acceptance, the "
                    "one step to run next, and the credentials that step still waits on. Reads this folder's files "
                    "and your own credentials file: it asks no source and writes no file, so it is always safe to "
                    "run. With no Search yet it points at doxo new-search.",
    )
    parser.add_argument("--json", action="store_true",
                        help="print the report as one JSON document instead of lines of text, for a program or an "
                             "agent to read: a format version and one entry per Search, with the next step's "
                             "command as the list of words it runs with")
    args = parser.parse_args(argv)  # the Review and its Searches come from doxo.toml, never from the command line
    review = find()
    review.stop_if_unusable("searches", "bibliography")  # the two places every line below is read from
    # Every answer, and every read of the credentials file, is taken before a single character goes out: a run that
    # stops on a credentials file doxo cannot read then leaves no half document for a script to fail to parse.
    searches = list(report(review))
    if args.json:
        print(json.dumps({"format": FORMAT, "searches": [entry(one) for one in searches]}))
        return
    if not searches:
        print(f"no Search in {review.searches}: run {NEW_SEARCH} to start one, then doxo status again")
        return
    for one in searches:
        if one is not searches[0]:
            print()
        print(f"{one.name}:")
        print(f"  stages run: {', '.join(one.done) if one.done else 'none'}")
        print(f"  unscreened: {len(one.unscreened)} works with no line in {DECISIONS}")
        if one.unaccepted:  # left off when there is no draft, the way the keys line is
            print(f"  unaccepted: {one.unaccepted} lines of {AGENT} no screen has a decision for")
        print(f"  next: {one.next}")
        if one.missing_keys:
            print(f"  missing keys: {', '.join(one.missing_keys)} (run {KEYS_TO_SET})")
