"""Match hand-downloaded PDFs in <search>/fulltext/inbox/ to work IDs and file them.

`doxo inbox <search>` takes the PDFs a researcher downloaded by hand, through their own library
login, and moves each one that identifies a work of the Search that still needs a copy into
`<search>/fulltext/`, named for that work.

A PDF is filed only if its first 3 pages identify the work (see src/doxo/pdf_identity.py):
the full title as one phrase in a title block, plus an author name or the DOI.
Where several rows are one work (merged_into), any of them may supply those, and the
PDF is filed under the first work's ID.
A title quoted in another paper's introduction or references is not enough.
Every PDF is scored against every work first; pairs are then assigned longest
title first, one PDF per work, so "Discussion of X" beats X. Exact byte
duplicates are removed; a second copy of an already-filed work and unmatched
PDFs stay in the inbox, as does a file that cannot be read, which is reported.
A chapter inside a book, or a paper with no author
name or DOI on its first pages, is filed by hand as fulltext/<id>.pdf.

The stage asks no source: it reads no key and makes no request, so the retry failures the scripts
README counts for the other stages cannot happen here. What stops it is one ID naming two works,
which stops it before anything is filed or removed, and a Search with no fulltext/inbox/ to read,
which is the crash the script always had.
"""
import argparse
import hashlib
import os

from pypdf import PdfReader

from doxo import shortlist
from doxo.pdf_identity import mismatch
from doxo.review import find

ASKS_WITH = ()  # files the PDFs already in hand: it asks no source, so it needs no key


def main(argv):
    """File the hand-downloaded PDFs of the Search named, in the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo inbox",
        description="Match the hand-downloaded PDFs in <search>/fulltext/inbox/ to the works of the "
                    "Search that still need a copy, and file each one as <search>/fulltext/<work id>.pdf. "
                    "A PDF is filed only where its first 3 pages identify the work: its full title as one "
                    "phrase in a title block, plus an author name or its DOI. A title quoted in another "
                    "paper is not enough, and pairs are assigned longest title first, one PDF per work, so "
                    "\"Discussion of X\" beats X. Where several rows are one work, any of them may supply "
                    "those, and the PDF is filed under the first work's ID. Exact byte duplicates are "
                    "removed; a second copy of an already-filed work, a PDF no work matches and a file that "
                    "cannot be read all stay in the inbox, the last two reported. Prints one line per PDF, "
                    "then the works still missing. Asks no source: it reads no key and makes no request. One "
                    "ID naming two works stops the run before it files or removes anything.",
    )
    parser.add_argument("search", metavar="<search>",
                        help="name of the Search folder inside the Review's searches folder, "
                             "such as search-2026-12-10; not a path")
    args = parser.parse_args(argv)
    D = find().search(args.search)  # find() first: a bad format or name stops before any read
    INBOX = os.path.join(shortlist.fulltext_dir(D), "inbox")

    todo = {w["id"]: w for w in shortlist.needing_copy(D)}
    described = shortlist.descriptions(D)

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
        for wid in todo:
            titles = [len(r["title"]) for r in described[wid] if not mismatch(pages, r)]
            if titles:
                pairs.append((max(titles), name, wid))

    filed = set()
    for _, name, wid in sorted(pairs, reverse=True):
        if name in filed or wid not in todo:
            continue
        target = shortlist.new_copy_path(D, wid)
        os.rename(os.path.join(INBOX, name), target)
        filed.add(name)
        print(f"{name}\t-> {os.path.basename(target)[:-4]}\t{todo.pop(wid)['title'][:60]}")

    for name in sorted(set(names) - filed):
        print(f"{name}\tno match, left in inbox")

    print("still missing:", " ".join(sorted(todo)) or "none")
