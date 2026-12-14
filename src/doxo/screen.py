"""`doxo screen --accept`: bring an agent's screening into the file the run trusts.

An agent **Screener** judges **Works** and writes its decisions to `screening-agent.txt` in the **Search**
folder, one line per **Work**, in the shape `screening_decisions.txt` holds: the **Work** ID, the decision, the
reason code, and anything else the **Screener** wanted to say. That file is a proposal, not a decision. It is in
none of the screens `doxo add` reads, so nothing an agent judged reaches a **Shortlist** through it, and no stage
ever writes to it: an agent that wrote into `screening_decisions.txt` itself would be replacing a person's
judgment, which the command below exists to make unnecessary.

`doxo screen --accept <search>` appends to `screening_decisions.txt` each agent line whose **Work** has no line
there yet, and prints how many it added and how many it skipped. A **Work** the researcher has decided keeps
their line and gains no other, so the human judgment is the one `doxo add` acts on: the comparison is by **Work**
rather than by ID, because one **Work** may hold two IDs and be decided under either, and `doxo add` settles the
IDs of one **Work** by rank rather than by which line was written last, so an agent's `inc` put beside a person's
`exc` would beat it. As with every reader of a **Search**'s works, `doxo work_ids` says which IDs are one
**Work**.

What the command changes is only what it adds. It reads the file, and writes back the bytes it found with the
new lines after them, so a line a person typed stays word for word where it was and a file with no final
newline keeps that missing newline. Running it again therefore adds nothing: the first run's lines are now the
**Work**'s line in that file, and each is skipped as decided.

Each appended line carries the agent's own words plus one trailing token, `agent`, saying who judged the
**Work**, so the file is still its own audit trail after the copy: which decisions came from a person and which
were accepted from a draft stays readable (bautheac/doxo#179 compares the two with `doxo agreement`,
bautheac/doxo#180 counts the ones a **Search** has not accepted yet). Position is the whole safety of that
marker. The screening files are split on whitespace and read three tokens deep: token one is the **Work**, token
two the decision, token three the inclusion code, and nothing reads past that. A token after the code is
therefore invisible to `doxo add`, `doxo check` and `doxo agreement`, and each of them was checked parsing a
marked line, not assumed to. The marker must never *become* token three, which is why a line of fewer than three
words is refused: appending it to `W0042 inc` would write `agent` into the **Shortlist** as that **Work**'s
inclusion code, and `doxo add` -- which stops on an `inc` line with no code -- would then run clean and export a
code nobody chose. A line for an already decided **Work** is skipped before its shape is asked, since nothing is
appended for it.

It asks no **Source** and needs no credential, and it writes the one file a person owns: run `doxo status`
first to see what a **Search** still awaits, and `doxo check` after to see that the accepted decisions name
**Works** the **Search** holds.
"""
import argparse
import sys

from doxo import safe_write, search_name, status
from doxo.kept_rows import work_id
from doxo.review import find
from doxo.work_ids import WorkIds

ASKS_WITH = ()  # reads and writes two files of the Search: it asks no source, so it needs no key

# The agent's own screen, in the Search folder. It shares the `screening` prefix of the human screens because it
# holds their shape, and `doxo check` is told in its own code that this one is a proposal nobody has accepted
# (bautheac/doxo#178): a file no stage reads cannot make a Review inconsistent.
AGENT = "screening-agent.txt"

# The token marking an accepted line as the agent's: the last word of the line, and never the third.
MARKER = "agent"


def planned(search):
    """(the marked lines to append, how many were skipped) from the **Search**'s agent screen.

    Skipped is one per agent line whose **Work** already has a line in the authoritative screen -- including the
    lines an earlier run of this command appended, which is what makes a rerun add nothing. Blank and `#` lines
    decide nothing and are in neither count, as they are in no screen `doxo add` reads.

    The undecided **Works** come from `doxo status`, which already mirrors `doxo add`'s reading of that file, so
    this command adds no third copy of it.
    """
    path = search / AGENT
    with open(path, encoding="utf-8") as f:
        draft = f.readlines()
    work_ids = WorkIds.of(search)
    decided = {work_ids.first(wid) for wid in status.read_screen(search, status.DECISIONS)}
    append, skipped = [], 0
    for number, line in enumerate(draft, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        if work_ids.first(work_id(words[0])) in decided:
            skipped += 1  # a person, or an earlier run of this command, settled this Work already
            continue
        if len(words) < 3:
            sys.exit(f"{path.name}:{number} is not a decision line: \"{line.strip()}\" names no code, and the "
                     f"agent marker has to sit after one; {status.DECISIONS} not written")
        if words[-1] != MARKER:  # an agent that marked its own draft is not marked twice
            words = [*words, MARKER]
        append.append(" ".join(words) + "\n")
    return append, skipped


def append_to(path, lines):
    """Put `lines` after the bytes of `path`, changing nothing already in it.

    Written whole through `doxo safe_write`, so an interrupted run leaves the file as it was. The one byte this
    may add inside the old text is the newline a file with no final one needs before a line of its own.
    """
    held = path.read_bytes() if path.exists() else b""
    seam = b"\n" if held and not held.endswith(b"\n") else b""
    safe_write.write_bytes(path, held + seam + "".join(lines).encode("utf-8"))


def main(argv):
    """Accept the agent's screen of the Search named into the file the run trusts."""
    parser = argparse.ArgumentParser(
        prog="doxo screen",
        description="Accept an agent Screener's decisions into a Search's own screening file. The agent writes "
                    "screening-agent.txt in the Search folder; --accept appends every line of it whose Work has "
                    "no line yet in screening_decisions.txt, each one marked as the agent's, and leaves every "
                    "line already there untouched. A Work you have decided keeps your decision: it gains no "
                    "agent line, and a rerun adds nothing. Prints how many lines it appended and how many it "
                    "skipped. Asks no Source, needs no credential, and writes that one file.",
    )
    parser.add_argument("--accept", action="store_true", required=True,
                        help="append the undecided agent lines to screening_decisions.txt, marked as agent-made")
    search_name.add_argument(parser)
    args = parser.parse_args(argv)
    D = find().search(args.search)  # find() first: a bad name or config stops before any read or write
    decisions = D / status.DECISIONS
    if not (D / AGENT).is_file():
        sys.exit(f"nothing accepted: {D / AGENT} is not there, so {decisions} not written. An agent Screener "
                 "writes its decisions into that file before you accept them")
    append, skipped = planned(D)
    if append:
        append_to(decisions, append)
    print(f"accepted {len(append)} agent decisions, skipped {skipped} already decided: {decisions}")
