"""The DOI or arXiv ID a new row lacks, from Semantic Scholar.

A row with a DOI and no arXiv ID, or the reverse, is not found in another file of its Search by
a key it does not carry (`Kept.link_to_other_files`). Semantic Scholar knows both for a paper it
holds. It answers a DOI or an arXiv ID alike, and needs no key: semantic_scholar_api_key is sent
where it is set, since the shared anonymous pool often answers 429. A paper it does not hold is no
answer, and a request that still fails after retries stops the stage before it writes.
"""
import os

from doxo.kept_rows import sure_keys
from doxo.source_fetch import fetch, in_path, stop_unwritten


def of(key, written):
    """The sure keys Semantic Scholar gives for the work behind key, "doi:<DOI>" or "arxiv:<ID>"
    as doi_keys makes it, or [] where it does not hold the work. `written` is the file the
    stage leaves unwritten if the request fails."""
    kind, value = key.split(":", 1)
    ident = f"{'ARXIV' if kind == 'arxiv' else 'DOI'}:{value}"
    token = os.environ.get("semantic_scholar_api_key")
    with stop_unwritten(written):
        answer = fetch(f"https://api.semanticscholar.org/graph/v1/paper/{in_path(ident)}",
                       params={"fields": "externalIds"}, headers={"x-api-key": token} if token else None)
        found = answer and answer.json()
    if not found:
        return []
    ids = found.get("externalIds") or {}
    return sure_keys({"doi": ids.get("DOI"), "arxiv": ids.get("ArXiv"), "s2": found.get("paperId")})
