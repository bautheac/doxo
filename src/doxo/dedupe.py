"""Merge one **Search**'s records into works by DOI, arXiv ID and normalised title.

`doxo dedupe <search>` reads `records*.jsonl` and writes `works.jsonl` (one line per work, with
every source and query that found it). It fills missing arXiv metadata from the arXiv API. A rerun
keeps every earlier row, its ID and its stored values, as `doxo.kept_rows` describes, and prints
where the records differ from them. A request that still fails after retries stops the run before
`works.jsonl` is written. A new work another file of the Search already holds is marked merged_into
that row (`Kept.link_to_other_files`); Semantic Scholar is asked only for the DOI or arXiv ID such a
work lacks.

Beside the stage, the module answers one question for another stage, because `records*.jsonl` is its file
and no other module globs it: `seen_in_records` gives the DOIs, arXiv IDs and titles the **Records** hold.
It gives those values and never the rows, whose `id` a stage would take for the **Work** they name.
"""
import argparse, glob, json, re
from typing import NamedTuple

from doxo import credentials, other_key, search_name, sources
from doxo.kept_rows import Kept, doi_keys, sure_keys, title_keys
from doxo.review import find
from doxo.source_fetch import require, stop_unwritten
from doxo.work_identity import arxiv_in_doi, norm_doi, published, title_key, unversioned

ASKS_WITH = ()  # arXiv needs no key, and semantic_scholar_api_key is sent to Semantic Scholar only where set


def keys(r):
    doi = norm_doi(r.get("doi"))
    if arxiv_in_doi(doi):
        r["arxiv"] = r.get("arxiv") or arxiv_in_doi(doi)
    return doi_keys(r) + title_keys(r)


def grouped(records, keys_of):
    """records in groups: two that share a key, directly or through others, are in one."""
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x

    named = [keys_of(r) or [f"rec:{i}"] for i, r in enumerate(records)]
    for ks in named:
        for k in ks:
            parent[find(k)] = find(ks[0])
    groups = {}
    for r, ks in zip(records, named):
        groups.setdefault(find(ks[0]), []).append(r)
    return list(groups.values())


def describe(g):
    """One work from the records of it."""
    # Records of the published version supply the metadata, then the others,
    # with arXiv-source records last.
    g = sorted(g, key=lambda r: (not published(r), r["source"] == "arxiv"))
    pick = lambda f: next((r[f] for r in g if r.get(f)), None)
    w = {f: pick(f) for f in ("title", "year", "doi", "arxiv", "openalex", "s2", "venue", "type", "authors", "abstract", "cited_by", "retracted")}
    # An arXiv DOI only repeats the arXiv ID; keep the first other DOI instead.
    w["doi"] = next((r["doi"] for r in g if r.get("doi") and not arxiv_in_doi(r["doi"])), None)
    # The native IDs of imported entries, written only where a Record has one, so other works keep their bytes.
    w.update({f: pick(f) for f in ("eid", "ut") if pick(f)})
    for scholar in ("scholar", "scholar_cluster"):  # only a work Scholar found has them; snowball asks the cluster
        if pick(scholar):
            w[scholar] = pick(scholar)
    w["abstract"] = max((r.get("abstract") or "" for r in g), key=len)
    w["found_by"] = sorted({f"{r['source']}:{r['query']}" for r in g})
    w["n_records"] = len(g)
    return w


def short_title_key(w):
    # A short title is no merge key: it finds an earlier work only with its year, and
    # only one that has no DOI or arXiv ID.
    t = title_key(w.get("title"))
    return [] if doi_keys(w) or title_keys(w) else [f"short:{t}|{w.get('year')}"]


def sure(records):
    return [k for r in records for k in sure_keys(r)]


def _records(search):
    """Every row of the **Search**'s **Records**, of a split set too, read in the order of their names."""
    rows = []
    for p in sorted(glob.glob(f"{glob.escape(search)}/records*.jsonl")):
        with open(p) as f:  # not read_text(): a blank line inside a records file is damage to see, not to skip
            rows += [json.loads(l) for l in f]
    return rows


class Seen(NamedTuple):
    """What a set of rows already says is known: sets of values, as `doxo work_identity` reads them."""

    doi: set     # every DOI the rows carry, bare and lower case
    arxiv: set   # every arXiv ID, without its version
    title: set   # every title, as its key

    @classmethod
    def of(cls, rows):
        """These rows' answer to "has this work been seen", each identifier they name read as one.

        Any rows answer, not a **Search**'s **Records** alone, so that a stage which asks the same question of
        the works it read and of the Records asks it once: a row that names no DOI, no arXiv ID and no title
        is silent rather than a value every blank row shares.
        """
        return cls({k for k in (norm_doi(r.get("doi")) for r in rows) if k},
                   {k for k in (unversioned(r.get("arxiv")) for r in rows) if k},
                   {k for k in (title_key(r.get("title")) for r in rows) if k})


def seen_in_records(search):
    """The DOIs, arXiv IDs and titles a **Search**'s **Records** hold, for a stage that asks what it has seen.

    A stage asks here instead of reaching into `records*.jsonl`, that file being this stage's own
    (bautheac/doxo#140). It is worth asking of the **Records** and not only of the works: `doxo dedupe` folds a
    group of them into one work row, which cannot carry every identifier of the group, so a DOI, an arXiv ID or a
    title can live in no works file and still tell a stage it holds the work already (bautheac/doxo#138).

    Keys and not rows, on purpose. A row carries an `id`, and a stage that lets the last row of an ID speak for a
    work would let a **Record** retitle the work of an earlier stage and decide what that stage asks a source
    with, which is the ordering hazard measured in bautheac/doxo#138. Values answer the same question and cannot
    be taken for a work.
    """
    return Seen.of(_records(search))


def main(argv):
    """Merge the records of the Search named into works, in the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo dedupe",
        description="Merge a Search's records into works by DOI, arXiv ID and normalised title. "
                    "Reads records*.jsonl, writes works.jsonl (one line per work, with every source "
                    "and query that found it). Fills missing arXiv metadata from the arXiv API. A "
                    "rerun keeps every earlier row, its ID and its stored values, and prints where "
                    "the records differ from them. A request that still fails after retries stops "
                    "the run before works.jsonl is written. A new work with a DOI and no arXiv ID, or "
                    "the reverse, that another file of the Search shares no key with is looked up in "
                    "Semantic Scholar for the one it lacks; the semantic_scholar_api_key variable is "
                    "sent too where it is set. Such a work is marked merged_into the earliest row it "
                    "shares a DOI, arXiv ID or source ID with in the Search's other files. Each lookup "
                    "answer is added to lookups.jsonl as it comes, even if a later request then stops "
                    "the run, and a key answered is not asked again; a key Semantic Scholar did not "
                    "hold is asked again only with --retry-not-held.",
    )
    search_name.add_argument(parser)
    other_key.add_argument(parser)
    args = parser.parse_args(argv)
    review = find()
    credentials.preflight()  # the key file, before this stage reads or writes any of the Search's files
    D = review.search(args.search)
    recs = _records(D)

    for i, r in enumerate(recs):
        r["_k"], r["_at"] = keys(r), i

    groups = grouped(recs, lambda r: r["_k"])

    # Every earlier work stays, under its ID: screening decisions, seed lists, PDF names
    # and Zotero items all refer to it.
    works = Kept(f"{D}/works.jsonl", "W{:04d}", lambda w: sure_keys(w) + title_keys(w) + short_title_key(w), "found_by")
    found = {}  # ID of an earlier work -> its records in this run


    def put(w, records):
        found.setdefault(w["id"], []).extend(records)
        for r in records:
            works.note(w, r)

    # A group may hang together by a title alone. So it is taken apart into the records that
    # identifiers connect, and only those can show two earlier works to be one.
    parts = [grouped(g, sure_keys) for g in groups]
    for part in (p for of_group in parts for p in of_group):
        works.join(sure(part))
    by_title_only = []  # the groups that no identifier finds a work for
    for g, of_group in zip(groups, parts):
        held, rest = [], []
        for part in of_group:
            matches = works.matching(sure(part))
            if matches:
                held.append((matches[0], part))
            else:
                rest += part
        if not held:
            by_title_only.append(g)
            continue
        for w, part in held:
            put(w, part)
        if rest:  # the rest of the group goes with it, to a work it does not differ from if any
            put(next((w for w, _ in held if not works.differs(w, rest)), held[0][0]), rest)

    taken = set(found)  # a title alone does not take a work that has its own records
    new_groups = []     # the records of each work not held yet
    for g in by_title_only:
        named = any(r["_k"] for r in g)  # two works of one short title stay two
        w = works.by_title([k for r in g for k in title_keys(r)] if named else short_title_key(g[0]), g, taken)
        if w:
            taken.add(w["id"])
            put(w, g)
        else:
            new_groups.append(g)

    # In the order read, which decides between records that are otherwise as good.
    described = {wid: describe(sorted(g, key=lambda r: r["_at"])) for wid, g in found.items()}
    new = [describe(g) for g in new_groups]

    # Fill missing title, abstract, year and authors of arXiv works (MCP and web
    # hits often carry only an ID and a title) from the arXiv API. Fields that a
    # source or an earlier run already gave are not asked for.
    ARXIV_FIELDS = ("title", "abstract", "year", "authors")
    pairs = [(w, {}) for w in new] + [(w, works.by_id[wid]) for wid, w in described.items()]
    missing = [w for w, held in pairs if w["arxiv"] and not all(w.get(f) or held.get(f) for f in ARXIV_FIELDS)]
    for i in range(0, len(missing), 50):
        batch = missing[i:i + 50]
        with stop_unwritten(f"{D}/works.jsonl"):
            feed = sources.arxiv({"id_list": ",".join(w["arxiv"] for w in batch), "max_results": 50}, request=require).atom()
        for got in sources.arxiv_entries(feed):
            for w in batch:
                if unversioned(w["arxiv"]) == got["arxiv"]:
                    for f in ARXIV_FIELDS:
                        w[f] = w.get(f) or got[f]

    # Withdrawn arXiv papers say so in the abstract or comment.
    for w, held in pairs:
        if re.search(r"\b(withdrawn|withdraw this paper)\b", w["abstract"] or held.get("abstract") or "", re.I):
            w["retracted"] = w.get("retracted") or "withdrawn?"

    for wid, w in described.items():
        held, n_records = works.by_id[wid], w.pop("n_records")
        works.fill(held, w)
        held["n_records"] = max(held.get("n_records") or 0, n_records)  # like found_by, it never shrinks
    for w, g in sorted(zip(new, new_groups), key=lambda p: (-len(p[0]["found_by"]), p[0]["title"] or "")):
        works.new(w)
        for r in g:
            works.note(w, r)
    for part in (p for g in new_groups for p in grouped(g, sure_keys)):  # two new works can be one
        works.join(sure(part))
    works.link_to_other_files(other_key.Lookups(D, f"{D}/works.jsonl", args.retry_not_held))
    works.write()
    held = works.works()
    if not sources.semantic_scholar_has_key():
        print("no semantic_scholar_api_key environment variable is set: no key was sent to Semantic Scholar")
    print(f"records {len(recs)} -> works {len(held)}, new {sum(w in held for w in new)}; "
          f"flagged retracted/withdrawn {sum(1 for w in held if w.get('retracted'))}")
