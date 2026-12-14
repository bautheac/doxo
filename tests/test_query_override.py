"""A `[queries.<name>]` block of one `query` line plus an old string, run through the `doxo` command.

An expert keeps full control of one **Source** without giving up the translation for the others:
beside `query`, an old key -- `boolean` for OpenAlex and CORE, `plain` for Semantic Scholar and
Crossref, `arxiv` for arXiv -- is sent as written to the **Sources** of that form, and every other
**Source** still gets the translation of `query` (bautheac/doxo#154, story 43). Each test is a whole
stage on a throwaway **Review** with the network faked, asserting the exact string each **Source** is
asked.
"""
import unittest

from fake_network import Response, run_doxo, throwaway_review, work, write

NAME = "search-under-test"
EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'

HEAD = '''tag = "lit-search-2030-01-02"
log = "docs/research/search-log-2030-01-02.md"
from_year = 2030
semantic_scholar_seeds = []
'''

WORDS = "large language model analyst report"
BOOLEAN = '"analyst report" AND (LLM OR "large language model")'
PLAIN = "analyst report generation by a language model"
ARXIV = 'abs:"analyst report" AND cat:q-fin.GN'
TRANSLATED = {"boolean": WORDS, "plain": WORDS,
              "arxiv": "all:large AND all:language AND all:model AND all:analyst AND all:report"}


def definition(**keys):
    """A `search.toml` of one query family holding exactly those keys, in the order given."""
    lines = "".join(f"{name} = '{value}'\n" for name, value in keys.items())
    return HEAD + f"\n[queries.Q1_analyst_report]\n{lines}"


def empty_answers(asked):
    """A `serve` that records each source's request parameters and answers it with no hits."""

    def serve(request):
        asked.setdefault(request.url.split("/")[2], []).append(request.params)
        if "arxiv" in request.url:
            return Response(EMPTY_FEED)
        return Response({"results": [], "meta": {"count": 0}, "total": 0})

    return serve


def search_asked(case, toml):
    """Run `doxo search` on a throwaway **Review** holding that definition, and return the parameters
    each source was sent, one entry per **Source** host. A run that stops is a failed test."""
    review = throwaway_review(case, NAME)
    (review.search(NAME) / "search.toml").write_text(toml)
    asked = {}

    printed, code = run_doxo(["search", NAME], review.root, empty_answers(asked))

    case.assertEqual(code, 0, printed)
    return {host: params[0] for host, params in asked.items()}


class BooleanOverride(unittest.TestCase):
    """`boolean` beside `query`: the two Boolean sources are asked the written string, the rest the translation."""

    def test_the_written_boolean_string_replaces_the_translation_for_the_boolean_sources(self):
        asked = search_asked(self, definition(query=WORDS, boolean=BOOLEAN))

        self.assertEqual(asked["api.openalex.org"]["search"], BOOLEAN)
        self.assertEqual(asked["api.core.ac.uk"]["q"], f"({BOOLEAN}) AND yearPublished>=2030")

    def test_the_other_sources_still_get_the_translation(self):
        asked = search_asked(self, definition(query=WORDS, boolean=BOOLEAN))

        self.assertEqual(asked["api.semanticscholar.org"]["query"], TRANSLATED["plain"])
        self.assertEqual(asked["export.arxiv.org"]["search_query"], TRANSLATED["arxiv"])


class PlainOverride(unittest.TestCase):
    """`plain` beside `query`: Semantic Scholar loses the translation, the Boolean and arXiv sources keep theirs."""

    def test_the_written_plain_string_replaces_the_translation_for_semantic_scholar(self):
        asked = search_asked(self, definition(query=WORDS, plain=PLAIN))

        self.assertEqual(asked["api.semanticscholar.org"]["query"], PLAIN)

    def test_the_boolean_and_arxiv_sources_still_get_the_translation(self):
        asked = search_asked(self, definition(query=WORDS, plain=PLAIN))

        self.assertEqual(asked["api.openalex.org"]["search"], TRANSLATED["boolean"])
        self.assertEqual(asked["api.core.ac.uk"]["q"], f"({TRANSLATED['boolean']}) AND yearPublished>=2030")
        self.assertEqual(asked["export.arxiv.org"]["search_query"], TRANSLATED["arxiv"])


class ArxivOverride(unittest.TestCase):
    """`arxiv` beside `query`: arXiv is asked the written search_query, the rest the translation."""

    def test_the_written_arxiv_string_replaces_the_translation_for_arxiv(self):
        asked = search_asked(self, definition(query=WORDS, arxiv=ARXIV))

        self.assertEqual(asked["export.arxiv.org"]["search_query"], ARXIV)

    def test_the_other_sources_still_get_the_translation(self):
        asked = search_asked(self, definition(query=WORDS, arxiv=ARXIV))

        self.assertEqual(asked["api.openalex.org"]["search"], TRANSLATED["boolean"])
        self.assertEqual(asked["api.semanticscholar.org"]["query"], TRANSLATED["plain"])


class EveryFormOverridden(unittest.TestCase):
    """`query` with all three old keys written out: no translation is used, yet the block settles, so
    the run does not stop for want of a query."""

    def test_each_source_is_asked_the_string_written_for_its_form(self):
        asked = search_asked(self, definition(query=WORDS, boolean=BOOLEAN, plain=PLAIN,
                                             arxiv='abs:"analyst report"'))

        self.assertEqual(asked["api.openalex.org"]["search"], BOOLEAN)
        self.assertEqual(asked["api.core.ac.uk"]["q"], f"({BOOLEAN}) AND yearPublished>=2030")
        self.assertEqual(asked["api.semanticscholar.org"]["query"], PLAIN)
        self.assertEqual(asked["export.arxiv.org"]["search_query"], 'abs:"analyst report"')


class NoOverride(unittest.TestCase):
    """The two blocks this changes must not touch: a `query` line alone, and the three strings alone."""

    def test_a_query_line_on_its_own_still_goes_to_every_source_translated(self):
        asked = search_asked(self, definition(query=WORDS))

        self.assertEqual(asked["api.openalex.org"]["search"], TRANSLATED["boolean"])
        self.assertEqual(asked["api.semanticscholar.org"]["query"], TRANSLATED["plain"])
        self.assertEqual(asked["api.core.ac.uk"]["q"], f"({TRANSLATED['boolean']}) AND yearPublished>=2030")
        self.assertEqual(asked["export.arxiv.org"]["search_query"], TRANSLATED["arxiv"])

    def test_a_block_of_the_three_strings_still_sends_each_one_as_written(self):
        asked = search_asked(self, definition(boolean='("tide" OR "tidal") AND moon', plain="tidal moon",
                                             arxiv="abs:tide AND abs:moon"))

        self.assertEqual(asked["api.openalex.org"]["search"], '("tide" OR "tidal") AND moon')
        self.assertEqual(asked["api.semanticscholar.org"]["query"], "tidal moon")
        self.assertEqual(asked["export.arxiv.org"]["search_query"], "abs:tide AND abs:moon")


SEVERAL = HEAD + f'''
[queries.Q1_analyst_report]
query = '{WORDS}'
boolean = '{BOOLEAN}'

[queries.Q2_words_only]
query = 'tides and the moon'

[queries.Q3_written_out]
boolean = '("tide" OR "tidal") AND moon'
plain = 'tidal moon'
arxiv = 'abs:tide AND abs:moon'
'''


class OverrideInOneFamilyOfSeveral(unittest.TestCase):
    """Three families, one of them overridden: an override stays inside its own block."""

    def test_every_family_keeps_its_own_three_strings(self):
        asked = {}

        def serve(request):
            asked.setdefault(request.url.split("/")[2], []).append(request.params)
            if "arxiv" in request.url:
                return Response(EMPTY_FEED)
            return Response({"results": [], "meta": {"count": 0}, "total": 0})

        review = throwaway_review(self, NAME)
        (review.search(NAME) / "search.toml").write_text(SEVERAL)
        printed, code = run_doxo(["search", NAME], review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual([p["search"] for p in asked["api.openalex.org"]],
                         [BOOLEAN, "tides and the moon", '("tide" OR "tidal") AND moon'])
        self.assertEqual([p["query"] for p in asked["api.semanticscholar.org"]],
                         [WORDS, "tides and the moon", "tidal moon"])
        self.assertEqual([p["search_query"] for p in asked["export.arxiv.org"]],
                         [TRANSLATED["arxiv"], "all:tides AND all:and AND all:the AND all:moon",
                          "abs:tide AND abs:moon"])


class CrossrefGetsTheOverriddenPlain(unittest.TestCase):
    """`plain` is Crossref's form too, so `doxo expand` is asked the written string, not the translation."""

    def test_the_written_plain_string_reaches_crossref_whole(self):
        review = throwaway_review(self, NAME)
        folder = review.search(NAME)
        (folder / "search.toml").write_text(definition(query=WORDS, plain=PLAIN))
        write(folder / "works.jsonl", [{"id": "W0001", "title": "Analyst reports", "doi": "10.1/a",
                                        "arxiv": None}])
        write(folder / "included.jsonl", [work("W0001")])
        asked = []

        def serve(request):
            asked.append(request)
            if "crossref" in request.url:
                return Response({"message": {"items": [{"title": ["An analyst report"], "DOI": "10.2139/a1"}]}})
            if request.url.endswith("/paper/batch"):
                return Response([None])
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            raise AssertionError(f"unexpected request to {request.url}")

        printed, code = run_doxo(["expand", NAME], review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual([r.params["query.bibliographic"] for r in asked if "crossref" in r.url],
                         [PLAIN] * 2)  # SSRN, then NBER


if __name__ == "__main__":
    unittest.main()
