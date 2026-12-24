"""`doxo sync` run whole against the in-memory library, dry and for real.

The collection is the one the **Review** config names, so every **Review** here is built with
`collection="Test"`, and no test types a name on the command line.
"""
import copy, hashlib, importlib, json, os, sys, unittest, urllib.error
from unittest import mock

from fake_network import (ENV, Library, Response, credentials_home, faked, offline, run_doxo, throwaway_review,
                          work, write)

SEARCH = "search-under-test"
COLLECTION = "Test"


def pdf(wid):
    return f"%PDF\nTitle of {wid}"


def digest(wid):
    return hashlib.md5(pdf(wid).encode()).hexdigest()


class Sync(unittest.TestCase):
    """A throwaway Review with one Search, and a library whose collection "Test" is self.coll."""

    def setUp(self):
        """The stage takes no name: the Searches and the collection come from the Review's config."""
        self.review = throwaway_review(self, SEARCH, collection=COLLECTION)
        self.dir = self.review.search(SEARCH)
        (self.dir / "fulltext").mkdir()
        self.new_library()

    def new_library(self, *others):
        """A fresh library holding the collections others, then "Test"."""
        self.library = Library()
        for name in others:
            self.library.add_collection(name)
        self.coll = self.library.add_collection(COLLECTION)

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
        return run_doxo(["sync", *options], self.review.root, serve or self.library).printed

    def sync_stops(self, options, message):
        """The stage exits with that whole message, leaves the library as it was, and prints no key."""
        before = copy.deepcopy((self.library.collections, self.library.items))

        printed, code = run_doxo(["sync", *options], self.review.root, self.library)

        self.assertEqual((code, printed), (1, message + "\n"))
        self.assertEqual((self.library.collections, self.library.items), before)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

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

        self.assertEqual(list(self.library.collections.values()).count(COLLECTION), 1)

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
        # An upload of the stage's own that stopped halfway. The note is deliberately the marker an
        # attachment got before it was renamed, so the library the stage tests against is a real one.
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
            '  extra: "lit-id: W0002" -> "lit-id: W0002\\nlit-status: inc I1\\nlit-wrote: itemType:aeffb33..."',
            '  url: "" -> "https://doi.org/10.1/w0002"',
            "would change W0003:",
            '  DOI: "" -> "10.1/w0003"',
            '  creators: "" -> "Ada Lovelace"',
            '  date: "" -> "2025"',
            '  extra: "lit-id: W0003" -> "lit-id: W0003\\nlit-status: inc I1\\nlit-wrote: itemType:aeffb33..."',
            '  url: "" -> "https://doi.org/10.1/w0003"',
            "would change W0004:",
            '  DOI: "" -> "10.1/w0004"',
            '  creators: "" -> "Ada Lovelace"',
            '  date: "" -> "2025"',
            '  extra: "lit-id: W0004" -> "lit-id: W0004\\nlit-status: inc I1\\nlit-wrote: itemType:aeffb33..."',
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

        printed = self.sync("--dry-run", "--overwrite").splitlines()

        self.assertIn('  abstractNote: "A long abstract. A long abstract. A long abstract. A long ab..." -> ""',
                      printed)
        self.assertIn('  title: "...xxxxxxxxxxxxxxxxxxx old" -> "...xxxxxxxxxxxxxxxxxxx new"', printed)

    def test_it_does_not_create_the_collection(self):
        self.library = Library()

        printed = self.sync("--dry-run")

        self.assertEqual((self.library.collections, self.library.items), ({}, {}))
        self.assertIn(f'would create collection "{COLLECTION}"', printed)
        self.assertIn("would create W0001", printed)

    def test_a_mistyped_option_stops_the_run_before_anything_is_written(self):
        before = copy.deepcopy(self.library.items)

        printed, code = run_doxo(["sync", "--dryrun"], self.review.root, self.library)

        self.assertEqual(code, 2, printed)
        self.assertIn("unrecognized arguments: --dryrun", printed)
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
            "DOI": "10.1/w0001", "url": "https://doi.org/10.1/w0001", "extra": item["extra"],
            "collections": [self.coll], "tags": [{"tag": "lit-search-2026-12-10"}, {"tag": "needs-fulltext"}]})
        self.assertRegex(item["extra"], r"^lit-id: W0001\nlit-status: inc I1\nlit-wrote: itemType:\w{8} ")
        attachment, = self.children(key)
        self.assertEqual((attachment["filename"], attachment["md5"]),
                         ("W0001.pdf", digest("W0001")))
        self.assertEqual(list(self.library.files.values()), [pdf("W0001").encode()])

    def test_an_update_keeps_the_owner_s_tags_notes_collections_and_fields(self):
        self.shortlist(work("W0001", title="A better title"))
        parent = self.item("W0001", title="", tags=[{"tag": "read me"}], collections=[self.coll, "MINE"], rights="Mine",
                           extra="lit-id: W0001\nlit-status: unres\nMy own line")
        note = {"itemType": "note", "parentItem": parent, "note": "My thoughts", "tags": [{"tag": "idea"}]}
        key = self.library.add_item(dict(note))

        printed = self.sync()

        item = self.library.items[parent]
        self.assertEqual(
            (item["title"], item["tags"], item["collections"], item["rights"]),
            ("A better title", [{"tag": "read me"}], [self.coll, "MINE"], "Mine"))
        self.assertEqual(item["extra"].splitlines()[:2], ["lit-id: W0001", "lit-status: inc I1"])
        self.assertEqual(item["extra"].splitlines()[-1], "My own line")
        self.assertEqual(self.library.items[key], note)
        self.assertIn("items synced 1", printed)

    def test_an_update_manages_authors_and_keeps_the_owner_s_editors_and_translators(self):
        self.shortlist(work("W0001", authors=["Ada Lovelace", "Alan Turing"]))
        editor = {"creatorType": "editor", "firstName": "Grace", "lastName": "Hopper"}
        translator = {"creatorType": "translator", "name": "Emmy Noether"}
        parent = self.item("W0001", creators=[editor, {"creatorType": "author", "name": "A. L."}, translator])

        self.sync("--overwrite")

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
                       # still on its way up, under the name the stage would use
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
        self.library.add_collection(COLLECTION)
        self.shortlist(work("W0001", title="A better title"), work("W0002", access_route="none found"))
        self.item("W0001")
        stop = f'2 collections are named "{COLLECTION}" (C1, C2): rename all but one. Nothing written.'

        for options in ([], ["--dry-run"]):
            with self.subTest(options=options):
                self.sync_stops(options, stop)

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

        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.sync(serve=serve)
        # assertRaises holds the error until the test case is collected; its open response body closes with it.
        caught.exception.close()

        self.assertEqual(self.library.items, before)


class HandEdits(Sync):
    """A field a person corrected in the library is kept, and reported, unless they ask for it back.

    The record of what sync wrote is the `lit-wrote:` line of Extra: one short digest per managed field.
    A field follows the shortlist while the library still holds what sync wrote, or holds nothing and was
    never recorded. Otherwise someone changed it, and sync keeps their value.
    """

    def synced_once(self, **row):
        """The library holds W0001 as a first sync made it."""
        self.shortlist(work("W0001", access_route="none found", title="First title", **row))
        self.sync()
        (key, _), = ((k, d) for k, d in self.library.items.items() if "extra" in d)
        return key

    def edit(self, key, **fields):
        self.library.items[key].update(fields)

    def test_a_field_the_researcher_corrected_is_kept_and_reported(self):
        key = self.synced_once()
        self.edit(key, title="Tidied title")
        self.shortlist(work("W0001", access_route="none found", title="Newer title"))

        printed = self.sync()

        self.assertEqual(self.library.items[key]["title"], "Tidied title")
        self.assertIn('kept W0001 title: "Tidied title" -> "Newer title" (library value kept)', printed)

    def test_a_hand_corrected_author_list_is_kept(self):
        key = self.synced_once()
        mine = [{"creatorType": "author", "name": "Ada K. Lovelace"}]
        self.edit(key, creators=mine)
        self.shortlist(work("W0001", access_route="none found", authors=["A. Lovelace"]))

        self.sync()

        self.assertEqual(self.library.items[key]["creators"], mine)

    def test_a_field_nobody_touched_follows_the_shortlist(self):
        key = self.synced_once()
        self.shortlist(work("W0001", access_route="none found", title="Newer title"))

        printed = self.sync()

        self.assertEqual(self.library.items[key]["title"], "Newer title")
        self.assertNotIn("kept", printed)

    def test_the_other_fields_and_lit_status_still_follow_while_one_is_kept(self):
        key = self.synced_once()
        self.edit(key, title="Tidied title")
        self.shortlist(work("W0001", access_route="none found", title="Newer title", year=2024, status="unres", code=""))

        self.sync()

        item = self.library.items[key]
        self.assertEqual((item["title"], item["date"], item["extra"].splitlines()[1]),
                         ("Tidied title", "2024", "lit-status: unres"))

    def test_a_kept_field_is_reported_on_every_run_until_it_is_settled(self):
        key = self.synced_once()
        self.edit(key, title="Tidied title")
        self.shortlist(work("W0001", access_route="none found", title="Newer title"))
        self.sync()

        printed = self.sync()

        self.assertIn("kept W0001 title", printed)
        self.assertIn("items synced 0", printed)

    def test_a_library_value_that_agrees_with_the_shortlist_is_settled(self):
        key = self.synced_once()
        self.edit(key, title="Tidied title")
        self.shortlist(work("W0001", access_route="none found", title="Tidied title"))
        self.sync()
        self.shortlist(work("W0001", access_route="none found", title="Newest title"))

        self.sync()

        self.assertEqual(self.library.items[key]["title"], "Newest title")

    def test_an_item_sync_never_wrote_keeps_a_different_value_and_fills_an_empty_one(self):
        self.shortlist(work("W0001", title="Theirs", year=2024))
        key = self.item("W0001", title="Mine")

        printed = self.sync()

        item = self.library.items[key]
        self.assertEqual((item["title"], item["date"]), ("Mine", "2024"))
        self.assertIn('kept W0001 title: "Mine" -> "Theirs" (library value kept)', printed)

    def test_an_item_type_the_researcher_changed_is_kept_with_its_own_venue_field(self):
        key = self.synced_once(venue="A journal")
        self.edit(key, itemType="conferencePaper", proceedingsTitle="A journal")
        self.library.items[key].pop("publicationTitle", None)
        self.shortlist(work("W0001", access_route="none found", title="First title", venue="Other journal"))

        printed = self.sync()

        item = self.library.items[key]
        self.assertEqual((item["itemType"], item["proceedingsTitle"]), ("conferencePaper", "Other journal"))
        self.assertIn("kept W0001 itemType", printed)

    def test_a_kept_item_type_sync_never_writes_keeps_its_own_creators(self):
        """Zotero refuses an `author` on a presentation, so adding the row's authors would lose the whole update."""
        self.shortlist(work("W0001", authors=["A. Lovelace"], status="unres", code=""))
        presenters = [{"creatorType": "presenter", "name": "A. Lovelace"}]
        key = self.item("W0001", itemType="presentation", creators=presenters)

        printed = self.sync()

        item = self.library.items[key]
        self.assertEqual((item["itemType"], item["creators"]), ("presentation", presenters))
        self.assertEqual(item["extra"].splitlines()[1], "lit-status: unres")
        self.assertIn("kept W0001 itemType", printed)

    def test_a_kept_item_type_sync_never_writes_gets_none_of_the_row_s_fields(self):
        """A patent has no `date` field: writing the row's year there would lose the whole update."""
        self.shortlist(work("W0001", title="Theirs", year=2024, doi="10.1/x", status="unres", code=""))
        key = self.item("W0001", itemType="patent", title="", issueDate="2023")

        printed = self.sync()

        item = self.library.items[key]
        self.assertEqual({k: item.get(k) for k in ("itemType", "title", "date", "DOI", "url", "issueDate")},
                         {"itemType": "patent", "title": "", "date": None, "DOI": None, "url": None, "issueDate": "2023"})
        self.assertEqual(item["extra"].splitlines()[1], "lit-status: unres")
        self.assertIn("kept W0001 itemType", printed)

    def test_a_dry_run_lists_what_it_would_keep_and_writes_nothing(self):
        key = self.synced_once()
        self.edit(key, title="Tidied title")
        self.shortlist(work("W0001", access_route="none found", title="Newer title"))
        before = copy.deepcopy(self.library.items)

        printed = self.sync("--dry-run")

        self.assertIn('would keep W0001 title: "Tidied title" -> "Newer title" (library value kept)', printed)
        self.assertEqual(self.library.items, before)

    def test_overwrite_takes_the_shortlist_s_value_back(self):
        key = self.synced_once()
        self.edit(key, title="Tidied title")
        self.shortlist(work("W0001", access_route="none found", title="Newer title"))

        printed = self.sync("--overwrite")

        self.assertEqual(self.library.items[key]["title"], "Newer title")
        self.assertNotIn("kept", printed)

    def test_the_researcher_s_own_extra_lines_survive_the_record(self):
        key = self.synced_once()
        self.edit(key, extra=self.library.items[key]["extra"] + "\nMy own line")
        self.shortlist(work("W0001", access_route="none found", title="Newer title"))

        self.sync()

        self.assertTrue(self.library.items[key]["extra"].endswith("\nMy own line"))
        self.assertEqual(self.library.items[key]["title"], "Newer title")

    def test_help_says_a_corrected_field_is_kept_and_overwrite_takes_it_back(self):
        words = " ".join(run_doxo(["sync", "--help"], serve=offline).printed.split())

        self.assertIn("--overwrite", words)
        self.assertIn("keeps a value the library holds that sync did not write", words)


class Redirected(Sync):
    """A redirect the library answers is followed by urllib, headers and all.

    `doxo.source_fetch.Redirects` keeps `Zotero-API-Key` off a hop that changes host or scheme, but the sync
    stage talks to the library with its own requests, so it has to ask for that handler itself. urllib drops
    `Authorization` on its own and never a project's own header name.
    """

    def redirected_sync(self, target):
        """Headers on the request the library redirected, and headers on the hop that followed it."""
        self.shortlist(work("W0001", access_route="none found"))
        sent = []

        def serve(request):
            sent.append((request.url, request.headers))
            if len(sent) == 1:
                return Response(status=302, headers={"Location": target})
            if request.url == target:
                return Response([{"key": self.coll, "data": {"name": COLLECTION}}])  # as the library would
            return self.library(request)

        self.sync("--dry-run", serve=serve)
        hop = [headers for url, headers in sent if url == target]
        self.assertEqual(len(hop), 1, f"the redirect was not followed to {target}: {sent}")
        return sent[0][1], hop[0]

    def test_key_is_not_forwarded_when_the_library_redirects_off_it(self):
        for target in ("https://storage.example/collections", "http://library.example/collections"):
            with self.subTest(target):
                first, second = self.redirected_sync(target)

                self.assertIn(ENV["zotero_api_key"], str(first))
                self.assertNotIn(ENV["zotero_api_key"], str(second))

    def test_key_is_kept_when_the_library_redirects_within_itself(self):
        first, second = self.redirected_sync("https://library.example/collections/moved")

        self.assertIn(ENV["zotero_api_key"], str(second))


class ConfiguredPlaces(unittest.TestCase):
    """The paths doxo.toml names, as the sync meets them: one line, exit 1, the library untouched.

    The sync reads the Searches and writes the library. It never opens the bibliography, so it is not the
    stage that refuses over a bibliography path: `doxo check` says that one, and a sync of a Review whose
    data is sound is not held up by a file it would not touch.
    """

    def test_a_searches_folder_that_is_not_there_stops_before_any_request(self):
        review = throwaway_review(self, collection=COLLECTION)
        review.searches.rmdir()
        library = Library()
        library.add_collection(COLLECTION)

        printed, code = run_doxo(["sync", "--dry-run"], review.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertEqual(printed.splitlines(), [f"{review.config} points searches at {review.searches}, "
                                                "which is not a folder: make it, or fix the field"])
        self.assertEqual((library.collections, library.items), ({"C1": COLLECTION}, {}))

    def test_a_bibliography_that_could_never_be_written_is_left_to_the_stage_that_writes_it(self):
        review = throwaway_review(self, SEARCH, collection=COLLECTION, bibliography="nope/library.bib")
        write(review.search(SEARCH) / "included.jsonl", [work("W0001", access_route="none found")])
        review.bibliography.parent.rmdir()
        library = Library()

        printed, code = run_doxo(["sync", "--dry-run"], review.root, library)

        self.assertEqual(code, 0, printed)
        self.assertIn(f'would create collection "{COLLECTION}"', printed)
        self.assertIn("would create W0001", printed)


class Command(unittest.TestCase):
    """What `doxo sync` offers a researcher, and which collection it syncs."""

    def shortlist(self, review, *works):
        write(review.search(SEARCH) / "included.jsonl", list(works))

    def test_help_names_dry_run_and_the_variables_and_takes_no_name(self):
        printed, code = run_doxo(["sync", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo sync [-h] [--overwrite] [--dry-run]", printed)  # no <search>, no collection name
        self.assertNotIn("<search>", printed)
        for store in ("/srv", "homelab", "sops.yaml", "exec-env"):
            self.assertNotIn(store, printed.lower())  # no secret store and no path, only the variables
        # argparse wraps the description at its own width, so the sentences are read back unwrapped.
        words = " ".join(printed.split())
        self.assertIn("the collection comes from doxo.toml", words)
        self.assertIn("--dry-run lists what would be created, changed and attached", words)
        for variable in ("zotero_api_url", "zotero_api_key", "zotero_user_id"):
            self.assertIn(variable, words)
        self.assertIn("never prints a key", words)

    def test_a_collection_name_on_the_command_line_is_refused(self):
        review = throwaway_review(self, SEARCH)
        self.shortlist(review, work("W0001", access_route="none found"))
        library = Library()

        printed, code = run_doxo(["sync", "--dry-run", "Another Collection"], review.root, library)

        self.assertEqual(code, 2, printed)
        self.assertIn("unrecognized arguments: Another Collection", printed)
        self.assertEqual((library.collections, library.items), ({}, {}))

    def test_a_dry_run_syncs_the_collection_the_config_names_and_writes_nothing(self):
        """Another name in the config, a collection of the old name in the library: only the config's counts."""
        review = throwaway_review(self, SEARCH, collection="Digital Financial Analyst")
        self.shortlist(review, work("W0001", access_route="none found"))
        library = Library()
        kept = library.add_collection(COLLECTION)
        library.add_item({"itemType": "journalArticle", "title": "Not this one", "extra": "lit-id: W0001",
                          "collections": [kept], "tags": []})
        before = copy.deepcopy((library.collections, library.items))

        printed, code = run_doxo(["sync", "--dry-run"], review.root, library)

        self.assertEqual(code, 0, printed)
        self.assertIn(f'would create collection "{review.collection}"', printed)
        self.assertNotIn("reusing collection", printed)
        self.assertEqual((library.collections, library.items), before)  # nothing written, nothing changed

    def test_the_command_lists_the_stage_after_bibliography_and_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("sync the library collection the Review config names", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("sync", listed)
        self.assertLess(listed.index("bibliography"), listed.index("sync"))
        self.assertLess(listed.index("sync"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_review_with_no_search_stops_before_it_asks_the_library_anything(self):
        review = throwaway_review(self)
        library = Library()
        library.add_collection(review.collection)

        printed, code = run_doxo(["sync", "--dry-run"], review.root, offline)  # offline: no request is answered

        self.assertEqual(code, 1, printed)
        self.assertIn("nothing to sync", printed)
        self.assertIn(str(review.searches), printed)
        self.assertIn(review.collection, printed)
        self.assertEqual((library.collections, library.items), ({"C1": review.collection}, {}))

    def test_a_review_missing_the_collection_field_names_the_field(self):
        review = throwaway_review(self, SEARCH, collection=None)
        self.shortlist(review, work("W0001", access_route="none found"))

        printed, code = run_doxo(["sync", "--dry-run"], review.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("lacks collection", printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)


class LibraryAddress(Sync):
    """Where the stage asks the library, and the old names it refuses to ask it under.

    `zotero_api_url` is the one library credential `doxo sync` does not stop for: the default is Zotero at
    `https://api.zotero.org`, and Altero -- or any other Zotero-compatible server -- is reached by setting it
    (bautheac/doxo#164). A credential left under its old spelling stops the run instead of being read as the
    new one, so a half-finished upgrade says what to rename rather than sending a request with no key in it.
    """

    # Distinct from every ENV value, so the test can say the refusal named the variable and not its content.
    OLD = "SECRET-the-old-altero-key"

    def setUp(self):
        super().setUp()
        self.shortlist(work("W0001", access_route="none found"))

    def asked(self, *options, serve=None):
        """(the URL of every request the run made, what it printed, its exit code)."""
        seen = []

        def record(request):
            seen.append(request.url)
            return (serve or self.library)(request)

        printed, code = run_doxo(["sync", *options], self.review.root, record)
        return seen, printed, code

    @staticmethod
    def hosts(urls):
        """The host of each request, which is the whole of what these tests are about."""
        return [url.split("/")[2] for url in urls]

    def test_a_run_that_sets_no_url_asks_the_default_zotero_api(self):
        """No `zotero_api_url` anywhere: not in the fake overlay, not in the shell that runs the suite."""
        with mock.patch.dict(ENV), mock.patch.dict(os.environ):
            ENV.pop("zotero_api_url", None)
            os.environ.pop("zotero_api_url", None)
            urls, printed, code = self.asked("--dry-run")

        self.assertEqual(code, 0, printed)
        self.assertTrue(urls, "the run asked the library nothing, so no default was ever shown")
        self.assertEqual(set(self.hosts(urls)), {"api.zotero.org"})

    def test_a_blank_url_is_no_address_and_the_default_stands(self):
        """A name set empty in the environment is still a name set, but it is not a server to ask."""
        with mock.patch.dict(ENV, {"zotero_api_url": ""}):
            urls, printed, code = self.asked("--dry-run")

        self.assertEqual(code, 0, printed)
        self.assertEqual(set(self.hosts(urls)), {"api.zotero.org"})

    def test_the_url_variable_is_the_way_to_ask_another_server(self):
        urls, printed, code = self.asked("--dry-run")

        self.assertEqual(code, 0, printed)
        self.assertEqual(set(self.hosts(urls)), {"library.example"})

    def test_a_trailing_slash_on_the_url_does_not_double_the_path(self):
        with mock.patch.dict(ENV, {"zotero_api_url": "https://library.example/"}):
            urls, printed, code = self.asked("--dry-run")

        self.assertEqual(code, 0, printed)
        self.assertTrue(urls, "the run asked the library nothing, so the address was never shown")
        for url in urls:
            self.assertFalse("//users" in url, f"{url} asks an empty user, so the slash was left in")
            self.assertTrue(url.startswith("https://library.example/users/"), url)

    def test_an_old_library_variable_stops_the_run_before_it_asks_anything(self):
        before = copy.deepcopy((self.library.collections, self.library.items))

        with mock.patch.dict(os.environ, {"altero_api_key": self.OLD}):
            urls, printed, code = self.asked("--dry-run", serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertEqual(urls, [], "the run asked the library before refusing the old name")
        self.assertEqual(printed.splitlines(), [
            "doxo no longer reads altero_api_key: it is zotero_api_key now. Rename it in your environment "
            "or your credentials file, so nothing was written"])
        self.assertEqual((self.library.collections, self.library.items), before)
        self.assertNotIn(self.OLD, printed, "the refusal said what the old variable holds, not its name")

    def test_one_line_names_every_old_variable_and_its_new_name(self):
        with mock.patch.dict(os.environ, {"altero_api_url": self.OLD, "altero_user_id": self.OLD}):
            urls, printed, code = self.asked("--dry-run", serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertEqual(urls, [], "the run asked the library before refusing the old names")
        self.assertEqual(len(printed.splitlines()), 1, f"the refusal is {len(printed.splitlines())} lines")
        for old, new in (("altero_api_url", "zotero_api_url"), ("altero_user_id", "zotero_user_id")):
            self.assertIn(old, printed, f"{old} is refused without being named")
            self.assertIn(new, printed, f"{old} is refused without saying what replaces it")
        self.assertNotIn("altero_api_key", printed, "the refusal named a variable nothing was set under")
        self.assertNotIn(self.OLD, printed)

    def test_an_old_name_in_the_credentials_file_stops_the_run_too(self):
        """A key written under the old name by an earlier doxo is the same half-finished upgrade."""
        with credentials_home(f'altero_user_id = "{self.OLD}"'):
            urls, printed, code = self.asked("--dry-run", serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertEqual(urls, [], "the run asked the library before refusing the old name")
        self.assertIn("altero_user_id", printed)
        self.assertIn("zotero_user_id", printed)
        self.assertNotIn(self.OLD, printed)


    def test_the_old_name_is_not_one_the_credentials_file_takes(self):
        """The rename closed the way in as well as the way out: an old name is no name doxo reads, so `doxo
        keys set` refuses it and the refusal points at the name that works (bautheac/doxo#164)."""
        with credentials_home() as file:
            printed, code = run_doxo(["keys", "set", "altero_api_key"], serve=offline, stdin=self.OLD)

        self.assertEqual(code, 1, printed)
        self.assertEqual(file.read_text() if file.exists() else "", "", "the old name was written to the file")
        self.assertIn("altero_api_key", printed, "the refusal did not say which name it turned down")
        self.assertIn("zotero_api_key", printed, "the refusal did not name the credential that is read")
        self.assertNotIn(self.OLD, printed, "the refusal echoed what came in on standard input")


class WrittenBytes(Sync):
    """What a real run sends the library, byte for byte, for one Review and this library.

    There is no old script to cite: `doxo sync` changed on purpose in #49 (ADR 0005), so a hand-corrected
    field is kept and the `lit-wrote:` line records what the stage wrote. The source of these bytes is the
    code at this commit, read in `src/doxo/sync.py`, and nothing older. The other tests of the write
    path read the library back as dicts, which say nothing of the key order, the separators or the raw body
    of what was sent.

    Each write is pinned as the request that carried it: method, path, the version the PUT names, and the
    body as it left, in order. The shapes: a new item for each reason (a journal article that needs its full
    text, an arXiv preprint that is unresolved, a conference paper), each with its Extra and its `lit-wrote:`
    line; a PUT that fills the empty fields of an item, and one that fills what is empty while keeping a
    title a person corrected, which the transcript then says; a PDF attached to an existing item, an upload
    that stopped halfway and is resumed, and a PDF attached to a new item; an excluded work and an unknown
    lit-id, both left alone.
    """

    def pdf(self, wid):
        super().pdf(wid)
        os.utime(self.dir / "fulltext" / f"{wid}.pdf", (1_700_000_000, 1_700_000_000))  # the form carries mtime

    def written(self, library, *options):
        """The transcript of one run and the write requests the library saw, with each body as sent."""
        sent = []

        def serve(request):
            if request.method != "GET":
                headers = {k.lower(): v for k, v in request.headers.items()}
                path = request.url.split(f"/users/{ENV['zotero_user_id']}", 1)[-1]
                sent.append((request.method, path, headers.get("if-unmodified-since-version"),
                             request.body.decode()))
            return library(request)

        return run_doxo(["sync", *options], self.review.root, serve).printed, sent

    def test_what_a_run_sends_and_prints_is_what_the_code_wrote(self):
        self.shortlist(
            work("W0001", access_route="none found", venue="A journal", abstract="About W0001."),
            work("W0002", status="unres", code="U1", doi=None, arxiv="2501.00002", venue="arXiv"),
            work("W0003"), work("W0004", title="A better title"), work("W0005", status="exc", code="E1"),
            work("W0006", doi="10.1145/3000001", venue="Proceedings of the Workshop", access_route="none found"),
            work("W0007"))
        for wid in ("W0001", "W0003", "W0007"):
            self.pdf(wid)
        self.item("W0003")
        self.item("W0004", title="Title of W0004, as the owner corrected it")
        self.item("W0005")
        self.item("W0999")
        self.attachment(self.item("W0007"), filename="W0007.pdf", note="Uploaded by lit_altero.py")

        printed, sent = self.written(self.library)

        self.assertEqual(printed, ('reusing collection C1\n'
                     'excluded work W0005: item left as is\n'
                     'unknown lit-id W0999: item left as is\n'
                     'items synced 3\n'
                     'kept W0004 title: "Title of W0004, as the owner corrected it" -> "A better title" (library value kept)\n'
                     'posted 3 items\n'
                     'targets=5 already=5 new=3\n'
                     'pdfs attached 3\n'))
        self.assertEqual(sent, [
            ('PUT', '/items/K1', '1',
             '{"itemType": "journalArticle", "title": "Title of W0003", '
             '"extra": "lit-id: W0003\\nlit-status: inc I1\\nlit-wrote: itemType:aeffb331 title:f3fe4c67 creators:8f0e60cd date:ca013911 DOI:cd6d7bf0 url:ceb52e29 abstractNote:dd29ecf5 venue:dd29ecf5", '
             '"collections": ["C1"], "tags": [], "key": "K1", "version": 1, "date": "2025", '
             '"DOI": "10.1/w0003", "url": "https://doi.org/10.1/w0003", '
             '"creators": [{"creatorType": "author", "name": "Ada Lovelace"}]}'),
            ('PUT', '/items/K2', '2',
             '{"itemType": "journalArticle", "title": "Title of W0004, as the owner corrected it", '
             '"extra": "lit-id: W0004\\nlit-status: inc I1\\nlit-wrote: itemType:aeffb331 creators:8f0e60cd date:ca013911 DOI:f39eed85 url:1d033359 abstractNote:dd29ecf5 venue:dd29ecf5", '
             '"collections": ["C1"], "tags": [], "key": "K2", "version": 2, "date": "2025", '
             '"DOI": "10.1/w0004", "url": "https://doi.org/10.1/w0004", '
             '"creators": [{"creatorType": "author", "name": "Ada Lovelace"}]}'),
            ('PUT', '/items/K5', '5',
             '{"itemType": "journalArticle", "title": "Title of W0007", '
             '"extra": "lit-id: W0007\\nlit-status: inc I1\\nlit-wrote: itemType:aeffb331 title:a0a032e3 creators:8f0e60cd date:ca013911 DOI:896c94ba url:9cc69ebf abstractNote:dd29ecf5 venue:dd29ecf5", '
             '"collections": ["C1"], "tags": [], "key": "K5", "version": 5, "date": "2025", '
             '"DOI": "10.1/w0007", "url": "https://doi.org/10.1/w0007", '
             '"creators": [{"creatorType": "author", "name": "Ada Lovelace"}]}'),
            ('POST', '/items', None,
             '[{"itemType": "journalArticle", "title": "Title of W0001", '
             '"creators": [{"creatorType": "author", "name": "Ada Lovelace"}], "date": "2025", '
             '"DOI": "10.1/w0001", "url": "https://doi.org/10.1/w0001", '
             '"abstractNote": "About W0001.", '
             '"extra": "lit-id: W0001\\nlit-status: inc I1\\nlit-wrote: itemType:aeffb331 title:c581c23c creators:8f0e60cd date:ca013911 DOI:cd6c0bb1 url:fef3b6f2 abstractNote:61d1564d venue:17581f15", '
             '"publicationTitle": "A journal", "collections": ["C1"], '
             '"tags": [{"tag": "lit-search-2026-12-10"}, {"tag": "needs-fulltext"}]}, '
             '{"itemType": "preprint", "title": "Title of W0002", '
             '"creators": [{"creatorType": "author", "name": "Ada Lovelace"}], "date": "2025", '
             '"DOI": "", "url": "https://arxiv.org/abs/2501.00002", "abstractNote": "", '
             '"extra": "lit-id: W0002\\nlit-status: unres U1\\nlit-wrote: itemType:b65178b1 title:e295a9a9 creators:8f0e60cd date:ca013911 DOI:dd29ecf5 url:34ba1050 abstractNote:dd29ecf5 venue:dd29ecf5", '
             '"repository": "", "collections": ["C1"], "tags": [{"tag": "lit-search-2026-12-10"}, '
             '{"tag": "needs-abstract"}]}, {"itemType": "conferencePaper", "title": "Title of W0006", '
             '"creators": [{"creatorType": "author", "name": "Ada Lovelace"}], "date": "2025", '
             '"DOI": "10.1145/3000001", "url": "https://doi.org/10.1145/3000001", "abstractNote": "", '
             '"extra": "lit-id: W0006\\nlit-status: inc I1\\nlit-wrote: itemType:b85d78d2 title:300da0ba creators:8f0e60cd date:ca013911 DOI:c75e6667 url:7bfdd575 abstractNote:dd29ecf5 venue:d3d56ec9", '
             '"proceedingsTitle": "Proceedings of the Workshop", "collections": ["C1"], '
             '"tags": [{"tag": "lit-search-2026-12-10"}, {"tag": "needs-fulltext"}]}]'),
            ('POST', '/items', None,
             '[{"itemType": "attachment", "parentItem": "K1", "linkMode": "imported_file", '
             '"title": "Full Text PDF", "contentType": "application/pdf", "filename": "W0003.pdf", '
             '"note": "Uploaded by doxo sync", "tags": [], "relations": {}}]'),
            ('POST', '/items/K10/file', None,
             'md5=b612a2faa0cf36fc0af00ec5da431198&filename=W0003.pdf&filesize=19&mtime=1700000000000'),
            ('POST', 'https://files.example/upload/U1', None,
             '<%PDF\nTitle of W0003>'),
            ('POST', '/items/K10/file', None,
             'upload=U1'),
            ('POST', '/items/K6/file', None,
             'md5=8ff0e04ef3cb221cd73f02515e436784&filename=W0007.pdf&filesize=19&mtime=1700000000000'),
            ('POST', 'https://files.example/upload/U1', None,
             '<%PDF\nTitle of W0007>'),
            ('POST', '/items/K6/file', None,
             'upload=U1'),
            ('POST', '/items', None,
             '[{"itemType": "attachment", "parentItem": "K7", "linkMode": "imported_file", '
             '"title": "Full Text PDF", "contentType": "application/pdf", "filename": "W0001.pdf", '
             '"note": "Uploaded by doxo sync", "tags": [], "relations": {}}]'),
            ('POST', '/items/K11/file', None,
             'md5=66c3e70270f856103c8716545973e187&filename=W0001.pdf&filesize=19&mtime=1700000000000'),
            ('POST', 'https://files.example/upload/U1', None,
             '<%PDF\nTitle of W0001>'),
            ('POST', '/items/K11/file', None,
             'upload=U1')])

    def test_a_missing_collection_is_created_before_anything_is_put_in_it(self):
        self.shortlist(work("W0001", access_route="none found"))

        printed, sent = self.written(Library())

        self.assertEqual(printed, ('created collection C1\n'
                     'items synced 0\n'
                     'posted 1 items\n'
                     'targets=1 already=0 new=1\n'
                     'pdfs attached 0\n'))
        self.assertEqual(sent, [
            ('POST', '/collections', None,
             '[{"name": "Test"}]'),
            ('POST', '/items', None,
             '[{"itemType": "journalArticle", "title": "Title of W0001", '
             '"creators": [{"creatorType": "author", "name": "Ada Lovelace"}], "date": "2025", '
             '"DOI": "10.1/w0001", "url": "https://doi.org/10.1/w0001", "abstractNote": "", '
             '"extra": "lit-id: W0001\\nlit-status: inc I1\\nlit-wrote: itemType:aeffb331 title:c581c23c creators:8f0e60cd date:ca013911 DOI:cd6c0bb1 url:fef3b6f2 abstractNote:dd29ecf5 venue:dd29ecf5", '
             '"publicationTitle": "", "collections": ["C1"], '
             '"tags": [{"tag": "lit-search-2026-12-10"}, {"tag": "needs-fulltext"}]}]')])


class ImportSaysNothing(unittest.TestCase):
    """The stage takes its words in main(argv): importing the module neither reads nor asks."""

    def test_the_module_imports_without_arguments_without_the_review_or_any_key(self):
        """Nothing is stood in for but the offline world: the stage reads no key, opens no file and asks
        nothing until main() runs, so a bare import must survive no credentials and no Review."""
        with faked(offline), mock.patch.object(sys, "argv", ["doxo"]), \
                mock.patch.dict(os.environ, {}, clear=True):
            module = importlib.reload(importlib.import_module("doxo.sync"))

        self.assertTrue(callable(module.main))


if __name__ == "__main__":
    unittest.main()
