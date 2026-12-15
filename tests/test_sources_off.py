"""A **Review** can turn **Sources** off in `doxo.toml`, and `doxo search` then never asks one.

Every test runs the command on a throwaway Review with the network faked, and reads back every URL the
run was given: a Source the Review left out must be absent from the whole run, not merely from the
results, and a config that names a Source doxo does not search stops when the config is read -- which is
why the bad-config tests run `doxo check`, a stage that asks nothing at all, as well as `doxo search`.
"""
import os, unittest
from urllib.parse import urlsplit

from fake_network import ENV, Response, offline, run_doxo, throwaway_review

NAME = "search-under-test"
EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'

# One query family, so a whole Search is one request per Source.
ONE = '''tag = "lit-search-golden"
log = "docs/research/search-log-golden.md"
from_year = 2018
semantic_scholar_seeds = []

[queries.Q1_alpha]
boolean = '"alpha"'
plain = "alpha"
arxiv = 'ti:alpha'
'''

# Each Source, as the host it answers on and the id `doxo search` records it under. The hosts a Review
# cannot turn off are the services the other stages ask: Crossref, Unpaywall, SerpAPI and the library.
HOST_OF = {"api.openalex.org": "openalex", "api.semanticscholar.org": "semanticscholar",
           "api.core.ac.uk": "core", "export.arxiv.org": "arxiv"}

# The four, in the order `doxo search` asks them, whatever order the config lists.
ALL_FOUR = ["openalex", "semanticscholar", "core", "arxiv"]


def empty_answers(asked):
    """A `serve` that answers every Source with no hits and records every URL it was given."""
    def serve(request):
        asked.append(request.url)
        url = request.url
        if "api.openalex.org" in url:
            return Response({"meta": {"count": 0}, "results": []})
        if "api.semanticscholar.org" in url:
            return Response({"total": 0, "offset": 0, "data": []})
        if "api.core.ac.uk" in url:
            return Response({"totalHits": 0, "results": []})
        if "export.arxiv.org" in url:
            return Response(EMPTY_FEED)
        return offline(request)
    return serve


def sources_asked(asked):
    """The Sources whose host the run asked, in the order it first asked one.

    Anything the run reached that is none of the four -- an auth endpoint, a metadata endpoint, a host
    doxo knows nothing of -- raises here rather than passing unnoticed, so "it did not ask CORE" cannot
    be satisfied by asking CORE somewhere else.
    """
    names = []
    for url in asked:
        host = urlsplit(url).netloc
        if host not in HOST_OF:
            raise AssertionError(f"doxo asked an unexpected host {host}: {url}")
        if HOST_OF[host] not in names:
            names.append(HOST_OF[host])
    return names


def search_review(case, **fields):
    """A throwaway Review whose one Search is defined by ONE, with `fields` laid on its doxo.toml."""
    review = throwaway_review(case, NAME, **fields)
    (review.search(NAME) / "search.toml").write_text(ONE)
    return review


class SearchRunsWhatTheReviewNames(unittest.TestCase):
    """`doxo search` asks the Sources the Review names, and asks nothing else."""

    def test_it_asks_only_the_sources_the_review_names(self):
        review = search_review(self, sources=["openalex", "arxiv"])
        asked = []

        printed, code = run_doxo(["search", NAME], review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(sources_asked(asked), ["openalex", "arxiv"],
                         "doxo asked a Source the Review turned off, or skipped one it turned on")
        self.assertEqual(printed.splitlines(), ["openalex Q1_alpha 200 0 0", "arxiv Q1_alpha 200 None 0"])
        self.assertEqual((review.search(NAME) / "hits.tsv").read_text().splitlines(),
                         ["source\tquery\thttp\thits_reported\trecords_kept",
                          "openalex\tQ1_alpha\t200\t0\t0", "arxiv\tQ1_alpha\t200\tNone\t0"])
        self.assertEqual((review.search(NAME) / "records.jsonl").read_text(), "")

    def test_without_the_field_it_asks_all_four(self):
        """The default is today's behaviour: a Review that names nothing searches everything."""
        review = search_review(self)
        asked = []

        printed, code = run_doxo(["search", NAME], review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(sources_asked(asked), ALL_FOUR)
        self.assertEqual(len(printed.splitlines()), 4, printed)
        self.assertEqual(len((review.search(NAME) / "hits.tsv").read_text().splitlines()), 5)

    def test_it_names_all_four_and_asks_them_in_doxo_s_order(self):
        review = search_review(self, sources=["arxiv", "core", "semanticscholar", "openalex"])
        asked = []

        printed, code = run_doxo(["search", NAME], review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(sources_asked(asked), ALL_FOUR,
                         "naming every Source in another order changed the order of the run")

    def test_a_source_the_review_turned_off_is_not_asked_even_with_its_key_set(self):
        """The key is what a Source is asked with, so this proves the turned-off answer is the Review's.

        `asked_keys` is read inside `serve`, which runs while the request is being made: the environment
        held CORE's key at the moment doxo decided what to ask, and CORE still got nothing -- not the
        search, and not an auth or metadata call either, since every URL of the run is in `asked`.
        """
        review = search_review(self, sources=["openalex", "arxiv"])
        asked, asked_keys = [], {}
        answer = empty_answers([])

        def serve(request):
            asked.append(request.url)
            asked_keys["core_api_key"] = os.environ.get("core_api_key")
            asked_keys["semantic_scholar_api_key"] = os.environ.get("semantic_scholar_api_key")
            return answer(request)

        printed, code = run_doxo(["search", NAME], review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked_keys["core_api_key"], ENV["core_api_key"], "the test ran without the key set")
        self.assertEqual(asked_keys["semantic_scholar_api_key"], ENV["semantic_scholar_api_key"])
        self.assertEqual(sources_asked(asked), ["openalex", "arxiv"])
        for url in asked:
            self.assertNotIn("core.ac.uk", url, f"doxo asked a Source the Review turned off: {url}")
            self.assertNotIn("semanticscholar.org", url, f"doxo asked a Source the Review turned off: {url}")


class RerunCannotReachPastTheReview(unittest.TestCase):
    """`doxo search <search> source:query` cannot reach past what the Review turned on."""

    def test_rerunning_a_turned_off_source_stops_and_writes_nothing(self):
        review = search_review(self, sources=["openalex", "arxiv"])
        search = review.search(NAME)
        (search / "records.jsonl").write_text("earlier record\n")
        (search / "hits.tsv").write_text("earlier row\n")
        asked = []

        printed, code = run_doxo(["search", NAME, "core:Q1_alpha"], review.root, empty_answers(asked))

        self.assertEqual(code, 1, printed)
        self.assertEqual(printed.splitlines(), [f"{review.config} searches no Source named core, so "
                                                "core:Q1_alpha ran nothing and wrote nothing"])
        self.assertEqual(sources_asked(asked), [])
        self.assertEqual((search / "records.jsonl").read_text(), "earlier record\n")
        self.assertEqual((search / "hits.tsv").read_text(), "earlier row\n")

    def test_rerunning_a_source_the_review_keeps_still_runs(self):
        review = search_review(self, sources=["openalex", "arxiv"])
        asked = []

        printed, code = run_doxo(["search", NAME, "arxiv:Q1_alpha"], review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(sources_asked(asked), ["arxiv"])
        self.assertEqual(printed.splitlines(), ["arxiv Q1_alpha 200 None 0"])


class ReadTime(unittest.TestCase):
    """A `sources` list doxo cannot honour stops the run when the Review config is read."""

    def line(self, review, argv):
        """What the command says about this config: one line, exit 1, no request, nothing written."""
        before = {str(p.relative_to(review.root)): p.read_bytes() for p in sorted(review.root.rglob("*"))
                  if p.is_file()}
        asked = []

        def serve(request):
            asked.append(request.url)
            return offline(request)

        printed, code = run_doxo(argv, review.root, serve)

        self.assertEqual(code, 1, printed)
        self.assertEqual(printed.splitlines(), [printed.strip()], f"the stop is not one line: {printed}")
        self.assertEqual(asked, [], "a refused config still asked a source")
        self.assertEqual({str(p.relative_to(review.root)): p.read_bytes()
                          for p in sorted(review.root.rglob("*")) if p.is_file()}, before,
                         "a refused config wrote into the Review")
        return printed.strip()

    def assert_stops_everywhere(self, review, expected):
        """Both the stage that asks sources and the stage that asks nothing give the same one line.

        The line coming from `doxo check` is the proof that the name is rejected when the config is read
        rather than by `doxo search` when it happens to run.
        """
        for argv in (["check"], ["search", NAME]):
            with self.subTest(stage=argv[0]):
                self.assertEqual(self.line(review, argv), expected)

    def test_an_unknown_source_name_is_named(self):
        review = search_review(self, sources=["openalex", "google"])

        self.assert_stops_everywhere(
            review,
            f'{review.config} has sources = ["openalex", "google"]: no Source named "google"; '
            "doxo searches openalex, semanticscholar, core, arxiv and scholar")

    def test_every_unknown_source_name_is_named_in_one_line(self):
        review = search_review(self, sources=["google", "bing"])

        self.assert_stops_everywhere(
            review,
            f'{review.config} has sources = ["google", "bing"]: no Source named "google", "bing"; '
            "doxo searches openalex, semanticscholar, core, arxiv and scholar")

    def test_an_empty_list_is_refused_rather_than_searching_nothing(self):
        review = search_review(self, sources=[])

        self.assert_stops_everywhere(
            review, f"{review.config} has sources = []: name at least one of openalex, semanticscholar, "
                    "core, arxiv and scholar, or drop the field to search openalex, semanticscholar, "
                    "core and arxiv")

    def test_a_sources_value_that_is_not_a_list_is_named(self):
        review = search_review(self, sources="openalex")

        self.assert_stops_everywhere(
            review, f'{review.config} has sources = "openalex": doxo reads a list of Source names: '
                    "openalex, semanticscholar, core, arxiv and scholar")

    def test_the_services_that_are_not_sources_cannot_be_turned_off_here(self):
        """Unpaywall, SerpAPI, Crossref and the library answer a stage, not a Search."""
        review = search_review(self, sources=["unpaywall", "serpapi", "crossref", "altero"])

        self.assert_stops_everywhere(
            review,
            f'{review.config} has sources = ["unpaywall", "serpapi", "crossref", "altero"]: no Source '
            'named "unpaywall", "serpapi", "crossref", "altero"; doxo searches openalex, '
            "semanticscholar, core, arxiv and scholar")


if __name__ == "__main__":
    unittest.main()
