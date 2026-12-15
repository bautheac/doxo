"""Check that the committed search data of a **Review** agrees with itself. Offline.

`doxo check` takes no arguments: the Searches it checks and the bibliography it compares them to
come from the Review config (see `doxo.review`). Writes nothing. Prints one line per problem and
exits 1 if there is any, 0 if there is none, so that CI can run it.

It also reads each Search's `hits.tsv` and prints one `coverage:` line for every **Source** that
**Search** last skipped for want of its key. That is a report of what the **Search** covered, not a
problem: a researcher who starts with the free **Sources** has a consistent **Review**, and the line is
there so an audit of it cannot read a skipped **Source** as a **Source** with nothing to find.

A config that points a path at a place which is not there -- a searches folder that does not exist, a
bibliography that could never be written -- ends the run with one line naming the field, before any data
is read: a checker that found no Search would report the Review as consistent, and a green gate that read
nothing is worse than a red one. A bibliography file that is simply absent is a different case, and is
judged by whether the Review has anything to put in it.

For every `search-*` folder of the Review and the bibliography the config names:
  - IDs are unique in each included.jsonl. Rows that merged_into, in any search, makes one
    work count once: the first work's row if there is one. No other row of it is included
    in the same search while that one is not
  - no two included rows of one search, neither carrying merged_into, share a DOI, arXiv ID (an arXiv
    DOI counts as one) or source ID. A shared title alone is no reason: two works may have one
  - over all searches, the DOIs and titles of included works are unique. Two works may share a
    title when a row names the other's ID in distinct_from; the list must hold IDs that have a record
  - an ID that two searches hold is one work: its rows share a DOI, arXiv ID or source ID, or
    a title with a family name in common (where one side names no author, years at most one
    apart). A title of 25 characters or fewer also needs the years, where both give any, to
    be equal, and no two DOIs or two arXiv IDs
  - the bibliography holds exactly the included works of every search, with the inclusion
    codes of the earliest search that includes each
  - the bibliography keys each work by its first ID, the one merged_into leads to, whichever row
    speaks. Under each marker line there is one entry, keyed to that ID, with the same first
    author as included.jsonl
  - every ID in a screening or seed file has a record in its search. An excluded hand-search hit
    may instead carry its title and arXiv ID on the decision line. An agent's own screen,
    `screening-agent.txt`, is not one of those files: it waits for `doxo screen --accept`

The checker shares no code with the bibliography writer, on purpose: a checker that reads the file
with the writer's parser accepts whatever the writer gets wrong (docs/adr/0001). The Review config is
all it takes from the package.
"""
import argparse, collections, glob, itertools, json, os, re, sys, unicodedata

from doxo.review import find

ASKS_WITH = ()  # reads the committed data of the Review: it asks no source, so it needs no key


def rows(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def lines(path):
    with open(path, encoding="utf-8") as f:
        return [l.split() for l in f if l.strip() and not l.startswith("#")]


def letters(text):
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text.lower() if c.isalnum())


def repeated(pairs):
    """Values held by more than one ID, as (value, [ids])."""
    held = collections.defaultdict(list)
    for wid, value in pairs:
        if value:
            held[value].append(wid)
    return [(v, ids) for v, ids in held.items() if len(ids) > 1]


def first(into, wid):
    seen = set()
    while wid in into and wid not in seen:
        seen.add(wid)
        wid = into[wid]
    return wid


def standing_rows(into, found):
    """{shortlist ID: the ID of the row that stands for its work}."""
    chosen = {}  # the work's first ID -> the ID of its row
    for w in found:
        work = first(into, w["id"])
        if work not in chosen or w["id"] == work:
            chosen[work] = w["id"]
    return {w["id"]: chosen[first(into, w["id"])] for w in found}


def marks(r):
    """What tells which paper a row is: its identifiers and its title."""
    doi, arxiv = (r.get("doi") or "").lower().split("doi.org/")[-1], r.get("arxiv") or ""
    if doi.startswith("10.48550/arxiv."):
        doi, arxiv = "", arxiv or doi[len("10.48550/arxiv."):]
    found = {("doi", doi), ("arxiv", re.sub(r"v\d+$", "", arxiv)), ("title", letters(r.get("title"))),
             ("openalex", r.get("openalex")), ("s2", r.get("s2")), ("scholar", r.get("scholar")),
             ("eid", r.get("eid")), ("ut", r.get("ut"))}
    return {(kind, value) for kind, value in found if value}


def words(text):
    """The plain words of a text, lower case, accents and joined letters folded."""
    folded = str.maketrans({"\u00e6": "ae", "\u0153": "oe", "\u00f8": "o", "\u0142": "l", "\u0111": "d", "\u0131": "i"})
    text = unicodedata.normalize("NFKD", text or "").casefold().translate(folded)
    return re.findall(r"[a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c)))


def one_paper(ours, theirs):
    """Whether two searches' rows under one ID are one work."""
    our_marks, their_marks = (set().union(*map(marks, side)) for side in (ours, theirs))
    shared = our_marks & their_marks
    if any(kind != "title" for kind, _ in shared):
        return True
    if not shared:
        return False
    years, their_years = ({r["year"] for r in side if r.get("year")} for side in (ours, theirs))
    titles = [r.get("title") for r in ours if ("title", letters(r.get("title"))) in shared]
    if all(len(" ".join(words(t))) <= 25 for t in titles):
        if years and their_years and not years & their_years:
            return False
        if {"doi", "arxiv"} & {kind for kind, _ in our_marks} & {kind for kind, _ in their_marks}:
            return False
    names, their_names = ({w[-1] for r in side for a in r.get("authors") or [] if (w := words(a.split(",")[0]))}
                          for side in (ours, theirs))
    if names and their_names:
        return bool(names & their_names)
    return not (years and their_years) or any(abs(a - b) <= 1 for a in years for b in their_years)


def clashes(held):
    """An ID two searches hold for different works. held is {ID: {search name: rows}}."""
    for wid, by_search in sorted(held.items()):
        for (a, ours), (b, theirs) in itertools.combinations(by_search.items(), 2):
            if not one_paper(ours, theirs):
                yield f"{wid} names different works in {a} and {b}"


def bib_entries(path):
    """(text above the first marker, [(work id, code, entry text)]). A marker is a "% <id> <code>" line."""
    with open(path, encoding="utf-8") as f:
        parts = re.split(r"^% ((?:W|S\d-|H-|E-)\d+) (\S+)\n", f.read(), flags=re.M)
    return parts[0], [tuple(parts[i:i + 3]) for i in range(1, len(parts), 3)]


def entry_problem(wid, authors, text):
    """What is wrong with the text under a work's marker line, or None."""
    keys = [k.replace("_", "-") for k in re.findall(r"^@\w+\{([^,\s]*),", text, re.M)]
    if keys != [wid]:
        return f"{wid} needs one entry keyed {wid}, found {', '.join(keys) or 'none'}"
    m = re.search(r"\bauthor\s*=\s*\{(.*?)\}\s*[,}\n]", text, re.I | re.S)
    if not m:
        return f"{wid} entry has no author"
    if authors and first_author_differs(authors[0], m[1]):
        return f"{wid} first author differs from included.jsonl"
    return None


def first_author_differs(expected, field):
    first = field.split(" and ")[0]
    first = re.sub(r"\\[a-zA-Z'\"`^~=.]|[{}]", "", first)  # LaTeX accents
    family = first.split(",")[0] if "," in first else first.split()[-1]
    return letters(family) not in letters(expected)


def screened_ids(search):
    """(file name, work id) for every ID in a screening or seed file that needs a record.

    The files a run acts on, which is not every file the glob below finds: `screening-agent.txt` is the agent's
    proposal, named for `doxo screen --accept` to offer up, and no stage reads it until a person accepts it.
    Holding a draft to the record rule would fail a **Review** that is consistent without it, and the line the
    researcher has since accepted is checked where it counts: in the file the **Shortlist** is built from.
    Saying how many agent decisions still wait is `doxo status`'s job, not this gate's (bautheac/doxo#180).
    """
    def wid(token):
        return f"W{int(token):04d}" if token.isdigit() else token

    here = glob.escape(search)  # the folder of a Review comes from its config, so it is a path first
    screens = [p for p in glob.glob(f"{here}/screening*.txt") + glob.glob(f"{here}/seeds-*.txt")
               if os.path.basename(p) != "screening-agent.txt"]
    for path in sorted(screens):
        for p in lines(path):
            if p[0].startswith("H-") and p[1:2] == ["exc"] and "arxiv" in p:
                continue
            for token in p[1:] if p[0] == "title" else p[:1]:
                yield os.path.basename(path), wid(token)
    title_pass = f"{search}/title_pass.txt"
    if os.path.exists(title_pass):
        for p in lines(title_pass):
            for token in p:
                yield "title_pass.txt", wid(token)


def tab_rows(path):
    """The rows of a tab-separated file, cut on the tab and on nothing else.

    Not `lines`, which cuts on arbitrary whitespace and is right for the screening and seed files that are
    written that way: a query family is a TOML table key, and a quoted key may hold a space, so whitespace
    would turn `Q1 alpha` into two columns and read the next one as the family.
    """
    with open(path, encoding="utf-8") as f:
        return [row.rstrip("\n").split("\t") for row in f if row.strip()]


def skipped_sources(search):
    """The Sources this Search answered nothing for, as (source, variable, [query families]).

    `hits.tsv` keeps a row per run, so a pair's last row is what the **Search** holds now: a rerun after the
    key arrived leaves its own row and settles the skip, though the earlier row stays in the file as
    history. One entry per **Source**, because one missing key costs that **Source** under every query
    family of the **Search**, and the auditor wants the **Source**, not a line per pair.
    """
    path = f"{search}/hits.tsv"
    last = {}  # (source, query family) -> the http cell of its latest row, which is today's answer
    for fields in tab_rows(path) if os.path.exists(path) else []:
        if len(fields) > 2:
            last[(fields[0], fields[1])] = fields[2]
    by_source = {}  # (source, variable) -> the query families still left skipped under it
    for (source, family), http in last.items():
        if http.startswith("skipped:"):
            by_source.setdefault((source, http[len("skipped:"):]), []).append(family)
    return [(source, var, families) for (source, var), families in by_source.items()]


def check(review):
    """(problems, included works, coverage notes) for the **Searches** of a **Review**.

    A coverage note says a **Source** a **Search** last skipped for want of its key. It is never a problem:
    a **Review** whose only gap is a key nobody set stays green, and says what it did not cover.
    """
    searches = [s.rstrip("/") for s in sorted(glob.glob(f"{glob.escape(str(review.searches))}/search-*/"))]
    coverage = []
    for search in searches:
        for source, var, families in skipped_sources(search):
            coverage.append(f"coverage: {os.path.basename(search)} skipped {source} for "
                            f"{', '.join(families)}: no {var} environment variable is set")
    problems, included = [], {}  # included: the work's first ID -> its row
    records = {s: [r for path in glob.glob(f"{glob.escape(s)}/*.jsonl") for r in rows(path) if "id" in r]
               for s in searches}
    into = {r["id"]: r["merged_into"] for s in searches for r in records[s] if r.get("merged_into")}
    all_ids = {r["id"] for s in searches for r in records[s]}
    held = {}
    for search in searches:
        for r in records[search]:
            if marks(r):
                held.setdefault(r["id"], {}).setdefault(os.path.basename(search), []).append(r)
    problems += clashes(held)
    for search in searches:
        shortlist = f"{search}/included.jsonl"
        found = rows(shortlist) if os.path.exists(shortlist) else []  # a new search has none yet
        for wid, ids in repeated((w["id"], w["id"]) for w in found):
            problems.append(f"included.jsonl: ID {wid} appears {len(ids)} times")
        stands_for = standing_rows(into, found)
        status = {w["id"]: w["status"] for w in found}
        for w in found:
            other = stands_for[w["id"]]
            if w["status"] == "inc" and status[other] != "inc":
                problems.append(f"included.jsonl: {w['id']} is included but is the same work as {other}, which is not")
        unmarked = [w for w in found if w["status"] == "inc" and w["id"] not in into]
        for (kind, value), ids in repeated((w["id"], key) for w in unmarked for key in marks(w) if key[0] != "title"):
            problems.append(f"included.jsonl: {', '.join(ids)} share {kind} {value}")
        for w in found:
            if w["status"] == "inc" and stands_for[w["id"]] == w["id"]:
                included.setdefault(first(into, w["id"]), w)

        known = {r["id"] for r in records[search]}
        for name, wid in screened_ids(search):
            if wid not in known:
                problems.append(f"{name}: {wid} has no record")

    for doi, ids in repeated((w["id"], (w.get("doi") or "").lower()) for w in included.values()):
        problems.append(f"included.jsonl: {', '.join(ids)} share DOI {doi}")
    apart = set()  # pairs of work IDs a hand mark says are different works
    for search in searches:
        for w in (rows(f"{search}/included.jsonl") if os.path.exists(f"{search}/included.jsonl") else []):
            named = w.get("distinct_from", [])
            if not isinstance(named, list) or not all(isinstance(i, str) for i in named):
                problems.append(f"included.jsonl: {w['id']} distinct_from must be a list of IDs")
                continue
            for other in named:
                if other not in all_ids:
                    problems.append(f"included.jsonl: {w['id']} distinct_from names {other}, which has no record")
                apart.add(frozenset((first(into, w["id"]), first(into, other))))
    for _, ids in repeated((w["id"], letters(w.get("title"))) for w in included.values()):
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if frozenset((first(into, a), first(into, b))) not in apart:
                    problems.append(f"included.jsonl: {a}, {b} share a title")

    if not review.bibliography.is_file():
        # A Review with included works and no bibliography is a run short, not a file to open: one line
        # says what to run. A Review with nothing included has no bibliography to need yet, so the absent
        # file is no problem, and the checks above are all there is to say.
        if included:
            problems.append(f"{review.bibliography.name}: not written yet: run doxo bibliography")
        return problems, len(included), coverage

    bib_name = review.bibliography.name
    above, blocks = bib_entries(review.bibliography)
    if re.search(r"^@\w+\{", above, re.M):
        problems.append(f"{bib_name}: an entry sits above the first marker line")
    for wid, ids in repeated((wid, wid) for wid, _, _ in blocks):
        problems.append(f"{bib_name}: {wid} has {len(ids)} marker lines")
    bib = {wid: (code, text) for wid, code, text in blocks}
    for wid in sorted(included.keys() - bib.keys()):
        problems.append(f"{bib_name}: no entry for included work {wid}")
    for wid in sorted(bib.keys() - included.keys()):
        problems.append(f"{bib_name}: {wid} is not an included work")
    for wid in sorted(included.keys() & bib.keys()):
        code, entry = bib[wid]
        if code != included[wid].get("code"):
            problems.append(f"{bib_name}: {wid} is coded {code}, included.jsonl says {included[wid].get('code')}")
        problem = entry_problem(wid, included[wid].get("authors"), entry)
        if problem:
            problems.append(f"{bib_name}: {problem}")
    return problems, len(included), coverage


def main(argv):
    """Run the check on the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo check",
        description="Check that the Review's committed search data agrees with itself, and its "
                    "bibliography with that data. Prints a coverage line for every Source a Search "
                    "skipped for want of its key, which reports the search rather than faulting it. "
                    "Writes nothing. Exits 1 on any problem, 0 if there "
                    "is none, so that CI can run it.",
    )
    parser.parse_args(argv)  # the searches and the bibliography come from doxo.toml, not the command
    review = find()
    review.stop_if_unusable("searches", "bibliography")
    problems, n, coverage = check(review)
    for note in coverage:  # what the Search did not cover, ahead of whether what it wrote agrees
        print(note)
    print("\n".join(problems) if problems else f"search data consistent: {n} included works")
    sys.exit(1 if problems else 0)
