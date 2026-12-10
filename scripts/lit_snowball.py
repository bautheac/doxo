#!/usr/bin/env python3
"""Stage 4: one snowball round through OpenAlex (backward references + forward citations).

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_snowball.py <search dir> <round number> <seed id file>'

Seed id file: one work id per line (e.g. W0018), taken from works.jsonl or an
earlier round's snowball file. Writes snowball-<round>.jsonl with every new
candidate, tagged by whether it passes the topic rule used before manual screening.
"""
import json, os, re, sys, time
import requests

D, ROUND, SEEDS = sys.argv[1], sys.argv[2], sys.argv[3]
KEY = os.environ["openalex_api_key"]
S = requests.Session()

known = {}
for path in [f"{D}/works.jsonl"] + [f"{D}/snowball-{r}.jsonl" for r in range(1, int(ROUND))]:
    for l in open(path):
        w = json.loads(l)
        known[w["id"]] = w
seed_ids = [l.split()[0] for l in open(SEEDS) if l.strip() and not l.startswith("#")]


def oa(path, **params):
    """GET with retries on 429 and 5xx. A request that still fails stops the run
    before anything is written, so a partial round never replaces a full one."""
    for attempt in range(5):
        r = S.get(f"https://api.openalex.org/{path}", params={**params, "api_key": KEY}, timeout=60)
        if r.status_code != 429 and r.status_code < 500:
            break
        time.sleep(2 ** attempt)
    if r.status_code == 429 or r.status_code >= 500:
        sys.exit(f"OpenAlex {r.status_code} on {path} after retries; snowball-{ROUND}.jsonl not written")
    return r


def oa_json(path, **params):
    """Like oa(), for requests that must succeed: any non-200 stops the run."""
    r = oa(path, **params)
    if r.status_code != 200:
        sys.exit(f"OpenAlex {r.status_code} on {path}; snowball-{ROUND}.jsonl not written")
    return r.json()


def resolve(w):
    if w.get("openalex"):
        return w["openalex"]
    if w.get("doi"):
        r = oa(f"works/doi:{w['doi']}", select="id")
        if r.status_code == 200:
            return r.json()["id"].rsplit("/", 1)[-1]
    if w.get("arxiv"):
        r = oa("works", filter=f"locations.landing_page_url:https://arxiv.org/abs/{w['arxiv']}", select="id")
        if r.status_code == 200 and r.json()["results"]:
            return r.json()["results"][0]["id"].rsplit("/", 1)[-1]
    return None


def ntitle(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()[:120]


known_oa = {w.get("openalex") for w in known.values()} - {None}
known_doi = {w.get("doi") for w in known.values()} - {None}
known_t = {ntitle(w.get("title")) for w in known.values()}

cand = {}  # openalex id -> set of (direction, seed)
unresolved = []
for sid in seed_ids:
    w = known[sid]
    oid = resolve(w)
    if not oid:
        unresolved.append(sid)
        continue
    for ref in oa_json(f"works/{oid}", select="referenced_works").get("referenced_works") or []:
        cand.setdefault(ref.rsplit("/", 1)[-1], set()).add(f"back:{sid}")
    cursor = "*"
    while cursor:
        j = oa_json("works", filter=f"cites:{oid}", select="id", **{"per-page": 200, "cursor": cursor})
        for c in j.get("results", []):
            cand.setdefault(c["id"].rsplit("/", 1)[-1], set()).add(f"fwd:{sid}")
        cursor = j.get("meta", {}).get("next_cursor") if j.get("results") else None

cand = {k: v for k, v in cand.items() if k not in known_oa}

TOPIC = re.compile(r"analyst|equity research|earnings call|conference call|sell-side|investment research|financial report", re.I)
AI = re.compile(r"language model|llm|gpt|chatgpt|generative|artificial intelligence|\bai\b|agent|machine learning|nlp|transformer|bert", re.I)
ROLE = re.compile(r"information discovery|interpretation role|discovery role|information intermediar|information processing|private information", re.I)

ids = list(cand)
out = []
for i in range(0, len(ids), 50):
    j = oa_json("works", filter="openalex_id:" + "|".join(ids[i:i + 50]), **{"per-page": 50},
                select="id,title,publication_year,doi,abstract_inverted_index,primary_location,type,cited_by_count,is_retracted,authorships")
    for w in j.get("results", []):
        inv = w.get("abstract_inverted_index") or {}
        pos = {p: t for t, ps in inv.items() for p in ps}
        abstract = " ".join(pos[p] for p in sorted(pos))
        doi = (w.get("doi") or "").replace("https://doi.org/", "").lower() or None
        title = w.get("title") or ""
        if (doi and doi in known_doi) or ntitle(title) in known_t:
            continue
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

# A rerun of this round keeps its IDs: screening files, seed lists, PDFs and
# Altero items refer to them. Only candidates not seen before get new numbers.
old = {}
if os.path.exists(f"{D}/snowball-{ROUND}.jsonl"):
    for l in open(f"{D}/snowball-{ROUND}.jsonl"):
        o = json.loads(l)
        old[("oa", o["openalex"])] = o["id"]
        if o.get("doi"):
            old.setdefault(("doi", o["doi"]), o["id"])
out.sort(key=lambda w: (not w["passes_rule"], -len(w["via"])))
taken = {None}
for w in out:
    w["id"] = next((old[k] for k in (("oa", w["openalex"]), ("doi", w["doi"])) if old.get(k) not in taken), None)
    taken.add(w["id"])
n = max((int(i.split("-")[1]) for i in old.values()), default=0)
for w in out:
    if w["id"] is None:
        n += 1
        w["id"] = f"S{ROUND}-{n:04d}"
with open(f"{D}/snowball-{ROUND}.jsonl", "w") as f:
    for w in out:
        f.write(json.dumps(w) + "\n")
print(f"seeds {len(seed_ids)} (unresolved in OpenAlex: {unresolved}); new candidates {len(out)}; pass topic rule {sum(w['passes_rule'] for w in out)}")
