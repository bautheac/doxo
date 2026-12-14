"""Seed search (protocol Stage 1) across OpenAlex, Semantic Scholar, CORE and arXiv.

Usage:
  doxo search <search>
  doxo search <search> source:query

The queries and years come from the Search's own search.toml. The optional second argument
"source:query" reruns one pair and appends its results.

The Review's doxo.toml may name the Sources it searches. A Source it leaves out is never asked, key
set or not, and naming one on the command line stops rather than silently doing nothing.

Writes <search>/records.jsonl (one normalised record per hit) and <search>/hits.tsv
(source, query, http, hits reported, records kept). A run with no source:query truncates both.
Asks with the openalex_api_key and core_api_key variables, never prints a key, and stops before any
request when one of them is missing; semantic_scholar_api_key is sent too where it is set. A
source:query rerun asks one source, so it needs that source's key alone, and arXiv needs none.
A query that still fails after retries, on any page, has "failed:<status or error>"
under http, and the run goes on. Its records, if any, are partial.
"""
import argparse, json, sys

from doxo import credentials, search_definition, search_name, sources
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
    params = {"per-page": PER_QUERY}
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
            j = sources.openalex("works", params={**params, **page}, request=require).json()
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
    j = sources.semantic_scholar("graph/v1/paper/search", request=require, params={
        "query": q, "limit": PER_QUERY, "year": f"{from_year}-",
        "fields": "title,year,externalIds,venue,authors,abstract,citationCount,publicationTypes",
    }).json()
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
    j = sources.core("v3/search/works/", params={
        "q": f"({q}) AND yearPublished>={from_year}", "limit": PER_QUERY,
    }, request=require).json()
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
    feed = sources.arxiv({"search_query": q, "max_results": PER_QUERY, "sortBy": "relevance"}, request=require).atom()
    recs = [dict(
        title=e["title"], year=e["year"], doi=e["doi"], arxiv=e["arxiv"], venue="arXiv", type="preprint",
        authors=e["authors"], abstract=e["abstract"], cited_by=None,
    ) for e in sources.arxiv_entries(feed) if e["year"] >= from_year]
    return 200, sources.arxiv_total(feed), recs


SOURCES = {"openalex": (openalex, "boolean"), "semanticscholar": (s2, "plain"), "core": (core, "boolean"),
           "arxiv": (arxiv, "arxiv")}


def ask(search, only, definition, enabled):
    """Ask every source of every query family, and write the Search's records and hits files.

    `only` is a "source:query" pair to rerun, or None for the whole Search. `enabled` is the Sources this
    Review searches: one it left out is never asked, whatever keys are set for it. Without `only` both
    files are opened for writing, so an earlier run's rows go; with it they are appended to, and the
    header line is not written again. A pair that still fails after retries is written up under
    `failed:` and the run goes on, leaving partial records.
    """
    from_year = definition["from_year"]
    # Each family: Boolean string (OpenAlex, CORE), plain string (Semantic Scholar), arXiv
    # search_query. An old block writes them out; a block of one `query` line has them translated.
    queries = search_definition.queries(search, definition)
    mode = "a" if only else "w"
    with open(search / "records.jsonl", mode) as rec_f, open(search / "hits.tsv", mode) as hit_f:
        if not only:
            hit_f.write("source\tquery\thttp\thits_reported\trecords_kept\n")
        for qid, strings in queries.items():
            for name, (fn, idx) in SOURCES.items():
                if name not in enabled:
                    continue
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
    search_name.add_argument(parser)
    parser.add_argument("source_query", metavar="source:query", nargs="?",
                        help="rerun one source and query family and append its results, "
                             "such as openalex:Q1_llm_analyst_report; the whole Search runs without it")
    args = parser.parse_args(argv)
    review = find()  # find() first: a bad format or name stops before any read
    search = review.search(args.search)
    source = (args.source_query or "").split(":", 1)[0]
    if source and not review.uses(source):
        sys.exit(f"{review.config} searches no Source named {source}, so {args.source_query} ran "
                 "nothing and wrote nothing")
    credentials.stop_if_missing(*ASKS_BY_SOURCE.get(source, ASKS_WITH))
    ask(search, args.source_query, search_definition.read(search, "from_year", "queries"), review.sources)
