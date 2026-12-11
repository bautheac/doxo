"""What differs between searches comes from <search dir>/search.toml, not from the stages.

Each test runs a whole stage on a small search directory, with the network faked.
"""
import json, unittest

from fake_network import Library, Response, SearchDir, offline, run, work, write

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


class Another(SearchDir):
    """A search that shares nothing with the current one."""

    def setUp(self):
        super().setUp()
        (self.dir / "search.toml").write_text(ANOTHER)


class SeedSearch(Another):
    def test_the_queries_and_years_sent_are_the_definition_s(self):
        asked = {}

        def serve(request):
            asked[request.url.split("/")[2]] = request.params
            if "arxiv" in request.url:
                return Response(EMPTY_FEED)
            return Response({"results": [], "meta": {"count": 0}, "total": 0})

        run("lit_search.py", [str(self.dir)], serve)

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

        with self.assertRaises(SystemExit) as stopped:
            run("lit_search.py", [str(self.dir)], offline)

        self.assertIn("search.toml", str(stopped.exception.code))
        self.assertEqual((self.dir / "records.jsonl").read_text(), "earlier\n")


class Expand(Another):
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

        run("lit_expand.py", [str(self.dir)], serve)

        self.assertEqual([r.params["query.bibliographic"] for r in asked if "crossref" in r.url],
                         ["tides and the moon"] * 2)  # SSRN, then NBER
        self.assertIn('"via": ["ssrn:Q1", "nber:Q1"]', (self.dir / "expand.jsonl").read_text())


class Snowball(Another):
    def setUp(self):
        super().setUp()
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Tides", "openalex": "WSEED"}])
        (self.dir / "seeds-1.txt").write_text("W0001\n")
        self.args = [str(self.dir), "1", str(self.dir / "seeds-1.txt")]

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

        run("lit_snowball.py", self.args, serve)

        passed = {r["openalex"]: r["passes_rule"] for r in map(json.loads, open(self.dir / "snowball-1.jsonl"))}
        self.assertEqual(passed, {"W1": True, "W2": False, "W3": True, "W4": False})

    def test_a_definition_with_no_topic_rule_stops_before_any_request(self):
        with self.assertRaises(SystemExit) as stopped:
            run("lit_snowball.py", self.args, offline)

        self.assertIn("lacks topic_rule", str(stopped.exception.code))


class LibrarySync(Another):
    def test_a_new_item_is_tagged_for_its_own_search(self):
        write(self.dir / "included.jsonl", [work("W0001", access_route="none found")])
        library = Library()

        run("lit_altero.py", [str(self.dir), "Test"], library)

        self.assertEqual([t["tag"] for t in library.items["K1"]["tags"]], ["lit-search-2030-01-02", "needs-fulltext"])


class Bibliography(Another):
    def test_the_head_names_the_search_s_own_log_and_folder(self):
        write(self.dir / "included.jsonl", [work("W0001", doi=None, arxiv="2501.00001")])

        run("lit_bibtex.py", [str(self.dir), str(self.dir / "out.bib")], offline)

        self.assertEqual((self.dir / "out.bib").read_text().splitlines()[:2], [
            "% Included set of the literature search logged in docs/research/search-log-2030-01-02.md",
            f"% Keys are the work ids in docs/research/{self.dir.name}/included.jsonl"])


class Agreement(Another):
    def test_the_sample_is_drawn_as_the_definition_says(self):
        with (self.dir / "search.toml").open("a") as f:
            f.write('[agreement]\nrandom_seed = 7\nabstract = 1\ntitle_excluded = 2\ntitle_passed = 1\n'
                    'already_seen = ["W0001"]\n')
        write(self.dir / "works.jsonl", [{"id": f"W000{n}"} for n in range(1, 6)])
        # W0001 was seen, so the sample is the two other drops and one of the two other passes.
        (self.dir / "title_pass.txt").write_text("1 2 3\n")
        (self.dir / "screening-second.txt").write_text("title 2 3 4 5\n2 inc I1\n3 exc E1\n")
        (self.dir / "screening_decisions.txt").write_text("2 inc I1\n3 inc I1\n")

        printed = run("lit_agreement.py", [str(self.dir)], offline)

        self.assertIn("title: n=3 agreement=33.3%", printed)  # the two drops were kept by the second screen
        self.assertIn("abstract: n=2 agreement=50.0%", printed)

    def test_a_search_with_no_second_screen_says_so(self):
        with self.assertRaises(SystemExit) as stopped:
            run("lit_agreement.py", [str(self.dir)], offline)

        self.assertIn("lacks agreement", str(stopped.exception.code))


if __name__ == "__main__":
    unittest.main()
