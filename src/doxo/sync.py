"""Push works that need library access into the **Review**'s Altero (Zotero-compatible) collection.

`doxo sync` takes no **Search** and no collection name. The collection is the one `doxo.toml` names as
`collection`, so a typed name can neither create a second collection nor point at another one. It syncs
the whole Review, over every Search in the Review's searches folder, which is why it needs no Search
named either.

    doxo sync --dry-run

--dry-run lists what would be created, changed and attached, and writes nothing. Drop it to write.

A new item is tagged with the "tag" in the search.toml of each Search that has the work and does not
exclude it. Where several Searches have a work, its item also gets any of those tags that it lacks.
No tag is removed.

Also uploads a Search's `fulltext/<lit-id>.pdf`, or the one another Search holds, as an attachment to
each item that has no PDF yet, so the PDF syncs to Zotero Desktop. A link to a web page is not a PDF.
An upload of this stage's own that stopped halfway is resumed: it knows its attachments by the note
"Uploaded by lit_altero.py" on them, never by filename. An item with any other PDF attachment (linked
or stored, whether or not its file has arrived) gets nothing, and that attachment is never uploaded to.

Targets: included works with no open-access copy, unresolved works, and every included work whose PDF
is held in a Search's fulltext/, so that those PDFs reach Altero. Where Searches judge a work
differently, "inc" wins over "unres" and that over "exc". A work excluded by every Search that has it is
never added, and an item of a work every Search excludes is left untouched: no field changes and no PDF.
Every other item is a target, and the fields this stage manages on it are brought in line with its
Shortlist row, except a field a person corrected in the library: see docs/adr/0005. A value the library
holds that this stage did not write is kept and reported as `kept`, and --overwrite takes the row's value
back. What the stage wrote is recorded as digests in a `lit-wrote:` line of Extra.

Idempotent: reuses the collection by name (and stops, writing nothing, if two have that name), skips
works already in it (matched on the "lit-id:" line in each item's Extra field), and brings the fields it
manages on existing items (type, title, authors, date, DOI, URL, abstract, venue, and the lit-* and
arXiv lines of Extra) in line with its Shortlist row, keeping any other field and Extra line the user
added, and any creator who is not an author (editor, translator and so on). A dry run shows the old and
new value of each field it would change, shortened.

Where two works are marked as one (merged_into), only one is a target, and neither a second item for it
nor a change to the later one's item is made. Where several Searches have such a work, the one item it
has in the library follows the row that speaks for it across them, tags and PDF included, and keeps its
own lit-id. A new item takes the work's first ID as its lit-id, the key the bibliography uses. An item whose lit-id is on no Search's Shortlist (a record since merged or removed) is
reported and left untouched.

Asks the library with the altero_api_url, altero_api_key and altero_user_id variables, never prints a
key, and stops before any request when one of them is missing. It talks to the library with its own
requests, not the shared source fetcher, but it borrows that module's redirect handler: urllib sends a
request's headers on to whatever host a redirect names, and `Zotero-API-Key` is not one of the handful it
drops by itself.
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

from doxo import credentials, search_definition, shortlist
from doxo.review import find
from doxo.source_fetch import Redirects
from doxo.work_identity import norm_doi, published
from doxo.work_ids import WorkIds

ASKS_WITH = ("altero_api_url", "altero_api_key", "altero_user_id")

# The stage's own requests bypass source_fetch, so it asks for that module's redirect policy itself.
OPENER = urllib.request.build_opener(Redirects)


class Altero(NamedTuple):
    """The library this run talks to: where it is, and who is asking. Read in main, never at import."""

    base: str
    key: str
    user: str

    def call(self, method, path, body=None, extra=None):
        req = urllib.request.Request(
            f"{self.base}/users/{self.user}{path}",
            data=None if body is None else json.dumps(body).encode(),
            headers={"Zotero-API-Key": self.key, "Zotero-API-Version": "3", "Content-Type": "application/json",
                     **(extra or {})},
            method=method,
        )
        with OPENER.open(req, timeout=60) as r:
            return json.loads(r.read() or b"null")


class Library(NamedTuple):
    """The reads and the writes `doxo sync` makes of the library, over the Altero it asks.

    Each read is one listing a page at a time, as `every` does it, in the order the plan asks for them:
    nothing is cached, batched or reordered, because the run's requests are what its tests pin."""

    altero: Altero

    def collections_named(self, name):
        """The keys of every collection with that name."""
        return [c["key"] for c in every(self.altero, "/collections") if c["data"]["name"] == name]

    def items_in(self, coll):
        """Map lit-id to item for every top-level item in the collection."""
        have = {}
        for i in every(self.altero, f"/collections/{coll}/items/top"):
            for line in (i["data"].get("extra") or "").splitlines():
                if line.startswith("lit-id: "):
                    have[line[8:].strip()] = i
        return have

    def pdf_attachments(self, item_key):
        """The data of the item's child attachments that are PDFs. A web link is not a PDF, whatever it
        points at."""
        return [k["data"] for k in every(self.altero, f"/items/{item_key}/children")
                if k["data"].get("contentType") == "application/pdf" and k["data"].get("linkMode") != "linked_url"]

    def create_collection(self, name):
        """The key of the new collection of that name."""
        res = self.altero.call("POST", "/collections", [{"name": name}])
        return res["successful"]["0"]["key"]

    def update_item(self, item, data):
        """Put the item as given, and only while it still carries the version it was read at. The
        library refuses a stale one, which reaches the caller as an HTTPError."""
        return self.altero.call("PUT", f"/items/{item['key']}", data,
                                {"If-Unmodified-Since-Version": str(item["version"])})

    def create_items(self, items):
        """One batch of items as the library answers it: `successful` and `failed`. How the batch was
        made is the caller's."""
        return self.altero.call("POST", "/items", items)

    def attach_pdf(self, parent, path, resume=None):
        """Zotero file-upload flow: attachment item, upload authorization, upload, register.

        With `resume`, the key of an attachment item whose file never arrived.
        """
        blob = open(path, "rb").read()
        fname = os.path.basename(path)
        key = resume
        if key is None:
            res = self.altero.call("POST", "/items", [{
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
        hdr = {"Zotero-API-Key": self.altero.key, "Zotero-API-Version": "3", "If-None-Match": "*",
               "Content-Type": "application/x-www-form-urlencoded"}
        url = f"{self.altero.base}/users/{self.altero.user}/items/{key}/file"
        auth = json.loads(raw("POST", url, form, hdr))
        if auth.get("exists"):
            return
        body = auth["prefix"].encode("latin-1") + blob + auth["suffix"].encode("latin-1")
        raw("POST", auth["url"], body, {"Content-Type": auth["contentType"]})
        raw("POST", url, urllib.parse.urlencode({"upload": auth["uploadKey"]}).encode(), hdr)


def raw(method, url, body, headers):
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with OPENER.open(req, timeout=120) as r:
        return r.read()


# Stored by the server on every attachment item this script makes. A filename proves nothing.
MARKER = "Uploaded by lit_altero.py"


CONFERENCE_DOI = ("10.1145/", "10.48448/", "10.18653/", "10.1609/aaai")
VENUE_FIELD = {"journalArticle": "publicationTitle", "conferencePaper": "proceedingsTitle", "preprint": "repository"}
MANAGED_EXTRA = ("lit-id:", "lit-status:", "arXiv:", "lit-wrote:")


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


PROSE = ("itemType", "title", "creators", "date", "DOI", "url", "abstractNote", "venue")


def prose(data):
    """The fields a person may correct, one comparable value each. Of the creators, only the authors."""
    return {"itemType": data.get("itemType", ""), "title": data.get("title", ""),
            "creators": [c for c in data.get("creators", []) if c.get("creatorType") == "author"],
            "date": data.get("date", ""), "DOI": data.get("DOI", ""), "url": data.get("url", ""),
            "abstractNote": data.get("abstractNote", ""), "venue": data.get(VENUE_FIELD.get(data.get("itemType")), "")}


def fingerprint(value):
    return hashlib.sha1(json.dumps(value, sort_keys=True).encode()).hexdigest()[:8]


def wrote_line(digests):
    """The `lit-wrote:` line of Extra: a digest for each field this stage last wrote, so a value it
    did not write is told from one it did."""
    return "lit-wrote: " + " ".join(f"{f}:{digests[f]}" for f in PROSE if f in digests)


def recorded(extra):
    """field -> digest from the `lit-wrote:` line of an item's Extra; empty for an item without one."""
    for line in (extra or "").splitlines():
        if line.startswith("lit-wrote:"):
            return dict(p.split(":", 1) for p in line.split()[1:] if ":" in p)
    return {}


def to_item(w, coll, tags, reason):
    item = managed(w)
    item["extra"] += "\n" + wrote_line({f: fingerprint(v) for f, v in prose(item).items()})
    return {**item, "collections": [coll], "tags": [{"tag": t} for t in (*tags, reason)]}


class KeptField(NamedTuple):
    lid: str
    field: str
    held: object  # the library's value
    wanted: object  # the shortlist row's


def change(item, w, tags, overwrite=False):
    """(item data with the managed fields in line with the work's shortlist row and the tags it
    lacks added, names of the fields that differ, the fields kept as a person left them), or None
    if nothing differs and nothing is kept.

    A prose field follows the row while the library holds what this stage last wrote, or holds nothing
    and was never recorded. Any other value is a person's: it stays, and is reported, unless `overwrite`.
    lit-id, lit-status and arXiv are the stage's own and always follow."""
    data, want = item["data"], managed(w)
    held, wanted, base = prose(data), prose(want), recorded(data.get("extra"))
    take, kept, digests, kind = {}, [], {}, held["itemType"]
    for f in PROSE:
        if f != "itemType" and kind not in VENUE_FIELD:
            continue  # a type sync never writes has fields of its own (a patent has no date): all of them are the person's
        if held[f] == wanted[f]:
            digests[f] = fingerprint(wanted[f])
        elif overwrite or (f in base and fingerprint(held[f]) == base[f]) or (f not in base and held[f] in ("", [])):
            take[f] = wanted[f]
            digests[f] = fingerprint(wanted[f])
        else:
            kept.append(KeptField(w["id"], f, held[f], wanted[f]))
            if f in base:
                digests[f] = base[f]
        if f == "itemType":
            kind = take.get("itemType", kind)
    new = {k: v for k, v in data.items() if "itemType" not in take or k not in VENUE_FIELD.values()}
    new.update({f: v for f, v in take.items() if f not in ("creators", "venue")})
    if "creators" in take:
        new["creators"] = with_authors(data.get("creators", []), take["creators"])
    if kind in VENUE_FIELD:
        venue = take.get("venue", held["venue"])
        if venue:
            new[VENUE_FIELD[kind]] = venue
        else:
            new.pop(VENUE_FIELD[kind], None)
    held_tags = data.get("tags", [])
    new["tags"] = held_tags + [{"tag": t} for t in tags if t not in {h["tag"] for h in held_tags}]
    user_extra = [l for l in (data.get("extra") or "").splitlines() if not l.startswith(MANAGED_EXTRA)]
    new["extra"] = "\n".join([want["extra"], wrote_line(digests)] + user_extra)
    differ = [k for k, v in new.items() if data.get(k, [] if k in ("creators", "tags") else "") != v]
    differ += [k for k in VENUE_FIELD.values() if data.get(k) and k not in new]
    if not differ and not kept:
        return None
    return new, sorted(differ), kept


def every(altero, path):
    """All of a listing. The server gives it a page at a time."""
    rows = []
    while True:
        page = altero.call("GET", f"{path}?limit=100&start={len(rows)}")
        if not page:
            return rows
        rows += page


def items_followed(have, combined, work_ids):
    """{lit-id of each item to bring in line: the shortlist row it follows}. The rest are left
    as they are: unknown, excluded, or a second item of a work."""
    followed = {}
    for w in combined.works:
        if shortlist.excluded(w):
            continue
        if w["id"] in combined.shared:
            # One item: under the speaking row's ID, else the first ID, else another of the work's.
            first = work_ids.first(w["id"])
            mine = [i for i in have if work_ids.first(i) == first and (i in combined.by_id or i == first)]
            lid = work_ids.alias_among(mine, w["id"])
        else:
            first = work_ids.first(w["id"])
            # A first ID that no Shortlist holds is still the lit-id of the item made for the work.
            lid = w["id"] if w["id"] in have else first if first not in combined.by_id and first in have else None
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
    lid: str  # lit-id of its item: the work's first ID, as the bibliography keys it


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
    kept: list[KeptField]  # fields left as a person set them
    summary: str


# What `upload_for` decides about the PDF a Search holds for an item the library already has.
PDF_REGISTERED = "registered"
PDF_FOREIGN = "foreign"
PDF_RESUME = "resume"
PDF_NEW = "new"


def upload_for(attachments, pdf):
    """What to do about the PDF a Search holds for an item the library already has: (case, key).

    `attachments` are that item's PDF attachments, as `Library.pdf_attachments` gives them, and `pdf` the
    file a Search holds. The case is one of the four above: `PDF_REGISTERED` and `PDF_FOREIGN` add nothing,
    and only a foreign one is said out loud; `PDF_RESUME` carries the key of our own attachment whose upload
    stopped, and `PDF_NEW` says the item has no PDF attachment of any kind. The key is None in every case
    but that one.

    A pure function of its two arguments, so the rule is a value a test can call: it has no `lid` to print.
    """
    # The server sets md5 only once the file is registered.
    if any(k.get("md5") for k in attachments):
        return PDF_REGISTERED, None
    # Without it, one this script made is an upload that stopped halfway. Any other is the
    # user's: it is not touched, and the item gets no second PDF.
    if any(MARKER not in (k.get("note") or "") or k.get("filename") != os.path.basename(pdf) for k in attachments):
        return PDF_FOREIGN, None
    if attachments:
        return PDF_RESUME, attachments[0]["key"]
    return PDF_NEW, None


def plan(library, d, name, overwrite=False):
    """Read the shortlists of every search and the library and decide what to write. Writes nothing."""
    search_definition.read(d, "tag")  # stop now if this search has no definition
    combined = shortlist.across_searches(d)
    for line in shortlist.differences(d):
        print(line)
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

    named = library.collections_named(name)
    if len(named) > 1:
        sys.exit(f'{len(named)} collections are named "{name}" ({", ".join(named)}): '
                 "rename all but one. Nothing written.")
    coll = named[0] if named else None
    if coll:
        print("reusing collection", coll)
    have = library.items_in(coll) if coll else {}

    work_ids = WorkIds.of(d)
    followed = items_followed(have, combined, work_ids)
    changes, kept = [], []
    for lid, i in have.items():
        rows = [by_id[lid]] if lid in by_id else [w for r, w in by_id.items() if work_ids.first(r) == lid]
        if not rows:
            print(f"unknown lit-id {lid}: item left as is")
        elif lid not in followed:
            print(f"{'excluded' if shortlist.excluded(rows[0]) else 'merged'} work {lid}: item left as is")
        else:
            w = followed[lid]
            # A work that only one search has is not retagged: that tag may have been removed by hand.
            wanted = tags[w["id"]] if w["id"] in combined.shared else []
            if changed := change(i, {**w, "id": lid}, wanted, overwrite):
                data, fields, left = changed
                kept += left
                if fields:
                    changes.append(Change(lid, i, data, fields))

    in_library = {work_ids.first(lid): lid for lid in have}
    new = []
    for w, reason in targets:
        other = in_library.get(work_ids.first(w["id"]))
        if other is None:
            new.append(New(w, reason, work_ids.first(w["id"])))
        elif w["id"] not in have:
            print(f"{w['id']} not added: the library holds it as {other}")

    uploads = []
    for lid, i in have.items():
        pdf = held.get(followed[lid]["id"]) if lid in followed else None
        if not pdf:
            continue
        case, key = upload_for(library.pdf_attachments(i["key"]), pdf)
        if case == PDF_FOREIGN:
            print(f"{lid}: no PDF added, it has one this script did not make")
        elif case != PDF_REGISTERED:
            uploads.append(Upload(lid, i["key"], pdf, key))
    uploads += [Upload(lid, None, held[w["id"]], None) for w, _, lid in new if w["id"] in held]

    return Plan(coll, tags, changes, new, uploads, kept, f"targets={len(targets)} already={len(have)} new={len(new)}")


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


def say_kept(todo, verb):
    for lid, field, held, wanted in todo.kept:
        print(f"{verb} {lid} {field}: {old_and_new(shown(field, held), shown(field, wanted))} (library value kept)")


def preview(todo, name):
    if todo.collection is None:
        print(f'would create collection "{name}"')
    for lid, item, data, fields in todo.changes:
        print(f"would change {lid}:")
        for f in fields:
            print(f"  {f}: {old_and_new(shown(f, item['data'].get(f, '')), shown(f, data.get(f, '')))}")
    say_kept(todo, "would keep")
    for w, reason, lid in todo.new:
        print(f"would create {lid} ({reason}, {item_type(w)}): {w.get('title') or ''}")
    for lid, _, pdf, resume in todo.uploads:
        print(f"would {'resume the upload of' if resume else 'attach'} {os.path.basename(pdf)} to {lid}")
    print(todo.summary)
    print("dry run: nothing written")


def send(library, todo, name):
    coll = todo.collection
    if coll is None:
        coll = library.create_collection(name)
        print("created collection", coll)

    fixed = 0
    for lid, item, data, _ in todo.changes:
        try:
            library.update_item(item, data)
            fixed += 1
        except urllib.error.HTTPError as e:
            print(f"sync failed {lid}: {e.code} {e.read()[:200]!r}")
    print("items synced", fixed)
    say_kept(todo, "kept")

    created = {}  # lit-id -> key of its new item
    for i in range(0, len(todo.new), 50):
        batch = todo.new[i : i + 50]
        res = library.create_items(
            [to_item({**w, "id": lid}, coll, todo.tags[w["id"]], reason) for w, reason, lid in batch])
        for n, why in res.get("failed", {}).items():
            lid = batch[int(n)].lid
            left_out = "".join(f"; {os.path.basename(u.pdf)} not attached" for u in todo.uploads if u.lid == lid)
            print(f"not created {lid}: {why.get('code')} {why.get('message')}{left_out}")
        for n, item in res.get("successful", {}).items():
            created[batch[int(n)].lid] = item["key"]
        print("posted", len(res.get("successful", {})), "items")
    print(todo.summary)

    attached = 0
    for lid, parent, pdf, resume in todo.uploads:
        parent = parent or created.get(lid)
        if parent:
            library.attach_pdf(parent, pdf, resume)
            attached += 1
    print("pdfs attached", attached)


def main(argv):
    """Sync the Shortlists of the Review of the current folder into the collection its config names."""
    parser = argparse.ArgumentParser(
        prog="doxo sync",
        description="Sync the library collection doxo.toml names as collection with the Shortlists of every "
                    "Search in the Review's searches folder. Its targets are the works that need library "
                    "access -- every unresolved work, and every included work with no open-access copy -- "
                    "plus every included work a Search holds a PDF of, each judged on the row of the earliest "
                    "Search that speaks for it. Takes no arguments: the collection comes from doxo.toml, so a "
                    "typed name can never create a second collection. --dry-run lists what would be created, "
                    "changed and attached, old and new value for each field it would change, and writes "
                    "nothing. A new item is tagged with the \"tag\" of each Search that has the work and does "
                    "not exclude it. The fields it manages on an existing item are brought in line with the "
                    "row, except that it keeps a value the library holds that sync did not write (a field a person "
                    "corrected), and says so, unless --overwrite takes the row's value back; it keeps every other field and Extra line, every tag and every creator that is not "
                    "an author. An item of a work every Search excludes is left untouched, so its lit-status "
                    "line keeps its old value. A PDF is uploaded only into an attachment carrying this stage's "
                    "own note, so an upload that stopped halfway is resumed rather than duplicated, and an "
                    "attachment the owner made is reported and left alone. Stops, writing nothing, when two "
                    "collections share the name. Asks the library with the altero_api_url, altero_api_key and "
                    "altero_user_id variables, never prints a key, and stops before any request when one of "
                    "them is missing.",
    )
    parser.add_argument("--overwrite", action="store_true",
                        help="replace a field a person changed in the library with the shortlist's value")
    parser.add_argument("--dry-run", action="store_true", help="list what would be written, and write nothing")
    args = parser.parse_args(argv)  # the Searches and the collection come from doxo.toml, never the command line
    review = find()
    # The searches folder is the one path this stage reads; it never opens the bibliography, so it does not
    # refuse over a place it has no business writing.
    review.stop_if_unusable("searches")
    credentials.stop_if_missing(*ASKS_WITH)
    searches = review.all_searches()
    if not searches:
        sys.exit(f"no Search in {review.searches}: nothing to sync, so {review.collection} was left untouched")
    # Named in the guard above, so a Review doxo cannot read stops on its config and a missing key is
    # said before any folder is listed or any request sent.
    library = Library(Altero(os.environ["altero_api_url"].rstrip("/"), os.environ["altero_api_key"],
                             os.environ["altero_user_id"]))
    # Any Search of the Review reads the same Review: the Searches are the config's, and so is the collection.
    # The one thing the anchor still decides is which file goes up when two Searches hold a different PDF of
    # one work under the same ID. The earliest holds it, as the earliest speaks for every shared row does.
    todo = plan(library, str(searches[0]), review.collection, args.overwrite)
    if args.dry_run:
        preview(todo, review.collection)
    else:
        send(library, todo, review.collection)
