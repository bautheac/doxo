#!/usr/bin/env python3
"""Stage 2: merge records into works by DOI, arXiv ID and normalised title.

Usage: python3 scripts/lit_dedupe.py <search dir>
Reads records*.jsonl, writes works.jsonl (one line per work, with every source
and query that found it). Fills missing arXiv metadata from the arXiv API.
A rerun keeps every earlier row, its ID and its stored values, as shared/kept_rows.py
describes, and prints where the records differ from them.
A request that still fails after retries stops the run before works.jsonl is written.
"""
import glob, json, re, sys

from shared.kept_rows import Kept, identifiers, source_ids
from shared.source_fetch import require, stop_unwritten
from shared.work_identity import arxiv_in_doi, norm_doi, published, title_key, unversioned

D = sys.argv[1]
recs = [json.loads(l) for p in sorted(glob.glob(f"{D}/records*.jsonl")) for l in open(p)]


def keys(r):
    doi = norm_doi(r.get("doi"))
    if arxiv_in_doi(doi):
        r["arxiv"] = r.get("arxiv") or arxiv_in_doi(doi)
    return identifiers(r)


parent = {}
def find(x):
    while parent.setdefault(x, x) != x:
        parent[x] = parent[parent[x]]; x = parent[x]
    return x

for i, r in enumerate(recs):
    ks = keys(r) or [f"rec:{i}"]
    r["_k"] = ks
    for k in ks[1:]:
        parent[find(k)] = find(ks[0])
    find(ks[0])

groups = {}
for r in recs:
    groups.setdefault(find(r["_k"][0]), []).append(r)


def describe(g):
    """One work from the records of it."""
    # Records of the published version supply the metadata, then the others,
    # with arXiv-source records last.
    g = sorted(g, key=lambda r: (not published(r), r["source"] == "arxiv"))
    pick = lambda f: next((r[f] for r in g if r.get(f)), None)
    w = {f: pick(f) for f in ("title", "year", "doi", "arxiv", "openalex", "s2", "venue", "type", "authors", "abstract", "cited_by", "retracted")}
    # An arXiv DOI only repeats the arXiv ID; keep the first other DOI instead.
    w["doi"] = next((r["doi"] for r in g if r.get("doi") and not arxiv_in_doi(r["doi"])), None)
    w["abstract"] = max((r.get("abstract") or "" for r in g), key=len)
    w["found_by"] = sorted({f"{r['source']}:{r['query']}" for r in g})
    w["n_records"] = len(g)
    return w


def short_title_key(w):
    # A short title is no merge key: it finds an earlier work only with its year.
    t = title_key(w.get("title"))
    return [] if len(t) > 25 else [f"short:{t}|{w.get('year')}"]


# Every earlier work stays, under its ID: screening decisions, seed lists, PDF names
# and Altero items all refer to it.
works = Kept(f"{D}/works.jsonl", "W{:04d}", lambda w: identifiers(w) + source_ids(w) + short_title_key(w), "found_by")
found = {}  # ID of an earlier work -> its records in this run
new = []    # the records of each work not held yet
taken = set()  # earlier works already matched on a short title alone
for g in groups.values():
    named = list(dict.fromkeys(k for r in g for k in r["_k"] if not k.startswith("rec:")))
    matches = works.matching(named + [k for r in g for k in source_ids(r)])
    if matches:
        w = works.one_work(matches)
    elif not named:  # two works of one short title stay two
        w = next((m for k in short_title_key(g[0]) for m in works.matching([k]) if m["id"] not in taken), None)
    else:
        w = None
    if w:
        taken.add(w["id"])
        found.setdefault(w["id"], []).extend(g)
    else:
        new.append(g)

described = {wid: describe(g) for wid, g in found.items()}
new = [describe(g) for g in new]

# Fill missing title, abstract, year and authors of arXiv works (MCP and web
# hits often carry only an ID and a title) from the arXiv API. Fields that a
# source or an earlier run already gave are not asked for.
ARXIV_FIELDS = ("title", "abstract", "year", "authors")
pairs = [(w, {}) for w in new] + [(w, works.by_id[wid]) for wid, w in described.items()]
missing = [w for w, held in pairs if w["arxiv"] and not all(w.get(f) or held.get(f) for f in ARXIV_FIELDS)]
ns = {"a": "http://www.w3.org/2005/Atom"}
for i in range(0, len(missing), 50):
    batch = missing[i:i + 50]
    with stop_unwritten(f"{D}/works.jsonl"):
        feed = require("https://export.arxiv.org/api/query",
                       params={"id_list": ",".join(w["arxiv"] for w in batch), "max_results": 50}).atom()
    for e in feed.findall("a:entry", ns):
        aid = re.search(r"(\d{4}\.\d{4,5})", e.findtext("a:id", namespaces=ns)).group(1)
        for w in batch:
            if unversioned(w["arxiv"]) == aid:
                got = {
                    "title": " ".join(e.findtext("a:title", namespaces=ns).split()),
                    "abstract": " ".join(e.findtext("a:summary", namespaces=ns).split()),
                    "year": int(e.findtext("a:published", namespaces=ns)[:4]),
                    "authors": [a.findtext("a:name", namespaces=ns) for a in e.findall("a:author", ns)],
                }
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
for w in sorted(new, key=lambda w: (-len(w["found_by"]), w["title"] or "")):
    works.new(w)
works.write()
print(f"records {len(recs)} -> works {len(works.rows)}, new {len(new)}; "
      f"flagged retracted/withdrawn {sum(1 for w in works.rows if w.get('retracted'))}")
