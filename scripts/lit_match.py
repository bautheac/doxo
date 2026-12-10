"""Decide whether the first pages of a PDF identify a given work.

Shared by lit_versions.py and lit_inbox.py, so that both file a PDF under a
work ID on the same evidence.
"""
import re

TITLE_BLOCK = 2500  # normalised characters; leaves room for cover-sheet headers


def norm(s):
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))


def mismatch(pages, w):
    """Return None if the page texts identify work w, else why they do not.

    pages are the texts of the first few pages. Title words scattered through
    an introduction, or the title quoted late on a page, do not count.
    """
    texts = [f" {norm(t)} " for t in pages]
    title = f" {norm(w['title'])} "
    at = [(t, t.find(title)) for t in texts]
    hits = [(t, i) for t, i in at if 0 <= i <= TITLE_BLOCK]
    if not hits:
        return "title phrase not in title block"
    if all(t[:i].endswith((" discussion of", " comment on")) for t, i in hits):
        return "discussion of the work"
    both = "".join(texts)
    if w.get("doi") and f" {norm(w['doi'])} " in both:
        return None
    for author in w.get("authors") or []:
        name = norm(author)
        surname = name.split()[-1] if name else ""
        # A short surname ("Do", "Li") is too common a word to count alone.
        if name and (f" {name} " in both or (len(surname) > 3 and f" {surname} " in both)):
            return None
    return "no author or DOI match"
