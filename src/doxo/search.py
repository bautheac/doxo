"""Seed search (protocol Stage 1) across OpenAlex, Semantic Scholar, CORE and arXiv, and Google Scholar where asked.

Usage:
  doxo search <search>
  doxo search <search> source:query

The queries and years come from the Search's own search.toml. The optional second argument
"source:query" reruns one pair and appends its results.

The Review's doxo.toml may name the Sources it searches. A Source it leaves out is never asked, key
set or not, and naming one on the command line stops rather than silently doing nothing.

Google Scholar, through SerpAPI, is a fifth Source a Review turns on by naming "scholar" in its `sources`:
it costs a SerpAPI credit per page, so without that it is never asked. It is asked each query family's
`scholar` string, as written, for `scholar_pages` pages of 20 results (2 unless the Review says), published
from the Search's from_year; a family with no `scholar` string is not asked of it. Its records go to
<search>/records_scholar.jsonl, which a run of the whole Search or of a scholar:query pair rewrites for the
queries it asked, and the pages it spent are appended to <search>/scholar_log.tsv. It stops when serpapi_key
is missing, as every Source does, and skips it when other Sources remain.

Writes <search>/records.jsonl (one normalised record per hit) and <search>/hits.tsv
(source, query, http, hits reported, records kept). A run with no source:query truncates both.
Asks with the openalex_api_key and core_api_key variables, never prints a key; semantic_scholar_api_key
is sent too where it is set. A Source whose key is missing is skipped rather than fatal: one warning line
names the variable, its rows say "skipped:<variable>" under http, and no request reaches it, so a
researcher starts with the Sources that need no key. A source:query rerun asks one source, so it needs
that source's key alone, and arXiv needs none. The run stops and writes nothing only when every Source it
was asked for is missing its key: a rerun of one keyless Source, or a Review that turns off the Sources
that need no key.
A query that still fails after retries, on any page, has "failed:<status or error>"
under http, and the run goes on. Its records, if any, are partial.
"""
import argparse, json, sys

from doxo import credentials, safe_write, scholar, search_definition, search_name, sources
from doxo.review import find
from doxo.source_fetch import Failed, require
from doxo.work_identity import arxiv_from, norm_doi

PER_QUERY = 50
ASKS_WITH = ()  # it stops for no key: it gives up the one Source whose key is missing, and asks the rest
# The Sources doxo search skips when their key is not set, each with the variable that would hold it and the
# lookup that says whether it does. Semantic Scholar is asked with its key only where it is set and arXiv
# needs none, so neither is here: the run stops, and writes nothing, only when every Source it was asked for
# is one of these and has no key. A source:query rerun asks one Source, so its own key is the only one it
# needs.
SKIPS_WITHOUT = {"openalex": ("openalex_api_key", sources.openalex_has_key),
                 "core": ("core_api_key", sources.core_has_key),
                 "scholar": ("serpapi_key", sources.serpapi_has_key)}



def keyless_sources(wanted):
    """The Sources out of `wanted` that have no key set, each with the variable that would hold it.

    A Source doxo asks for free is absent from `SKIPS_WITHOUT`, so it is never missing one, and a Source
    added to it has to say where its key is read: `doxo.sources` is where a Source's key lives.
    """
    return [(name, var) for name, (var, has_key) in SKIPS_WITHOUT.items()
            if name in wanted and not has_key()]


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
    scope, bare = q  # decided with the definition, which knows whether a researcher wrote the string
    if scope == "all":
        # A title filter has no relevance ranking, so keep every hit (up to 400).
        params.update({"filter": f"{flt},title.search:{bare}", "per-page": 200})
        pages = [{"page": 1}, {"page": 2}]
    else:
        if scope == "some":  # its search takes no field, and a filter on titles would drop the other words' matches
            unquoted = " ".join(bare.split('"')[0::2])  # what doxo rendered as operators, not text inside a phrase
            wider = ", and a NOT there excludes from every field it searches" if "NOT" in unquoted.split() else ""
            print(f"OpenAlex cannot limit some words to titles beside others: asked {bare!r} as plain words{wider}")
        params["search"], params["filter"] = bare, flt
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


# Each Source is asked one key of a family's strings; "openalex" is the (scope, string) pair, not a FORMS name.
SOURCES = {"openalex": (openalex, "openalex"), "semanticscholar": (s2, "plain"), "core": (core, "boolean"),
           "arxiv": (arxiv, "arxiv")}


def ask_scholar(search, qid, query, from_year, max_pages):
    """One query family of Google Scholar: (hits row's http, total, Records), the pages spent logged.

    `query` is the family's `scholar` string. The Records are what `scholar.record` gives, in rank order,
    each tagged with its source, query and rank like the other Sources'.
    """
    pages = scholar.search(query, from_year, max_pages)
    scholar.log(search, "search", qid, query, from_year, pages.counts)
    recs = [dict(source="scholar", query=qid, rank=rank, **scholar.record(r)) for rank, r in enumerate(pages.results, 1)]
    return pages.code, pages.total, recs, len(pages.counts)


def write_scholar_records(search, only, made, order):
    """Write records_scholar.jsonl from `made`, the Records of each query this run asked, by query.

    A run of the whole Search holds only what it asked. A scholar:query pair keeps the other queries' rows
    where they are and replaces that query's, so a rerun gives the same file and no row twice. Rows run in
    the order of `order`, the Search's query families, then by rank; rows of a family it no longer holds
    keep their place after them.
    """
    path = search / "records_scholar.jsonl"
    kept = []
    if only and path.exists():
        kept = [json.loads(line) for line in path.read_text().splitlines() if line]
        kept = [r for r in kept if r["query"] not in made]
    rows = sorted(kept + [r for recs in made.values() for r in recs], key=lambda r: (order.index(r["query"]) if r["query"] in order else len(order), r["rank"]))
    safe_write.write_jsonl(path, rows)


def ask(search, only, definition, enabled, skipped, scholar_pages=2):
    """Ask every source of every query family, and write the Search's records and hits files.

    `only` is a "source:query" pair to rerun, or None for the whole Search. `enabled` is the Sources this
    Review searches: one it left out is never asked, whatever keys are set for it. `skipped` maps the
    Sources it does search but cannot ask for want of a key, to that variable: each one is sent no request
    and gets one `skipped:<variable>` row per query family, so the file says what the run left undone.
    Without `only` both files are opened for writing, so an earlier run's rows go; with it they are
    appended to, and the header line is not written again. A pair that still fails after retries is
    written up under `failed:` and the run goes on, leaving partial records.

    Google Scholar is asked after the other four, each family's `scholar` string for up to `scholar_pages`
    pages, and its Records go to records_scholar.jsonl: see `ask_scholar` and `write_scholar_records`. A
    family without a `scholar` string gets a `no_scholar_query` row and is not asked.
    """
    from_year = definition["from_year"]
    # Each family: the OpenAlex pair, the boolean string (CORE), the plain string (Semantic Scholar), the arXiv
    # search_query. An old block writes them out; a block of one `query` line has them translated.
    queries = search_definition.queries(search, definition)
    mode = "a" if only else "w"
    made, credits = {}, 0  # Scholar's Records by query, and the SerpAPI pages this run spent
    with open(search / "records.jsonl", mode) as rec_f, open(search / "hits.tsv", mode) as hit_f:
        if not only:
            hit_f.write("source\tquery\thttp\thits_reported\trecords_kept\n")
        for qid, strings in queries.items():
            for name, (fn, idx) in SOURCES.items():
                if name not in enabled:
                    continue
                if only and only != f"{name}:{qid}":
                    continue
                if name in skipped:
                    hit_f.write(f"{name}\t{qid}\tskipped:{skipped[name]}\tNone\t0\n")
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
            if "scholar" not in enabled or (only and only != f"scholar:{qid}"):
                continue
            if strings["scholar"] is None:
                hit_f.write(f"scholar\t{qid}\tno_scholar_query\tNone\t0\n")
                continue
            if "scholar" in skipped:
                hit_f.write(f"scholar\t{qid}\tskipped:{skipped['scholar']}\tNone\t0\n")
                continue
            try:
                code, total, recs, spent = ask_scholar(search, qid, strings["scholar"], from_year, scholar_pages)
            except Exception as e:  # an answer that is not Scholar's: record the failure, keep going
                code, total, recs, spent = f"failed:{e.status if isinstance(e, Failed) else type(e).__name__}", None, [], 0
            made[qid], credits = recs, credits + spent
            hit_f.write(f"scholar\t{qid}\t{code}\t{total}\t{len(recs)}\n")
            print("scholar", qid, code, total, len(recs), f"pages {spent}", flush=True)
    if made:
        write_scholar_records(search, only, made, list(queries))
        print(f"scholar: {credits} SerpAPI credits spent, one per page; see {scholar.LOG}", flush=True)


def main(argv):
    """Run the seed search of the Search named, in the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo search",
        description="Run the seed search across OpenAlex, Semantic Scholar, CORE and arXiv, and Google "
                    "Scholar where doxo.toml names scholar in sources: it asks each query family's scholar "
                    "string, for scholar_pages pages of 20 results (one SerpAPI credit each, logged in "
                    "<search>/scholar_log.tsv) and writes <search>/records_scholar.jsonl, with the "
                    "serpapi_key variable. Writes "
                    "<search>/records.jsonl (one normalised record per hit) and <search>/hits.tsv "
                    "(source, query, http, hits reported, records kept); with no source:query it "
                    "truncates both. The queries and years come from the Search's own search.toml. "
                    "A query that still fails after retries is written as \"failed:<status or error>\" "
                    "under http and the run goes on, so its records are partial. Asks with the "
                    "openalex_api_key and core_api_key variables, never prints a key; "
                    "semantic_scholar_api_key is sent too where it is set. A Source whose key is "
                    "missing is skipped rather than fatal: one warning line names the variable, its rows "
                    "say skipped:<variable> under http, and no request reaches it. A source:query rerun "
                    "needs that source's key alone, and arXiv needs none; a run with no Source left to ask "
                    "stops and writes nothing.",
    )
    search_name.add_argument(parser)
    parser.add_argument("source_query", metavar="source:query", nargs="?",
                        help="rerun one source and query family and append its results, "
                             "such as openalex:Q1_llm_analyst_report; the whole Search runs without it")
    args = parser.parse_args(argv)
    review = find()  # find() first: a bad format or name stops before any read
    credentials.preflight()  # then the key file: `ask()` truncates this Search's own files, after this
    search = review.search(args.search)
    source = (args.source_query or "").split(":", 1)[0]
    if source and not review.uses(source):
        sys.exit(f"{review.config} searches no Source named {source}, so {args.source_query} ran "
                 "nothing and wrote nothing")
    wanted = (source,) if source else review.sources
    skipped = dict(keyless_sources(wanted))  # Source -> the variable it would have been asked with
    if set(wanted) <= set(skipped):  # a rerun of one keyless Source, or a Review with no free Source left
        credentials.stop_if_missing(*[skipped[name] for name in wanted])
    for name, var in skipped.items():
        print(f"skipped {name}: no {var} environment variable is set", flush=True)
    ask(search, args.source_query, search_definition.read(search, "from_year", "queries"), review.sources,
        skipped, review.scholar_pages)
