"""Match hand-downloaded PDFs in <dir>/fulltext/inbox/ to work IDs and file them.

A PDF is filed only if its first 3 pages identify the work (see lit_match.py):
the full title as one phrase in a title block, plus an author name or the DOI.
A title quoted in another paper's introduction or references is not enough.
Every PDF is scored against every work first; pairs are then assigned longest
title first, one PDF per work, so "Discussion of X" beats X. Exact byte
duplicates are removed; a second copy of an already-filed work and unmatched
PDFs stay in the inbox. A chapter inside a book, or a paper with no author
name or DOI on its first pages, is filed by hand as fulltext/<id>.pdf.

Usage:
  uv run --with pypdf python3 -I scripts/lit_inbox.py docs/research/search-2026-12-10
"""
import hashlib
import json
import os
import sys

from pypdf import PdfReader

# python3 -I leaves the script's own directory off the path.
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from lit_match import mismatch  # noqa: E402

D = sys.argv[1]
FT = os.path.join(D, "fulltext")
INBOX = os.path.join(FT, "inbox")


works = [json.loads(l) for l in open(os.path.join(D, "included.jsonl"))]
todo = {w["id"]: w for w in works
        if (w["status"] == "unres" or w.get("access_route") == "none found")
        and not os.path.exists(os.path.join(FT, f"{w['id']}.pdf"))}

seen, pairs, names = set(), [], []
for name in sorted(os.listdir(INBOX)):
    path = os.path.join(INBOX, name)
    digest = hashlib.md5(open(path, "rb").read()).hexdigest()
    if digest in seen:
        os.remove(path)
        print(f"{name}\tduplicate bytes, removed")
        continue
    seen.add(digest)
    pages = [p.extract_text() or "" for p in PdfReader(path).pages[:3]]
    names.append(name)
    pairs += [(len(w["title"]), name, wid) for wid, w in todo.items() if not mismatch(pages, w)]

filed = set()
for _, name, wid in sorted(pairs, reverse=True):
    if name in filed or wid not in todo:
        continue
    os.rename(os.path.join(INBOX, name), os.path.join(FT, f"{wid}.pdf"))
    filed.add(name)
    print(f"{name}\t-> {wid}\t{todo.pop(wid)['title'][:60]}")

for name in sorted(set(names) - filed):
    print(f"{name}\tno match, left in inbox")

print("still missing:", " ".join(sorted(todo)) or "none")
