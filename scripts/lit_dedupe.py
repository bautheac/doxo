#!/usr/bin/env python3
"""Stage 2: merge records into works by DOI, arXiv ID and normalised title.

Usage: python3 scripts/lit_dedupe.py <search dir>
Reads records*.jsonl, writes works.jsonl (one line per work, with every source
and query that found it). Fills missing arXiv metadata from the arXiv API.
A request that still fails after retries stops the run before works.jsonl is written.
"""
import glob, json, re, sys

from shared.source_fetch import Failed, require

D = sys.argv[1]
recs = [json.loads(l) for p in sorted(glob.glob(f"{D}/records*.jsonl")) for l in open(p)]


def ntitle(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()[:120] or None


def keys(r):
    k = []
    doi = r.get("doi")
    if doi and doi.startswith("10.48550/arxiv."):
        r["arxiv"] = r.get("arxiv") or doi.split("arxiv.", 1)[1]
        doi = None
    if doi: k.append("doi:" + doi)
    if r.get("arxiv"): k.append("ax:" + re.sub(r"v\d+$", "", r["arxiv"]))
    if ntitle(r.get("title")) and len(ntitle(r["title"])) > 25: k.append("t:" + ntitle(r["title"]))
    return k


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

# DOI prefixes of preprint servers and data repositories, not published versions.
PREPRINT_DOI = ("10.48550/", "10.2139/ssrn", "10.5281/", "10.17605/", "10.6084/", "10.21203/", "10.31219/", "10.31235/")


def published(r):
    doi = (r.get("doi") or "").lower()
    return bool(doi) and not doi.startswith(PREPRINT_DOI)


works = []
for g in groups.values():
    # Records of the published version supply the metadata, then the others,
    # with arXiv-source records last.
    g.sort(key=lambda r: (not published(r), r["source"] == "arxiv"))
    pick = lambda f: next((r[f] for r in g if r.get(f)), None)
    w = {f: pick(f) for f in ("title", "year", "doi", "arxiv", "openalex", "s2", "venue", "type", "authors", "abstract", "cited_by", "retracted")}
    # An arXiv DOI only repeats the arXiv ID; keep the first other DOI instead.
    w["doi"] = next((r["doi"] for r in g if r.get("doi") and not r["doi"].lower().startswith("10.48550/")), None)
    w["abstract"] = max((r.get("abstract") or "" for r in g), key=len)
    w["found_by"] = sorted({f"{r['source']}:{r['query']}" for r in g})
    w["n_records"] = len(g)
    works.append(w)

# Fill missing title, abstract, year and authors of arXiv works (MCP and web
# hits often carry only an ID and a title) from the arXiv API. Fields that a
# source already gave are kept.
ARXIV_FIELDS = ("title", "abstract", "year", "authors")
missing = [w for w in works if w["arxiv"] and not all(w.get(f) for f in ARXIV_FIELDS)]
ns = {"a": "http://www.w3.org/2005/Atom"}
for i in range(0, len(missing), 50):
    batch = missing[i:i + 50]
    try:
        feed = require("https://export.arxiv.org/api/query",
                       params={"id_list": ",".join(w["arxiv"] for w in batch), "max_results": 50}).atom()
    except Failed as e:
        sys.exit(f"{e}; {D}/works.jsonl not written")
    for e in feed.findall("a:entry", ns):
        aid = re.search(r"(\d{4}\.\d{4,5})", e.findtext("a:id", namespaces=ns)).group(1)
        for w in batch:
            if re.sub(r"v\d+$", "", w["arxiv"]) == aid:
                got = {
                    "title": " ".join(e.findtext("a:title", namespaces=ns).split()),
                    "abstract": " ".join(e.findtext("a:summary", namespaces=ns).split()),
                    "year": int(e.findtext("a:published", namespaces=ns)[:4]),
                    "authors": [a.findtext("a:name", namespaces=ns) for a in e.findall("a:author", ns)],
                }
                for f in ARXIV_FIELDS:
                    w[f] = w.get(f) or got[f]

# Withdrawn arXiv papers say so in the abstract or comment.
for w in works:
    if re.search(r"\b(withdrawn|withdraw this paper)\b", w["abstract"] or "", re.I):
        w["retracted"] = w.get("retracted") or "withdrawn?"

# Keep the IDs of an earlier run: screening decisions, seed lists, PDF names and
# Altero items all refer to them. Only works not seen before get new numbers.
def id_keys(w):
    # Short-titled works without DOI have no merge key; match them on title and year.
    return keys(w) or [f"ts:{ntitle(w.get('title'))}|{w.get('year')}"]


old = {}
try:
    for line in open(f"{D}/works.jsonl"):
        o = json.loads(line)
        for k in id_keys(o):
            old.setdefault(k, []).append(o["id"])
except FileNotFoundError:
    pass
works.sort(key=lambda w: (-len(w["found_by"]), w["title"] or ""))
taken = {None}
for w in works:
    w["id"] = next((i for k in id_keys(w) for i in old.get(k, []) if i not in taken), None)
    taken.add(w["id"])
n = max((int(i[1:]) for ids in old.values() for i in ids), default=0)
for w in works:
    if w["id"] is None:
        n += 1
        w["id"] = f"W{n:04d}"
with open(f"{D}/works.jsonl", "w") as f:
    for w in works:
        f.write(json.dumps(w) + "\n")
print(f"records {len(recs)} -> works {len(works)}; flagged retracted/withdrawn {sum(1 for w in works if w.get('retracted'))}")
