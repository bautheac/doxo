"""The `Library` interface with nothing behind it but dicts: the adapter `doxo sync`'s plan is tested through.

`doxo sync` reads and writes the Altero (Zotero-compatible) library through the seven methods of
`doxo.library.Library`: three reads (which collections carry a name, which items a collection holds, which PDFs
hang off an item) and four writes. `fake_network.Library` answers those requests at the HTTP level, which is what
keeps the real adapter honest about every request it makes. This is the second adapter (bautheac/doxo#112): the
same seven methods, no request at all, so a test can call `plan()` on a **Review** and read the `Plan` back as
values rather than as a transcript.

Collections are keyed `C1`, `C2` and items `K1`, `K2`, in the order they arrive, as `fake_network.Library` keys
them, so a test can name the key it expects without counting. A read gives an item as the library gives it: the
data, with the key and the version it was last written at stamped into it and repeated around it.

The builders a test fills the fixture with are `_add_collection` and `_add_item`, underscore-named so the only
public callables the class declares are the seven of the interface. tests/test_plan_through_adapter.py pins that
set against `doxo.library.Library`, which is also what keeps the two from drifting apart.
"""
import hashlib
import os

from doxo.library import MARKER


class MemoryLibrary:
    """A library of dicts: the seven `Library` methods, and no network request among them."""

    def __init__(self):
        self.collections = {}  # key -> name
        self.items = {}  # key -> data, as stored: without the key and version a read adds
        self.versions = {}  # key -> the run's counter when that item was last written
        self.version = 0

    def _add_collection(self, name):
        """Put a collection in the library, as its owner made it by hand."""
        key = f"C{len(self.collections) + 1}"
        self.collections[key] = name
        return key

    def _add_item(self, data, key=None):
        """Put an item in the library and answer with its key; `key` stands for one already there."""
        return self._put(key or f"K{len(self.items) + 1}", data)

    def _put(self, key, data):
        self.version += 1
        self.items[key], self.versions[key] = dict(data), self.version
        return key

    def _data(self, key):
        """The stored data, as the library stamps it on the way out."""
        return {**self.items[key], "key": key, "version": self.versions[key]}

    def _read(self, key):
        data = self._data(key)
        return {"key": key, "version": data["version"], "data": data}

    def collections_named(self, name):
        """The keys of every collection with that name, oldest first."""
        return [key for key, held in self.collections.items() if held == name]

    def items_in(self, coll):
        """Map lit-id to item for the top-level items of the collection, as the listing gives them."""
        have = {}
        for key, data in self.items.items():
            if data.get("parentItem") or coll not in data.get("collections", []):
                continue
            for line in (data.get("extra") or "").splitlines():
                if line.startswith("lit-id: "):
                    have[line[8:].strip()] = self._read(key)
        return have

    def pdf_attachments(self, item_key):
        """The data of the item's child attachments that are PDFs. A web link is not a PDF, whatever it
        points at."""
        return [self._data(key) for key, data in self.items.items()
                if data.get("parentItem") == item_key and data.get("contentType") == "application/pdf"
                and data.get("linkMode") != "linked_url"]

    def create_collection(self, name):
        """The key of the new collection of that name, as the run reads it back from the library."""
        return self._add_collection(name)

    def update_item(self, item, data):
        """Hold the item's new data under its key.

        The library refuses a write of a stale version; in memory nothing else changes an item between the
        listing that read it and this call, so there is no stale write here to refuse.
        """
        self._put(item["key"], data)

    def create_items(self, items):
        """One batch of items, answered as the library answers it. Nothing of a dict is rejected, so
        `failed` is always empty: a test that wants a refusal writes the answer itself."""
        keys = [self._add_item(data) for data in items]
        return {"successful": {str(n): {"key": key} for n, key in enumerate(keys)}, "failed": {}}

    def attach_pdf(self, parent, path, resume=None):
        """File the PDF as `parent`'s child, or finish the upload of one already filed under `resume`.

        What it leaves is the child an upload that reached the end leaves in the library: this stage's own note,
        the filename, and the md5 the server sets when it registers the bytes.
        """
        if resume is None:
            resume = self._add_item({"itemType": "attachment", "parentItem": parent, "linkMode": "imported_file",
                                     "title": "Full Text PDF", "contentType": "application/pdf",
                                     "filename": os.path.basename(path), "note": MARKER, "tags": [],
                                     "relations": {}})
        with open(path, "rb") as handle:
            self._put(resume, {**self.items[resume], "md5": hashlib.md5(handle.read()).hexdigest()})
