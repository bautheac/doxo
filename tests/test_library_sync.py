"""lit_altero.py run whole against the in-memory library."""
import contextlib, copy, hashlib, io, json, unittest, urllib.error

from fake_network import Library, Response, SearchDir, run, work, write


def pdf(wid):
    return f"%PDF\nTitle of {wid}"


def digest(wid):
    return hashlib.md5(pdf(wid).encode()).hexdigest()


class Sync(SearchDir):
    """A search folder, and a library whose collection "Test" is self.coll."""

    def setUp(self):
        super().setUp()
        (self.dir / "fulltext").mkdir()
        self.new_library()

    def new_library(self, *others):
        """A fresh library holding the collections others, then "Test"."""
        self.library = Library()
        for name in others:
            self.library.add_collection(name)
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
        self.new_library(*(f"Another {n}" for n in range(100)))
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
        # An upload of the script's that stopped halfway.
        self.attachment(self.item("W0004"), filename="W0004.pdf", note="Uploaded by lit_altero.py")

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
            "would change W0002:",
            '  DOI: "" -> "10.1/w0002"',
            '  creators: "" -> "Ada Lovelace"',
            '  date: "" -> "2025"',
            '  extra: "lit-id: W0002" -> "lit-id: W0002\\nlit-status: inc I1"',
            '  url: "" -> "https://doi.org/10.1/w0002"',
            "would change W0003:",
            '  DOI: "" -> "10.1/w0003"',
            '  creators: "" -> "Ada Lovelace"',
            '  date: "" -> "2025"',
            '  extra: "lit-id: W0003" -> "lit-id: W0003\\nlit-status: inc I1"',
            '  url: "" -> "https://doi.org/10.1/w0003"',
            "would change W0004:",
            '  DOI: "" -> "10.1/w0004"',
            '  creators: "" -> "Ada Lovelace"',
            '  date: "" -> "2025"',
            '  extra: "lit-id: W0004" -> "lit-id: W0004\\nlit-status: inc I1"',
            '  url: "" -> "https://doi.org/10.1/w0004"',
            "would create W0001 (needs-fulltext, journalArticle): Title of W0001",
            "would attach W0003.pdf to W0003",
            "would resume the upload of W0004.pdf to W0004",
            "would attach W0001.pdf to W0001",
            "targets=3 already=3 new=1",
            "dry run: nothing written",
        ])

    def test_a_long_value_is_shortened_around_where_it_changes(self):
        self.new_library()
        self.shortlist(work("W0001", title="x" * 100 + " new"))
        self.item("W0001", title="x" * 100 + " old", abstractNote="A long abstract. " * 20)

        printed = self.sync("--dry-run").splitlines()

        self.assertIn('  abstractNote: "A long abstract. A long abstract. A long abstract. A long ab..." -> ""',
                      printed)
        self.assertIn('  title: "...xxxxxxxxxxxxxxxxxxx old" -> "...xxxxxxxxxxxxxxxxxxx new"', printed)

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


class Writes(Sync):
    def children(self, parent):
        return [d for d in self.library.items.values() if d.get("parentItem") == parent]

    def test_a_new_work_is_created_with_its_pdf(self):
        self.shortlist(work("W0001", access_route="none found", venue="A journal"))
        self.pdf("W0001")

        self.sync()

        (key, item), = ((k, d) for k, d in self.library.items.items() if "extra" in d)
        self.assertEqual(item, {
            "itemType": "journalArticle", "title": "Title of W0001", "publicationTitle": "A journal",
            "creators": [{"creatorType": "author", "name": "Ada Lovelace"}], "date": "2025", "abstractNote": "",
            "DOI": "10.1/w0001", "url": "https://doi.org/10.1/w0001", "extra": "lit-id: W0001\nlit-status: inc I1",
            "collections": [self.coll], "tags": [{"tag": "lit-search-2026-12-10"}, {"tag": "needs-fulltext"}]})
        attachment, = self.children(key)
        self.assertEqual((attachment["filename"], attachment["md5"]),
                         ("W0001.pdf", digest("W0001")))
        self.assertEqual(list(self.library.files.values()), [pdf("W0001").encode()])

    def test_an_update_keeps_the_owner_s_tags_notes_collections_and_fields(self):
        self.shortlist(work("W0001", title="A better title"))
        parent = self.item("W0001", tags=[{"tag": "read me"}], collections=[self.coll, "MINE"], rights="Mine",
                           extra="lit-id: W0001\nlit-status: unres\nMy own line")
        note = {"itemType": "note", "parentItem": parent, "note": "My thoughts", "tags": [{"tag": "idea"}]}
        key = self.library.add_item(dict(note))

        printed = self.sync()

        item = self.library.items[parent]
        self.assertEqual(
            (item["title"], item["tags"], item["collections"], item["rights"], item["extra"]),
            ("A better title", [{"tag": "read me"}], [self.coll, "MINE"], "Mine",
             "lit-id: W0001\nlit-status: inc I1\nMy own line"))
        self.assertEqual(self.library.items[key], note)
        self.assertIn("items synced 1", printed)

    def test_an_update_manages_authors_and_keeps_the_owner_s_editors_and_translators(self):
        self.shortlist(work("W0001", authors=["Ada Lovelace", "Alan Turing"]))
        editor = {"creatorType": "editor", "firstName": "Grace", "lastName": "Hopper"}
        translator = {"creatorType": "translator", "name": "Emmy Noether"}
        parent = self.item("W0001", creators=[editor, {"creatorType": "author", "name": "A. L."}, translator])

        self.sync()

        self.assertEqual(self.library.items[parent]["creators"], [
            {"creatorType": "author", "name": "Ada Lovelace"}, {"creatorType": "author", "name": "Alan Turing"},
            editor, translator])

    def test_the_owner_s_order_of_creators_is_no_change_while_the_authors_agree(self):
        self.shortlist(work("W0001"))
        theirs = [{"creatorType": "editor", "name": "Grace Hopper"}, {"creatorType": "author", "name": "Ada Lovelace"}]
        parent = self.item("W0001", creators=list(theirs))
        self.sync()

        printed = self.sync()

        self.assertEqual(self.library.items[parent]["creators"], theirs)
        self.assertIn("items synced 0", printed)

    def test_an_item_the_owner_edits_during_the_run_is_not_overwritten(self):
        self.shortlist(work("W0001", title="A better title"))
        parent = self.item("W0001")

        def serve(request):
            if request.method == "PUT":
                self.library.put(parent, {**self.library.items[parent], "tags": [{"tag": "just added"}]})
            return self.library(request)

        printed = self.sync(serve=serve)

        self.assertEqual(self.library.items[parent]["tags"], [{"tag": "just added"}])
        self.assertIn("sync failed W0001: 412", printed)

    def test_a_pdf_is_attached_to_an_item_that_has_none(self):
        self.shortlist(work("W0001"))
        self.pdf("W0001")
        parent = self.item("W0001")

        printed = self.sync()

        self.assertEqual([c["md5"] for c in self.children(parent)], [digest("W0001")])
        self.assertIn("pdfs attached 1", printed)
        self.assertIn("pdfs attached 0", self.sync())

    def test_an_interrupted_upload_is_resumed_not_duplicated(self):
        self.shortlist(work("W0001", access_route="none found"))
        self.pdf("W0001")

        def serve(request):
            if request.url.startswith(Library.STORAGE):
                raise OSError("connection dropped")
            return self.library(request)

        with self.assertRaises(OSError):
            self.sync(serve=serve)
        self.sync()

        key, = (k for k, d in self.library.items.items() if "extra" in d)
        self.assertEqual([c["md5"] for c in self.children(key)], [digest("W0001")])

    def test_a_pdf_attachment_of_the_owner_s_gets_no_second_pdf(self):
        for theirs in ({"linkMode": "linked_file", "path": "/home/owner/paper.pdf"},
                       {"linkMode": "imported_file", "filename": "Lovelace - 2025.pdf", "md5": "abc"},
                       {"linkMode": "imported_url", "filename": "Lovelace - 2025.pdf"},
                       # still on its way up, under the name the script would use
                       {"linkMode": "imported_file", "filename": "W0001.pdf", "title": "Full Text PDF"}):
            with self.subTest(theirs):
                self.new_library()
                self.shortlist(work("W0001"))
                self.pdf("W0001")
                parent = self.item("W0001")
                self.attachment(parent, **theirs)
                before = copy.deepcopy(self.children(parent))

                printed = self.sync()

                self.assertEqual(self.children(parent), before)
                self.assertIn("pdfs attached 0", printed)
                # One with no file on the server may be a stopped upload, so the run says it is there.
                self.assertEqual("W0001: no PDF added, it has one this script did not make" in printed,
                                 "md5" not in theirs)

    def test_an_unfinished_upload_of_the_script_s_is_left_once_the_owner_adds_a_pdf(self):
        self.shortlist(work("W0001"))
        self.pdf("W0001")
        parent = self.item("W0001")
        self.attachment(parent, filename="W0001.pdf", note="Uploaded by lit_altero.py")
        self.attachment(parent, linkMode="linked_file", path="/home/owner/mine.pdf")
        before = copy.deepcopy(self.children(parent))

        self.sync()

        self.assertEqual(self.children(parent), before)

    def test_a_link_to_a_pdf_on_the_web_is_not_a_pdf(self):
        self.shortlist(work("W0001"))
        self.pdf("W0001")
        parent = self.item("W0001")
        key = self.attachment(parent, linkMode="linked_url", url="https://owner.example/paper.pdf")
        before = dict(self.library.items[key])

        self.sync()

        self.assertEqual(self.library.items[key], before)
        self.assertEqual([c["filename"] for c in self.children(parent) if c.get("md5")], ["W0001.pdf"])

    def test_an_item_of_an_unknown_lit_id_gets_no_pdf(self):
        self.shortlist(work("W0001"))
        self.pdf("W0009")
        parent = self.item("W0009")

        printed = self.sync()

        self.assertEqual(self.children(parent), [])
        self.assertIn("unknown lit-id W0009: item left as is", printed)

    def test_two_collections_of_the_name_stop_the_run_before_anything_is_written(self):
        self.library.add_collection("Test")
        self.shortlist(work("W0001", title="A better title"), work("W0002", access_route="none found"))
        self.item("W0001")
        before = copy.deepcopy((self.library.collections, self.library.items))

        for options in ((), ("--dry-run",)):
            with self.subTest(options=options), self.assertRaises(SystemExit) as stopped:
                self.sync(*options)
            self.assertEqual(str(stopped.exception.code),
                             '2 collections are named "Test" (C1, C2): rename all but one. Nothing written.')

        self.assertEqual((self.library.collections, self.library.items), before)

    def test_a_work_whose_item_is_not_created_is_named_with_the_pdf_left_out(self):
        self.shortlist(work("W0001", access_route="none found"), work("W0002", access_route="none found"))
        self.pdf("W0002")

        def serve(request):
            if request.method == "POST" and request.url.endswith("/items"):
                first = self.library.add_item(json.loads(request.body)[0])
                return Response({"successful": {"0": {"key": first}},
                                 "failed": {"1": {"code": 400, "message": "Bad date"}}})
            return self.library(request)

        printed = self.sync(serve=serve).splitlines()

        self.assertIn("not created W0002: 400 Bad date; W0002.pdf not attached", printed)
        self.assertIn("pdfs attached 0", printed)

    def test_a_failed_read_stops_the_run_before_anything_is_written(self):
        self.shortlist(work("W0001", title="A better title"), work("W0002", access_route="none found"))
        self.pdf("W0001")
        self.item("W0001")
        before = copy.deepcopy(self.library.items)

        def serve(request):
            return Response("down", 500) if request.url.endswith("/children") else self.library(request)

        with self.assertRaises(urllib.error.HTTPError):
            self.sync(serve=serve)

        self.assertEqual(self.library.items, before)


if __name__ == "__main__":
    unittest.main()
