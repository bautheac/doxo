"""The adapter `doxo sync` talks to the library through: where a request is built and sent.

The stage is the plan, the report and the run: what a sync would write, what it printed, what came back.
Every request it makes of the library is built and sent here and nowhere else -- `Zotero.call` for the JSON
API, `raw` for the upload flow, whose bodies are bytes rather than JSON and whose answers are read as bytes,
`every` for a listing the server gives a page at a time, and `Library` for the reads and the writes themselves.

The library is Zotero unless the researcher points it elsewhere: `DEFAULT_BASE` is zotero.org's own API, and
`zotero_api_url` stands for any server that speaks the same one, Altero included.

Two of these requests carry `Zotero-API-Key`, so none goes out through `urllib.request.urlopen`: the default
opener hands a request's headers to whatever host a redirect names, and urllib drops only a handful of
well-known names on that hop. `OPENER` is built with `doxo source_fetch`'s redirect handler, which is the
one thing of that module the library requests borrow; the requests stay the stage's own.
"""
import hashlib
import json
import os
import pathlib
import urllib.parse
import urllib.request
from typing import NamedTuple

from doxo import credentials
from doxo.source_fetch import Redirects


# The stage's own requests bypass source_fetch, so it asks for that module's redirect policy itself.
OPENER = urllib.request.build_opener(Redirects)

# The library a run asks when `zotero_api_url` is not set: Zotero's own server, which needs no other knowledge
# from a researcher than the key and user ID on zotero.org's settings page.
DEFAULT_BASE = "https://api.zotero.org"


def api_url():
    """Where the library this run asks is: `zotero_api_url`, or Zotero's own server where nothing sets it.

    The read belongs to this module rather than to the stage, because this is the module that owns the address
    and the request built on it. It is also the only credential the stage does not stop for: a name set to
    nothing is no server to ask, so the default answers for that too, and a trailing slash goes because the
    path is written from the address' first character.
    """
    return (credentials.credential("zotero_api_url") or DEFAULT_BASE).rstrip("/")


class Zotero(NamedTuple):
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


class Library:
    """The reads and the writes `doxo sync` makes of the library, over the Zotero it asks.

    Each read is one listing a page at a time, as `every` does it, in the order the plan asks for them:
    nothing is cached, batched or reordered, because the run's requests are what its tests pin.

    A plain class rather than a `NamedTuple` over its one field: it is behaviour over the Zotero, not a value
    of its own, and a tuple's `count`, `index` and positional indexing mean nothing for a request adapter.
    `Zotero` stays a `NamedTuple` because it is a value: where the library is, and who is asking."""

    def __init__(self, zotero):
        self.zotero = zotero

    def collections_named(self, name):
        """The keys of every collection with that name."""
        return [c["key"] for c in every(self.zotero, "/collections") if c["data"]["name"] == name]

    def items_in(self, coll):
        """Map lit-id to item for every top-level item in the collection."""
        have = {}
        for i in every(self.zotero, f"/collections/{coll}/items/top"):
            for line in (i["data"].get("extra") or "").splitlines():
                if line.startswith("lit-id: "):
                    have[line[8:].strip()] = i
        return have

    def pdf_attachments(self, item_key):
        """The data of the item's child attachments that are PDFs. A web link is not a PDF, whatever it
        points at."""
        return [k["data"] for k in every(self.zotero, f"/items/{item_key}/children")
                if k["data"].get("contentType") == "application/pdf" and k["data"].get("linkMode") != "linked_url"]

    def create_collection(self, name):
        """The key of the new collection of that name."""
        res = self.zotero.call("POST", "/collections", [{"name": name}])
        return res["successful"]["0"]["key"]

    def update_item(self, item, data):
        """Put the item as given, and only while it still carries the version it was read at. The
        library refuses a stale one, which reaches the caller as an HTTPError."""
        return self.zotero.call("PUT", f"/items/{item['key']}", data,
                                {"If-Unmodified-Since-Version": str(item["version"])})

    def create_items(self, items):
        """One batch of items as the library answers it: `successful` and `failed`. How the batch was
        made is the caller's."""
        return self.zotero.call("POST", "/items", items)

    def attach_pdf(self, parent, path, resume=None):
        """Zotero file-upload flow: attachment item, upload authorization, upload, register.

        With `resume`, the key of an attachment item whose file never arrived.
        """
        blob = pathlib.Path(path).read_bytes()
        fname = os.path.basename(path)
        key = resume
        if key is None:
            res = self.zotero.call("POST", "/items", [{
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
        hdr = {"Zotero-API-Key": self.zotero.key, "Zotero-API-Version": "3", "If-None-Match": "*",
               "Content-Type": "application/x-www-form-urlencoded"}
        url = f"{self.zotero.base}/users/{self.zotero.user}/items/{key}/file"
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


# Stored by the server on every attachment item doxo sync makes. A filename proves nothing.
MARKER = "Uploaded by doxo sync"
# The note's text while the stage was the script `lit_altero.py`. A library synced before the rename holds
# attachments carrying it, so sync reads both and writes only MARKER: reading one alone turns every old
# half-uploaded PDF into a stranger's attachment, and its file is never sent.
MARKERS = (MARKER, "Uploaded by lit_altero.py")


def every(zotero, path):
    """All of a listing. The server gives it a page at a time."""
    rows = []
    while True:
        page = zotero.call("GET", f"{path}?limit=100&start={len(rows)}")
        if not page:
            return rows
        rows += page
