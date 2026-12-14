"""`plan()` called on the in-memory `Library` adapter, so the plan is a value and no request is made.

`doxo sync` decides what a **Review** owes the library inside `plan()`, which asks the library only through the
seven methods of `doxo.library.Library`. tests/test_library_sync.py reaches the same plan by running the whole
stage against `fake_network.Library`, which is what pins every request and its order. Here the adapter is
`tests/in_memory_library.py` instead, so each test builds a throwaway **Review** the same way and calls `plan()`
on it directly, then reads the `Plan` as the values it holds: the item that would change, the works that would
be created, the PDFs that would go up, and the fields that are somebody else's (bautheac/doxo#112).

The Review is the one the sync tests build: two Search folders copied from tests/fixtures/search.toml, so both
Shortlists of one work are read together, and a collection named in doxo.toml.
"""
import contextlib
import copy
import io
import unittest

from doxo.library import Library
from doxo.sync import KeptField, Upload, plan, to_item
from fake_network import throwaway_review, work, write
from in_memory_library import MemoryLibrary

SEARCH = "search-under-test"
SECOND = "search-under-test-two"
COLLECTION = "Test"
TAG = "lit-search-2026-12-10"  # the tag tests/fixtures/search.toml gives every Search copied from it
REASON = "needs-fulltext"


class Planned(unittest.TestCase):
    """A throwaway Review of two Searches, and a memory library holding the collection "Test"."""

    def setUp(self):
        review = throwaway_review(self, SEARCH, SECOND, collection=COLLECTION)
        self.dir = review.search(SEARCH)
        self.other = review.search(SECOND)
        (self.dir / "fulltext").mkdir()
        self.library = MemoryLibrary()
        self.coll = self.library._add_collection(COLLECTION)

    def shortlist(self, *rows):
        """Put the same rows on both Shortlists, so the works are shared between the two Searches."""
        for folder in (self.dir, self.other):
            write(folder / "included.jsonl", rows)

    def pdf(self, wid):
        """The file the earliest Search holds for the work of that ID, and where `plan` says it found it."""
        folder = self.dir / "fulltext"
        folder.mkdir(exist_ok=True)
        (folder / f"{wid}.pdf").write_text(f"%PDF\nTitle of {wid}")
        return str(folder / f"{wid}.pdf")

    def item(self, wid, **data):
        """An item of the collection under the lit-id `wid`, as the stage finds it there."""
        return self.library._add_item({"itemType": "journalArticle", "title": f"Title of {wid}",
                                       "extra": f"lit-id: {wid}", "collections": [self.coll], "tags": [], **data})

    def synced_item(self, row, **person):
        """The item a run of this row last left in the collection, plus anything a person has since put in it.

        `to_item` is what the stage builds for a work it has never held, `lit-wrote:` record included, so the
        fields a test then leaves alone are the ones still covered by that record.
        """
        return self.library._add_item({**to_item(row, self.coll, [TAG], REASON), **person})

    def planned(self, library=None):
        """The plan of this Review's earliest Search, and what the stage printed on the way to it.

        `plan` prints its lines as it reads, so they are held back from the suite's output and handed to the test.
        """
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            todo = plan(library or self.library, str(self.dir), COLLECTION)
        return todo, printed.getvalue()

    def test_a_shared_work_whose_item_sits_under_the_later_id_is_changed_once(self):
        """Two Shortlists have the work, and one of them names it by the ID the library holds it under.

        The row of the work's first ID speaks for it, so the item follows that row's fields and keeps its own
        lit-id; the work is not added a second time, and the PDF one Search holds goes to the item already there.
        """
        first, later = work("W0001", access_route="none found"), work("W0002", access_route="none found",
                                                                     merged_into="W0001")
        write(self.dir / "included.jsonl", [first])
        write(self.other / "included.jsonl", [later])
        held = self.pdf("W0002")
        key = self.synced_item(later)

        todo, printed = self.planned()

        (changed,) = todo.changes
        self.assertEqual((changed.lid, changed.item["key"]), ("W0002", key))
        self.assertEqual(changed.fields, ["DOI", "extra", "title", "url"])
        self.assertEqual(changed.data["DOI"], "10.1/w0001")  # the speaking row's value ...
        self.assertEqual(changed.data["extra"].splitlines()[0], "lit-id: W0002")  # ... under the item's own ID
        self.assertEqual(todo.new, [])
        self.assertEqual(todo.uploads, [Upload("W0002", key, held, None)])
        self.assertIn("W0001 not added: the library holds it as W0002", printed)

    def test_an_item_whose_lit_id_is_on_no_shortlist_is_neither_changed_nor_uploaded(self):
        """The work no Shortlist lists any more: the stage changes no field and uploads no PDF of it."""
        self.shortlist(work("W0001", access_route="arXiv"))  # a known route and no held PDF: not a target
        self.pdf("W0999")  # the file a Search still holds for the work no Shortlist lists
        self.item("W0999", title="An older record")

        todo, printed = self.planned()

        self.assertEqual((todo.changes, todo.new, todo.uploads, todo.kept), ([], [], [], []))
        self.assertIn("unknown lit-id W0999: item left as is", printed)

    def test_a_field_a_person_corrected_in_the_library_comes_back_as_a_kept_field(self):
        """The value the stage did not write is the person's: it stays, and the plan reports it."""
        row = work("W0001", access_route="none found", title="First title")
        self.shortlist({**row, "title": "Newer title"})
        self.synced_item(row, title="Tidied title")

        todo, _ = self.planned()

        # The four values, in the order the report of a kept field reads them (docs/adr/0005).
        self.assertEqual(todo.kept, [KeptField("W0001", "title", "Tidied title", "Newer title")])
        # Nothing else differs, so the plan queues no change for the item: the kept field is only ever said.
        self.assertEqual(todo.changes, [])

    def test_a_held_pdf_for_a_work_the_library_lacks_is_an_upload_with_no_item_key_yet(self):
        """A new work's PDF waits on its item: `send` takes the key from the batch that creates it."""
        self.shortlist(work("W0001", access_route="none found"))
        held = self.pdf("W0001")

        todo, _ = self.planned()

        (upload,) = todo.uploads
        self.assertIsNone(upload.parent)
        self.assertEqual((upload.lid, upload.resume, upload.pdf), ("W0001", None, held))
        self.assertEqual([n.lid for n in todo.new], ["W0001"])
        self.assertEqual(todo.changes, [])

    def test_an_attachment_the_earlier_marker_names_is_still_our_own_upload(self):
        """A library that predates the marker rename: its unfinished PDF is resumed, not left alone.

        The attachment carries the note the stage wrote under the old script name, and no `md5`, so its upload
        stopped between the item and the bytes. Matching only the note the stage writes now would make this one
        somebody else's: the run would say so and never send the PDF (bautheac/doxo#165).
        """
        row = work("W0001", access_route="none found")
        self.shortlist(row)
        held = self.pdf("W0001")
        parent = self.synced_item(row)
        half = self.library._add_item({"itemType": "attachment", "parentItem": parent, "linkMode": "imported_file",
                                       "title": "Full Text PDF", "contentType": "application/pdf",
                                       "filename": "W0001.pdf", "note": "Uploaded by lit_altero.py", "tags": [],
                                       "relations": {}})

        todo, printed = self.planned()

        self.assertEqual(todo.uploads, [Upload("W0001", parent, held, half)])
        self.assertNotIn("no PDF added", printed)

    def test_two_collections_of_the_configured_name_stop_the_run_before_anything_is_written(self):
        """The name the **Review** config gives is on two collections: the run stops, and the library is as it was.

        It stops where it has read the collections and chosen none of them, so it neither reuses one nor says it
        is reusing one, and no item of the collection it could not choose is changed.
        """
        library = MemoryLibrary()
        named = [library._add_collection(COLLECTION), library._add_collection(COLLECTION)]
        library._add_item({"itemType": "journalArticle", "title": "Title of W0001", "extra": "lit-id: W0001",
                           "collections": [named[0]], "tags": []})
        self.shortlist(work("W0001", title="A better title"), work("W0002", access_route="none found"))
        before = copy.deepcopy((library.collections, library.items))

        with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stdout(io.StringIO()) as printed:
            plan(library, str(self.dir), COLLECTION)

        self.assertEqual(str(stopped.exception), f'2 collections are named "{COLLECTION}" (C1, C2): '
                                                "rename all but one. Nothing written.")
        self.assertNotIn("reusing collection", printed.getvalue())
        self.assertEqual((library.collections, library.items), before)


def declared(adapter):
    """The public callables a class body declares.

    `vars` rather than `inspect.getmembers` because the interface is what the module writes, not what the class
    inherits: getmembers walks the base classes and answers with `object`'s members beside the methods. The
    filter is what keeps the comparison honest: it drops `__init__` and the dunders, and `MemoryLibrary`'s
    `_add_*` builders, which fill a test's fixture rather than answer the stage.
    """
    return {name for name, value in vars(adapter).items() if callable(value) and not name.startswith("_")}


class AdapterInterface(unittest.TestCase):
    """The two adapters of the library interface hold the same seven methods, so neither can drift."""

    def test_the_memory_adapter_declares_exactly_the_library_methods(self):
        self.assertEqual(declared(MemoryLibrary), declared(Library))

    def test_the_library_interface_is_the_three_reads_and_four_writes_the_stage_needs(self):
        """The names are wanted as well as equal: a rename on both sides at once is still a change to the seam."""
        self.assertEqual(declared(Library), {"collections_named", "items_in", "pdf_attachments",
                                             "create_collection", "update_item", "create_items", "attach_pdf"})


if __name__ == "__main__":
    unittest.main()
