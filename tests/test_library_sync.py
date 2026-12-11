"""lit_altero.py run whole against the in-memory library."""
import contextlib, copy, io, unittest

from fake_network import Library, SearchDir, run, work, write


def pdf(wid):
    return f"%PDF\nTitle of {wid}"


class Sync(SearchDir):
    """A search folder, and a library whose collection "Test" is self.coll."""

    def setUp(self):
        super().setUp()
        (self.dir / "fulltext").mkdir()
        self.library = Library()
        self.coll = self.library.add_collection("Test")

    def shortlist(self, *works):
        write(self.dir / "included.jsonl", works)

    def pdf(self, wid):
        (self.dir / "fulltext" / f"{wid}.pdf").write_text(pdf(wid))

    def item(self, wid, **data):
        return self.library.add_item({"itemType": "journalArticle", "title": f"Title of {wid}",
                                      "extra": f"lit-id: {wid}", "collections": [self.coll], "tags": [], **data})

    def attachment(self, parent, **data):
        return self.library.add_item({"itemType": "attachment", "parentItem": parent, "linkMode": "imported_file",
                                      "contentType": "application/pdf", **data})

    def sync(self, *options, serve=None):
        return run("lit_altero.py", [str(self.dir), "Test", *options], serve or self.library)

    def lit_ids(self):
        return sorted(d["extra"].splitlines()[0][8:] for d in self.library.items.values() if "extra" in d)


class Paging(Sync):
    def test_a_work_past_the_first_page_of_the_collection_is_not_added_again(self):
        works = [work(f"W{n:04d}", access_route="none found") for n in range(1, 102)]
        self.shortlist(*works)
        for w in works:
            self.item(w["id"])

        self.sync()

        self.assertEqual(len(self.lit_ids()), 101)

    def test_a_collection_past_the_first_page_is_reused(self):
        self.library = Library()
        for n in range(100):
            self.library.add_collection(f"Another {n}")
        self.coll = self.library.add_collection("Test")
        self.shortlist(work("W0001", access_route="none found"))

        self.sync()

        self.assertEqual(list(self.library.collections.values()).count("Test"), 1)

    def test_a_pdf_past_the_first_page_of_notes_is_not_attached_again(self):
        self.shortlist(work("W0001"))
        self.pdf("W0001")
        parent = self.item("W0001")
        for n in range(25):
            self.library.add_item({"itemType": "note", "parentItem": parent, "note": f"Note {n}"})
        self.attachment(parent, filename="W0001.pdf", md5="abc")

        printed = self.sync()

        self.assertIn("pdfs attached 0", printed)


class DryRun(Sync):
    def setUp(self):
        super().setUp()
        self.shortlist(work("W0001", access_route="none found"), work("W0002"), work("W0003"), work("W0004"))
        for wid in ("W0001", "W0003", "W0004"):
            self.pdf(wid)
        self.item("W0002")
        self.item("W0003")
        self.attachment(self.item("W0004"), filename="W0004.pdf")  # an upload that stopped halfway

    def test_nothing_is_written(self):
        before = copy.deepcopy((self.library.collections, self.library.items))
        methods = []

        def serve(request):
            methods.append(request.method)
            return self.library(request)

        self.sync("--dry-run", serve=serve)

        self.assertEqual((self.library.collections, self.library.items), before)
        self.assertEqual(set(methods), {"GET"})

    def test_it_lists_what_a_run_would_create_change_and_attach(self):
        printed = self.sync("--dry-run")

        self.assertEqual(printed.splitlines(), [
            "reusing collection C1",
            "would change W0002: DOI, creators, date, extra, url",
            "would change W0003: DOI, creators, date, extra, url",
            "would change W0004: DOI, creators, date, extra, url",
            "would create W0001 (needs-fulltext, journalArticle): Title of W0001",
            "would attach W0003.pdf to W0003",
            "would resume the upload of W0004.pdf to W0004",
            "would attach W0001.pdf to W0001",
            "targets=3 already=3 new=1",
            "dry run: nothing written",
        ])

    def test_it_does_not_create_the_collection(self):
        self.library = Library()

        printed = self.sync("--dry-run")

        self.assertEqual((self.library.collections, self.library.items), ({}, {}))
        self.assertIn('would create collection "Test"', printed)
        self.assertIn("would create W0001", printed)

    def test_a_mistyped_option_stops_the_run_before_anything_is_written(self):
        before = copy.deepcopy(self.library.items)

        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.sync("--dryrun")

        self.assertEqual(self.library.items, before)


if __name__ == "__main__":
    unittest.main()
