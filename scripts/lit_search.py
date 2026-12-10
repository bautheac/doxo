#!/usr/bin/env python3
"""Seed search (protocol Stage 1) across OpenAlex, Semantic Scholar, CORE and arXiv.

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_search.py docs/research/search-2026-12-10'

Optional third argument "source:query" reruns one pair and appends its results.

Writes <out>/records.jsonl (one normalised record per hit) and <out>/hits.tsv
(source, query, hits reported, records kept). Never prints keys.
"""
import json, os, re, sys, time, xml.etree.ElementTree as ET
import requests

OUT = sys.argv[1]
PER_QUERY = 50
FROM_YEAR = 2018

# Each family: Boolean string (OpenAlex, CORE), plain string (Semantic Scholar),
# arXiv search_query.
QUERIES = {
    "Q1_llm_analyst_report": (
        '("large language model" OR LLM OR GPT OR "generative AI") AND ("analyst report" OR "equity research" OR "sell-side")',
        "large language model analyst report generation equity research",
        '(abs:"large language model" OR abs:LLM OR abs:GPT) AND (abs:"analyst report" OR abs:"equity research" OR abs:"sell-side")',
    ),
    "Q2_llm_earnings_call": (
        '("large language model" OR LLM OR GPT OR ChatGPT) AND ("earnings call" OR "conference call" OR "earnings conference call")',
        "large language model earnings call transcripts analysis",
        '(abs:"large language model" OR abs:LLM OR abs:GPT) AND (abs:"earnings call" OR abs:"conference call")',
    ),
    "Q3_analyst_discovery_interpretation": (
        'analyst AND ("information discovery" OR "information interpretation" OR "discovery and interpretation")',
        "analyst information discovery interpretation roles earnings conference calls",
        'abs:analyst AND (abs:"information discovery" OR abs:"interpretation")',
    ),
    "Q4_llm_context_disclosures": (
        '("large language model" OR LLM) AND (filings OR "corporate disclosure" OR "10-K" OR "earnings call") AND (context OR "historical" OR temporal OR retrieval)',
        "LLM financial disclosures historical context temporal evidence retrieval filings",
        '(abs:"large language model" OR abs:LLM) AND (abs:filings OR abs:disclosure OR abs:"earnings call") AND (abs:context OR abs:temporal OR abs:historical)',
    ),
    "Q5_ai_vs_human_analyst": (
        '("large language model" OR "artificial intelligence" OR AI OR ChatGPT OR GPT-4 OR "multi-agent") AND ("financial analyst" OR "financial analysts" OR "sell-side analyst" OR "professional analyst" OR "professional analysts" OR "analyst forecast" OR "analyst reports")',
        "can AI match professional financial analysts reports comparison",
        '(abs:"large language model" OR abs:ChatGPT OR abs:GPT OR abs:AI) AND (abs:"financial analyst" OR abs:"sell-side" OR abs:"professional analysts" OR abs:"analyst forecasts" OR abs:"analyst reports")',
    ),
    "Q6_llm_financial_insight_eval": (
        '("large language model" OR LLM) AND ("financial insight" OR "investment insight" OR "financial analysis") AND (evaluation OR benchmark)',
        "evaluating LLM generated financial insights benchmark financial analysis",
        '(abs:"large language model" OR abs:LLM) AND (abs:"financial analysis" OR abs:"investment insight") AND (abs:benchmark OR abs:evaluation)',
    ),
    "Q7_llm_agent_earnings_forecast": (
        '("large language model" OR LLM OR agent OR agents) AND ("earnings forecast" OR "earnings forecasting" OR "earnings prediction" OR "EPS forecast") AND (filings OR transcripts OR "earnings call" OR news)',
        "LLM agents earnings forecasting filings earnings call transcripts benchmark",
        '(abs:"large language model" OR abs:LLM OR abs:agent OR abs:agents) AND (abs:"earnings forecasting" OR abs:"earnings forecast" OR abs:"earnings prediction")',
    ),
    # Title-field search: catches records with no abstract, which relevance ranking buries.
    "Q8_title_ai_analyst": (
        'title:(analyst OR analysts OR "equity research") AND (AI OR LLM OR LLMs OR "language model" OR "language models" OR GPT OR ChatGPT OR "multi-agent" OR "generative")',
        "AI LLM analyst",
        '(ti:analyst OR ti:analysts OR ti:"equity research") AND (ti:AI OR ti:LLM OR ti:LLMs OR ti:"language model" OR ti:"language models" OR ti:GPT OR ti:ChatGPT)',
    ),
}

S = requests.Session()
S.headers["User-Agent"] = "lit-search/1.0"


def get(url, **kw):
    for attempt in range(6):
        r = S.get(url, timeout=60, **kw)
        if r.status_code not in (429, 500, 502, 503, 504):
            return r
        time.sleep(2 ** attempt)
    return r


def norm_doi(d):
    if not d:
        return None
    d = d.lower().strip()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d)
    return d or None


def arxiv_from(*vals):
    for v in vals:
        if v:
            m = re.search(r"(\d{4}\.\d{4,5})", str(v))
            if m and ("arxiv" in str(v).lower() or re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", str(v))):
                return m.group(1)
    return None


def inv_abstract(inv):
    if not inv:
        return ""
    pos = {}
    for w, idx in inv.items():
        for i in idx:
            pos[i] = w
    return " ".join(pos[i] for i in sorted(pos))


def openalex(qid, q):
    flt = f"from_publication_date:{FROM_YEAR}-01-01"
    params = {"per-page": PER_QUERY, "api_key": os.environ["openalex_api_key"]}
    results = []
    if q.startswith("title:"):
        # A title filter has no relevance ranking, so keep every hit (up to 400).
        params.update({"filter": f"{flt},title.search:{q[6:]}", "per-page": 200})
        for page in (1, 2):
            r = get("https://api.openalex.org/works", params={**params, "page": page})
            j = r.json()
            results += j.get("results", [])
    else:
        params["search"], params["filter"] = q, flt
        r = get("https://api.openalex.org/works", params=params)
        j = r.json()
        results = j.get("results", [])
    recs = []
    for w in results:
        loc = (w.get("primary_location") or {})
        src = (loc.get("source") or {})
        recs.append(dict(
            title=w.get("title"), year=w.get("publication_year"), doi=norm_doi(w.get("doi")),
            arxiv=arxiv_from(loc.get("landing_page_url"), *(l.get("landing_page_url") for l in w.get("locations", []))),
            openalex=w["id"].rsplit("/", 1)[-1], venue=src.get("display_name"), type=w.get("type"),
            authors=[a["author"]["display_name"] for a in w.get("authorships", [])][:6],
            abstract=inv_abstract(w.get("abstract_inverted_index")), cited_by=w.get("cited_by_count"),
            retracted=w.get("is_retracted"),
        ))
    return r.status_code, j.get("meta", {}).get("count"), recs


def s2(qid, q):
    r = get("https://api.semanticscholar.org/graph/v1/paper/search", params={
        "query": q, "limit": PER_QUERY, "year": f"{FROM_YEAR}-",
        "fields": "title,year,externalIds,venue,authors,abstract,citationCount,publicationTypes",
    }, headers={"x-api-key": os.environ.get("semantic_scholar_api_key", "")})
    time.sleep(1.1)
    if r.status_code != 200:
        return r.status_code, None, []
    j = r.json()
    recs = []
    for p in j.get("data", []):
        ids = p.get("externalIds") or {}
        recs.append(dict(
            title=p.get("title"), year=p.get("year"), doi=norm_doi(ids.get("DOI")), arxiv=ids.get("ArXiv"),
            s2=p.get("paperId"), venue=p.get("venue"), type=",".join(p.get("publicationTypes") or []),
            authors=[a["name"] for a in p.get("authors", [])][:6], abstract=p.get("abstract") or "",
            cited_by=p.get("citationCount"),
        ))
    return r.status_code, j.get("total"), recs


def core(qid, q):
    r = get("https://api.core.ac.uk/v3/search/works/", params={
        "q": f"({q}) AND yearPublished>={FROM_YEAR}", "limit": PER_QUERY,
    }, headers={"Authorization": f"Bearer {os.environ['core_api_key']}"})
    if r.status_code != 200:
        return r.status_code, None, []
    j = r.json()
    recs = []
    for w in j.get("results", []):
        ids = {i.get("type"): i.get("identifier") for i in (w.get("identifiers") or []) if isinstance(i, dict)}
        recs.append(dict(
            title=w.get("title"), year=w.get("yearPublished"), doi=norm_doi(w.get("doi")),
            arxiv=w.get("arxivId") or arxiv_from(ids.get("ARXIV_ID")), core=w.get("id"),
            venue=(w.get("publisher") or ""), type=w.get("documentType"),
            authors=[a.get("name") for a in (w.get("authors") or [])][:6],
            abstract=(w.get("abstract") or "")[:3000], cited_by=w.get("citationCount"),
        ))
    return r.status_code, j.get("totalHits"), recs


def arxiv(qid, q):
    r = get("https://export.arxiv.org/api/query", params={
        "search_query": q, "max_results": PER_QUERY, "sortBy": "relevance",
    })
    time.sleep(3)
    ns = {"a": "http://www.w3.org/2005/Atom", "o": "http://a9.com/-/spec/opensearch/1.1/"}
    root = ET.fromstring(r.content)
    total = root.findtext("o:totalResults", namespaces=ns)
    recs = []
    for e in root.findall("a:entry", ns):
        aid = arxiv_from(e.findtext("a:id", namespaces=ns))
        year = int(e.findtext("a:published", namespaces=ns)[:4])
        if year < FROM_YEAR:
            continue
        doi = e.find("{http://arxiv.org/schemas/atom}doi")
        recs.append(dict(
            title=" ".join(e.findtext("a:title", namespaces=ns).split()), year=year,
            doi=norm_doi(doi.text if doi is not None else None), arxiv=aid, venue="arXiv", type="preprint",
            authors=[a.findtext("a:name", namespaces=ns) for a in e.findall("a:author", ns)][:6],
            abstract=" ".join(e.findtext("a:summary", namespaces=ns).split()), cited_by=None,
        ))
    return r.status_code, total, recs


SOURCES = {"openalex": (openalex, 0), "semanticscholar": (s2, 1), "core": (core, 0), "arxiv": (arxiv, 2)}

ONLY = sys.argv[2] if len(sys.argv) > 2 else None
mode = "a" if ONLY else "w"
os.makedirs(OUT, exist_ok=True)
with open(f"{OUT}/records.jsonl", mode) as rec_f, open(f"{OUT}/hits.tsv", mode) as hit_f:
    if not ONLY:
        hit_f.write("source\tquery\thttp\thits_reported\trecords_kept\n")
    for qid, strings in QUERIES.items():
        for name, (fn, idx) in SOURCES.items():
            if ONLY and ONLY != f"{name}:{qid}":
                continue
            try:
                code, total, recs = fn(qid, strings[idx])
            except Exception as e:  # record the failure, keep going
                code, total, recs = f"error:{type(e).__name__}", None, []
            for rank, rec in enumerate(recs, 1):
                rec_f.write(json.dumps(dict(source=name, query=qid, rank=rank, **rec)) + "\n")
            hit_f.write(f"{name}\t{qid}\t{code}\t{total}\t{len(recs)}\n")
            print(name, qid, code, total, len(recs), flush=True)
