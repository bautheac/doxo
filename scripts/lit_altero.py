"""Push works that need library access into an Altero (Zotero-compatible) collection.

Usage (keys come from SOPS, never printed):
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_altero.py docs/research/search-2026-12-10 "Digital Financial Analyst"'

Also uploads <dir>/fulltext/<lit-id>.pdf as an attachment to each item that
has no PDF yet, so the PDF syncs to Zotero Desktop.

Targets: included works with no open-access copy, unresolved works, and every
included work whose PDF is held in <dir>/fulltext/, so that those PDFs reach
Altero. An excluded work is never added, and an item it already has is left
untouched: no field changes and no PDF.
Idempotent: reuses the collection by name, skips works already in it
(matched on the "lit-id:" line in each item's Extra field), and brings the
fields it manages on existing items (type, title, authors, date, DOI, URL,
abstract, venue, and the lit-* and arXiv lines of Extra) in line with
included.jsonl, keeping any other field and Extra line the user added.
Where two works are marked as one (merged_into), only one is a target, and neither a
second item for it nor a change to the later one's item is made.
An item whose lit-id is not in included.jsonl (a record since merged or
removed) is reported and left untouched.
"""
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

from shared import shortlist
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
            "tags": [], "relations": {},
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


def to_item(w, coll, reason):
    return {**managed(w), "collections": [coll],
            "tags": [{"tag": "lit-search-2026-12-10"}, {"tag": reason}]}


def sync(item, w):
    """Bring the managed fields of an existing item in line with the record. True if changed."""
    data, want = item["data"], managed(w)
    user_extra = [l for l in (data.get("extra") or "").splitlines() if not l.startswith(MANAGED_EXTRA)]
    want["extra"] = "\n".join([want["extra"]] + user_extra)
    if all(data.get(k, [] if k == "creators" else "") == v for k, v in want.items()):
        return False
    # A type change must not carry the old type's venue field.
    new = {k: v for k, v in data.items() if k not in VENUE_FIELD.values()}
    new.update(want)
    call("PUT", f"/items/{item['key']}", new, {"If-Unmodified-Since-Version": str(item["version"])})
    return True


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


def main(d, name):
    works, ones, held = shortlist.read(d), shortlist.one_per_work(d), shortlist.copies(d)
    targets = []
    for w in ones:
        if shortlist.needs_library_access(w):
            targets.append((w, "needs-abstract" if shortlist.unresolved(w) else "needs-fulltext"))
        elif not shortlist.excluded(w) and w["id"] in held:
            targets.append((w, "has-fulltext"))

    coll = next((c["key"] for c in every("/collections") if c["data"]["name"] == name), None)
    if coll is None:
        res = call("POST", "/collections", [{"name": name}])
        coll = res["successful"]["0"]["key"]
        print("created collection", coll)
    else:
        print("reusing collection", coll)

    have = collection_items(coll)

    fixed = 0
    by_id = {w["id"]: w for w in works}
    excluded = {w["id"] for w in works if shortlist.excluded(w)}
    later = by_id.keys() - {w["id"] for w in ones}
    left_alone = excluded | later
    for lid, i in have.items():
        if lid not in by_id:
            print(f"unknown lit-id {lid}: item left as is")
            continue
        if lid in left_alone:
            print(f"{'excluded' if lid in excluded else 'merged'} work {lid}: item left as is")
            continue
        try:
            fixed += sync(i, by_id[lid])
        except urllib.error.HTTPError as e:
            print(f"sync failed {lid}: {e.code} {e.read()[:200]!r}")
    print("items synced", fixed)

    merged = merged_ids(d)
    in_library = {first_of(merged, lid): lid for lid in have}
    new = []
    for w, reason in targets:
        other = in_library.get(first_of(merged, w["id"]))
        if other is None:
            new.append(to_item(w, coll, reason))
        elif w["id"] not in have:
            print(f"{w['id']} not added: the library holds it as {other}")
    for i in range(0, len(new), 50):
        res = call("POST", "/items", new[i : i + 50])
        if res.get("failed"):
            print("failed:", json.dumps(res["failed"]))
        print("posted", len(res.get("successful", {})), "items")
    print(f"targets={len(targets)} already={len(have)} new={len(new)}")

    if new:
        have = collection_items(coll)
    attached = 0
    for lid, i in have.items():
        pdf = held.get(lid) or shortlist.pdf_path(d, lid)
        if lid in left_alone or not os.path.exists(pdf):
            continue
        kids = [k for k in every(f"/items/{i['key']}/children")
                if k["data"].get("contentType") == "application/pdf"]
        # The server sets md5 only once the file is registered; a PDF child
        # without it is an upload that stopped halfway.
        if any(k["data"].get("md5") for k in kids):
            continue
        attach_pdf(i["key"], pdf, kids[0]["key"] if kids else None)
        attached += 1
    print("pdfs attached", attached)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
