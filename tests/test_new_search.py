"""`doxo new-search`, run the way a researcher runs it, with the network faked.

A researcher gives the command their queries and gets a **Search**: the dated folder in the **Review**'s
searches folder and its `search.toml`, with the tag, the search log path and the start year filled in
from the date, and -- after the first **Search** -- the settings of the last one taken over so only the
queries change (bautheac/doxo#154, stories 35-38). The proof that matters is not that the file
parses -- it is that `doxo search` runs on the file the command wrote and asks every **Source** the
**Review** searches, of the line the researcher typed. So the tests run the command, read back what a
researcher would find in the folder, and run the next stage over the top of it.

Nothing here depends on the year the suite runs in beyond one call to the clock: the values the command
writes all come from the same date, so they are read back from it.
"""
import datetime
import tomllib
import unittest

from fake_network import DEFINITION, Response, offline, run_doxo, throwaway_review

DAY = datetime.date.today()
NAME = f"search-{DAY.isoformat()}"
LOG = f"docs/research/search-log-{DAY.isoformat()}.md"

ONE = "large language model analyst report"
ANOTHER = '("equity research" OR "sell-side") AND analyst NOT blog'
EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'

# A **Search** the **Review** already has, of an earlier date than the one under test.
PREVIOUS = "search-2026-01-02"


def earlier(year, seeds=()):
    """A **Search** definition holding one start year and those seeds, and nothing else."""
    listed = ", ".join(f'"{seed}"' for seed in seeds)
    return (f'tag = "lit-search-{year}"\nlog = "docs/research/search-log-{year}.md"\n'
            f"from_year = {year}\nsemantic_scholar_seeds = [{listed}]\n"
            f"\n[queries.Q1_words]\nquery = \"tides and the moon\"\n")


# A previous **Search** whose topic rule holds what no definition may carry raw: DEL, a line break, a tab,
# a backslash, both quote kinds, an accented word, a character beyond the Basic Plane. Written as TOML
# escapes by hand, so what comes back is settled by `tomllib` and not by the command under test.
HARD = r'''tag = "lit-search-2026-01-02"
log = "docs/research/search-log-2026-01-02.md"
from_year = 2018
semantic_scholar_seeds = ["W0035", "W1141"]

[topic_rule]
topic = "analyst\u007Freport|équité"
ai = "line\nbreak|tab\there|\\bagent\\b"
role = "say \"hi\" or 'no' | \U0001F4C8 chart"

[queries.Q1_tides]
query = "tides and the moon"
'''


def refused(asked):
    """A `serve` that records each request and then refuses it, so a green run proves nothing was asked."""
    def serve(request):
        asked.append(request.url)
        return offline(request)

    return serve


def empty(request):
    """An answer with nothing found, from any source, so a stage runs to the end of its queries."""
    if "arxiv" in request.url:
        return Response(EMPTY_FEED)
    return Response({"results": [], "meta": {"count": 0}, "total": 0})


def tree(root):
    """Every file of the Review, by path, as bytes."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*"))
            if path.is_file()}


class WritesTheDefinition(unittest.TestCase):
    def setUp(self):
        self.review = throwaway_review(self)

    def definition(self):
        return tomllib.loads((self.review.search(NAME) / "search.toml").read_text())

    def test_the_folder_and_its_definition_are_created_from_the_queries(self):
        printed, code = run_doxo(["new-search", ONE], self.review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertIn(f"created {NAME} with 1 query: docs/research/{NAME}/search.toml", printed)
        self.assertTrue((self.review.search(NAME) / "search.toml").is_file(),
                        f"doxo new-search left no search.toml behind: {printed}")

    def test_the_printed_count_is_the_arguments_it_was_given(self):
        """A broken shell quote eats a query, so the line says how many landed in families."""
        printed, code = run_doxo(["new-search", ONE, ANOTHER, ONE], self.review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertIn(f"created {NAME} with 3 queries:", printed)

    def test_the_file_holds_the_date_filled_in_and_a_family_per_query(self):
        run_doxo(["new-search", ONE, ANOTHER], self.review.root, offline)

        definition = self.definition()
        self.assertEqual(definition["tag"], f"lit-search-{DAY.isoformat()}")
        self.assertEqual(definition["log"], LOG)
        self.assertEqual(definition["from_year"], DAY.year - 10)
        self.assertEqual(definition["semantic_scholar_seeds"], [])
        self.assertNotIn("topic_rule", definition, "the command invented a topic rule nobody asked for")
        self.assertEqual([(name, block["query"]) for name, block in definition["queries"].items()],
                         [("Q1_large_language_model", ONE),
                          ("Q2_equity_research_sell", ANOTHER)])

    def test_doxo_search_runs_on_the_definition_and_asks_each_source(self):
        """The ticket's proof: a file that only parses is not enough, so the next stage really runs on it."""
        hosts = []

        def serve(request):
            hosts.append(request.url.split("/")[2])
            return empty(request)

        printed, code = run_doxo(["new-search", ONE], self.review.root, offline)
        self.assertEqual(code, 0, printed)

        printed, code = run_doxo(["search", NAME], self.review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(sorted(hosts), sorted(["api.openalex.org", "api.semanticscholar.org",
                                                "api.core.ac.uk", "export.arxiv.org"]),
                         "doxo search stopped, or asked something other than the four sources")
        rows = (self.review.search(NAME) / "hits.tsv").read_text().splitlines()
        self.assertEqual([row.split("\t")[0] for row in rows[1:]],
                         ["openalex", "semanticscholar", "core", "arxiv"])

    def test_the_command_creates_no_file_beyond_the_definition(self):
        run_doxo(["new-search", ONE], self.review.root, offline)

        self.assertEqual(sorted(path.name for path in self.review.search(NAME).iterdir()), ["search.toml"])

    def test_the_review_still_agrees_with_itself_afterwards(self):
        """`doxo check` is the gate a run ends on, so a Search from nothing but queries must be a whole one."""
        run_doxo(["new-search", ONE], self.review.root, offline)

        printed, code = run_doxo(["check"], self.review.root, offline)

        self.assertEqual(code, 0, printed)


class WritesTheLineTheSourcesAreAsked(unittest.TestCase):
    """The family holds the query as typed, which is the form `doxo search` translates per **Source**.

    A block of three strings written out by the command would pass a test that only read the file back, and
    would tell the researcher nothing about their own words. So the strings each **Source** is sent are the
    proof, and `from_year` is asked with them.
    """

    QUERY = '("large language model" OR LLM) AND "equity research" NOT blog'

    def setUp(self):
        self.review = throwaway_review(self)
        self.asked = {}

        def serve(request):
            self.asked[request.url.split("/")[2]] = request.params
            return empty(request)

        printed, code = run_doxo(["new-search", self.QUERY], self.review.root, offline)
        self.assertEqual(code, 0, printed)
        printed, code = run_doxo(["search", NAME], self.review.root, serve)
        self.assertEqual(code, 0, printed)

    def test_the_written_line_is_translated_for_every_source(self):
        self.assertEqual(self.asked["api.openalex.org"]["search"], self.QUERY)
        self.assertEqual(self.asked["api.core.ac.uk"]["q"],
                         f"({self.QUERY}) AND yearPublished>={DAY.year - 10}")
        self.assertEqual(self.asked["api.semanticscholar.org"]["query"],
                         '"large language model" LLM "equity research"')
        self.assertEqual(self.asked["export.arxiv.org"]["search_query"],
                         '(all:"large language model" OR all:LLM) AND all:"equity research" '
                         "ANDNOT all:blog")

    def test_the_start_year_goes_with_it(self):
        self.assertEqual(self.asked["api.openalex.org"]["filter"],
                         f"from_publication_date:{DAY.year - 10}-01-01")
        self.assertEqual(self.asked["api.semanticscholar.org"]["year"], f"{DAY.year - 10}-")


class WritesWhatIsTyped(unittest.TestCase):
    """The query line survives the file whatever quoting it holds, and `doxo search` runs on the result.

    Each case is the one a researcher can actually type, and each takes a different branch of the command's
    writing: plain words and an apostrophe alone go in double quotes, a double quote goes in single quotes,
    and both together, or a control character at all, go in escapes. Only the last group can be written
    wrongly -- a raw newline in a one-line TOML string, or a character beyond the Basic Plane as the pair of
    surrogates JSON escapes to by default -- and `tomllib`, which is what `doxo search` reads the definition
    with, is what refuses them (found by the reviewer bot on this command).
    """

    CASES = (
        ("plain words", "large language model analyst report"),
        ("a double quote", '("large language model" OR LLM) AND "equity research"'),
        ("an apostrophe and no double quote", "analysts' forecasts for a bank's capital"),
        ("both quote kinds", 'says "both" and an apostrophe\'s too'),
        ("a line break, as a pasted query holds", "bank\nAND capital"),
        ("a carriage return", "bank\rAND capital"),
        ("a tab", "bank\tAND capital"),
        ("a character beyond the Basic Plane, and both quote kinds", '"bank" analyst\'s \U0001F4C8'),
        ("a delete", "bank\x7fAND capital"),
        ("a backslash", "C:\\ equity OR C++"),
        ("an accented word", "équité research analyst"),
    )

    def definition(self):
        """One **Search** of all of them, read back with the parser the stages use."""
        review = throwaway_review(self)

        printed, code = run_doxo(["new-search", *[query for _, query in self.CASES]], review.root, offline)

        self.assertEqual(code, 0, printed)
        return review, tomllib.loads((review.search(NAME) / "search.toml").read_text())

    def test_each_query_comes_back_as_it_was_typed(self):
        _, definition = self.definition()

        self.assertEqual([block["query"] for block in definition["queries"].values()],
                         [query for _, query in self.CASES])

    def test_each_family_is_numbered_before_its_words(self):
        """Two queries of the same shape still get two blocks: the number is what makes a family unique."""
        _, definition = self.definition()

        self.assertEqual(list(definition["queries"]),
                         ["Q1_large_language_model", "Q2_large_language_model",
                          "Q3_analysts_forecasts_for", "Q4_says_both_an", "Q5_bank_capital",
                          "Q6_bank_capital", "Q7_bank_capital", "Q8_bank_analyst_s", "Q9_bank_capital",
                          "Q10_c_equity_c", "Q11_quit_research_analyst"])

    def test_doxo_search_runs_on_a_definition_holding_every_one(self):
        review, _ = self.definition()
        rows = []

        def serve(request):
            rows.append(request.url.split("/")[2])
            return empty(request)

        printed, code = run_doxo(["search", NAME], review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(len(rows), 4 * len(self.CASES), "one request per Source and family")
        hits = (review.search(NAME) / "hits.tsv").read_text().splitlines()
        self.assertEqual(len(hits) - 1, 4 * len(self.CASES), "one hits row per Source and family")


class CopiesThePreviousSearch(unittest.TestCase):
    """A researcher's second **Search** changes the queries, not the settings (bautheac/doxo#154, story 37).

    The latest **Search** the **Review** holds, by folder name, lends the new one its start year, its seeds, its
    `[topic_rule]` and its `[agreement]` sample: a project answers those once, and a researcher who retypes them
    retypes them wrong. The tag, the log and the queries are the new **Search**'s own, from today and from the
    arguments. Each case runs the command and reads the file back with the parser the stages use; the ones that
    are about what a **Source** is asked run `doxo search` over the result.
    """

    def written(self, review):
        return tomllib.loads((review.search(NAME) / "search.toml").read_text(encoding="utf-8"))

    def test_the_settings_the_previous_search_holds_are_copied(self):
        review = throwaway_review(self, PREVIOUS)
        held = tomllib.loads(DEFINITION.read_text(encoding="utf-8"))

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 0, printed)
        written = self.written(review)
        for key in ("from_year", "semantic_scholar_seeds", "topic_rule", "agreement"):
            with self.subTest(key=key):
                self.assertEqual(written[key], held[key], f"[{key}] did not come from the earlier Search")

    def test_the_tag_the_log_and_the_queries_stay_the_new_ones(self):
        review = throwaway_review(self, PREVIOUS)

        printed, code = run_doxo(["new-search", ONE, ANOTHER], review.root, offline)

        self.assertEqual(code, 0, printed)
        written = self.written(review)
        self.assertEqual(written["tag"], f"lit-search-{DAY.isoformat()}")
        self.assertEqual(written["log"], LOG)
        self.assertEqual([(name, block["query"]) for name, block in written["queries"].items()],
                         [("Q1_large_language_model", ONE), ("Q2_equity_research_sell", ANOTHER)])

    def test_the_copied_start_year_is_the_one_the_sources_are_asked(self):
        """The point of copying `from_year` is the year the next run searches from, so it is asked there."""
        review = throwaway_review(self, PREVIOUS)
        asked = {}

        def serve(request):
            asked[request.url.split("/")[2]] = request.params
            return empty(request)

        printed, code = run_doxo(["new-search", ONE], review.root, offline)
        self.assertEqual(code, 0, printed)
        printed, code = run_doxo(["search", NAME], review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked["api.openalex.org"]["filter"], "from_publication_date:2018-01-01")
        self.assertEqual(asked["api.semanticscholar.org"]["year"], "2018-")
        self.assertIn("yearPublished>=2018", asked["api.core.ac.uk"]["q"])

    def test_the_latest_search_by_folder_name_is_the_one_it_copies(self):
        """Latest means latest by name, not most recently touched: the later folder is written first here."""
        review = throwaway_review(self, "search-2026-03-01", "search-2026-03-02")
        (review.search("search-2026-03-02") / "search.toml").write_text(earlier(2011, ["W0009"]))
        (review.search("search-2026-03-01") / "search.toml").write_text(earlier(1999, ["W0001"]))

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 0, printed)
        written = self.written(review)
        self.assertEqual(written["from_year"], 2011, "the copy came from a Search other than the latest name")
        self.assertEqual(written["semantic_scholar_seeds"], ["W0009"])

    def test_the_copy_asks_no_source_and_never_waits_for_input(self):
        review = throwaway_review(self, PREVIOUS)
        asked = []

        printed, code = run_doxo(["new-search", ONE], review.root, refused(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, [], "reading the earlier Search asked a Source something")

    def test_a_first_search_still_takes_the_defaults(self):
        """Nothing about the first **Search** of a **Review** changes: there is no name to copy from."""
        review = throwaway_review(self)

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 0, printed)
        written = self.written(review)
        self.assertEqual(written["from_year"], DAY.year - 10)
        self.assertEqual(written["semantic_scholar_seeds"], [])
        self.assertNotIn("topic_rule", written, "a ruleless first Search gained a topic rule")
        self.assertNotIn("agreement", written, "a Search with no second screener gained a sample")

    def test_a_previous_search_without_a_rule_or_a_sample_lends_only_what_it_holds(self):
        review = throwaway_review(self, PREVIOUS)
        (review.search(PREVIOUS) / "search.toml").write_text(earlier(2020, ["W0001", "W0002"]))

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 0, printed)
        written = self.written(review)
        self.assertEqual(written["from_year"], 2020)
        self.assertEqual(written["semantic_scholar_seeds"], ["W0001", "W0002"])
        self.assertNotIn("topic_rule", written)
        self.assertNotIn("agreement", written)

    def test_an_empty_rule_or_sample_lends_no_block_at_all(self):
        """An empty `[topic_rule]` means the same **Search** as none, and `doxo snowball` stops on a key it lacks."""
        review = throwaway_review(self, PREVIOUS)
        (review.search(PREVIOUS) / "search.toml").write_text(earlier(2020) + "\n[topic_rule]\n\n[agreement]\n")

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 0, printed)
        written = self.written(review)
        self.assertEqual(written["from_year"], 2020, "a table nobody filled stopped the settings coming over")
        self.assertNotIn("topic_rule", written, "an empty table was carried over as a rule")
        self.assertNotIn("agreement", written, "an empty table was carried over as a sample")

    def test_a_field_that_is_not_the_table_it_mimics_stops_naming_it(self):
        """`topic_rule = "none"` reads like the word `doxo snowball` records for a ruleless Search; it is not."""
        review = throwaway_review(self, PREVIOUS)
        (review.search(PREVIOUS) / "search.toml").write_text(
            earlier(2020).replace("semantic_scholar_seeds = []",
                                  'semantic_scholar_seeds = []\ntopic_rule = "none"'))

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("topic_rule", printed)
        self.assertIn("search.toml", printed)
        self.assertIn("not written", printed)
        self.assertFalse(review.search(NAME).exists(), "a stopped run reserved the Search folder")

    def test_a_copied_rule_comes_back_as_it_was_held_and_doxo_search_runs_on_it(self):
        """The copy goes through the command's own escaper, so a value needing escapes survives it.

        Re-emitting the earlier file's text would be the easy way to write a definition no stage can read: a raw
        DEL is what `tomllib` refuses. Two escapers in this package hold that lesson now, this one and
        `doxo init`'s, and one shared writer is filed as bautheac/doxo#235.
        """
        review = throwaway_review(self, PREVIOUS)
        (review.search(PREVIOUS) / "search.toml").write_text(HARD, encoding="utf-8")
        rows = []

        def serve(request):
            rows.append(request.url.split("/")[2])
            return empty(request)

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 0, f"{printed}: the copied rule left a definition doxo cannot read")
        written = self.written(review)
        self.assertEqual(written["topic_rule"], tomllib.loads(HARD)["topic_rule"])
        self.assertEqual(written["semantic_scholar_seeds"], ["W0035", "W1141"])

        printed, code = run_doxo(["search", NAME], review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(len(rows), 4, "one request per Source for the new family")

    def test_a_copied_field_doxo_cannot_write_stops_naming_it_and_makes_no_folder(self):
        review = throwaway_review(self, PREVIOUS)
        (review.search(PREVIOUS) / "search.toml").write_text(
            earlier(2020).replace("from_year = 2020", "from_year = 2020-05-06"))

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("from_year", printed)
        self.assertIn(PREVIOUS, printed)
        self.assertFalse(review.search(NAME).exists(), "a stopped run reserved the Search folder")

    def test_an_earlier_search_with_no_definition_stops_naming_it(self):
        """A **Search** doxo cannot read is not an excuse for inventing settings: the run stops and says so."""
        review = throwaway_review(self, PREVIOUS)
        (review.search(PREVIOUS) / "search.toml").unlink()

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn(PREVIOUS, printed)
        self.assertIn("search.toml", printed)
        self.assertEqual(list(review.searches.iterdir()), [review.search(PREVIOUS)],
                         "a run that copied nothing made a folder anyway")

    def test_the_search_it_copies_from_is_left_as_it_was(self):
        review = throwaway_review(self, PREVIOUS)
        before = tree(review.search(PREVIOUS))

        printed, code = run_doxo(["new-search", ONE], review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual(tree(review.search(PREVIOUS)), before, "the earlier Search was rewritten")
        self.assertEqual(sorted(path.name for path in review.search(NAME).iterdir()), ["search.toml"])


class KeepsWhatTheReviewHas(unittest.TestCase):
    """A new Search never costs a researcher an old one, and never reaches outside the Review."""

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.before = tree(self.review.root)
        self.asked = []

        printed, code = run_doxo(["new-search", ONE], self.review.root, refused(self.asked))
        self.printed, self.code = printed, code

    def test_a_folder_that_is_already_a_search_stops_and_writes_nothing(self):
        self.assertEqual(self.code, 1, self.printed)
        self.assertIn(NAME, self.printed)
        self.assertIn("not written", self.printed)
        self.assertEqual(tree(self.review.root), self.before, "the run changed the Review")

    def test_the_stopped_run_asks_no_source(self):
        self.assertEqual(self.asked, [], "creating a Search asked a Source something")

    def test_the_existing_search_keeps_its_own_definition(self):
        kept = (self.review.search(NAME) / "search.toml").read_bytes()
        self.assertEqual(kept, DEFINITION.read_bytes(), "an existing Search lost its definition")


class NamesTheSearch(unittest.TestCase):
    def test_the_name_option_sets_the_folder(self):
        review = throwaway_review(self)

        printed, code = run_doxo(["new-search", "--name", "search-2030-01-02", ONE], review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertTrue((review.search("search-2030-01-02") / "search.toml").is_file())
        self.assertFalse(review.search(NAME).exists(), "the dated folder was made as well")

    def test_a_named_folder_still_takes_the_settings_of_the_latest_search(self):
        """`--name` moves the folder, nothing else: the copy and today's tag and log are unchanged by it."""
        review = throwaway_review(self, PREVIOUS)
        (review.search(PREVIOUS) / "search.toml").write_text(earlier(2011, ["W0007"]))

        printed, code = run_doxo(["new-search", "--name", "search-2030-01-02", ONE], review.root, offline)

        self.assertEqual(code, 0, printed)
        written = tomllib.loads((review.search("search-2030-01-02") / "search.toml").read_text())
        self.assertEqual(written["from_year"], 2011)
        self.assertEqual(written["semantic_scholar_seeds"], ["W0007"])
        self.assertEqual(written["tag"], f"lit-search-{DAY.isoformat()}")
        self.assertEqual(written["log"], LOG)

    def test_a_name_that_is_not_a_search_name_stops_with_one_line(self):
        for bad in ("pilot", "search-2030/inside", "search-../escape"):
            with self.subTest(name=bad):
                review = throwaway_review(self)

                printed, code = run_doxo(["new-search", "--name", bad, ONE], review.root, offline)

                self.assertEqual(code, 1, printed)
                self.assertIn("--name", printed)
                self.assertEqual(list(review.searches.iterdir()), [], "the run left a folder behind")

    def test_no_query_is_answered_with_the_usage_line(self):
        review = throwaway_review(self)

        printed, code = run_doxo(["new-search"], review.root, offline)

        self.assertEqual(code, 2, printed)
        self.assertIn("usage: doxo new-search", printed)
        self.assertIn("<query>", printed)
        self.assertEqual(tree(review.root), {"doxo.toml": review.config.read_bytes()},
                         "asking for the usage made a Search anyway")

    def test_a_review_with_no_config_stops_before_writing(self):
        bare = throwaway_review(self, no_config=True)

        printed, code = run_doxo(["new-search", ONE], bare.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("doxo.toml", printed)
        self.assertEqual(list(bare.searches.iterdir()), [])


class FromWhereTheResearcherStands(unittest.TestCase):
    def test_a_subfolder_of_the_review_is_still_the_same_review(self):
        """doxo finds its Review by walking up, so a run from inside the searches folder belongs here too."""
        review = throwaway_review(self)

        printed, code = run_doxo(["new-search", ONE], review.searches, offline)

        self.assertEqual(code, 0, printed)
        self.assertTrue((review.search(NAME) / "search.toml").is_file(),
                        f"running from the searches folder wrote nothing there: {printed}")



if __name__ == "__main__":
    unittest.main()
