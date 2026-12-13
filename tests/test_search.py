"""`doxo search <search> [source:query]`: the seed search, run whole through the command.

The moved tests keep their assertions and change only how they call the stage. What is new here is
the stage's own contract at this seam: the bytes and lines the old script left behind, the pair
argument that appends while a bare run truncates, a failing query that is logged rather than fatal,
and a Search name that is refused before either file is opened.
"""
import unittest
from unittest import mock

from fake_network import ENV, Response, offline, run_doxo, throwaway_review

NAME = "search-under-test"
EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'

# One query family, whose boolean asks OpenAlex for titles: the shape that costs two pages.
ONE = '''tag = "lit-search-golden"
log = "docs/research/search-log-golden.md"
from_year = 2018
semantic_scholar_seeds = []

[queries.Q1_alpha]
boolean = 'title:(alpha OR "beta")'
plain = "alpha and beta"
arxiv = 'ti:alpha'
'''


def openalex_work(n):
    """One OpenAlex work, with the inverted abstract and the locations the stage reads."""
    return {
        "id": f"https://openalex.org/W10{n}", "title": f"Alpha work {n}", "publication_year": 2024,
        "doi": f"https://doi.org/10.1/a{n}", "type": "article", "cited_by_count": 3 + n,
        "is_retracted": n == 2,
        "primary_location": {"landing_page_url": f"https://arxiv.org/abs/2401.0000{n}",
                             "source": {"display_name": "Journal of Alphabets"}},
        "locations": [{"landing_page_url": f"https://repo.example/{n}"}],
        "authorships": [{"author": {"display_name": "Ada Lovelace"}},
                        {"author": {"display_name": "Grace, Hopper"}}],
        "abstract_inverted_index": {"Alpha": [0], "models": [1], "of": [2], "beta": [3]},
    }


# arXiv answers with two entries, one published before from_year and so dropped.
ARXIV_FEED = '''<feed xmlns="http://www.w3.org/2005/Atom"
 xmlns:o="http://a9.com/-/spec/opensearch/1.1/" xmlns:a="http://arxiv.org/schemas/atom">
<o:totalResults>2</o:totalResults>
<entry><id>http://arxiv.org/abs/2501.00001v2</id><title>  Alpha   Models   for  Beta </title>
<published>2025-03-01T00:00:00Z</published><summary>a   long   abstract  </summary>
<a:doi>https://doi.org/10.1/ALPHA</a:doi>
<author><name>Ada Lovelace</name></author><author><name>Grace Hopper</name></author></entry>
<entry><id>http://arxiv.org/abs/1701.00002v1</id><title>Too Old</title>
<published>2017-01-01T00:00:00Z</published><summary>before from_year</summary>
<author><name>Someone Else</name></author></entry>
</feed>'''


def answer(request, **faults):
    """The answer to one seed-search request; `faults` names the sources that answer badly."""
    url, params = request.url, request.params
    if "api.openalex.org" in url:
        if "openalex" in faults:
            return faults["openalex"](request)
        if params.get("page") == "2":
            return Response({}, 500)
        return Response({"meta": {"count": 7}, "results": [openalex_work(1), openalex_work(2)]})
    if "api.semanticscholar.org" in url:
        if "s2" in faults:
            return faults["s2"](request)
        return Response({"total": 2, "offset": 0, "data": [
            {"paperId": "p1", "title": "Alpha paper", "year": 2023, "venue": "WEF",
             "publicationTypes": ["JournalArticle", "Review"], "citationCount": 9, "abstract": None,
             "authors": [{"name": "Ada Lovelace"}],
             "externalIds": {"DOI": "10.1/s2a", "ArXiv": "2305.00001"}},
            {"paperId": "p2", "title": "Beta paper", "year": 2019, "authors": [], "externalIds": None,
             "publicationTypes": None}]})
    if "api.core.ac.uk" in url:
        if "core" in faults:
            return faults["core"](request)
        return Response({"totalHits": 1, "results": [
            {"id": 55, "title": "Core alpha", "yearPublished": 2022, "doi": "10.1/core",
             "arxivId": None, "documentType": "article", "publisher": "Core Press", "citationCount": 1,
             "abstract": "kept   as  written", "authors": [{"name": "Ada Lovelace"}, {"name": ""}],
             "identifiers": [{"type": "ARXIV_ID", "identifier": "arxiv.org/abs/2202.02222"},
                             {"type": "DOI", "identifier": "10.1/core"}]}]})
    if "export.arxiv.org" in url:
        if "arxiv" in faults:
            return faults["arxiv"](request)
        return Response(ARXIV_FEED)
    raise AssertionError(f"unexpected request to {url}")


def served(**faults):
    """A serve for the whole seed search, with those sources answering badly."""
    return lambda request: answer(request, **faults)


def golden(case):
    """A throwaway Review whose one Search is defined by ONE, the family the bytes below are for."""
    review = throwaway_review(case, NAME)
    (review.search(NAME) / "search.toml").write_text(ONE)
    return review


class WrittenBytes(unittest.TestCase):
    """What the stage leaves behind, byte for byte, for one Search and these answers."""

    def test_the_lines_and_files_are_the_old_script_s(self):
        """Every printed line and written byte `git show 0d0ef17:scripts/lit_search.py` left for
        this Search and these answers. The script is gone; what it wrote is the contract, including
        the OpenAlex row that says failed:500 because its second page did not answer, and the arXiv
        hit published before from_year and so dropped."""
        review = golden(self)
        search = review.search(NAME)

        printed, code = run_doxo(["search", NAME], review.root, served())

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "openalex Q1_alpha failed:500 7 2\n"
                                  "semanticscholar Q1_alpha 200 2 2\n"
                                  "core Q1_alpha 200 1 1\n"
                                  "arxiv Q1_alpha 200 2 1\n")
        self.assertEqual((search / "hits.tsv").read_text(),
                         "source\tquery\thttp\thits_reported\trecords_kept\n"
                         "openalex\tQ1_alpha\tfailed:500\t7\t2\n"
                         "semanticscholar\tQ1_alpha\t200\t2\t2\n"
                         "core\tQ1_alpha\t200\t1\t1\n"
                         "arxiv\tQ1_alpha\t200\t2\t1\n")
        self.assertEqual((search / "records.jsonl").read_text(), """\
{"source": "openalex", "query": "Q1_alpha", "rank": 1, "title": "Alpha work 1", "year": 2024, \
"doi": "10.1/a1", "arxiv": "2401.00001", "openalex": "W101", "venue": "Journal of Alphabets", \
"type": "article", "authors": ["Ada Lovelace", "Grace, Hopper"], "abstract": "Alpha models of beta", \
"cited_by": 4, "retracted": false}
{"source": "openalex", "query": "Q1_alpha", "rank": 2, "title": "Alpha work 2", "year": 2024, \
"doi": "10.1/a2", "arxiv": "2401.00002", "openalex": "W102", "venue": "Journal of Alphabets", \
"type": "article", "authors": ["Ada Lovelace", "Grace, Hopper"], "abstract": "Alpha models of beta", \
"cited_by": 5, "retracted": true}
{"source": "semanticscholar", "query": "Q1_alpha", "rank": 1, "title": "Alpha paper", "year": 2023, \
"doi": "10.1/s2a", "arxiv": "2305.00001", "s2": "p1", "venue": "WEF", "type": "JournalArticle,Review", \
"authors": ["Ada Lovelace"], "abstract": "", "cited_by": 9}
{"source": "semanticscholar", "query": "Q1_alpha", "rank": 2, "title": "Beta paper", "year": 2019, \
"doi": null, "arxiv": null, "s2": "p2", "venue": null, "type": "", "authors": [], "abstract": "", \
"cited_by": null}
{"source": "core", "query": "Q1_alpha", "rank": 1, "title": "Core alpha", "year": 2022, \
"doi": "10.1/core", "arxiv": "2202.02222", "core": 55, "venue": "Core Press", "type": "article", \
"authors": ["Ada Lovelace", ""], "abstract": "kept   as  written", "cited_by": 1}
{"source": "arxiv", "query": "Q1_alpha", "rank": 1, "title": "Alpha Models for Beta", "year": 2025, \
"doi": "10.1/alpha", "arxiv": "2501.00001", "venue": "arXiv", "type": "preprint", \
"authors": ["Ada Lovelace", "Grace Hopper"], "abstract": "a long abstract", "cited_by": null}
""")

    def test_a_bare_run_truncates_and_a_source_query_appends(self):
        """The data trap in README.md, kept: only the pair argument spares the files."""
        review = golden(self)
        search = review.search(NAME)
        for name in ("records.jsonl", "hits.tsv"):
            (search / name).write_text("an earlier run's line\n")

        run_doxo(["search", NAME], review.root, served())

        self.assertNotIn("an earlier run's line", (search / "records.jsonl").read_text())
        self.assertEqual((search / "hits.tsv").read_text().splitlines()[0],
                         "source\tquery\thttp\thits_reported\trecords_kept")
        whole = (search / "records.jsonl").read_text()
        core_row = ('{"source": "core", "query": "Q1_alpha", "rank": 1, "title": "Core alpha",'
                    ' "year": 2022, "doi": "10.1/core", "arxiv": "2202.02222", "core": 55,'
                    ' "venue": "Core Press", "type": "article",'
                    ' "authors": ["Ada Lovelace", ""], "abstract": "kept   as  written",'
                    ' "cited_by": 1}')

        run_doxo(["search", NAME, "core:Q1_alpha"], review.root, served())

        self.assertEqual((search / "records.jsonl").read_text().splitlines(), [*whole.splitlines(), core_row])
        self.assertEqual((search / "hits.tsv").read_text().splitlines()[-1], "core\tQ1_alpha\t200\t1\t1")
        self.assertEqual((search / "hits.tsv").read_text().count("source\tquery"), 1,
                         "the header is not written again by an appending run")

    def test_no_key_value_is_printed_or_written(self):
        review = golden(self)

        printed, code = run_doxo(["search", NAME], review.root, served())

        self.assertEqual(code, 0)
        transcript = printed + (review.search(NAME) / "hits.tsv").read_text()
        for secret in ENV.values():
            self.assertNotIn(secret, transcript)


class SemanticScholarKey(unittest.TestCase):
    def sent_headers(self, drop_key):
        review = golden(self)
        seen = []

        def serve(request):
            if "api.semanticscholar.org" in request.url:
                seen.append({k.lower(): v for k, v in request.headers.items()})
            return answer(request)

        with mock.patch.dict(ENV):  # the variables the faked network sets
            if drop_key:
                del ENV["semantic_scholar_api_key"]
            run_doxo(["search", NAME, "semanticscholar:Q1_alpha"], review.root, serve)
        return seen

    def test_an_unset_key_sends_no_x_api_key_header(self):
        seen = self.sent_headers(drop_key=True)

        self.assertTrue(seen)
        self.assertTrue(all("x-api-key" not in headers for headers in seen))

    def test_a_set_key_is_sent(self):
        seen = self.sent_headers(drop_key=False)

        self.assertEqual([h.get("x-api-key") for h in seen], [ENV["semantic_scholar_api_key"]])


class FailureIsLoggedNotFatal(unittest.TestCase):
    """This stage's own failure behaviour: a query that still fails does not stop the run."""

    def test_a_failing_source_is_written_up_and_the_others_are_still_asked(self):
        review = golden(self)
        search = review.search(NAME)

        printed, code = run_doxo(["search", NAME], review.root, served(
            core=lambda request: Response({}, 404),
            arxiv=lambda request: Response(EMPTY_FEED, 503)))

        self.assertEqual(code, 0, "a request that fails after retries does not stop the stage")
        self.assertEqual((search / "hits.tsv").read_text().splitlines(), [
            "source\tquery\thttp\thits_reported\trecords_kept",
            "openalex\tQ1_alpha\tfailed:500\t7\t2",
            "semanticscholar\tQ1_alpha\t200\t2\t2",
            "core\tQ1_alpha\tfailed:404\tNone\t0",
            "arxiv\tQ1_alpha\tfailed:503\tNone\t0"])
        self.assertIn("core Q1_alpha failed:404 None 0", printed)
        self.assertNotIn('"source": "core"', (search / "records.jsonl").read_text())

    def test_a_dropped_connection_is_written_up_too(self):
        def dropped(request):
            raise ConnectionResetError("while reading the answer")

        review = golden(self)

        printed, code = run_doxo(["search", NAME], review.root, served(s2=dropped))

        self.assertEqual(code, 0)
        self.assertIn("semanticscholar Q1_alpha failed:ConnectionResetError None 0", printed)


class RefusesBeforeTruncating(unittest.TestCase):
    """A run that cannot name its Search opens neither file, because a bare run truncates the pair."""

    def check(self, *words, **fields):
        """Run the stage on those words, and return the Review and what it printed, having asked
        nothing and truncated nothing."""
        review = throwaway_review(self, NAME, **fields)
        search = review.search(NAME)
        (search / "search.toml").write_text(ONE)
        for name in ("records.jsonl", "hits.tsv"):
            (search / name).write_text("an earlier run's line\n")
        before = {name: (search / name).read_bytes() for name in ("records.jsonl", "hits.tsv")}

        printed, code = run_doxo(["search", *words], review.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertEqual({name: (search / name).read_bytes() for name in before}, before,
                         "a refused run truncates nothing")
        return review, printed

    def test_a_search_name_that_is_not_there_is_refused(self):
        review, printed = self.check("search-2026-12-1")

        self.assertIn(f"no Search search-2026-12-1 in {review.searches}", printed)
        self.assertIn(NAME, printed, "the Searches that exist are listed")

    def test_a_path_is_refused(self):
        printed = self.check(f"docs/research/{NAME}")[1]

        self.assertIn("expected a Search name, not a path", printed)

    def test_a_review_of_another_format_is_refused(self):
        printed = self.check(NAME, format=2)[1]

        self.assertIn("has format = 2", printed)


class Command(unittest.TestCase):
    """What `doxo search` offers a researcher, and where the command lists it."""

    def test_help_lists_both_arguments_and_says_what_the_stage_writes(self):
        printed, code = run_doxo(["search", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo search [-h] <search> [source:query]", printed)
        self.assertIn("records.jsonl", printed)
        self.assertIn("hits.tsv", printed)
        self.assertIn("truncates both", printed)
        self.assertIn("not a path", printed)
        self.assertIn("source:query", printed)

    def test_the_command_lists_the_stage_in_stage_order(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("run the seed search of one Search across the four sources",
                      " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertEqual(listed[0], "search", "search is the first stage the command lists")
        self.assertLess(listed.index("search"), listed.index("agreement"),
                        "the stage rows go above agreement")
        self.assertLess(listed.index("agreement"), listed.index("check"), "check stays last")


if __name__ == "__main__":
    unittest.main()
