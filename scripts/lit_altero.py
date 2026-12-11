"""Push works that need library access into an Altero (Zotero-compatible) collection.

Usage (keys come from SOPS, never printed):
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_altero.py docs/research/search-2026-12-10 "Digital Financial Analyst" --dry-run'

--dry-run lists what would be created, changed and attached, and writes nothing.
Drop it to write.

One collection holds the works of every search: <dir> and the search-* folders beside it.
A new item is tagged with the "tag" in the search.toml of each search that has the work and
does not exclude it. Where several searches have a work, its item also gets any of those
tags that it lacks. No tag is removed.

Also uploads <dir>/fulltext/<lit-id>.pdf, or the one another search holds, as an attachment to each item that
has no PDF yet, so the PDF syncs to Zotero Desktop. A link to a web page is not a
PDF. An upload of the script's own that stopped halfway is resumed: the script
knows its attachments by the note "Uploaded by lit_altero.py" on them, never by
filename. An item with any other PDF attachment (linked or stored, whether or not
its file has arrived) gets nothing, and that attachment is never uploaded to.

Targets: included works with no open-access copy, unresolved works, and every
included work whose PDF is held in a search's fulltext/, so that those PDFs reach
Altero. Where searches judge a work differently, "inc" wins over "unres" and that over
"exc". A work excluded by every search that has it is never added, and an item it already has is left
untouched: no field changes and no PDF.
Idempotent: reuses the collection by name (and stops, writing nothing, if two
have that name), skips works already in it
(matched on the "lit-id:" line in each item's Extra field), and brings the
fields it manages on existing items (type, title, authors, date, DOI, URL,
abstract, venue, and the lit-* and arXiv lines of Extra) in line with
its shortlist row, keeping any other field and Extra line the user added, and any
creator who is not an author (editor, translator and so on). A dry run shows
the old and new value of each field it would change, shortened.
Where two works are marked as one (merged_into), only one is a target, and neither a
second item for it nor a change to the later one's item is made. Where several searches
have such a work, the one item it has in the library follows the row that speaks for it
across them, tags and PDF included, and keeps its own lit-id.
An item whose lit-id is on no search's shortlist (a record since merged or
removed) is reported and left untouched.
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

from shared import search_definition, shortlist
from shared.kept_rows import first_of, merged_ids
from shared.work_identity import norm_doi, published

BASE = os.environ["altero_api_url"].rstrip("/")
KEY = os.environ["altero_api_key"]
USER = os.environ["altero_user_id"]
HDR = {"Zotero-API-Key": KEY, "Zotero-API-Version": "3", "Content-Type": "application/json"}


def call(method, path, body=None, extra=None):
    req = urllib.request.Request(
        f"{BASE}/users/{USER}{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={**HDR, **(extra or {})},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")


def raw(method, url, body, headers):
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


# Kept by the server on every attachment item this script makes. A filename proves nothing.
MARKER = "Uploaded by lit_altero.py"


def attach_pdf(parent, path, key=None):
    """Zotero file-upload flow: attachment item, upload authorization, upload, register.

    With key, resumes an attachment item whose file never arrived.
    """
    blob = open(path, "rb").read()
    fname = os.path.basename(path)
    if key is None:
        res = call("POST", "/items", [{
            "itemType": "attachment", "parentItem": parent, "linkMode": "imported_file",
            "title": "Full Text PDF", "contentType": "application/pdf", "filename": fname,
            "note": MARKER, "tags": [], "relations": {},
        }])
        if res.get("failed"):
            raise RuntimeError(json.dumps(res["failed"]))
        key = res["successful"]["0"]["key"]
    form = urllib.parse.urlencode({
        "md5": hashlib.md5(blob).hexdigest(), "filename": fname,
        "filesize": len(blob), "mtime": int(os.path.getmtime(path) * 1000),
    }).encode()
    hdr = {"Zotero-API-Key": KEY, "Zotero-API-Version": "3", "If-None-Match": "*",
           "Content-Type": "application/x-www-form-urlencoded"}
    url = f"{BASE}/users/{USER}/items/{key}/file"
    auth = json.loads(raw("POST", url, form, hdr))
    if auth.get("exists"):
        return
    body = auth["prefix"].encode("latin-1") + blob + auth["suffix"].encode("latin-1")
    raw("POST", auth["url"], body, {"Content-Type": auth["contentType"]})
    raw("POST", url, urllib.parse.urlencode({"upload": auth["uploadKey"]}).encode(), hdr)


CONFERENCE_DOI = ("10.1145/", "10.48448/", "10.18653/", "10.1609/aaai")
VENUE_FIELD = {"journalArticle": "publicationTitle", "conferencePaper": "proceedingsTitle", "preprint": "repository"}
MANAGED_EXTRA = ("lit-id:", "lit-status:", "arXiv:")


def item_type(w):
    """The published version wins over an arXiv copy of the same work."""
    doi = norm_doi(w.get("doi")) or ""
    venue = (w.get("venue") or "").lower()
    if not published(w):
        return "preprint" if w.get("arxiv") or doi else "journalArticle"
    if any(s in venue for s in ("proceedings", "conference", "workshop", "knowledge discovery")) or doi.startswith(CONFERENCE_DOI):
        return "conferencePaper"
    return "journalArticle"


def creators(w):
    return [{"creatorType": "author", "name": a} for a in (w.get("authors") or [])]


def with_authors(held, authors):
    """An item's creators with its authors replaced. Editors, translators and the rest are the user's."""
    if [c for c in held if c.get("creatorType") == "author"] == authors:
        return held
    return authors + [c for c in held if c.get("creatorType") != "author"]


def managed(w):
    """The fields this script owns on an item; everything else belongs to the user."""
    t = item_type(w)
    extra = [f"lit-id: {w['id']}", f"lit-status: {w['status']} {w.get('code') or ''}".strip()]
    if w.get("arxiv") and published(w):
        extra.append(f"arXiv: {w['arxiv']}")
    if published(w) or not w.get("arxiv"):
        doi = norm_doi(w.get("doi"))
        url = f"https://doi.org/{doi}" if doi else ""
    else:
        url = f"https://arxiv.org/abs/{w['arxiv']}"
    venue = w.get("venue") or ""
    return {
        "itemType": t,
        "title": w.get("title") or "",
        "creators": creators(w),
        "date": str(w.get("year") or ""),
        "DOI": w.get("doi") or "",
        "url": url,
        "abstractNote": w.get("abstract") or "",
        "extra": "\n".join(extra),
        VENUE_FIELD[t]: "" if venue.lower() == "arxiv" else venue,
    }


def to_item(w, coll, tags, reason):
    return {**managed(w), "collections": [coll],
            "tags": [{"tag": t} for t in (*tags, reason)]}


def change(item, w, tags):
    """(item data with the managed fields in line with the work's shortlist row and the tags it
    lacks added, names of the fields that differ), or None if nothing differs."""
    data, want = item["data"], managed(w)
    held = data.get("tags", [])
    want["tags"] = held + [{"tag": t} for t in tags if t not in {h["tag"] for h in held}]
    user_extra = [l for l in (data.get("extra") or "").splitlines() if not l.startswith(MANAGED_EXTRA)]
    want["extra"] = "\n".join([want["extra"]] + user_extra)
    want["creators"] = with_authors(data.get("creators", []), want["creators"])
    differ = [k for k, v in want.items() if data.get(k, [] if k in ("creators", "tags") else "") != v]
    if not differ:
        return None
    # A type change must not carry the old type's venue field.
    new = {k: v for k, v in data.items() if k not in VENUE_FIELD.values()}
    new.update(want)
    differ += [k for k in VENUE_FIELD.values() if data.get(k) and k not in new]
    return new, sorted(differ)


def every(path):
    """All of a listing. The server gives it a page at a time."""
    rows = []
    while True:
        page = call("GET", f"{path}?limit=100&start={len(rows)}")
        if not page:
            return rows
        rows += page


def collection_items(coll):
    """Map lit-id to item for every top-level item in the collection."""
    have = {}
    for i in every(f"/collections/{coll}/items/top"):
        for line in (i["data"].get("extra") or "").splitlines():
            if line.startswith("lit-id: "):
                have[line[8:].strip()] = i
    return have


def items_followed(have, combined, merged):
    """{lit-id of each item to bring in line: the shortlist row it follows}. The rest are left
    as they are: unknown, excluded, or a second item of a work."""
    followed = {}
    for w in combined.works:
        if shortlist.excluded(w):
            continue
        if w["id"] in combined.shared:
            # One item: under the speaking row's ID, else the first ID, else another of the work's.
            first = first_of(merged, w["id"])
            mine = [i for i in have if i in combined.by_id and first_of(merged, i) == first]
            lid = min(mine, key=lambda i: (i != w["id"], i != first, i), default=None)
        else:
            lid = w["id"] if w["id"] in have else None
        if lid:
            followed[lid] = w
    return followed


class Change(NamedTuple):
    lid: str
    item: dict  # as read
    data: dict  # as it would be sent
    fields: list  # names of those that differ


class New(NamedTuple):
    work: dict
    reason: str  # why it is a target


class Upload(NamedTuple):
    lid: str
    parent: str | None  # item key, None for an item still to be created
    pdf: str
    resume: str | None  # key of the script's own attachment whose upload stopped


class Plan(NamedTuple):
    collection: str | None  # its key, None if it has to be created
    tags: dict  # lit-id -> the tags of the searches that have the work
    changes: list[Change]
    new: list[New]
    uploads: list[Upload]
    summary: str


def plan(d, name):
    """Read the shortlists of every search and the library and decide what to write. Writes nothing."""
    search_definition.read(d, "tag")  # stop now if this search has no definition
    combined = shortlist.across_searches(d)
    by_id, ones = combined.by_id, combined.works
    held = shortlist.copies(d, ones)
    tag_of = {s: search_definition.read(s, "tag")["tag"] for s in combined.searches}
    tags = {lid: list(dict.fromkeys(tag_of[s] for s in found)) for lid, found in combined.held_by.items()}
    targets = []
    for w in ones:
        if shortlist.needs_library_access(w):
            targets.append((w, "needs-abstract" if shortlist.unresolved(w) else "needs-fulltext"))
        elif not shortlist.excluded(w) and w["id"] in held:
            targets.append((w, "has-fulltext"))

    named = [c["key"] for c in every("/collections") if c["data"]["name"] == name]
    if len(named) > 1:
        sys.exit(f'{len(named)} collections are named "{name}" ({", ".join(named)}): '
                 "rename all but one. Nothing written.")
    coll = named[0] if named else None
    if coll:
        print("reusing collection", coll)
    have = collection_items(coll) if coll else {}

    merged = merged_ids(d)
    followed = items_followed(have, combined, merged)
    changes = []
    for lid, i in have.items():
        if lid not in by_id:
            print(f"unknown lit-id {lid}: item left as is")
        elif lid not in followed:
            print(f"{'excluded' if shortlist.excluded(by_id[lid]) else 'merged'} work {lid}: item left as is")
        else:
            w = followed[lid]
            # A work that only one search has is not retagged: that tag may have been removed by hand.
            wanted = tags[w["id"]] if w["id"] in combined.shared else []
            if changed := change(i, {**w, "id": lid}, wanted):
                changes.append(Change(lid, i, *changed))

    in_library = {first_of(merged, lid): lid for lid in have}
    new = []
    for w, reason in targets:
        other = in_library.get(first_of(merged, w["id"]))
        if other is None:
            new.append(New(w, reason))
        elif w["id"] not in have:
            print(f"{w['id']} not added: the library holds it as {other}")

    uploads = []
    for lid, i in have.items():
        pdf = held.get(followed[lid]["id"]) if lid in followed else None
        if not pdf:
            continue
        # A web link is not a PDF, whatever it points at.
        pdfs = [k["data"] for k in every(f"/items/{i['key']}/children")
                if k["data"].get("contentType") == "application/pdf" and k["data"].get("linkMode") != "linked_url"]
        # The server sets md5 only once the file is registered.
        if any(k.get("md5") for k in pdfs):
            continue
        # Without it, one this script made is an upload that stopped halfway. Any other is the
        # user's: it is not touched, and the item gets no second PDF.
        if any(MARKER not in (k.get("note") or "") or k.get("filename") != os.path.basename(pdf) for k in pdfs):
            print(f"{lid}: no PDF added, it has one this script did not make")
            continue
        uploads.append(Upload(lid, i["key"], pdf, pdfs[0]["key"] if pdfs else None))
    uploads += [Upload(w["id"], None, held[w["id"]], None) for w, _ in new if w["id"] in held]

    return Plan(coll, tags, changes, new, uploads, f"targets={len(targets)} already={len(have)} new={len(new)}")


def shown(field, value):
    """A field's value as the preview gives it. Of the creators, only the authors can change."""
    if field == "tags":
        return "; ".join(t["tag"] for t in value or [])
    if field != "creators":
        return value
    return "; ".join(c.get("name") or f"{c.get('firstName', '')} {c.get('lastName', '')}".strip()
                     for c in value or [] if c.get("creatorType") == "author")


def old_and_new(old, new, width=60):
    """Both values, quoted, each cut to width from shortly before where they part."""
    start = max(0, len(os.path.commonprefix([old, new])) - width // 3)

    def cut(s):
        s = ("..." if start else "") + s[start:start + width] + ("..." if len(s) > start + width else "")
        return json.dumps(s, ensure_ascii=False)

    return f"{cut(old)} -> {cut(new)}"


def preview(todo, name):
    if todo.collection is None:
        print(f'would create collection "{name}"')
    for lid, item, data, fields in todo.changes:
        print(f"would change {lid}:")
        for f in fields:
            print(f"  {f}: {old_and_new(shown(f, item['data'].get(f, '')), shown(f, data.get(f, '')))}")
    for w, reason in todo.new:
        print(f"would create {w['id']} ({reason}, {item_type(w)}): {w.get('title') or ''}")
    for lid, _, pdf, resume in todo.uploads:
        print(f"would {'resume the upload of' if resume else 'attach'} {os.path.basename(pdf)} to {lid}")
    print(todo.summary)
    print("dry run: nothing written")


def send(todo, name):
    coll = todo.collection
    if coll is None:
        res = call("POST", "/collections", [{"name": name}])
        coll = res["successful"]["0"]["key"]
        print("created collection", coll)

    fixed = 0
    for lid, item, data, _ in todo.changes:
        try:
            call("PUT", f"/items/{item['key']}", data, {"If-Unmodified-Since-Version": str(item["version"])})
            fixed += 1
        except urllib.error.HTTPError as e:
            print(f"sync failed {lid}: {e.code} {e.read()[:200]!r}")
    print("items synced", fixed)

    created = {}  # lit-id -> key of its new item
    for i in range(0, len(todo.new), 50):
        batch = todo.new[i : i + 50]
        res = call("POST", "/items", [to_item(w, coll, todo.tags[w["id"]], reason) for w, reason in batch])
        for n, why in res.get("failed", {}).items():
            lid = batch[int(n)].work["id"]
            left_out = "".join(f"; {os.path.basename(u.pdf)} not attached" for u in todo.uploads if u.lid == lid)
            print(f"not created {lid}: {why.get('code')} {why.get('message')}{left_out}")
        for n, item in res.get("successful", {}).items():
            created[batch[int(n)].work["id"]] = item["key"]
        print("posted", len(res.get("successful", {})), "items")
    print(todo.summary)

    attached = 0
    for lid, parent, pdf, resume in todo.uploads:
        parent = parent or created.get(lid)
        if parent:
            attach_pdf(parent, pdf, resume)
            attached += 1
    print("pdfs attached", attached)


def main():
    parser = argparse.ArgumentParser(description="Sync the searches' shortlists into an Altero collection.")
    parser.add_argument("search", help="search folder")
    parser.add_argument("collection", help="collection name, created if there is none")
    parser.add_argument("--dry-run", action="store_true", help="list what would be written, and write nothing")
    args = parser.parse_args()
    todo = plan(args.search, args.collection)
    (preview if args.dry_run else send)(todo, args.collection)


if __name__ == "__main__":
    main()
