"""Match hand-downloaded PDFs in <dir>/fulltext/inbox/ to work IDs and file them.

A PDF is filed only if its first 3 pages identify the work (see shared/pdf_identity.py):
the full title as one phrase in a title block, plus an author name or the DOI.
A title quoted in another paper's introduction or references is not enough.
Every PDF is scored against every work first; pairs are then assigned longest
title first, one PDF per work, so "Discussion of X" beats X. Exact byte
duplicates are removed; a second copy of an already-filed work and unmatched
PDFs stay in the inbox, as does a file that cannot be read, which is reported.
A chapter inside a book, or a paper with no author
name or DOI on its first pages, is filed by hand as fulltext/<id>.pdf.

Usage:
  uv run --with pypdf python3 -I scripts/lit_inbox.py docs/research/search-2026-12-10
"""
import hashlib
import os
import sys

from pypdf import PdfReader

# python3 -I leaves the script's own directory off the path.
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from shared import shortlist  # noqa: E402
from shared.pdf_identity import mismatch  # noqa: E402

D = sys.argv[1]
INBOX = os.path.join(shortlist.fulltext_dir(D), "inbox")


todo = {w["id"]: w for w in shortlist.read(D) if shortlist.needs_copy(D, w)}

seen, pairs, names = set(), [], []
for name in sorted(os.listdir(INBOX)):
    path = os.path.join(INBOX, name)
    try:
        digest = hashlib.md5(open(path, "rb").read()).hexdigest()
        if digest in seen:
            os.remove(path)
            print(f"{name}\tduplicate bytes, removed")
            continue
        seen.add(digest)
        pages = [p.extract_text() or "" for p in PdfReader(path).pages[:3]]
    except Exception as e:  # pypdf raises many kinds on a broken file
        print(f"{name}\tunreadable ({type(e).__name__}), left in inbox")
        continue
    names.append(name)
    pairs += [(len(w["title"]), name, wid) for wid, w in todo.items() if not mismatch(pages, w)]

filed = set()
for _, name, wid in sorted(pairs, reverse=True):
    if name in filed or wid not in todo:
        continue
    os.rename(os.path.join(INBOX, name), shortlist.pdf_path(D, wid))
    filed.add(name)
    print(f"{name}\t-> {wid}\t{todo.pop(wid)['title'][:60]}")

for name in sorted(set(names) - filed):
    print(f"{name}\tno match, left in inbox")

print("still missing:", " ".join(sorted(todo)) or "none")
