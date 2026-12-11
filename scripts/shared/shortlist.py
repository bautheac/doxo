"""The shortlist of a search, <search dir>/included.jsonl, one work per line.

status is "inc" (included), "exc" (excluded) or "unres" (unresolved).
"""
import html
import json
import os

from shared.safe_write import write_jsonl, write_text

# What a new row takes from the work's record, in the order the fields are written.
FROM_RECORD = ("title", "year", "doi", "arxiv", "openalex", "venue", "authors", "abstract", "retracted")


def path(search):
    return os.path.join(search, "included.jsonl")


def read(search):
    with open(path(search)) as f:
        return [json.loads(l) for l in f]


def new_row(wid, code, record, note=None):
    """The row for a newly included work."""
    def clean(v):  # Crossref titles and abstracts carry HTML entities
        return " ".join(html.unescape(v).split()) if isinstance(v, str) else v

    row = {"id": wid, "status": "inc", "code": code, **{k: clean(record.get(k)) for k in FROM_RECORD}}
    return {**row, "note": note} if note else row


def write(search, works):
    write_jsonl(path(search), works)


def add(search, rows):
    """Add rows, keeping the text of those already there. Creates the shortlist if there is none."""
    old = ""
    if os.path.exists(path(search)):
        with open(path(search)) as f:
            old = f.read()
    if old and not old.endswith("\n"):
        old += "\n"
    write_text(path(search), old + "".join(json.dumps(w) + "\n" for w in rows))


def pdf_path(search, wid):
    return os.path.join(search, "fulltext", f"{wid}.pdf")


def excluded(w):
    return w["status"] == "exc"


def wants_copy(w):
    """No open copy is known for it, or it cannot be judged yet. Never an excluded work."""
    return not excluded(w) and (w["status"] == "unres" or w.get("access_route") == "none found")


def needs_copy(search, w):
    """Wants a copy and no PDF of it is held."""
    return wants_copy(w) and not os.path.exists(pdf_path(search, w["id"]))
