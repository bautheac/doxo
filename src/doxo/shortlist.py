"""The shortlist of a search, <search dir>/included.jsonl, one work per line.

status is "inc" (included), "exc" (excluded) or "unres" (unresolved).

Each search has its own. The bibliography and the library are built from them all, by
across_searches(). A PDF or an access route that any search holds counts for the work in
every one, and whether a work still needs a copy is judged on all the shortlists.
"""
import html
import json
import os
import sys
from typing import NamedTuple

from doxo.kept_rows import RANK, clash, first_of, merged_ids
from doxo.safe_write import jsonl, write_jsonl, write_text
from doxo.search_files import rows_with_ids, searches
from doxo.work_identity import arxiv_in_doi, norm_doi

# What a new row takes from the work's record, in the order the fields are written.
FROM_RECORD = ("title", "year", "doi", "arxiv", "openalex", "venue", "authors", "abstract", "retracted")


def path(search):
    return os.path.join(search, "included.jsonl")


def read(search):
    with open(path(search)) as f:
        return [json.loads(l) for l in f]


def _lines(search):
    """The lines as written, none if there is no shortlist yet."""
    if not os.path.exists(path(search)):
        return []
    with open(path(search)) as f:
        return f.readlines()


def ids(search):
    return {json.loads(l)["id"] for l in _lines(search)}


def one_per_work(search):
    """One row for each work: where several rows are one work, the first work's own row
    if it is here, else the first of them. read() gives them all, to be written back."""
    works, merged = read(search), merged_ids(search)
    chosen = {}  # the work's first ID -> the ID of its row here
    for w in works:
        first = first_of(merged, w["id"])
        if first not in chosen or w["id"] == first:
            chosen[first] = w["id"]
    kept = set(chosen.values())
    return [w for w in works if w["id"] in kept]


class Combined(NamedTuple):
    works: list      # one row for each work
    by_id: dict      # ID -> the row that speaks for it, for every ID on a shortlist
    searches: list   # the folders that have a shortlist
    held_by: dict    # ID of a row of works -> the folders that have the work and do not exclude it
    shared: set      # IDs of rows of works whose work is on more than one shortlist


def has_route(w):
    """Whether a way to a copy is recorded on the row."""
    return w.get("access_route") not in (None, "none found")


def _others(search):
    """(folder name, row) for each work on each other search's shortlist, earliest search first."""
    for s in searches(search):
        if s != search and os.path.exists(path(s)):
            for w in one_per_work(s):
                yield os.path.basename(s), w


def routes_elsewhere(search):
    """{the work's first ID: the earliest row of another search that records a route for it}."""
    merged, found = merged_ids(search), {}
    for _, w in _others(search):
        if has_route(w):
            found.setdefault(first_of(merged, w["id"]), w)
    return found


def judged_elsewhere(search):
    """{the work's first ID: [(folder name, status) for each other search that lists it]}."""
    merged, found = merged_ids(search), {}
    for name, w in _others(search):
        found.setdefault(first_of(merged, w["id"]), []).append((name, w["status"]))
    return found


def take_route(w, other):
    """Give row w the access route that row other records."""
    w["arxiv"] = w.get("arxiv") or arxiv_in_doi(w.get("doi"))
    w["access_route"], w["oa_url"] = other["access_route"], other.get("oa_url")


def stop_on_clash(search, ids):
    """Exit if one of ids names two works in the searches."""
    clashing = clash(search, ids)
    if clashing:
        sys.exit(f"{clashing}: give one of them another ID. Nothing written.")


def across_searches(search):
    """The shortlists of this search and those beside it, read as one. Among rows of equal
    status the earliest search's speaks. Where its row records no access route, it is given
    the earliest that another search records. Exits if one ID names two works."""
    folders = [s for s in searches(search) if os.path.exists(path(s))] or [search]
    merged, by_id, chosen, on, held, routed = merged_ids(search), {}, {}, {}, {}, {}

    def keep(rows, key, w):
        if key not in rows or RANK[w["status"]] > RANK[rows[key]["status"]]:
            rows[key] = w

    for s in folders:
        for w in read(s):
            keep(by_id, w["id"], w)
        for w in one_per_work(s):
            first = first_of(merged, w["id"])
            keep(chosen, first, w)
            on.setdefault(first, []).append(s)
            if has_route(w):
                routed.setdefault(first, w)
            if not excluded(w):
                held.setdefault(first, []).append(s)
    stop_on_clash(search, by_id.keys() | merged.keys() | set(merged.values()))
    for first, other in routed.items():
        if not has_route(chosen[first]):
            chosen[first] = dict(chosen[first])
            take_route(chosen[first], other)
    by_id.update({w["id"]: w for w in chosen.values()})
    return Combined(list(chosen.values()), by_id, folders,
                    {w["id"]: held.get(first, []) for first, w in chosen.items()},
                    {w["id"] for first, w in chosen.items() if len(on[first]) > 1})


def _same_text(v):
    return " ".join(v.split()) if isinstance(v, str) else v


# The fields an export is made from, and how each is read before two rows are compared.
# A field missing on one row and present on the other counts as a difference.
COMPARED = {
    "title": _same_text,
    "authors": lambda v: tuple(_same_text(a) for a in v or []) or None,
    "year": lambda v: str(v) if v not in (None, "") else None,
    "doi": norm_doi,
    "venue": _same_text,
}


def differences(search):
    """One line for each work whose rows differ, across searches, in title, authors, year, DOI or
    venue. across_searches() exports only the row that speaks, so a repair made in another is
    lost; the line starts with the work's first ID, the bibliography key, and names the files, the
    fields and the file that speaks. Empty for one search."""
    merged, rows = merged_ids(search), {}
    for s in searches(search):
        if os.path.exists(path(s)):
            for w in one_per_work(s):
                rows.setdefault(first_of(merged, w["id"]), []).append((s, w))
    lines = []
    for first, held in rows.items():
        speaker = max(held, key=lambda sw: RANK[sw[1]["status"]])  # the earliest of the highest status
        differing = [f for f, read in COMPARED.items() if len({read(w.get(f)) or None for _, w in held}) > 1]
        if differing:
            files = ", ".join(f"{os.path.basename(s)}/included.jsonl ({w['id']})" for s, w in held)
            lines.append(f"{first}: rows differ in {', '.join(differing)} ({files}); "
                         f"{os.path.basename(speaker[0])}/included.jsonl speaks, so a repair goes there, "
                         "or the others agree with it")
    return lines


def descriptions(search):
    """{ID of a row of one_per_work: that row, then every other that any search holds of its work}.
    A work merged from several may be known by any of their titles."""
    merged, held = merged_ids(search), {}
    for s in searches(search):
        for _, r in rows_with_ids(s):
            if r.get("title"):
                held.setdefault(first_of(merged, r["id"]), []).append(r)
    return {w["id"]: [w, *(r for r in held.get(first_of(merged, w["id"]), []) if r != w)]
            for w in one_per_work(search)}


def new_row(wid, status, code, record, note=None):
    """The row for a work newly judged "inc" or "unres"."""
    def clean(v):  # Crossref titles and abstracts carry HTML entities
        return " ".join(html.unescape(v).split()) if isinstance(v, str) else v

    row = {"id": wid, "status": status, "code": code, **{k: clean(record.get(k)) for k in FROM_RECORD}}
    return {**row, "note": note} if note else row


def write(search, works):
    write_jsonl(path(search), works)


def add(search, rows):
    """Add rows, keeping the text of those already there. Creates the shortlist if there is none."""
    old = "".join(_lines(search))
    if old and not old.endswith("\n"):
        old += "\n"
    write_text(path(search), old + jsonl(rows))


def fulltext_dir(search):
    return os.path.join(search, "fulltext")


def pdf_path(search, wid):
    return os.path.join(fulltext_dir(search), f"{wid}.pdf")


def included(w):
    return w["status"] == "inc"


def excluded(w):
    return w["status"] == "exc"


def unresolved(w):
    return w["status"] == "unres"


def needs_library_access(w):
    """No open copy is known for it, or it cannot be judged yet. Never an excluded work."""
    return not excluded(w) and (unresolved(w) or w.get("access_route") == "none found")


def new_copy_path(search, wid):
    """Where to file a PDF newly got for the work of wid: under its first ID."""
    return pdf_path(search, first_of(merged_ids(search), wid))


def copies(search, works=None):
    """{ID of a row of works (one_per_work if none are given): the PDF held of its work, under
    that ID or one merged with it, in this search or else another}."""
    merged, held = merged_ids(search), {}
    folders = [search, *(s for s in searches(search) if s != search)]
    for w in one_per_work(search) if works is None else works:
        first = first_of(merged, w["id"])
        ids = [w["id"], first, *(i for i, into in merged.items() if into == first)]
        pdf = next((p for p in (pdf_path(s, i) for s in folders for i in ids) if os.path.exists(p)), None)
        if pdf:
            held[w["id"]] = pdf
    return held


def needing_copy(search):
    """The works on this search's shortlist that, judged on every search's, need library
    access and of which no PDF is held."""
    held, merged = copies(search), merged_ids(search)
    overall = {first_of(merged, w["id"]): w for w in across_searches(search).works}
    return [w for w in one_per_work(search)
            if w["id"] not in held and needs_library_access(overall[first_of(merged, w["id"])])]
