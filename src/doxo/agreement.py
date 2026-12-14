"""Compare one **Search**'s two screens of the same **Works**. Offline.

`doxo agreement <search>` takes the name of a Search folder, never a path: `Review.search` (see
`doxo.search_name`) turns it into the folder inside the Review's searches folder. Writes nothing and
asks nothing. Prints percentage agreement and Cohen's kappa for the title and abstract screens, then
every disagreement.

Reads `screening-second.txt`, `title_pass.txt`, `screening_decisions.txt`, `works.jsonl` and the
`[agreement]` table of the Search's own `search.toml`, which says how the sample was drawn. The title
sample is every sampled title: some drawn from the first screen's exclusions and some from its passes.

`--agent` compares a different pair, and needs no second screener and no `[agreement]` table: the agent
**Screener**'s own screen against the researcher's. The agent screen is one decision per **Work** with no
title/abstract split, so the comparison it allows is of the **Works** both screens name; the figures are the
ones above prints, `screen.MARKER` is what tells the researcher's lines from the accepted agent ones they sit
beside in `screening_decisions.txt`, and each side is settled by `doxo add`'s own rules (`decided`), so this
report counts the decision the run acts on.
"""
import argparse, json, random, sys

from doxo import screen, search_name
from doxo.kept_rows import RANK, work_id
from doxo.review import find
from doxo.search_definition import read
from doxo.work_ids import WorkIds

ASKS_WITH = ()  # reads the two screens of the Search: it asks no source, so it needs no key


def lines(path):
    """The rows of a screening file: each line's words, blanks and comments left out."""
    with open(path, encoding="utf-8") as f:
        return [l.split() for l in f if l.strip() and not l.startswith("#")]


def kappa(pairs):
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    labels = {x for p in pairs for x in p}
    pe = sum(sum(a == l for a, _ in pairs) * sum(b == l for _, b in pairs) for l in labels) / n ** 2
    return po, (po - pe) / (1 - pe)


def report(search):
    """Print how far the two screens of one Search agree, and on which works they do not."""
    table = read(search, "agreement")["agreement"]

    second = lines(search / "screening-second.txt")
    title_keep = {work_id(n) for r in second if r[0] == "title" for n in r[1:]}
    abstract2 = {work_id(r[0]): r[1:] for r in second if r[0] != "title"}
    with open(search / "title_pass.txt", encoding="utf-8") as f:
        first_title = {work_id(n) for n in f.read().split()}
    first_abs = {work_id(r[0]): r[1:] for r in lines(search / "screening_decisions.txt")}

    # Rows marked merged_into stay in: they were works when the sample was drawn.
    with open(search / "works.jsonl", encoding="utf-8") as f:
        works = {w["id"] for w in map(json.loads, f)}
    # IDs already visible to the second screener were not sampled.
    seen = set(table["already_seen"])
    rng = random.Random(table["random_seed"])
    passed = sorted(first_title - seen)
    rng.sample(passed, table["abstract"])  # the abstract sample was drawn first
    sample = (rng.sample(sorted(works - first_title - seen), table["title_excluded"]) +
              rng.sample(passed, table["title_passed"]))

    title = [(i in first_title, i in title_keep) for i in sample]
    po, k = kappa(title)
    print(f"title: n={len(title)} agreement={po:.1%} kappa={k:.2f}")
    for i, (a, b) in zip(sample, title):
        if a != b:
            print(f"  {i} first={'pass' if a else 'drop'} second={'pass' if b else 'drop'}")

    both = [(first_abs[i][0], d[0]) for i, d in abstract2.items()]
    po, k = kappa(both)
    print(f"abstract: n={len(both)} agreement={po:.1%} kappa={k:.2f}")
    firm = [(a, b) for a, b in both if "unc" not in (a, b)]
    po, k = kappa(firm)
    print(f"abstract, both decided: n={len(firm)} agreement={po:.1%} kappa={k:.2f}")
    for i, d in abstract2.items():
        if first_abs[i][0] != d[0]:
            print(f"  {i} first={' '.join(first_abs[i])} second={' '.join(d)}")


def screen_rows(search, name):
    """The lines of one screen of the **Search**, as `lines` reads them; a file that is not there has none."""
    return lines(search / name) if (search / name).is_file() else []


def claimed(words):
    """What a screen line's second word decides, spelled the way `doxo add` and `doxo status` spell it.

    The one alias those two resolve: "unc" and "unres" are the same judgment, an unresolved **Work**, and
    `read_screen` folds them together before ranking. Nothing else is renamed -- an inclusion code, a note, or a
    decision word doxo does not know stays what the file calls it, as it stays that for `doxo add`.
    """
    return "unres" if words[0] in ("unc", "unres") else words[0]


def decided(rows, ids):
    """{Work: the words after its ID} of the line that speaks for each **Work** among `rows`.

    Both of `doxo add`'s resolution rules, so that this report counts the decision the run itself acts on rather
    than a third reading of the same file: within one ID the last line wins and an unresolved **Work** may be
    spelled "unc" (what `doxo status`'s `read_screen` does for `add`), and between the IDs of one **Work** the
    strongest of `inc`, `unres` and `exc` speaks (`kept_rows.RANK`, as `add.py` and `status.judged` both settle
    it, a tie going to the later line). So a second ID marked "duplicate" cannot overwrite the judgment written
    on the first, and reordering two lines that do not disagree does not move the figures. A line with one word
    decides nothing and is not a **Work**.
    """
    per_id = {work_id(row[0]): row[1:] for row in rows if len(row) > 1}
    spoke = {}
    for wid, words in per_id.items():
        first = ids.first(wid)
        if first not in spoke or RANK.get(claimed(words), 0) >= RANK.get(claimed(spoke[first]), 0):
            spoke[first] = words
    return spoke


def figures(label, pairs):
    """One `agreement=` line of the same shape as the three above, for the pair sets `kappa` cannot answer.

    `kappa` divides by `n` and by `1 - pe` with no guard, and both degenerate states are ordinary here: an agent
    screen that overlaps the researcher's on nothing has no pairs, and two screens that hold one decision and
    agree on every **Work** have `pe` of 1, where Cohen's kappa has no value to give. So this prints
    `undefined` where the number does not exist rather than raising, and `kappa`'s own answer where it does.
    """
    if not pairs:
        print(f"{label}: n=0 agreement=undefined kappa=undefined")
    elif len({word for pair in pairs for word in pair}) == 1:
        print(f"{label}: n={len(pairs)} agreement=100.0% kappa=undefined")
    else:
        po, k = kappa(pairs)
        print(f"{label}: n={len(pairs)} agreement={po:.1%} kappa={k:.2f}")


def agent_report(search):
    """Print how far the agent **Screener**'s screen agrees with the researcher's own decisions.

    The agent's file is a proposal, so the comparison is of the two screens, not of the file the proposal may
    later be copied into: `screening-agent.txt` against the lines of `screening_decisions.txt` that do not carry
    `screen.MARKER`. An accepted line is the agent's, not the researcher's, and counting it as theirs would score
    the agent against itself, so the marker is asked of each line before `decided` settles which one speaks for a
    **Work**. The pair set is the **Works** both screens name, and the second figure those of them neither left
    unresolved; both are counted on `claimed`'s spelling, so a judgment written `unc` on one screen and `unres` on
    the other is one judgment rather than a disagreement.
    """
    if not (search / screen.AGENT).is_file():
        sys.exit(f"nothing to compare: {search / screen.AGENT} is not there, so this Search has no agent screen "
                 "to set beside yours. An agent Screener writes its decisions into that file before "
                 "doxo agreement --agent can read it")
    ids = WorkIds.of(search)
    agent = decided(screen_rows(search, screen.AGENT), ids)
    human = decided([row for row in screen_rows(search, "screening_decisions.txt")
                     if row[-1] != screen.MARKER], ids)
    shared = [work for work in agent if work in human]
    print(f"works: agent={len(agent)} human={len(human)} both={len(shared)}")

    pairs = [(claimed(agent[work]), claimed(human[work])) for work in shared]
    figures("agent vs human", pairs)
    figures("agent vs human, both decided", [(a, b) for a, b in pairs if "unres" not in (a, b)])
    for work, (said, settled) in zip(shared, pairs):
        if said != settled:  # the words as the files spell them, the comparison as `add` settles them
            print(f"  {work} agent={' '.join(agent[work])} human={' '.join(human[work])}")


def main(argv):
    """Report the screener agreement of the Search named, in the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo agreement",
        description="Report how far a Search's second screener agrees with the first screen: "
                    "percentage agreement and Cohen's kappa for the title and abstract screens, then "
                    "every disagreement. Draws the sample again from the [agreement] table of the "
                    "Search's own search.toml. With --agent, compares the agent Screener's own screen "
                    "with the researcher's lines instead, and needs no [agreement] table. Writes nothing.",
    )
    parser.add_argument("--agent", action="store_true",
                        help="compare screening-agent.txt with the unmarked lines of "
                             "screening_decisions.txt, work by work, instead of the second screener's sample")
    search_name.add_argument(parser)
    args = parser.parse_args(argv)
    search = find().search(args.search)
    if args.agent:
        agent_report(search)
    else:
        report(search)
