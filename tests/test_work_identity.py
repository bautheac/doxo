"""Every stage reads titles, DOIs, arXiv IDs and "published or preprint" the same way.

Each test runs a whole `doxo` stage on a throwaway Review, with the network faked.
"""
import json, unittest

from fake_network import Library, Response, SearchDir, offline, run_doxo, throwaway_review, work, write

# One title, as two sources might spell it.
ACCENTED = "Na\u00efve na\u00efvet\u00e9 in analysts' r\u00e9sum\u00e9 forecasts"
PLAIN = "Naive naivete in analysts' resume forecasts"


def rows(path):
    return [json.loads(l) for l in path.read_text().splitlines()]


def record(title, **extra):
    return {"source": "openalex", "query": "Q1", "title": title, "year": 2025, "doi": None, "arxiv": None,
            "abstract": "", "authors": ["Ada Lovelace"], **extra}


class Inbox(unittest.TestCase):
    """`doxo inbox` on a throwaway Review: what a PDF's first pages must say to be filed."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def filed(self, title, page):
        """Whether the inbox files a PDF whose first page reads as page, for a work of that title."""
        write(self.dir / "included.jsonl", [work("W0001", title=title, access_route="none found")])
        inbox = self.dir / "fulltext" / "inbox"
        inbox.mkdir(parents=True)
        (inbox / "download.pdf").write_text(f"%PDF\n{page}")
        run_doxo(["inbox", self.SEARCH], self.review.root, serve=offline)
        return (self.dir / "fulltext" / "W0001.pdf").exists()

    def test_a_title_extracted_with_ligatures_is_filed(self):
        self.assertTrue(self.filed("Efficient workflows for financial filings",
                                   "Eﬃcient workﬂows for ﬁnancial ﬁlings\nAda Lovelace"))

    def test_a_title_with_accents_is_filed_when_the_pdf_has_none(self):
        self.assertTrue(self.filed(ACCENTED, f"{PLAIN}\nAda Lovelace"))

    def test_letters_that_unicode_does_not_take_apart_are_folded_too(self):
        self.assertTrue(self.filed("Manœuvres in Sørensen, Łukasiewicz and Yıldız filings",
                                   "Manoeuvres in Sorensen, Lukasiewicz and Yildiz filings\nAda Lovelace"))


class Merge(unittest.TestCase):
    """`doxo dedupe` folds accents the same way in a title and in a merge key."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_records_whose_titles_differ_only_in_accents_are_one_work(self):
        write(self.dir / "records.jsonl", [record(ACCENTED), record(PLAIN, source="core")])

        run_doxo(["dedupe", self.SEARCH], self.review.root, serve=offline)

        self.assertEqual([w["n_records"] for w in rows(self.dir / "works.jsonl")], [2])

class KnownWorks(unittest.TestCase):
    """A work already held, spelt with accents, is not a new candidate when a source leaves them off."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "works.jsonl",
              [{"id": w, "title": t, "openalex": o, "doi": None, "arxiv": None} for w, t, o in (
                  ("W0001", "Seed", "WSEED"), ("W0002", ACCENTED, None),
                  ("W0035", "Seed two", None), ("W0047", "Seed three", None), ("W1141", "Seed four", None))])

    def test_snowball(self):
        def serve(request):
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": ["W10"]})
            if request.params["filter"].startswith("cites:"):
                return Response({"results": [], "meta": {}})
            return Response({"results": [{"id": "W10", "title": PLAIN}]})

        (self.dir / "seeds-1.txt").write_text("W0001\n")
        run_doxo(["snowball", self.SEARCH, "1", str(self.dir / "seeds-1.txt")], self.review.root, serve)

        self.assertEqual(rows(self.dir / "snowball-1.jsonl"), [])

    def test_expansion(self):
        def serve(request):
            if request.url.endswith("api.crossref.org/works"):
                return Response({"message": {"items": [{"title": [PLAIN], "DOI": "10.2139/ssrn.1"}]}})
            if request.url.endswith("/paper/batch"):
                return Response([])
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            return Response({}, 404)

        write(self.dir / "included.jsonl", [])
        run_doxo(["expand", self.SEARCH], self.review.root, serve)

        self.assertEqual(rows(self.dir / "expand.jsonl"), [])

class OpenCopies(SearchDir):
    """A source that leaves the accents off a title is still talking about the same work."""

    def setUp(self):
        super().setUp()
        write(self.dir / "included.jsonl", [work("W0001", title=ACCENTED, access_route="none found")])

    def test_version_hunting_takes_the_scholar_result(self):
        # The class keeps SearchDir for its setUp alone now that every stage here runs as `doxo`, so
        # this run builds the Review it names its Search in.
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", [work("W0001", title=ACCENTED, access_route="none found")])

        def serve(request):
            if "serpapi" in request.url:
                return Response({"organic_results": [
                    {"title": PLAIN, "resources": [{"link": "https://repo.example/paper.pdf"}]}]})
            if request.url.endswith("/paper.pdf"):
                return Response(f"%PDF\n{PLAIN}\nAda Lovelace")
            return Response({})

        run_doxo(["versions", "search-2026-12-10"], review.root, serve)

        self.assertTrue((search / "fulltext" / "W0001.pdf").exists())

    def test_access_lookup_takes_the_core_copy(self):
        def serve(request):
            if "unpaywall" in request.url:
                return Response({}, 404)
            return Response({"results": [{"title": PLAIN, "downloadUrl": "https://core.example/1.pdf"}]})

        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", [work("W0001", title=ACCENTED, access_route="none found")])

        run_doxo(["access", "search-2026-12-10"], review.root, serve)

        self.assertEqual(rows(search / "included.jsonl")[0]["access_route"], "CORE")

class PublishedOrPreprint(unittest.TestCase):
    """`doxo sync` on a Review: which item type a work's DOI, venue and status say it has."""

    SEARCH = "search-2026-12-10"
    DOIS = ("10.48550/arxiv.2501.00001", "10.2139/ssrn.1", "10.5281/zenodo.1", "10.17605/osf.io/a",
            "10.6084/m9.figshare.1", "10.21203/rs.3.rs-1/v1", "10.31219/osf.io/b", "10.31235/osf.io/c")

    def setUp(self):
        """The stage takes no name: the Searches and the collection come from the Review's config."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_the_library_types_every_listed_preprint_server_as_a_preprint(self):
        write(self.dir / "included.jsonl", [
            work(f"W{n:04d}", doi=doi, venue="Some server", access_route="none found")
            for n, doi in enumerate(self.DOIS, 1)])
        library = Library()

        run_doxo(["sync"], self.review.root, library)

        self.assertEqual({d["DOI"]: d["itemType"] for d in library.items.values()},
                         dict.fromkeys(self.DOIS, "preprint"))

    def test_a_doi_written_as_a_link_is_typed_as_the_bare_one(self):
        write(self.dir / "included.jsonl",
              [work("W0001", doi="https://doi.org/10.1145/1", venue="ICAIF", access_route="none found")])
        library = Library()

        run_doxo(["sync"], self.review.root, library)

        self.assertEqual([(d["itemType"], d["url"]) for d in library.items.values()],
                         [("conferencePaper", "https://doi.org/10.1145/1")])


class Identifiers(unittest.TestCase):
    """A DOI is the same DOI in either case, and arXiv writes its own as "10.48550/arXiv.<id>"."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """A Review, so a stage that takes a Search name has one to name it in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_records_whose_dois_differ_only_in_case_are_one_work(self):
        write(self.dir / "records.jsonl", [record("One title", doi="10.1/ABC"), record("Another", doi="10.1/abc")])

        run_doxo(["dedupe", self.SEARCH], self.review.root, serve=offline)

        self.assertEqual([w["n_records"] for w in rows(self.dir / "works.jsonl")], [2])

    def test_expansion_knows_a_work_by_its_doi_in_either_case(self):
        def serve(request):
            if request.url.endswith("api.crossref.org/works"):
                return Response({"message": {"items": [{"title": ["Retitled since"], "DOI": "10.2139/SSRN.1"}]}})
            if request.url.endswith("/paper/batch"):
                return Response([])
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            return Response({}, 404)

        write(self.dir / "works.jsonl", [
            {"id": w, "title": f"Seed {w}", "doi": d, "arxiv": None}
            for w, d in (("W0035", "10.2139/SSRN.1"), ("W0047", None), ("W1141", None))])
        write(self.dir / "included.jsonl", [])
        run_doxo(["expand", self.SEARCH], self.review.root, serve)

        self.assertEqual(rows(self.dir / "expand.jsonl"), [])

    def test_access_lookup_reads_the_arxiv_id_from_its_doi(self):
        write(self.dir / "included.jsonl", [work("W0001", doi="10.48550/arXiv.2501.00001")])

        run_doxo(["access", self.SEARCH], self.review.root, serve=offline)

        self.assertEqual(rows(self.dir / "included.jsonl")[0]["oa_url"], "https://arxiv.org/abs/2501.00001")

    def test_access_lookup_points_to_ssrn_for_a_doi_written_as_a_link(self):
        write(self.dir / "included.jsonl", [work("W0001", doi="https://doi.org/10.2139/SSRN.1")])

        run_doxo(["access", self.SEARCH], self.review.root,
                 lambda request: Response({}, 404) if "unpaywall" in request.url else Response({"results": []}))

        self.assertEqual(rows(self.dir / "included.jsonl")[0]["try_first"],
                         "SSRN (free account): https://doi.org/10.2139/ssrn.1")

    def test_bibliography_does_not_ask_the_registry_for_an_arxiv_doi(self):
        write(self.dir / "included.jsonl", [work("W0001", doi="10.48550/arXiv.2501.00001")])

        run_doxo(["bibliography"], self.review.root, offline)

        self.assertIn("eprint = {2501.00001}", self.review.bibliography.read_text())


if __name__ == "__main__":
    unittest.main()
