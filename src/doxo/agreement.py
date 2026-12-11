"""Compare the second screening sample with the first screen of one **Search**. Offline.

`doxo agreement <search>` takes the name of a Search folder, never a path: `Review.search` (see
`doxo.search_name`) turns it into the folder inside the Review's searches folder. Writes nothing and
asks nothing. Prints percentage agreement and Cohen's kappa for the title and abstract screens, then
every disagreement.

Reads `screening-second.txt`, `title_pass.txt`, `screening_decisions.txt`, `works.jsonl` and the
`[agreement]` table of the Search's own `search.toml`, which says how the sample was drawn. The title
sample is every sampled title: some drawn from the first screen's exclusions and some from its passes.
"""
import argparse, json, random

from doxo.kept_rows import work_id
from doxo.review import find
from doxo.search_definition import read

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


def main(argv):
    """Report the screener agreement of the Search named, in the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo agreement",
        description="Report how far a Search's second screener agrees with the first screen: "
                    "percentage agreement and Cohen's kappa for the title and abstract screens, then "
                    "every disagreement. Draws the sample again from the [agreement] table of the "
                    "Search's own search.toml. Writes nothing.",
    )
    parser.add_argument("search", metavar="<search>",
                        help="name of the Search folder inside the Review's searches folder, "
                             "such as search-2026-12-10; not a path")
    args = parser.parse_args(argv)
    report(find().search(args.search))
