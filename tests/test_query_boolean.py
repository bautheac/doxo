"""A `query` line of Boolean operators, quoted phrases and brackets, run through the `doxo` command.

One line is written once and translated for each **Source**: OpenAlex and CORE are asked the Boolean
query as written, Semantic Scholar only its words and phrases, arXiv its `all:` field syntax with
`ANDNOT` for a negation. A line doxo cannot parse stops the **Search** before any request goes out.
The `bautheac/doxo#154` query line is the subject; a block written out as three strings is
tests/test_query_line.py's.
"""
import unittest

from fake_network import Response, offline, run_doxo, throwaway_review

NAME = "search-under-test"
EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
HEAD = '''tag = "lit-search-2030-01-02"
log = "docs/research/search-log-2030-01-02.md"
from_year = 2030
semantic_scholar_seeds = []
'''
YEAR = 2030


def definition(line):
    """A search.toml whose one query family is that `query` line."""
    return HEAD + f"\n[queries.Q1_boolean]\nquery = '{line}'\n"


def empty_answers(asked):
    """A `serve` that records each **Source**'s request parameters and answers it with no hits."""

    def serve(request):
        asked[request.url.split("/")[2]] = request.params
        if "arxiv" in request.url:
            return Response(EMPTY_FEED)
        return Response({"results": [], "meta": {"count": 0}, "total": 0})

    return serve


class EachSourceGetsItsOwnFormOfTheLine(unittest.TestCase):
    """The exact string every Source is sent for one `query` line."""

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)

    def sent(self, line):
        """The query string each Source was asked, by host, for that `query` line."""
        (self.dir / "search.toml").write_text(definition(line))
        asked = {}

        printed, code = run_doxo(["search", NAME], self.review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        return {"openalex": asked["api.openalex.org"]["search"],
                "semanticscholar": asked["api.semanticscholar.org"]["query"],
                "core": asked["api.core.ac.uk"]["q"],
                "arxiv": asked["export.arxiv.org"]["search_query"]}

    def check(self, line, boolean, plain, arxiv):
        """The two Boolean Sources are asked the line as written, CORE wrapped in its year filter."""
        self.assertEqual(self.sent(line), {"openalex": boolean, "semanticscholar": plain,
                                           "core": f"({boolean}) AND yearPublished>={YEAR}",
                                           "arxiv": arxiv})

    def test_or_is_kept_by_the_boolean_sources_and_dropped_by_the_keyword_source(self):
        self.check("a OR b", "a OR b", "a b", "all:a OR all:b")

    def test_a_bracketed_phrase_survives_in_every_form(self):
        self.check('("large language model" OR LLM) AND finance',
                   '("large language model" OR LLM) AND finance',
                   '"large language model" LLM finance',
                   '(all:"large language model" OR all:LLM) AND all:finance')

    def test_not_keeps_the_excluded_term_away_from_the_keyword_source(self):
        self.check("a NOT b", "a NOT b", "a", "all:a ANDNOT all:b")

    def test_not_also_excludes_a_whole_bracket(self):
        self.check("a NOT (b OR c)", "a NOT (b OR c)", "a", "all:a ANDNOT (all:b OR all:c)")

    def test_and_not_is_the_same_exclusion_written_with_the_and_out(self):
        self.check("a AND NOT b", "a AND NOT b", "a", "all:a ANDNOT all:b")

    def test_an_exclusion_inside_a_bracket_leaves_the_bracketed_terms_out_of_the_keyword_source(self):
        self.check("(a AND NOT b) OR c", "(a AND NOT b) OR c", "a c", "(all:a ANDNOT all:b) OR all:c")

    def test_terms_written_side_by_side_are_an_and_doxo_leaves_unwritten_for_the_boolean_sources(self):
        self.check('("a b") c', '("a b") c', '"a b" c', '(all:"a b") AND all:c')

    def test_a_lowercase_operator_is_an_ordinary_word(self):
        self.check("a and b or c", "a and b or c", "a and b or c",
                   "all:a AND all:and AND all:b AND all:or AND all:c")

    def test_the_spaces_of_the_line_are_normalised_without_otherwise_changing_it(self):
        self.check("  a     OR    b ", "a OR b", "a b", "all:a OR all:b")

    def test_a_long_synonym_list_is_translated_rather_than_crashing(self):
        """A flat chain of terms is a chain that deep in the tree doxo builds, so reading it back must
        not need recursion. A systematic review's synonym list runs to hundreds of words, and 1,200 is
        past the interpreter's recursion limit; the split-and-join this replaced coped with any length."""
        words = [f"w{n}" for n in range(1200)]
        line = " OR ".join(words)

        sent = self.sent(line)

        self.assertEqual(sent["openalex"], line)
        self.assertEqual(sent["core"], f"({line}) AND yearPublished>={YEAR}")
        self.assertEqual(sent["semanticscholar"], " ".join(words))
        self.assertEqual(sent["arxiv"], " OR ".join(f"all:{word}" for word in words))

    def test_a_long_run_of_terms_written_side_by_side_is_too(self):
        words = " ".join(f"w{n}" for n in range(1200))

        sent = self.sent(words)

        self.assertEqual(sent["openalex"], words)
        self.assertEqual(sent["semanticscholar"], words)
        self.assertEqual(sent["arxiv"], " AND ".join(f"all:w{n}" for n in range(1200)))


class AMalformedQuerySendsNoRequest(unittest.TestCase):
    """A line doxo cannot parse stops the **Search** before any **Source** is asked and before anything is written."""

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)

    def stop(self, line):
        """Run the Search on that one `query` line, and return what it stopped with."""
        return self.stops_at(definition(line))

    def stops_at(self, text):
        """Run the Search on that search.toml, and return what it stopped with."""
        (self.dir / "search.toml").write_text(text)
        for name in ("records.jsonl", "hits.tsv"):
            (self.dir / name).write_text("an earlier run's line\n")
        asked = []

        def serve(request):
            asked.append(request.url)
            return offline(request)

        printed, code = run_doxo(["search", NAME], self.review.root, serve)

        self.assertEqual(code, 1, printed)
        self.assertEqual(printed.count("\n"), 1, "one line, not a traceback")
        self.assertIn("[queries.Q1_boolean]", printed, "the stop line names the query")
        self.assertIn("search.toml", printed, "the stop line names the file to fix")
        self.assertEqual(asked, [], "doxo asked a Source about a query it cannot translate")
        for name in ("records.jsonl", "hits.tsv"):
            self.assertEqual((self.dir / name).read_text(), "an earlier run's line\n", f"{name} was written")
        return printed

    def test_an_unclosed_bracket_stops_the_run(self):
        self.assertIn("never closed", self.stop("(a OR b"))

    def test_a_bracket_closed_more_times_than_it_was_opened_stops_the_run(self):
        self.assertIn('has no "(" before it', self.stop("a OR b)"))

    def test_an_unclosed_quote_stops_the_run(self):
        self.assertIn("quotation opened at character 6 is never closed", self.stop('a OR "b'))

    def test_an_operator_with_nothing_after_it_stops_the_run(self):
        self.assertIn('"AND" at character 3 is not followed by a word, a phrase or a bracket', self.stop("a AND"))

    def test_two_operators_in_a_row_stop_the_run(self):
        self.assertIn('"AND" at character 3 is not followed by', self.stop("a AND OR b"))

    def test_a_query_of_nothing_but_an_exclusion_stops_the_run(self):
        self.assertIn("excludes nothing", self.stop("NOT a"))

    def test_an_empty_bracket_stops_the_run(self):
        self.assertIn("holds nothing", self.stop("a AND ()"))

    def test_an_empty_phrase_stops_the_run(self):
        self.assertIn("is empty", self.stop('a OR ""'))

    def test_a_phrase_of_nothing_but_spaces_stops_the_run(self):
        self.assertIn("is empty", self.stop('a OR "  "'))

    def test_brackets_nested_past_what_a_parser_can_reach_stop_the_run(self):
        """The tree is as deep as the brackets nest, and the read is recursive: past the interpreter's
        limit doxo says so rather than ending in a traceback."""
        self.assertIn("nested deeper than doxo can read", self.stop("(" * 2000 + "a" + ")" * 2000))

    def test_a_written_out_form_beside_the_line_does_not_rescue_a_line_doxo_cannot_read(self):
        """An old key beside the line sends its own Sources the written string instead of the
        translation, but the line is still read first: a malformed one costs no request either way."""
        printed = self.stops_at(HEAD + "\n[queries.Q1_boolean]\nquery = 'a AND'\n"
                                       "boolean = 'a OR b'\nplain = 'a b'\narxiv = 'all:a OR all:b'\n")

        self.assertIn('"AND" at character 3 is not followed by a word, a phrase or a bracket', printed)


if __name__ == "__main__":
    unittest.main()
