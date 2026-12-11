"""A request that fails is never read as an empty answer.

Each test runs a whole stage on a small search directory, with the network faked.
"""
import unittest

from fake_network import ENV, Response, run_doxo, throwaway_review, write

EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'


def dropped(request):
    raise ConnectionResetError(f"while reading {request.url} {request.params}")


class Dedupe(unittest.TestCase):
    """`doxo dedupe` stops on an arXiv request that still fails, and writes nothing."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "records.jsonl", [{"source": "mcp", "query": "Q1", "title": "A paper", "arxiv": "2501.00001"}])
        (self.dir / "works.jsonl").write_text('{"id": "W0001", "title": "A paper", "arxiv": "2501.00001"}\n')

    def merge_stops(self, serve, *named):
        path = self.dir / "works.jsonl"
        before = path.read_text()

        printed, code = run_doxo(["dedupe", self.SEARCH], self.review.root, serve=serve)

        self.assertEqual(code, 1)
        self.assertEqual(path.read_text(), before)
        for expected in (*named, path.name, "not written"):
            self.assertIn(expected, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

    def test_failed_metadata_request_writes_nothing(self):
        self.merge_stops(lambda request: Response(EMPTY_FEED, 503), "503")

    def test_answer_that_is_not_a_feed_writes_nothing(self):
        self.merge_stops(lambda request: Response("<html>Down for maintenance</html>"))


class Snowball(unittest.TestCase):
    """`doxo snowball` stops on an OpenAlex request that still fails, and writes nothing."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Seed", "openalex": None, "doi": "10.1/seed"}])
        (self.dir / "seeds-1.txt").write_text("W0001\n")
        (self.dir / "snowball-1.jsonl").write_text('{"id": "S1-0001", "openalex": "W10"}\n')

    def round_stops(self, serve, *named):
        path = self.dir / "snowball-1.jsonl"
        before = path.read_text()

        printed, code = run_doxo(["snowball", self.SEARCH, "1", str(self.dir / "seeds-1.txt")], self.review.root,
                                 serve=serve)

        self.assertEqual(code, 1)
        self.assertEqual(path.read_text(), before)
        for expected in ("OpenAlex", *named, path.name, "not written"):
            self.assertIn(expected, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

    def test_refused_seed_lookup_is_not_an_unresolved_seed(self):
        self.round_stops(lambda request: Response({}, 403), "403")

    def test_dropped_connection_writes_nothing(self):
        self.round_stops(dropped, "ConnectionResetError")


class Expand(unittest.TestCase):
    """`doxo expand` stops on a request that still fails, and writes nothing."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "works.jsonl",
              [{"id": w, "title": f"Seed {w}", "doi": None, "arxiv": None} for w in ("W0035", "W0047", "W1141")])
        write(self.dir / "included.jsonl", [])
        (self.dir / "expand.jsonl").write_text('{"id": "E-0001", "title": "Old", "doi": null, "arxiv": null}\n')

    def expansion_stops(self, serve, *named):
        path = self.dir / "expand.jsonl"
        before = path.read_text()

        printed, code = run_doxo(["expand", self.SEARCH], self.review.root, serve=serve)

        self.assertEqual(code, 1)
        self.assertEqual(path.read_text(), before)
        for expected in (*named, path.name, "not written"):
            self.assertIn(expected, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

    def test_dropped_connection_writes_nothing(self):
        self.expansion_stops(dropped, "Crossref", "ConnectionResetError")

    def test_rate_limit_late_in_the_run_writes_nothing(self):
        def serve(request):
            if "crossref" in request.url:
                return Response({"message": {"items": [{"title": ["New"], "DOI": "10.2139/new"}]}})
            return Response([], 429)

        self.expansion_stops(serve, "Semantic Scholar", "429")


    def paging(self, first_page):
        """Semantic Scholar answers every seed's first page of references with
        first_page, and 404 to any later page."""
        def serve(request):
            url = request.url
            if "crossref" in url:
                return Response({"message": {"items": []}})
            if url.endswith("/paper/batch"):
                return Response([])
            if url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            if url.endswith("/search/match"):
                return Response({"data": [{"paperId": "p1"}]})
            if request.params["offset"] != "0":
                return Response({}, 404)
            return first_page if url.endswith("/references") else Response({"data": []})
        return serve

    def test_missing_later_page_writes_nothing(self):
        first = Response({"data": [{"citedPaper": {"title": "New"}}], "next": 500})

        self.expansion_stops(self.paging(first), "Semantic Scholar", "404")

    def test_missing_first_page_means_the_paper_is_not_there(self):
        printed = run_doxo(["expand", self.SEARCH], self.review.root,
                           serve=self.paging(Response({}, 404))).printed

        self.assertIn("W0035 references: 0", printed)


def seed_sources(**faults):
    """Every source answers with nothing, except where faults[source](request) answers."""
    answers = {
        "openalex": Response({"results": [], "meta": {"count": 0}}),
        "semanticscholar": Response({"total": 0, "offset": 0}),
        "core": Response({"totalHits": 0, "results": []}),
        "arxiv": Response(EMPTY_FEED),
    }

    def serve(request):
        source = next(s for s in answers if s in request.url)
        fault = faults.get(source)
        return (fault and fault(request)) or answers[source]
    return serve


class Search(unittest.TestCase):
    """The seed search, run through `doxo search` on a throwaway Review of its own."""

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, "search-under-test")
        self.dir = self.review.search("search-under-test")

    def search(self, serve):
        """hits.tsv as {(source, query family): (http, hits_reported, records_kept)}"""
        self.printed = run_doxo(["search", self.dir.name], self.review.root, serve).printed
        rows = [l.split("\t") for l in (self.dir / "hits.tsv").read_text().splitlines()]
        return {(r[0], r[1].split("_")[0]): tuple(r[2:]) for r in rows if r[0] != "source"}

    def test_failed_first_page_is_not_hidden_by_a_good_second_page(self):
        def openalex(request):
            if request.params.get("page") == "1":
                return Response({}, 429)

        hits = self.search(seed_sources(openalex=openalex))

        self.assertEqual(hits["openalex", "Q8"][0], "failed:429")
        self.assertEqual(hits["openalex", "Q1"], ("200", "0", "0"))

    def test_failed_second_page_keeps_the_first_page_and_says_failed(self):
        def openalex(request):
            if request.params.get("page") == "1":
                return Response({"results": [{"id": "https://openalex.org/W1", "title": "Kept"}], "meta": {"count": 300}})
            if request.params.get("page") == "2":
                return Response({}, 500)

        hits = self.search(seed_sources(openalex=openalex))

        self.assertEqual(hits["openalex", "Q8"], ("failed:500", "300", "1"))
        self.assertIn('"title": "Kept"', (self.dir / "records.jsonl").read_text())

    def test_each_kind_of_failure_is_logged_and_the_run_goes_on(self):
        hits = self.search(seed_sources(
            openalex=lambda request: Response({"error": "something else"}),
            semanticscholar=dropped,
            core=lambda request: Response({}, 404),
            arxiv=lambda request: Response(EMPTY_FEED, 503)))

        self.assertEqual(len(hits), 32)
        self.assertEqual({source: row for (source, query), row in hits.items() if query == "Q1"}, {
            "openalex": ("failed:KeyError", "None", "0"),
            "semanticscholar": ("failed:ConnectionResetError", "None", "0"),
            "core": ("failed:404", "None", "0"),
            "arxiv": ("failed:503", "None", "0")})
        for secret in ENV.values():
            self.assertNotIn(secret, self.printed + (self.dir / "hits.tsv").read_text())


TITLE = "Large language models and the work of analysts"
PDF = f"%PDF\n{TITLE} Ada Lovelace"
COPY = "https://repo.example/copy.pdf"


class Versions(unittest.TestCase):
    """`doxo versions` on a Review: a failed hunt is a row, never a stop."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        self.works("W0001")
        self.asked = []

    def works(self, *ids):
        write(self.dir / "included.jsonl", [
            {"id": i, "status": "unres", "title": TITLE, "authors": ["Ada Lovelace"],
             "doi": f"10.1/{i}", "openalex": i} for i in ids])

    def hunt(self, openalex=None, s2=None, scholar=None, **hosts):
        """versions.tsv as {work id: result}. hosts answer the downloads, by first label."""
        def serve(request):
            self.asked.append(request.url)
            if "openalex" in request.url:
                return openalex or Response({"locations": []})
            if "semanticscholar" in request.url:
                return s2 or Response({})
            if "serpapi" in request.url:
                return scholar or Response({"organic_results": []})
            answer = hosts[request.url.split("/")[2].split(".")[0]]
            return answer(request) if callable(answer) else answer

        self.printed = run_doxo(["versions", self.SEARCH], self.review.root, serve).printed
        for secret in ENV.values():
            self.assertNotIn(secret, self.printed)
        rows = (self.dir / "versions.tsv").read_text().splitlines()[1:]
        return {r.split("\t")[0]: r.split("\t")[1] for r in rows}

    def copy_listed(self):
        return Response({"locations": [{"pdf_url": COPY}]})

    def test_nothing_anywhere_is_none(self):
        self.assertEqual(self.hunt(), {"W0001": "none"})

    def test_failed_openalex_lookup_is_failed_not_none(self):
        self.assertEqual(self.hunt(openalex=Response({}, 500)), {"W0001": "failed"})
        self.assertIn("OpenAlex failed: HTTP 500", self.printed)

    def test_failed_semantic_scholar_lookup_is_failed_not_none(self):
        self.assertEqual(self.hunt(s2=Response({}, 429)), {"W0001": "failed"})
        self.assertIn("Semantic Scholar failed: HTTP 429", self.printed)

    def test_failed_scholar_search_is_failed_and_the_next_work_is_still_hunted(self):
        self.works("W0001", "W0002")

        self.assertEqual(self.hunt(scholar=Response({}, 429)), {"W0001": "failed", "W0002": "failed"})
        self.assertIn("SerpAPI failed: HTTP 429", self.printed)

    def test_scholar_error_answer_is_failed_unless_it_means_no_results(self):
        out_of_credit = Response({"error": "Your account has run out of searches."})
        self.assertEqual(self.hunt(scholar=out_of_credit), {"W0001": "failed"})

        empty = Response({"error": "Google hasn't returned any results for this query."})
        self.assertEqual(self.hunt(scholar=empty), {"W0001": "none"})

    def test_failed_list_of_scholar_versions_keeps_the_first_result_links(self):
        first = Response({"organic_results": [{"title": TITLE, "resources": [{"link": COPY}],
                                              "inline_links": {"versions": {"cluster_id": "1"}}}]})

        def serve(request):
            if "serpapi" in request.url:
                return Response({}, 500) if "cluster" in request.params else first
            if "repo.example" in request.url:
                return Response(PDF)
            return Response({})

        run_doxo(["versions", self.SEARCH], self.review.root, serve)

        self.assertTrue((self.dir / "fulltext" / "W0001.pdf").exists())

    def test_download_that_fails_is_failed_not_none(self):
        self.assertEqual(self.hunt(openalex=self.copy_listed(), repo=Response("", 503)), {"W0001": "failed"})
        self.assertIn("repo.example failed: HTTP 503", self.printed)

    def test_download_cut_short_is_failed_not_none(self):
        cut = Response(PDF[:20], headers={"Content-Length": str(len(PDF))})

        self.assertEqual(self.hunt(openalex=self.copy_listed(), repo=cut), {"W0001": "failed"})
        self.assertIn("repo.example failed: IncompleteRead", self.printed)

    def test_download_the_host_does_not_have_or_refuses_is_none(self):
        for status in (403, 404):
            self.assertEqual(self.hunt(openalex=self.copy_listed(), repo=Response("", status)), {"W0001": "none"})

    def test_link_that_cannot_be_requested_is_none(self):
        for link in ("/relative.pdf", "repo.example/copy.pdf", "ftp://repo.example/copy.pdf", "https:///copy.pdf",
                     "http://[bad", "https://repo.example:port/copy.pdf", "https://repo..example/copy.pdf"):
            with self.subTest(link):
                listed = Response({"locations": [{"pdf_url": link}]})

                self.assertEqual(self.hunt(openalex=listed), {"W0001": "none"})
                self.assertNotIn("failed:", self.printed)

    def test_found_copy_wins_over_a_failed_lookup(self):
        found = self.hunt(openalex=self.copy_listed(), s2=Response({}, 500), repo=Response(PDF))

        self.assertEqual(found, {"W0001": "found"})

    def test_failed_rerun_does_not_replace_a_rejected_row(self):
        row = "W0001\trejected\t-\t1\tby hand\t"
        (self.dir / "versions.tsv").write_text(f"id\tresult\thost\tcandidates_tried\tscholar\turl\n{row}\n")

        self.assertEqual(self.hunt(openalex=Response({}, 500)), {"W0001": "rejected"})

    def test_redirect_is_followed(self):
        moved = Response("", 302, {"Location": "https://files.example/copy.pdf"})

        self.assertEqual(self.hunt(openalex=self.copy_listed(), repo=moved, files=Response(PDF)), {"W0001": "found"})

    def test_redirect_to_a_shadow_library_is_refused(self):
        moved = Response("", 302, {"Location": "https://sci-hub.example/copy.pdf"})

        self.assertEqual(self.hunt(openalex=self.copy_listed(), repo=moved), {"W0001": "none"})
        self.assertEqual([u for u in self.asked if "sci-hub" in u], [])


if __name__ == "__main__":
    unittest.main()
