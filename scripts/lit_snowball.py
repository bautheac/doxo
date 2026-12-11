#!/usr/bin/env python3
"""Stage 4: one snowball round through OpenAlex (backward references + forward citations).

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_snowball.py <search dir> <round number> <seed id file>'

Seed id file: one work id per line (e.g. W0018), taken from works.jsonl or an
earlier round's snowball file. Writes snowball-<round>.jsonl with every new
candidate, tagged by whether it passes the topic rule used before manual screening.
A request that still fails after retries stops the run before that file is written.
A rerun of a round keeps every earlier row, its ID and its stored values, as
shared/kept_rows.py describes, and prints where OpenAlex differs from them.
"""
import json, os, re, sys

from shared.kept_rows import Kept, first_work, merged_ids, sure_keys, title_keys
from shared.source_fetch import fetch, in_path, require, stop_unwritten
from shared.work_identity import norm_doi, title_key

D, ROUND, SEEDS = sys.argv[1], sys.argv[2], sys.argv[3]
KEY = os.environ["openalex_api_key"]

known = {}
for path in [f"{D}/works.jsonl"] + [f"{D}/snowball-{r}.jsonl" for r in range(1, int(ROUND))]:
    for l in open(path):
        w = json.loads(l)
        known[w["id"]] = w
seed_ids = [l.split()[0] for l in open(SEEDS) if l.strip() and not l.startswith("#")]


def oa(path, request=require, **params):
    """The JSON answer. request=fetch where OpenAlex may not have the work: that
    gives None. A request that still fails stops the run before anything is
    written, so a partial round never replaces a full one."""
    with stop_unwritten(f"{D}/snowball-{ROUND}.jsonl", on=path):
        r = request(f"https://api.openalex.org/{path}", params={**params, "api_key": KEY})
        return r and r.json()


def resolve(w):
    if w.get("openalex"):
        return w["openalex"]
    if w.get("doi"):
        j = oa(f"works/doi:{in_path(w['doi'])}", fetch, select="id")
        if j:
            return j["id"].rsplit("/", 1)[-1]
    if w.get("arxiv"):
        j = oa("works", filter=f"locations.landing_page_url:https://arxiv.org/abs/{w['arxiv']}", select="id")
        if j["results"]:
            return j["results"][0]["id"].rsplit("/", 1)[-1]
    return None


known_oa = {w.get("openalex") for w in known.values()} - {None}
known_doi = {norm_doi(w.get("doi")) for w in known.values()} - {None}
known_t = {title_key(w.get("title")) for w in known.values()}

cand = {}  # openalex id -> set of (direction, seed)
unresolved = []
merged = merged_ids(D)
for sid in seed_ids:
    w = first_work(known, merged, sid)
    oid = resolve(w)
    if not oid:
        unresolved.append(sid)
        continue
    for ref in oa(f"works/{oid}", select="referenced_works").get("referenced_works") or []:
        cand.setdefault(ref.rsplit("/", 1)[-1], set()).add(f"back:{sid}")
    cursor = "*"
    while cursor:
        j = oa("works", filter=f"cites:{oid}", select="id", **{"per-page": 200, "cursor": cursor})
        for c in j["results"]:
            cand.setdefault(c["id"].rsplit("/", 1)[-1], set()).add(f"fwd:{sid}")
        cursor = j.get("meta", {}).get("next_cursor") if j["results"] else None

# Every earlier candidate of this round stays, under its ID: screening files, seed lists,
# PDFs and Altero items refer to it.
round_rows = Kept(f"{D}/snowball-{ROUND}.jsonl", f"S{ROUND}-{{:04d}}", lambda w: sure_keys(w) + title_keys(w), "via",
                  held_here=known.values())
held_oa = {w.get("openalex") for w in round_rows.rows}
cand = {k: v for k, v in cand.items() if k not in known_oa or k in held_oa}

TOPIC = re.compile(r"analyst|equity research|earnings call|conference call|sell-side|investment research|financial report", re.I)
AI = re.compile(r"language model|llm|gpt|chatgpt|generative|artificial intelligence|\bai\b|agent|machine learning|nlp|transformer|bert", re.I)
ROLE = re.compile(r"information discovery|interpretation role|discovery role|information intermediar|information processing|private information", re.I)

ids = list(cand)
out = []
for i in range(0, len(ids), 50):
    j = oa("works", filter="openalex_id:" + "|".join(ids[i:i + 50]), **{"per-page": 50},
           select="id,title,publication_year,doi,abstract_inverted_index,primary_location,type,cited_by_count,is_retracted,authorships")
    for w in j["results"]:
        inv = w.get("abstract_inverted_index") or {}
        pos = {p: t for t, ps in inv.items() for p in ps}
        abstract = " ".join(pos[p] for p in sorted(pos))
        doi = norm_doi(w.get("doi"))
        title = w.get("title") or ""
        text = f"{title} {abstract}"
        oid = w["id"].rsplit("/", 1)[-1]
        out.append(dict(
            openalex=oid, title=title, year=w.get("publication_year"), doi=doi,
            authors=[a["author"]["display_name"] for a in w.get("authorships") or []],
            venue=((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
            type=w.get("type"), cited_by=w.get("cited_by_count"), retracted=w.get("is_retracted"),
            abstract=abstract[:3000], via=sorted(cand[oid]),
            passes_rule=bool(TOPIC.search(text) and (AI.search(text) or ROLE.search(text))),
        ))

# A candidate is an earlier row if it has that row's OpenAlex ID or DOI. Those are
# matched first, so that a title alone cannot take a row from its own candidate.
taken, unmatched, new = set(), [], []


def put(row, c):
    taken.add(row["id"])
    round_rows.fill(row, c)
    round_rows.note(row, c)


for c in out:
    row = round_rows.join(sure_keys(c))
    if row:
        put(row, c)
    else:
        unmatched.append(c)
for c in unmatched:
    row = round_rows.by_title(title_keys(c), [c], taken)
    if row:
        put(row, c)
    elif not ((c["doi"] and c["doi"] in known_doi) or title_key(c["title"]) in known_t):
        new.append(c)
for c in sorted(new, key=lambda w: (not w["passes_rule"], -len(w["via"]))):
    round_rows.new(c)
for c in new:  # two new candidates can be one work
    round_rows.join(sure_keys(c))
round_rows.write()
works = round_rows.works()
print(f"seeds {len(seed_ids)} (unresolved in OpenAlex: {unresolved}); "
      f"candidates {len(works)}, new {sum(c in works for c in new)}; "
      f"pass topic rule {sum(w['passes_rule'] for w in works)}")
