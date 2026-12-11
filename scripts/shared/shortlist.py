"""The shortlist of a search, <search dir>/included.jsonl, one work per line.

status is "inc" (included), "exc" (excluded) or "unres" (unresolved).
"""
import json
import os


def path(search):
    return os.path.join(search, "included.jsonl")


def read(search):
    with open(path(search)) as f:
        return [json.loads(l) for l in f]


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
