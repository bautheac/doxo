"""`doxo screen --accept`: bring an agent's screening into the file the run trusts.

An agent **Screener** judges **Works** and writes its decisions to `screening-agent.txt` in the **Search**
folder, one line per **Work**, in the shape `screening_decisions.txt` holds: the **Work** ID, the decision, the
reason code, and anything else the **Screener** wanted to say. That file is a proposal, not a decision. It is in
none of the screens `doxo add` reads, so nothing an agent judged reaches a **Shortlist** through it, and no stage
ever writes to it: an agent that wrote into `screening_decisions.txt` itself would be replacing a person's
judgment, which the command below exists to make unnecessary.

`doxo screen --accept <search>` appends to `screening_decisions.txt` each agent line whose **Work** has no human
line yet, and prints how many it added and how many it skipped. "No human line yet" is asked of every screen
`doxo add` reads, not of that one file, and the **Work** rather than the ID settles it -- both because the spec
says a person's decision on the **Work** wins, and because `doxo add` settles the IDs of one **Work** by rank
rather than by which line was written last. So an agent `inc` appended beside a person's `exc` -- in
`screening-rescreen.txt`, or under another of that **Work**'s two IDs -- would beat it, and is not appended
anywhere. As with every reader of a **Search**'s works, `doxo work_ids` says which IDs are one **Work**.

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
marked line, not assumed to. The marker must never sit *in* token three's place, which is why a line is refused
unless it has three words and none of them is the marker's own word before the last: appending to `W0042 inc`
would make `agent` that **Work**'s inclusion code, and so would copying an agent's own `W0042 inc agent`, and
`doxo add` -- which stops on an `inc` line with no code -- would then run clean and export a code nobody chose.
A line for an already decided **Work** is skipped before its shape is asked, since nothing is appended for it.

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

    Skipped is one per agent line whose **Work** already has a human line in any screen `doxo add` reads --
    including the lines an earlier run of this command appended, which is what makes a rerun add nothing. Blank
    and `#` lines decide nothing and are in neither count, as they are in no screen either.

    Both the file list and the reading of it come from `doxo status`, which already mirrors `doxo add`: which
    screens it reads, in its order, and what a line says. This command adds no third copy of that.
    """
    path = search / AGENT
    with open(path, encoding="utf-8") as f:
        draft = f.readlines()
    work_ids = WorkIds.of(search)
    decided = {work_ids.first(wid) for screen in status.screens(search)
               for wid in status.read_screen(search, screen)}
    append, skipped = [], 0
    for number, line in enumerate(draft, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        if work_ids.first(work_id(words[0])) in decided:
            skipped += 1  # a person settled this Work somewhere the run reads, or an earlier run did
            continue
        if len(words) < 3 or words[2] == MARKER:
            sys.exit(f"{path.name}:{number} is not a decision line: \"{line.strip()}\" has no inclusion code "
                     f"for the agent marker to sit after; {status.DECISIONS} not written")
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
                    "screening-agent.txt in the Search folder; --accept appends every line of it whose Work no "
                    "screen of the Search has a decision for yet, each one marked as the agent's, and leaves "
                    "every line already there untouched. A Work a person has decided keeps their decision: it "
                    "gains no agent line, and a rerun adds nothing. Prints how many lines it appended and how "
                    "many it skipped. Asks no Source, needs no credential, and writes that one file.",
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
