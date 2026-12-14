"""What differs between Searches comes from <search>/search.toml, not from the stages.

Each test runs a whole `doxo` stage on a throwaway Review, with the network faked.
"""
import json, re, unittest

from fake_network import ROOT, Library, Response, offline, run_doxo, throwaway_review, work, write

EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'

ANOTHER = '''
tag = "lit-search-2030-01-02"
log = "docs/research/search-log-2030-01-02.md"
from_year = 2030
semantic_scholar_seeds = []

[queries.Q1_tides]
boolean = '("tide" OR "tidal") AND moon'
plain = "tides and the moon"
arxiv = 'abs:tide AND abs:moon'
'''


class SeedSearch(unittest.TestCase):
    """The seed search of a Search that shares nothing with the current one, through `doxo search`."""

    def setUp(self):
        """The stage takes a Search name, so it needs a Review; its Search holds ANOTHER definition."""
        self.review = throwaway_review(self, "search-under-test")
        self.dir = self.review.search("search-under-test")
        (self.dir / "search.toml").write_text(ANOTHER)

    def test_the_queries_and_years_sent_are_the_definition_s(self):
        asked = {}

        def serve(request):
            asked[request.url.split("/")[2]] = request.params
            if "arxiv" in request.url:
                return Response(EMPTY_FEED)
            return Response({"results": [], "meta": {"count": 0}, "total": 0})

        run_doxo(["search", self.dir.name], self.review.root, serve)

        openalex, s2 = asked["api.openalex.org"], asked["api.semanticscholar.org"]
        self.assertEqual((openalex["search"], openalex["filter"]),
                         ('("tide" OR "tidal") AND moon', "from_publication_date:2030-01-01"))
        self.assertEqual((s2["query"], s2["year"]), ("tides and the moon", "2030-"))
        self.assertEqual(asked["api.core.ac.uk"]["q"], '(("tide" OR "tidal") AND moon) AND yearPublished>=2030')
        self.assertEqual(asked["export.arxiv.org"]["search_query"], "abs:tide AND abs:moon")
        self.assertEqual(len((self.dir / "hits.tsv").read_text().splitlines()), 5)

    def test_a_folder_with_no_definition_stops_before_its_records_are_truncated(self):
        (self.dir / "search.toml").unlink(missing_ok=True)
        (self.dir / "records.jsonl").write_text("earlier\n")

        printed, code = run_doxo(["search", self.dir.name], self.review.root, offline)

        self.assertEqual(code, 1)
        self.assertIn("search.toml", printed)
        self.assertEqual((self.dir / "records.jsonl").read_text(), "earlier\n")

    def test_the_stop_line_points_at_a_url_for_the_heading_that_starts_a_search(self):
        """A researcher told the file is missing is also told where to learn to write one. An installed
        doxo has no docs/reference.md beside it, so the pointer is a URL, and its anchor has to be the slug
        GitHub gives a heading the reference really has."""
        (self.dir / "search.toml").unlink(missing_ok=True)

        printed, code = run_doxo(["search", self.dir.name], self.review.root, offline)

        self.assertEqual(code, 1, printed)
        pointer = re.search(r"see (?P<page>https://github\.com/bautheac/doxo/blob/main/docs/reference\.md)#(?P<anchor>\S+)", printed)
        self.assertIsNotNone(pointer, f"the stop line names no URL to read: {printed}")
        headings = re.findall(r"^#{1,6}\s+(.*?)\s*$", (ROOT / "docs" / "reference.md").read_text(), re.M)
        slugs = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}
        self.assertIn(pointer["anchor"], slugs,
                      f"the stop line points at #{pointer['anchor']}, which docs/reference.md has no heading for")
        self.assertNotIn("in docs/reference.md", printed)


class Expand(unittest.TestCase):
    """`doxo expand` on a Search that shares nothing with the current one."""

    def setUp(self):
        """The stage takes a Search name, so it needs a Review; its Search holds ANOTHER definition."""
        self.review = throwaway_review(self, "search-under-test")
        self.dir = self.review.search("search-under-test")
        (self.dir / "search.toml").write_text(ANOTHER)

    def test_a_new_search_asks_its_own_queries_and_seeds_only(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Tides", "doi": "10.1/tides", "arxiv": None}])
        write(self.dir / "included.jsonl", [work("W0001")])
        asked = []

        def serve(request):
            asked.append(request)
            if "crossref" in request.url:
                return Response({"message": {"items": [{"title": ["Spring tides"], "DOI": "10.2139/spring"}]}})
            if request.url.endswith("/paper/batch"):
                return Response([None])
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            raise AssertionError(f"unexpected request to {request.url}")  # none about a seed

        run_doxo(["expand", self.dir.name], self.review.root, serve)

        self.assertEqual([r.params["query.bibliographic"] for r in asked if "crossref" in r.url],
                         ["tides and the moon"] * 2)  # SSRN, then NBER
        self.assertIn('"via": ["ssrn:Q1", "nber:Q1"]', (self.dir / "expand.jsonl").read_text())


class Snowball(unittest.TestCase):
    """The snowball round of a Search that shares nothing with the current one, through `doxo snowball`."""

    def setUp(self):
        """The stage takes a Search name, so it needs a Review; its Search holds ANOTHER definition."""
        self.review = throwaway_review(self, "search-under-test")
        self.dir = self.review.search("search-under-test")
        (self.dir / "search.toml").write_text(ANOTHER)
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Tides", "openalex": "WSEED"}])
        (self.dir / "seeds-1.txt").write_text("W0001\n")
        self.args = [self.dir.name, "1", str(self.dir / "seeds-1.txt")]

    def test_the_topic_rule_is_the_definition_s(self):
        titles = {"W1": "Spring TIDES and the Moon", "W2": "Tides and the sun", "W3": "Tides that predict harbours",
                  "W4": "Analyst reports and language models"}

        def serve(request):
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": list(titles)})
            if request.params["filter"].startswith("cites:"):
                return Response({"results": [], "meta": {}})
            return Response({"results": [{"id": i, "title": t} for i, t in titles.items()]})

        with (self.dir / "search.toml").open("a") as f:
            f.write("[topic_rule]\ntopic = 'tide'\nai = '\\bmoon\\b'\nrole = 'predict'\n")

        run_doxo(["snowball", *self.args], self.review.root, serve)

        passed = {r["openalex"]: r["passes_rule"] for r in map(json.loads, open(self.dir / "snowball-1.jsonl"))}
        self.assertEqual(passed, {"W1": True, "W2": False, "W3": True, "W4": False})

    def test_a_definition_with_no_topic_rule_stops_before_any_request(self):
        printed, code = run_doxo(["snowball", *self.args], self.review.root, offline)

        self.assertEqual(code, 1)
        self.assertIn("lacks topic_rule", printed)


class LibrarySync(unittest.TestCase):
    """`doxo sync` on a Search that shares nothing with the current one."""

    def setUp(self):
        """The stage takes no name: this Review holds one Search, with ANOTHER's definition."""
        self.review = throwaway_review(self, "search-under-test")
        self.dir = self.review.search("search-under-test")
        (self.dir / "search.toml").write_text(ANOTHER)

    def test_a_new_item_is_tagged_for_its_own_search(self):
        write(self.dir / "included.jsonl", [work("W0001", access_route="none found")])
        library = Library()

        run_doxo(["sync"], self.review.root, library)

        self.assertEqual([t["tag"] for t in library.items["K1"]["tags"]], ["lit-search-2030-01-02", "needs-fulltext"])


class Bibliography(unittest.TestCase):
    """`doxo bibliography` on a Search that shares nothing with the current one."""

    def setUp(self):
        """The stage takes no name; this Review holds one Search, with ANOTHER's definition."""
        self.review = throwaway_review(self, "search-under-test")
        self.dir = self.review.search("search-under-test")
        (self.dir / "search.toml").write_text(ANOTHER)

    def test_the_head_names_the_search_s_own_log_and_folder(self):
        write(self.dir / "included.jsonl", [work("W0001", doi=None, arxiv="2501.00001")])

        run_doxo(["bibliography"], self.review.root, offline)

        self.assertEqual(self.review.bibliography.read_text().splitlines()[:2], [
            "% Included set of the literature search logged in docs/research/search-log-2030-01-02.md",
            f"% Keys are the work ids in docs/research/{self.dir.name}/included.jsonl"])


if __name__ == "__main__":
    unittest.main()
