"""Seed search (protocol Stage 1) across OpenAlex, Semantic Scholar, CORE and arXiv.

Usage:
  doxo search <search>
  doxo search <search> source:query

The queries and years come from the Search's own search.toml. The optional second argument
"source:query" reruns one pair and appends its results.

Writes <search>/records.jsonl (one normalised record per hit) and <search>/hits.tsv
(source, query, http, hits reported, records kept). A run with no source:query truncates both.
Asks with the openalex_api_key and core_api_key variables, never prints a key, and stops before any
request when one of them is missing; semantic_scholar_api_key is sent too where it is set. A
source:query rerun asks one source, so it needs that source's key alone, and arXiv needs none.
A query that still fails after retries, on any page, has "failed:<status or error>"
under http, and the run goes on. Its records, if any, are partial.
"""
import argparse, json, os

from doxo import credentials, search_definition
from doxo.review import find
from doxo.source_fetch import Failed, require
from doxo.work_identity import arxiv_from, norm_doi

PER_QUERY = 50
ASKS_WITH = ("openalex_api_key", "core_api_key")  # semantic_scholar_api_key is welcome, not needed
# A source:query reruns one source alone, so it needs that source's key alone: Semantic Scholar works
# without one and arXiv needs none. A word that is no source's name asks for all of them.
ASKS_BY_SOURCE = {"openalex": ("openalex_api_key",), "semanticscholar": (), "core": ("core_api_key",),
                  "arxiv": ()}


def inv_abstract(inv):
    if not inv:
        return ""
    pos = {}
    for w, idx in inv.items():
        for i in idx:
            pos[i] = w
    return " ".join(pos[i] for i in sorted(pos))


def openalex(q, from_year):
    flt = f"from_publication_date:{from_year}-01-01"
    params = {"per-page": PER_QUERY, "api_key": os.environ["openalex_api_key"]}
    if q.startswith("title:"):
        # A title filter has no relevance ranking, so keep every hit (up to 400).
        params.update({"filter": f"{flt},title.search:{q[6:]}", "per-page": 200})
        pages = [{"page": 1}, {"page": 2}]
    else:
        params["search"], params["filter"] = q, flt
        pages = [{}]
    code, total, results = 200, None, []
    try:
        for page in pages:
            j = require("https://api.openalex.org/works", params={**params, **page}).json()
            results += j["results"]
            total = j["meta"]["count"]
    except Failed as e:  # keep the pages that did answer, under a "failed" row
        code = f"failed:{e.status}"
    recs = []
    for w in results:
        loc = (w.get("primary_location") or {})
        src = (loc.get("source") or {})
        recs.append(dict(
            title=w.get("title"), year=w.get("publication_year"), doi=norm_doi(w.get("doi")),
            arxiv=arxiv_from(loc.get("landing_page_url"), *(l.get("landing_page_url") for l in w.get("locations", []))),
            openalex=w["id"].rsplit("/", 1)[-1], venue=src.get("display_name"), type=w.get("type"),
            authors=[a["author"]["display_name"] for a in w.get("authorships", [])],
            abstract=inv_abstract(w.get("abstract_inverted_index")), cited_by=w.get("cited_by_count"),
            retracted=w.get("is_retracted"),
        ))
    return code, total, recs


def s2(q, from_year):
    j = require("https://api.semanticscholar.org/graph/v1/paper/search", params={
        "query": q, "limit": PER_QUERY, "year": f"{from_year}-",
        "fields": "title,year,externalIds,venue,authors,abstract,citationCount,publicationTypes",
    }, headers={"x-api-key": os.environ.get("semantic_scholar_api_key", "")}).json()
    total = j["total"]
    recs = []
    for p in j.get("data", []):  # left out when there are no hits
        ids = p.get("externalIds") or {}
        recs.append(dict(
            title=p.get("title"), year=p.get("year"), doi=norm_doi(ids.get("DOI")), arxiv=ids.get("ArXiv"),
            s2=p.get("paperId"), venue=p.get("venue"), type=",".join(p.get("publicationTypes") or []),
            authors=[a["name"] for a in p.get("authors", [])], abstract=p.get("abstract") or "",
            cited_by=p.get("citationCount"),
        ))
    return 200, total, recs


def core(q, from_year):
    j = require("https://api.core.ac.uk/v3/search/works/", params={
        "q": f"({q}) AND yearPublished>={from_year}", "limit": PER_QUERY,
    }, headers={"Authorization": f"Bearer {os.environ['core_api_key']}"}).json()
    recs = []
    for w in j["results"]:
        ids = {i.get("type"): i.get("identifier") for i in (w.get("identifiers") or []) if isinstance(i, dict)}
        recs.append(dict(
            title=w.get("title"), year=w.get("yearPublished"), doi=norm_doi(w.get("doi")),
            arxiv=w.get("arxivId") or arxiv_from(ids.get("ARXIV_ID")), core=w.get("id"),
            venue=(w.get("publisher") or ""), type=w.get("documentType"),
            authors=[a.get("name") for a in (w.get("authors") or [])],
            abstract=(w.get("abstract") or "")[:3000], cited_by=w.get("citationCount"),
        ))
    return 200, j.get("totalHits"), recs


def arxiv(q, from_year):
    root = require("https://export.arxiv.org/api/query", params={
        "search_query": q, "max_results": PER_QUERY, "sortBy": "relevance",
    }).atom()
    ns = {"a": "http://www.w3.org/2005/Atom", "o": "http://a9.com/-/spec/opensearch/1.1/"}
    total = root.findtext("o:totalResults", namespaces=ns)
    recs = []
    for e in root.findall("a:entry", ns):
        aid = arxiv_from(e.findtext("a:id", namespaces=ns))
        year = int(e.findtext("a:published", namespaces=ns)[:4])
        if year < from_year:
            continue
        doi = e.find("{http://arxiv.org/schemas/atom}doi")
        recs.append(dict(
            title=" ".join(e.findtext("a:title", namespaces=ns).split()), year=year,
            doi=norm_doi(doi.text if doi is not None else None), arxiv=aid, venue="arXiv", type="preprint",
            authors=[a.findtext("a:name", namespaces=ns) for a in e.findall("a:author", ns)],
            abstract=" ".join(e.findtext("a:summary", namespaces=ns).split()), cited_by=None,
        ))
    return 200, total, recs


SOURCES = {"openalex": (openalex, 0), "semanticscholar": (s2, 1), "core": (core, 0), "arxiv": (arxiv, 2)}


def ask(search, only, definition):
    """Ask every source of every query family, and write the Search's records and hits files.

    `only` is a "source:query" pair to rerun, or None for the whole Search. Without it both files
    are opened for writing, so an earlier run's rows go; with it they are appended to, and the
    header line is not written again. A pair that still fails after retries is written up under
    `failed:` and the run goes on, leaving partial records.
    """
    from_year = definition["from_year"]
    # Each family: Boolean string (OpenAlex, CORE), plain string (Semantic Scholar),
    # arXiv search_query.
    queries = {qid: (q["boolean"], q["plain"], q["arxiv"]) for qid, q in definition["queries"].items()}
    mode = "a" if only else "w"
    with open(search / "records.jsonl", mode) as rec_f, open(search / "hits.tsv", mode) as hit_f:
        if not only:
            hit_f.write("source\tquery\thttp\thits_reported\trecords_kept\n")
        for qid, strings in queries.items():
            for name, (fn, idx) in SOURCES.items():
                if only and only != f"{name}:{qid}":
                    continue
                try:
                    code, total, recs = fn(strings[idx], from_year)
                except Exception as e:  # record the failure, keep going
                    why = e.status if isinstance(e, Failed) else type(e).__name__
                    code, total, recs = f"failed:{why}", None, []
                for rank, rec in enumerate(recs, 1):
                    rec_f.write(json.dumps(dict(source=name, query=qid, rank=rank, **rec)) + "\n")
                hit_f.write(f"{name}\t{qid}\t{code}\t{total}\t{len(recs)}\n")
                print(name, qid, code, total, len(recs), flush=True)


def main(argv):
    """Run the seed search of the Search named, in the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo search",
        description="Run the seed search across OpenAlex, Semantic Scholar, CORE and arXiv. Writes "
                    "<search>/records.jsonl (one normalised record per hit) and <search>/hits.tsv "
                    "(source, query, http, hits reported, records kept); with no source:query it "
                    "truncates both. The queries and years come from the Search's own search.toml. "
                    "A query that still fails after retries is written as \"failed:<status or error>\" "
                    "under http and the run goes on, so its records are partial. Asks with the "
                    "openalex_api_key and core_api_key variables, never prints a key, and stops before "
                    "any request when one of them is missing; semantic_scholar_api_key is sent too "
                    "where it is set. A source:query rerun needs that source's key alone, and arXiv "
                    "needs none.",
    )
    parser.add_argument("search", metavar="<search>",
                        help="name of the Search folder inside the Review's searches folder, "
                             "such as search-2026-12-10; not a path")
    parser.add_argument("source_query", metavar="source:query", nargs="?",
                        help="rerun one source and query family and append its results, "
                             "such as openalex:Q1_llm_analyst_report; the whole Search runs without it")
    args = parser.parse_args(argv)
    search = find().search(args.search)  # find() first: a bad format or name stops before any read
    source = (args.source_query or "").split(":", 1)[0]
    credentials.stop_if_missing(*ASKS_BY_SOURCE.get(source, ASKS_WITH))
    ask(search, args.source_query, search_definition.read(search, "from_year", "queries"))
