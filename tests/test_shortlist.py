"""Stages that read or write the shortlist, each run whole on a throwaway search folder."""
import json, shutil, unittest

from fake_network import ENV, Library, Response, SearchDir, offline, run, run_doxo, throwaway_review, work, write

TITLES = {
    "W0001": "Analyst reports written by language models",
    "W0002": "Earnings calls and machine interpretation",
    "W0003": "Sentiment of chief executives in filings",
    "W0004": "Forecast dispersion after annual disclosures",
    "W0005": "Retrieval over historical regulatory filings",
    "W0006": "Information discovery by sell side research",
}


def shortlisted(wid, **extra):
    return work(wid, title=TITLES[wid], **extra)


def pdf(wid):
    return f"%PDF\n{TITLES[wid]} Ada Lovelace"


class WhichWorksNeedACopy(SearchDir):
    """W0001 and W0002 need a copy. W0003 and W0004 are excluded, W0004 with its PDF
    held. W0005 has an open route. W0006 has no route but its PDF is held."""

    def setUp(self):
        super().setUp()
        write(self.dir / "included.jsonl", [
            shortlisted("W0001", access_route="none found"),
            shortlisted("W0002", status="unres", access_route="Unpaywall (publisher)"),
            shortlisted("W0003", status="exc", code="E2", access_route="none found"),
            shortlisted("W0004", status="exc", code="E2", access_route="arXiv"),
            shortlisted("W0005", access_route="arXiv"),
            shortlisted("W0006", access_route="none found"),
        ])
        self.fulltext = self.dir / "fulltext"
        (self.fulltext / "inbox").mkdir(parents=True)
        for wid in ("W0004", "W0006"):
            (self.fulltext / f"{wid}.pdf").write_text(pdf(wid))

    def test_versions_hunts_only_works_that_need_a_copy(self):
        # The class stays a SearchDir for the stages still run by path, so the hunt runs on a copy of
        # this folder inside a throwaway Review: the same shortlist and the same two held PDFs.
        review = throwaway_review(self, self.dir.name)
        search = review.search(self.dir.name)
        shutil.copytree(str(self.dir), str(search), dirs_exist_ok=True)

        def serve(request):
            return Response({"organic_results": []} if "serpapi" in request.url else {})

        run_doxo(["versions", self.dir.name], review.root, serve)

        rows = (search / "versions.tsv").read_text().splitlines()[1:]
        self.assertEqual([r.split("\t")[0] for r in rows], ["W0001", "W0002"])

    def test_inbox_files_only_works_that_need_a_copy(self):
        """The stage takes a Search name, so it runs on a Review holding setUp's rows and copies."""
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", [
            shortlisted("W0001", access_route="none found"),
            shortlisted("W0002", status="unres", access_route="Unpaywall (publisher)"),
            shortlisted("W0003", status="exc", code="E2", access_route="none found"),
            shortlisted("W0004", status="exc", code="E2", access_route="arXiv"),
            shortlisted("W0005", access_route="arXiv"),
            shortlisted("W0006", access_route="none found"),
        ])
        fulltext = search / "fulltext"
        inbox = fulltext / "inbox"
        inbox.mkdir(parents=True)
        for wid in ("W0004", "W0006"):
            (fulltext / f"{wid}.pdf").write_text(pdf(wid))
        for wid in ("W0001", "W0002", "W0003"):
            (inbox / f"download-{wid}.pdf").write_text(pdf(wid))

        printed = run_doxo(["inbox", "search-2026-12-10"], review.root, serve=offline).printed

        self.assertEqual(sorted(p.name for p in fulltext.glob("*.pdf")),
                         ["W0001.pdf", "W0002.pdf", "W0004.pdf", "W0006.pdf"])
        self.assertEqual([p.name for p in inbox.iterdir()], ["download-W0003.pdf"])
        self.assertIn("still missing: none", printed)

    def test_library_gets_no_excluded_work(self):
        library = Library()

        run("lit_altero.py", [str(self.dir), "Test"], library)

        added = {d["extra"].split()[1]: d["tags"][1]["tag"] for d in library.items.values() if "extra" in d}
        self.assertEqual(added, {"W0001": "needs-fulltext", "W0002": "needs-abstract", "W0006": "needs-fulltext"})

    def test_library_leaves_the_item_of_an_excluded_work_alone(self):
        item = {"itemType": "journalArticle", "title": "My own title", "collections": ["C1"],
                "extra": "lit-id: W0004\nlit-status: inc I1"}
        library = Library(dict(item))
        library.add_collection("Test")

        printed = run("lit_altero.py", [str(self.dir), "Test"], library)

        self.assertEqual(library.items["K1"], item)
        self.assertEqual([d for d in library.items.values() if d.get("parentItem") == "K1"], [])
        self.assertIn("excluded work W0004: item left as is", printed)

    def test_access_lookup_skips_excluded_works(self):
        rows = [shortlisted("W0003", status="exc", access_route="none found"), shortlisted("W0004", status="exc")]
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", rows)

        run_doxo(["access", "search-2026-12-10"], review.root, serve=offline)

        self.assertEqual([json.loads(l) for l in (search / "included.jsonl").read_text().splitlines()], rows)


class Inbox(unittest.TestCase):
    """`doxo inbox` on a throwaway Review: a file it cannot read is reported, the rest still filed."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_files_it_cannot_read_are_reported_and_the_rest_still_filed(self):
        write(self.dir / "included.jsonl", [shortlisted("W0001", access_route="none found")])
        inbox = self.dir / "fulltext" / "inbox"
        inbox.mkdir(parents=True)
        (inbox / "a-login-page.pdf").write_text("<html>Please sign in</html>")
        (inbox / "b-folder").mkdir()
        (inbox / "c-paper.pdf").write_text(pdf("W0001"))

        printed = run_doxo(["inbox", self.SEARCH], self.review.root, serve=offline).printed

        self.assertTrue((self.dir / "fulltext" / "W0001.pdf").exists())
        self.assertEqual(sorted(p.name for p in inbox.iterdir()), ["a-login-page.pdf", "b-folder"])
        self.assertIn("a-login-page.pdf\tunreadable (ValueError), left in inbox", printed)
        self.assertIn("b-folder\tunreadable (IsADirectoryError), left in inbox", printed)


class FirstShortlist(unittest.TestCase):
    """`doxo add` on a Review: a new Search with merged works, one snowball round and their screens."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        paper = {"title": "A paper", "year": 2025, "doi": None, "arxiv": "2501.00001", "authors": ["Ada Lovelace"]}
        write(self.dir / "works.jsonl", [{"id": f"W000{n}", **paper} for n in (1, 2, 3)])
        write(self.dir / "snowball-1.jsonl", [{"id": "S1-0001", **paper}])
        (self.dir / "screening_decisions.txt").write_text("# id decision code\n0001 inc I3\n0002 exc E2\n0003 inc I1\n")
        (self.dir / "screening-snowball-1.txt").write_text("S1-0001 inc I2\n")

    def add(self):
        return run_doxo(["add", self.SEARCH], self.review.root, offline)

    def added(self):
        self.add()
        return [json.loads(l) for l in (self.dir / "included.jsonl").read_text().splitlines()]

    def addition_stops(self, *named):
        """The stage exits, leaves included.jsonl as it was and names what failed, without keys."""
        path = self.dir / "included.jsonl"
        before = path.read_text() if path.exists() else None

        printed, code = self.add()

        self.assertEqual(code, 1, printed)
        self.assertEqual(path.read_text() if path.exists() else None, before)
        for expected in (*named, path.name, "not written"):
            self.assertIn(expected, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

    def test_adding_works_creates_it_from_the_screens(self):
        rows = self.added()

        self.assertEqual([(r["id"], r["status"], r["code"]) for r in rows],
                         [("W0001", "inc", "I3"), ("W0003", "inc", "I1"), ("S1-0001", "inc", "I2")])
        self.assertEqual(list(rows[0]), ["id", "status", "code", "title", "year", "doi", "arxiv", "openalex", "venue",
                                         "authors", "abstract", "retracted", "access_route", "oa_url"])

    def test_the_latest_decision_on_a_work_wins(self):
        (self.dir / "screening-extra.txt").write_text("W0003 exc E7 on a closer look\n")

        self.assertEqual([r["id"] for r in self.added()], ["W0001", "S1-0001"])

    def test_a_later_decision_without_a_code_still_wins(self):
        (self.dir / "screening-extra.txt").write_text("W0003 exc\n")

        self.assertEqual([r["id"] for r in self.added()], ["W0001", "S1-0001"])

    def test_an_include_without_a_code_stops_the_run(self):
        (self.dir / "screening-extra.txt").write_text("W0003 inc\n")

        self.addition_stops("W0003", "code")

    def test_recording_exc_alone_leaves_an_existing_row_as_it_was(self):
        before = self.added()
        (self.dir / "screening-extra.txt").write_text("W0003 exc E7\n")

        printed, code = self.add()  # nothing to add

        self.assertEqual(code, 1, printed)
        self.assertIn("nothing to add", printed)
        self.assertEqual([json.loads(l) for l in (self.dir / "included.jsonl").read_text().splitlines()], before)

    def test_an_unresolved_work_gets_a_row_to_be_chased(self):
        (self.dir / "screening-extra.txt").write_text("W0002 unres - no abstract\n")

        rows = {r["id"]: r for r in self.added()}

        self.assertEqual((rows["W0002"]["status"], rows["W0002"]["code"]), ("unres", "-"))
        self.assertEqual(list(rows["W0002"]), ["id", "status", "code", "title", "year", "doi", "arxiv", "openalex",
                                               "venue", "authors", "abstract", "retracted", "note", "access_route",
                                               "oa_url"])

    def test_a_work_marked_unc_is_unresolved_and_its_note_is_not_a_code(self):
        (self.dir / "screening-rescreen.txt").write_text("0002 unc no abstract found\n")

        rows = {r["id"]: r for r in self.added()}

        self.assertEqual((rows["W0002"]["status"], rows["W0002"]["code"]), ("unres", "-"))


if __name__ == "__main__":
    unittest.main()
