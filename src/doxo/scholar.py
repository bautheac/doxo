"""Google Scholar through SerpAPI: the pages it is asked for, and the Records it gives.

`doxo search` asks it a query family's `scholar` string, and `doxo snowball` asks it who cites a seed
(`cites=<cluster id>`). Both ask in pages of 20 results, up to the Review's `scholar_pages`, and every page
asked is one SerpAPI credit: `Pages.counts` says how many were, and `log` keeps the spend in the Search's
`scholar_log.tsv`. The request itself is `doxo.sources.serpapi`, which `doxo versions` asks with too.

A Scholar result names a title, a line of authors, venue and year, a snippet, a link and two IDs, and
nothing else: no abstract and, mostly, no DOI. `record` keeps what a result gives and leaves out what it
does not, so a Record never holds a value Scholar did not say.
"""
import datetime
import json
import os
import re
from typing import NamedTuple

from doxo import sources
from doxo.source_fetch import Failed
from doxo.work_identity import norm_doi

PER_PAGE = 20  # the most SerpAPI gives a Scholar page
LOG = "scholar_log.tsv"
LOG_HEADER = "date\tkind\tquery\tasked\tfrom_year\tpage\tstart\tresults\n"
# A DOI only where the link says it is one: a doi.org link, or the /doi/ path of a publisher's site.
DOI_IN_LINK = re.compile(r"(?:doi\.org/|/doi/(?:(?:abs|full|pdf|epdf)/)?)(10\.\d{4,9}/[^\s?#]+)", re.I)
YEAR = re.compile(r"\b(?:19|20)\d\d\b")


class Pages(NamedTuple):
    code: object   # 200, or "failed:<status>" where a page did not answer: the pages before it are kept
    total: object  # the results Scholar says it has, or None
    results: list  # the organic results of every page asked, in order
    counts: list   # the number of results each page gave: its length is the credits the run spent


def ask(params, max_pages):
    """The pages of one Scholar query, at most `max_pages` of them, stopping at the first short page."""
    code, total, results, counts = 200, None, [], []
    for page in range(max_pages):
        start = page * PER_PAGE
        try:
            answer = sources.serpapi({**params, "num": PER_PAGE, **({"start": start} if start else {})})
        except Failed as e:
            code = f"failed:{e.status}"
            break
        if total is None:
            total = (answer.get("search_information") or {}).get("total_results")
        got = answer.get("organic_results") or []
        results += got
        counts.append(len(got))
        if len(got) < PER_PAGE:
            break
    return Pages(code, total, results, counts)


def search(query, from_year, max_pages):
    """A query family's `scholar` string, asked for works published in `from_year` or later."""
    return ask({"q": query, "as_ylo": from_year}, max_pages)


def cited_by(cluster, from_year, max_pages):
    """The works Scholar says cite the one with this cluster ID."""
    return ask({"cites": cluster, "as_ylo": from_year}, max_pages)


def log(search_dir, kind, query, asked, from_year, counts):
    """Append one row per page asked to the Search's `scholar_log.tsv`: the date, the query family or seed, what
    was actually sent (the `scholar` string, or the cluster ID asked with `cites=`) and the year floor, and how
    many results came back. The sent text is written as JSON so a tab or line break in it cannot split a row. The file only grows, so the credits a Search has spent can be added up from it."""
    path = os.path.join(search_dir, LOG)
    fresh = not os.path.exists(path)
    today = datetime.date.today().isoformat()
    with open(path, "a") as f:
        if fresh:
            f.write(LOG_HEADER)
        for page, n in enumerate(counts):
            f.write(f"{today}\t{kind}\t{query}\t{json.dumps(asked)}\t{from_year}\t{page + 1}\t{page * PER_PAGE}\t{n}\n")


def record(result):
    """One organic result as a Record's fields. A field Scholar did not give is not in it.

    `scholar` is the result's own ID and `scholar_cluster` the cluster of its versions, which is what
    `cites=` and `cluster=` take. `snippet` is the line Scholar shows under the title, which is no abstract.
    """
    info = result.get("publication_info") or {}
    head, _, rest = (info.get("summary") or "").partition(" - ")
    named = [a["name"] for a in info.get("authors") or [] if a.get("name")]
    listed = [n for n in (x.strip(" …") for x in head.split(",")) if n]
    authors = listed + [n for n in named if n not in listed]  # the linked authors are only some of them
    middle = rest.partition(" - ")[0]
    years = YEAR.findall(middle)
    venue = re.sub(r",?\s*(?:19|20)\d\d\s*$", "", middle).strip(" ,…") if years else middle.strip(" ,…")
    links = result.get("inline_links") or {}
    cites = links.get("cited_by") or {}
    link = result.get("link")
    found = DOI_IN_LINK.search(link or "")
    fields = dict(
        title=result.get("title"), year=int(years[-1]) if years else None,
        doi=norm_doi(found.group(1)) if found else None, authors=authors, venue=venue,
        snippet=result.get("snippet"), link=link, scholar=result.get("result_id"),
        scholar_cluster=cites.get("cites_id") or (links.get("versions") or {}).get("cluster_id"),
        cited_by=cites.get("total"),
    )
    return {k: v for k, v in fields.items() if v not in (None, "", [])}
