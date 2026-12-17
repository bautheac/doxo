"""A `[queries.<name>]` block written as one `query` line, run through the `doxo` command.

Each test is a whole stage on a throwaway **Review** with the network faked, asserting the exact
string every **Source** is asked. One line is doxo's to translate: OpenAlex and CORE are asked the
Boolean form, Semantic Scholar and Crossref the keywords, arXiv the field syntax. The old
three-string block is the other half of the contract, and stays working in the same file.
"""
import unittest

from fake_network import Response, offline, run_doxo, throwaway_review, work, write

NAME = "search-under-test"
EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
HOSTS = {"api.openalex.org": "openalex", "api.semanticscholar.org": "semanticscholar",
         "api.core.ac.uk": "core", "export.arxiv.org": "arxiv"}

HEAD = '''tag = "lit-search-2030-01-02"
log = "docs/research/search-log-2030-01-02.md"
from_year = 2030
semantic_scholar_seeds = []
'''

WORDS = HEAD + '''
[queries.Q1_analyst_report]
query = "large language model analyst report"
'''


def empty_answers(asked):
    """A `serve` that records each source's request parameters and answers it with no hits."""

    def serve(request):
        asked[request.url.split("/")[2]] = request.params
        if "arxiv" in request.url:
            return Response(EMPTY_FEED)
        return Response({"results": [], "meta": {"count": 0}, "total": 0})

    return serve


class PlainKeywords(unittest.TestCase):
    """A `query` line of plain words, and what each Source is actually asked for it."""

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        (self.dir / "search.toml").write_text(WORDS)

    def test_the_words_go_to_every_source_in_that_source_s_own_form(self):
        asked = {}

        printed, code = run_doxo(["search", NAME], self.review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked["api.openalex.org"]["search"], "large language model analyst report")
        self.assertEqual(asked["api.semanticscholar.org"]["query"], "large language model analyst report")
        self.assertEqual(asked["api.core.ac.uk"]["q"],
                         "(large language model analyst report) AND yearPublished>=2030")
        self.assertEqual(asked["export.arxiv.org"]["search_query"],
                         "all:large AND all:language AND all:model AND all:analyst AND all:report")

    def test_the_year_the_definition_gives_still_filters_every_source(self):
        asked = {}

        run_doxo(["search", NAME], self.review.root, empty_answers(asked))

        self.assertEqual(asked["api.openalex.org"]["filter"], "from_publication_date:2030-01-01")
        self.assertEqual(asked["api.semanticscholar.org"]["year"], "2030-")

    def test_one_word_needs_no_join_for_arxiv(self):
        (self.dir / "search.toml").write_text(WORDS.replace('"large language model analyst report"', '"ethics"'))
        asked = {}

        run_doxo(["search", NAME], self.review.root, empty_answers(asked))

        self.assertEqual(asked["export.arxiv.org"]["search_query"], "all:ethics")
        self.assertEqual(asked["api.openalex.org"]["search"], "ethics")

    def test_a_source_query_rerun_sends_the_translation_and_appends(self):
        (self.dir / "hits.tsv").write_text("an earlier run's line\n")
        asked = {}

        printed, code = run_doxo(["search", NAME, "arxiv:Q1_analyst_report"], self.review.root,
                                 empty_answers(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(list(asked), ["export.arxiv.org"], "the rerun asks one source alone")
        self.assertEqual(asked["export.arxiv.org"]["search_query"],
                         "all:large AND all:language AND all:model AND all:analyst AND all:report")
        self.assertEqual((self.dir / "hits.tsv").read_text().splitlines(),
                         ["an earlier run's line", "arxiv\tQ1_analyst_report\t200\tNone\t0"])


class MixedFamilies(unittest.TestCase):
    """A `query` family and an old three-string family in one Search: each is asked in its own form."""

    OLD = '''
[queries.Q2_tides]
boolean = '("tide" OR "tidal") AND moon'
plain = "tides and the moon"
arxiv = 'abs:tide AND abs:moon'
'''

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        (self.dir / "search.toml").write_text(WORDS + self.OLD)

    def test_every_source_gets_the_new_form_for_one_family_and_the_written_form_for_the_other(self):
        asked = {}

        def serve(request):
            asked.setdefault(HOSTS[request.url.split("/")[2]], []).append(request.params)
            if "arxiv" in request.url:
                return Response(EMPTY_FEED)
            return Response({"results": [], "meta": {"count": 0}, "total": 0})

        printed, code = run_doxo(["search", NAME], self.review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual([p["search"] for p in asked["openalex"]],
                         ["large language model analyst report", '("tide" OR "tidal") AND moon'])
        self.assertEqual([p["query"] for p in asked["semanticscholar"]],
                         ["large language model analyst report", "tides and the moon"])
        self.assertEqual([p["q"] for p in asked["core"]],
                         ["(large language model analyst report) AND yearPublished>=2030",
                          '(("tide" OR "tidal") AND moon) AND yearPublished>=2030'])
        self.assertEqual([p["search_query"] for p in asked["arxiv"]],
                         ["all:large AND all:language AND all:model AND all:analyst AND all:report",
                          "abs:tide AND abs:moon"])


class ExpandAsksTheTranslation(unittest.TestCase):
    """`doxo expand` asks Crossref the same family: its `plain` string is the translated one."""

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        (self.dir / "search.toml").write_text(WORDS)
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Analyst reports", "doi": "10.1/a",
                                          "arxiv": None}])
        write(self.dir / "included.jsonl", [work("W0001")])

    def test_the_words_reach_crossref_whole(self):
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

        printed, code = run_doxo(["expand", NAME], self.review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual([r.params["query.bibliographic"] for r in asked if "crossref" in r.url],
                         ["large language model analyst report"] * 2)  # SSRN, then NBER


class NoQueryAtAll(unittest.TestCase):
    """A block that leaves doxo nothing to ask: no `query` line, and not the three old strings either."""

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)

    def check(self, definition, qid="Q2_typo"):
        """Run the stage on that definition, and return what it printed, having asked nothing and
        truncated nothing. `qid` is the block the one line has to name."""
        (self.dir / "search.toml").write_text(definition)
        for name in ("records.jsonl", "hits.tsv"):
            (self.dir / name).write_text("an earlier run's line\n")
        asked = []

        def serve(request):
            asked.append(request.url)
            return offline(request)

        printed, code = run_doxo(["search", NAME], self.review.root, serve)

        self.assertEqual(code, 1, printed)
        self.assertEqual(printed.count("\n"), 1, "one line, not a traceback")
        self.assertIn(f"[queries.{qid}]", printed, "the stop line names the block")
        self.assertIn("search.toml", printed)
        self.assertEqual(asked, [], "doxo asked a source about a definition it refused")
        for name in ("records.jsonl", "hits.tsv"):
            self.assertEqual((self.dir / name).read_text(), "an earlier run's line\n", f"{name} was written")
        return printed

    def test_a_block_with_no_keys_at_all_is_refused(self):
        printed = self.check(WORDS + "\n[queries.Q2_typo]")

        self.assertIn("has no query, and lacks boolean, plain, arxiv", printed)

    def test_a_block_with_only_one_of_the_old_three_strings_is_refused(self):
        printed = self.check(WORDS + '\n[queries.Q2_typo]\nplain = "only a plain string"\n')

        self.assertIn("has no query, and lacks boolean, arxiv", printed,
                      "the line names the strings still wanted, and no other")

    def test_a_query_line_with_no_words_is_refused(self):
        """Without the check the empty line would go out as a search of nothing, on four sources."""
        printed = self.check(HEAD + '\n[queries.Q1_analyst_report]\nquery = ""\n', qid="Q1_analyst_report")

        self.assertIn("the query is empty", printed)


class TitleLimits(unittest.TestCase):
    """`title:` before a term limits it to titles, and each Source is asked what it can answer (bautheac/doxo#194)."""

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)

    def ask(self, line):
        (self.dir / "search.toml").write_text(HEAD + f"\n[queries.Q1_titles]\nquery = '{line}'\n")
        asked, pages = {}, []

        def serve(request):
            asked[request.url.split("/")[2]] = request.params
            if "openalex" in request.url:
                pages.append(request.params)
            if "arxiv" in request.url:
                return Response(EMPTY_FEED)
            return Response({"results": [], "meta": {"count": 0}, "total": 0})

        printed, code = run_doxo(["search", NAME], self.review.root, serve)
        self.assertEqual(code, 0, printed)
        return asked, pages, printed

    def test_a_limited_word_beside_a_free_one_is_limited_where_the_source_can_and_said_where_not(self):
        asked, pages, printed = self.ask("title:analyst report")

        self.assertEqual(asked["export.arxiv.org"]["search_query"], "ti:analyst AND all:report")
        self.assertEqual(asked["api.core.ac.uk"]["q"], "(title:analyst report) AND yearPublished>=2030")
        self.assertEqual(asked["api.semanticscholar.org"]["query"], "analyst report")
        self.assertEqual([p["search"] for p in pages], ["analyst report"], "one relevance search")
        self.assertIn("OpenAlex cannot limit some words to titles", printed)

    def test_a_line_limited_throughout_is_a_title_filter_for_openalex(self):
        asked, pages, printed = self.ask('title:("equity research" OR LLM)')

        self.assertEqual([(p["filter"], p["page"]) for p in pages],
                         [('from_publication_date:2030-01-01,title.search:("equity research" OR LLM)', str(n))
                          for n in (1, 2)])
        self.assertEqual(asked["export.arxiv.org"]["search_query"], '(ti:"equity research" OR ti:LLM)')
        self.assertNotIn("cannot limit", printed)

    def test_a_not_inside_a_limited_group_limits_its_exclusion_too(self):
        asked, pages, printed = self.ask('title:(analyst NOT junior)')

        self.assertEqual(asked["export.arxiv.org"]["search_query"], "(ti:analyst ANDNOT ti:junior)")
        self.assertEqual(asked["api.core.ac.uk"]["q"], "((title:analyst NOT title:junior)) AND yearPublished>=2030")
        self.assertEqual(asked["api.semanticscholar.org"]["query"], "analyst", "the exclusion is left out")
        self.assertEqual(pages[0]["filter"], "from_publication_date:2030-01-01,title.search:(analyst NOT junior)")

    def test_a_group_that_opens_on_a_limited_term_is_still_limited_throughout(self):
        """`title:` written after a bracket, not only before one: the group's scope comes from its terms."""
        asked, pages, printed = self.ask("(title:a OR title:b)")

        self.assertEqual(pages[0]["filter"], "from_publication_date:2030-01-01,title.search:(a OR b)")
        self.assertEqual(asked["export.arxiv.org"]["search_query"], "(ti:a OR ti:b)")
        self.assertEqual(asked["api.core.ac.uk"]["q"], "((title:a OR title:b)) AND yearPublished>=2030")
        self.assertEqual(asked["api.semanticscholar.org"]["query"], "a b")

    def test_a_limited_term_excluding_a_free_one_is_a_relevance_search_with_the_exclusion_kept(self):
        """A `some` scope beside a `NOT`: the kept word is what OpenAlex is asked, exclusion and all."""
        asked, pages, printed = self.ask("title:analyst NOT junior")

        self.assertEqual([p["search"] for p in pages], ["analyst NOT junior"])
        self.assertEqual(asked["api.semanticscholar.org"]["query"], "analyst", "the exclusion is left out")
        self.assertEqual(asked["export.arxiv.org"]["search_query"], "ti:analyst ANDNOT all:junior")
        self.assertIn("OpenAlex cannot limit some words to titles", printed)

    def test_a_comma_inside_a_word_is_asked_as_a_space(self):
        """A comma inside a word ends OpenAlex's filter value, so the title filter carries no comma at all.

        This is the shape that goes wrong quietly: measured on the live API `title.search:cancer` answers
        1741944 works, `title.search:cancer,has_fulltext:true` answers 830816 because the text after the comma
        became a second filter, and `title.search:cancer,bogus_filter:>5` is refused with a 400.
        """
        asked, pages, printed = self.ask("title:cancer,has_fulltext:true")

        self.assertEqual(pages[0]["filter"], "from_publication_date:2030-01-01,title.search:cancer has_fulltext:true")
        self.assertEqual(asked["api.core.ac.uk"]["q"],
                         "(title:cancer,has_fulltext:true) AND yearPublished>=2030",
                         "CORE is asked the comma: its parameter, where a comma is inert")

    def test_a_comma_between_limited_terms_is_asked_as_a_space_too(self):
        """A comma with a space after it cannot start a second filter, and is asked the same as one without."""
        asked, pages, printed = self.ask("title:cancer, title:has_fulltext:true")

        self.assertEqual(pages[0]["filter"], "from_publication_date:2030-01-01,title.search:cancer has_fulltext:true")

    def test_a_comma_inside_a_limited_phrase_is_asked_as_a_space_too(self):
        """A quoted comma is the one shape that cannot split -- `"new york,bogus_filter:>5"` answers instead of
        failing a 400 -- and it is normalised with the rest so the filter value has one rule, not two."""
        asked, pages, printed = self.ask('title:"cancer, biology"')

        self.assertEqual(pages[0]["filter"], 'from_publication_date:2030-01-01,title.search:"cancer biology"')
        self.assertEqual(asked["api.core.ac.uk"]["q"], '(title:"cancer, biology") AND yearPublished>=2030')

    def test_a_limited_exclusion_that_openalex_cannot_honour_says_it_widened(self):
        """`analyst NOT title:junior`: arXiv and CORE drop junior from titles, OpenAlex drops it from everything.

        Its search takes no field, so the exclusion loses the limit with the words (bautheac/doxo#194). The
        notice has to say that much, or the line reads as only the kept words being asked unfielded.
        """
        asked, pages, printed = self.ask("analyst NOT title:junior")

        self.assertEqual([p["search"] for p in pages], ["analyst NOT junior"])
        self.assertEqual(asked["export.arxiv.org"]["search_query"], "all:analyst ANDNOT ti:junior")
        self.assertEqual(asked["api.core.ac.uk"]["q"], "(analyst NOT title:junior) AND yearPublished>=2030")
        self.assertIn("asked 'analyst NOT junior' as plain words, and a NOT there excludes from every field",
                      printed)

    def test_a_title_prefix_with_nothing_after_it_is_refused_before_any_request(self):
        (self.dir / "search.toml").write_text(HEAD + "\n[queries.Q1_titles]\nquery = 'title: report'\n")

        printed, code = run_doxo(["search", NAME], self.review.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn('"title:" at character 1 must be followed at once by a word', printed)


class HandWrittenTitle(unittest.TestCase):
    """A `boolean` written by hand keeps reading a leading `title:` as a title search of the whole string."""

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)

    def ask(self, block):
        (self.dir / "search.toml").write_text(HEAD + "\n[queries.Q1_titles]\n" + block)
        asked, pages = {}, []

        def serve(request):
            asked[request.url.split("/")[2]] = request.params
            if "openalex" in request.url:
                pages.append(request.params)
            if "arxiv" in request.url:
                return Response(EMPTY_FEED)
            return Response({"results": [], "meta": {"count": 0}, "total": 0})

        printed, code = run_doxo(["search", NAME], self.review.root, serve)
        self.assertEqual(code, 0, printed)
        return asked, pages

    OLD = "plain = 'x'\narxiv = 'all:x'\n"

    def test_openalex_limits_every_term_and_core_is_sent_the_string_as_written(self):
        asked, pages = self.ask("boolean = 'title:(a OR b) AND (c OR d)'\n" + self.OLD)

        self.assertEqual(pages[0]["filter"],
                         "from_publication_date:2030-01-01,title.search:(a OR b) AND (c OR d)")
        self.assertEqual(asked["api.core.ac.uk"]["q"], "(title:(a OR b) AND (c OR d)) AND yearPublished>=2030")

    def test_a_string_doxo_cannot_read_is_still_a_title_filter_for_openalex(self):
        asked, pages = self.ask("boolean = 'title: \"equity research\"'\n" + self.OLD)

        self.assertEqual(pages[0]["filter"], 'from_publication_date:2030-01-01,title.search: "equity research"')

    def test_openalex_syntax_doxo_would_split_is_sent_untouched(self):
        asked, pages = self.ask("boolean = 'title:(\"equity research\"~3 OR LLM) AND (c OR d)'\n" + self.OLD)

        self.assertEqual(pages[0]["filter"],
                         'from_publication_date:2030-01-01,title.search:("equity research"~3 OR LLM) AND (c OR d)')
        self.assertEqual(asked["api.core.ac.uk"]["q"],
                         '(title:("equity research"~3 OR LLM) AND (c OR d)) AND yearPublished>=2030')

    def test_a_hand_written_comma_is_kept_even_though_openalex_splits_on_it(self):
        """The hand-written string keeps its commas, so a later change that unifies it with the translated
        path cannot quietly start rewriting them: `'title:cancer,has_fulltext:true'` really does ask a second
        OpenAlex filter (830816 works against 1741944), and `'title:cancer,bogus_filter:>5'` really does come
        back a 400 that `hits.tsv` records as `failed:400`. Verbatim is the chosen contract, not an oversight.
        """
        asked, pages = self.ask("boolean = 'title:cancer,has_fulltext:true'\n" + self.OLD)

        self.assertEqual(pages[0]["filter"],
                         "from_publication_date:2030-01-01,title.search:cancer,has_fulltext:true")
        self.assertEqual(asked["api.core.ac.uk"]["q"],
                         "(title:cancer,has_fulltext:true) AND yearPublished>=2030")

    def test_a_title_inside_a_hand_written_string_is_left_for_core(self):
        asked, pages = self.ask("boolean = '(title:a OR title:b) AND c'\n" + self.OLD)

        self.assertEqual(pages[0]["search"], "(title:a OR title:b) AND c", "OpenAlex is asked what was written")
        self.assertEqual(asked["api.core.ac.uk"]["q"], "((title:a OR title:b) AND c) AND yearPublished>=2030")

    def test_a_boolean_beside_a_query_line_is_read_the_same_way(self):
        asked, pages = self.ask("query = 'a b'\nboolean = 'title:(a OR b) AND (c OR d)'\n")

        self.assertEqual(pages[0]["filter"],
                         "from_publication_date:2030-01-01,title.search:(a OR b) AND (c OR d)")
        self.assertEqual(asked["api.semanticscholar.org"]["query"], "a b")


    def test_a_hand_written_boolean_without_a_leading_title_beside_a_query_line(self):
        """The `("none", boolean)` branch reached from a `query` line: OpenAlex is asked the string as written.

        The block writes both a `query` line and a `boolean`, so the `boolean` overrides the translation for
        OpenAlex and CORE alone, and because it does not start with `title:` nothing is read into a title
        filter -- the other Sources keep their translation of the line.
        """
        asked, pages = self.ask("query = 'a b'\nboolean = '(title:a OR title:b) AND c'\n")

        self.assertEqual(pages[0]["search"], "(title:a OR title:b) AND c")
        self.assertEqual(pages[0]["filter"], "from_publication_date:2030-01-01", "the year floor, no title.search:")
        self.assertEqual(asked["api.core.ac.uk"]["q"], "((title:a OR title:b) AND c) AND yearPublished>=2030")
        self.assertEqual(asked["api.semanticscholar.org"]["query"], "a b", "the line, not the override")


if __name__ == "__main__":
    unittest.main()
