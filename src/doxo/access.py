"""Find a legal open-access copy of every included work: Unpaywall, then arXiv, then CORE.

`doxo access <search>` rewrites `<search>/included.jsonl`, the **Shortlist**, with `access_route` and
`oa_url` set on the works it looked up. Only rows with no route or "none found" are looked up, and
never an excluded work or a row merged into another's; the rest are left exactly as they are, so a
route set by hand survives a rerun. A work that another **Search** of the same Review already records
a route for takes that one, with no lookup.

Asks with the unpaywall_email and core_api_key variables, never prints a key, and stops before any
request when one of them is missing.
A lookup that still fails after retries stops the run before included.jsonl is written.
"""
import argparse
from collections import Counter

from doxo import credentials, shortlist
from doxo.kept_rows import first_of, merged_ids
from doxo.open_copy import look_up
from doxo.review import find
from doxo.source_fetch import stop_unwritten

ASKS_WITH = ("unpaywall_email", "core_api_key")  # both are read by open_copy.look_up, below


def main(argv):
    """Look up the open-access routes of the Search named, in the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo access",
        description="Find a legal open-access copy of each included work (Unpaywall, then arXiv, then "
                    "CORE) and add access_route and oa_url to <search>/included.jsonl. Only rows with "
                    "no route or \"none found\" are looked up, and never an excluded work or a row "
                    "merged into another's: the rest are left as they are, so a route you set by hand "
                    "survives a rerun. A work another Search of the Review already records a route for "
                    "takes that one, with no lookup. A lookup that still fails after retries stops the "
                    "run before included.jsonl is written. Asks with the unpaywall_email and "
                    "core_api_key variables, never prints a key, and stops before any request when one "
                    "of them is missing.",
    )
    parser.add_argument("search", metavar="<search>",
                        help="name of the Search folder inside the Review's searches folder, "
                             "such as search-2026-12-10; not a path")
    args = parser.parse_args(argv)
    D = find().search(args.search)  # find() first: a bad format or name stops before any read
    credentials.stop_if_missing(*ASKS_WITH)
    works = shortlist.read(D)
    looked_at = {w["id"] for w in shortlist.one_per_work(D)}
    merged, elsewhere = merged_ids(D), shortlist.routes_elsewhere(D)
    for w in works:
        if w["id"] not in looked_at or shortlist.excluded(w) or shortlist.has_route(w):  # settled, perhaps by hand
            continue
        other = elsewhere.get(first_of(merged, w["id"]))
        if other:
            shortlist.stop_on_clash(D, {w["id"], other["id"]})
            shortlist.take_route(w, other)
            continue
        with stop_unwritten(shortlist.path(D), on=w["id"]):
            look_up(w)
    shortlist.write(D, works)
    print(Counter(w["access_route"].split(" (")[0] for w in works if w.get("access_route")))
