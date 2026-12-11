"""The shortlist of a search, <search dir>/included.jsonl, one work per line.

status is "inc" (included), "exc" (excluded) or "unres" (unresolved).
"""
import glob
import html
import json
import os

from shared.kept_rows import first_of, merged_ids
from shared.safe_write import jsonl, write_jsonl, write_text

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


def descriptions(search):
    """{ID of a row of one_per_work: that row, then every other the search holds of its work}.
    A work merged from several may be known by any of their titles."""
    merged, held = merged_ids(search), {}
    for file in sorted(glob.glob(f"{search}/*.jsonl")):
        with open(file) as f:
            for r in map(json.loads, f):
                if r.get("id") and r.get("title"):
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


def copies(search):
    """{ID of a row of one_per_work: the PDF held of its work, under that ID or one merged with it}."""
    merged, held = merged_ids(search), {}
    for w in one_per_work(search):
        first = first_of(merged, w["id"])
        ids = [w["id"], first, *(i for i, into in merged.items() if into == first)]
        pdf = next((p for p in (pdf_path(search, i) for i in ids) if os.path.exists(p)), None)
        if pdf:
            held[w["id"]] = pdf
    return held


def needing_copy(search):
    """The works that need library access and of which no PDF is held."""
    held = copies(search)
    return [w for w in one_per_work(search) if needs_library_access(w) and w["id"] not in held]
