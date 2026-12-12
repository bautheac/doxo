"""The DOI or arXiv ID a new row lacks, from Semantic Scholar.

A row with a DOI and no arXiv ID, or the reverse, is not found in another file of its Search by
a key it does not carry (`Kept.link_to_other_files`). Semantic Scholar knows both for a paper it
holds. It answers a DOI or an arXiv ID alike, and needs no key: semantic_scholar_api_key is sent
where it is set, since the shared anonymous pool often answers 429. A paper it does not hold is no
answer, and a request that still fails after retries stops the stage before it writes.

Each answer is appended to `<search>/lookups.jsonl` as it comes, so a stage that stops on a later
failure has not lost it: a line is {"asked": "doi:<DOI>" or "arxiv:<ID>", "found": the sure keys, or
null where Semantic Scholar does not hold the work}. A key answered is never asked again, and a
"not held" never expires: `--retry-not-held` asks again for those, and a line is added only if the
answer changed. The last line of a key speaks.
"""
import json
import os

from doxo.kept_rows import sure_keys
from doxo.source_fetch import fetch, in_path, stop_unwritten

FLAG = "--retry-not-held"


def add_argument(parser):
    """Declare the flag every stage that looks keys up takes."""
    parser.add_argument(FLAG, action="store_true", dest="retry_not_held",
                        help="ask Semantic Scholar again for each key that lookups.jsonl holds as not "
                             "held, which is otherwise never asked again")


class Lookups:
    """The keys of the same work that Semantic Scholar gives, kept in <search>/lookups.jsonl.

    Calling it with a key gives the sure keys of the work behind it, or [] where Semantic Scholar
    does not hold it. `written` is the file the stage leaves unwritten if a request fails."""

    def __init__(self, search, written, retry_not_held=False):
        self.path, self.written, self.retry_not_held = f"{search}/lookups.jsonl", written, retry_not_held
        self.answers = {}
        if os.path.exists(self.path):
            with open(self.path) as f:
                for line in f:
                    row = json.loads(line)
                    self.answers[row["asked"]] = row["found"]

    def __call__(self, key):
        if key in self.answers and not (self.retry_not_held and self.answers[key] is None):
            return self.answers[key] or []
        found = of(key, self.written)
        answer = found or None
        if self.answers.get(key, 0) != answer:
            self.answers[key] = answer
            with open(self.path, "a") as f:
                f.write(json.dumps({"asked": key, "found": answer}) + "\n")
                f.flush()
        return found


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
