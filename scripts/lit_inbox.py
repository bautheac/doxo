"""Match hand-downloaded PDFs in <dir>/fulltext/inbox/ to work IDs and file them.

For each PDF, normalises the text of the first 3 pages (every page for long
books, where the work may be one chapter) and looks for each work's full title
as one contiguous phrase. A bag of title words is not enough: generic titles
("Large Language Models and the Information Content of Analyst Reports") have
all their words in unrelated papers. Every PDF is scored against every work
first; pairs are then assigned longest title first, one PDF per work, so
"Discussion of X" beats X. Exact byte duplicates are removed; a second copy
of an already-filed work and unmatched PDFs stay in the inbox.

Usage:
  uv run --with pypdf python3 -I scripts/lit_inbox.py docs/research/search-2026-12-10
"""
import hashlib
import json
import os
import re
import sys

from pypdf import PdfReader

D = sys.argv[1]
FT = os.path.join(D, "fulltext")
INBOX = os.path.join(FT, "inbox")
STOP = {"a", "an", "the", "of", "and", "or", "in", "on", "for", "to", "from", "by", "with", "do", "is", "at"}


def norm(s):
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))


works = [json.loads(l) for l in open(os.path.join(D, "included.jsonl"))]
todo = {w["id"]: w for w in works
        if (w["status"] == "unres" or w.get("access_route") == "none found")
        and not os.path.exists(os.path.join(FT, f"{w['id']}.pdf"))}

seen, pairs, texts = set(), [], {}
for name in sorted(os.listdir(INBOX)):
    path = os.path.join(INBOX, name)
    digest = hashlib.md5(open(path, "rb").read()).hexdigest()
    if digest in seen:
        os.remove(path)
        print(f"{name}\tduplicate bytes, removed")
        continue
    seen.add(digest)
    reader = PdfReader(path)
    pages = reader.pages if len(reader.pages) > 100 else reader.pages[:3]
    text = norm(" ".join(p.extract_text() or "" for p in pages))
    texts[name] = text
    pairs += [(len(w["title"]), name, wid) for wid, w in todo.items() if norm(w["title"]) in text]

filed = set()
for _, name, wid in sorted(pairs, reverse=True):
    if name in filed or wid not in todo:
        continue
    os.rename(os.path.join(INBOX, name), os.path.join(FT, f"{wid}.pdf"))
    filed.add(name)
    print(f"{name}\t-> {wid}\t{todo.pop(wid)['title'][:60]}")

for name in sorted(set(texts) - filed):
    print(f"{name}\tno match, left in inbox")

print("still missing:", " ".join(sorted(todo)) or "none")
