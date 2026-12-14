"""`doxo search` skips a **Source** whose key is not set, rather than stopping the run.

A researcher starts with the Sources that need no signup, so a key never set costs that **Source** alone:
one warning line naming the variable, no request to it, and a `skipped:<variable>` row of `hits.tsv` so
the coverage the **Search** reports stays honest. See bautheac/doxo#154.

Every test runs the command on a throwaway **Review** with the network faked, and reads back what a
researcher and an auditor would read: the printed lines, the exit code, the Sources the run reached, and
the bytes of `hits.tsv` and `records.jsonl`.
"""
import unittest

import test_search
from fake_network import (ENV, credentials_home, offline, run_doxo, throwaway_review, work, write)
from test_credentials import refused, tree, unset
from test_sources_off import empty_answers, sources_asked

NAME = test_search.NAME
ONE = test_search.ONE
TWO = ONE + '\n[queries.Q2_beta]\nquery = "beta"\n'

# A query family is a TOML table key, and a quoted key may hold a space. `hits.tsv` separates its columns
# with tabs, so a name like this one survives the file and has to survive the reader of it too.
SPACED = '''tag = "lit-search-golden"
log = "docs/research/search-log-golden.md"
from_year = 2018
semantic_scholar_seeds = []

[queries."Q1 alpha"]
boolean = '"alpha"'
plain = "alpha"
arxiv = 'ti:alpha'
'''
SPACED_PAIR = SPACED + '''
[queries."Q1 beta"]
boolean = '"beta"'
plain = "beta"
arxiv = 'ti:beta'
'''


def review_with(case, definition=ONE, **fields):
    """A throwaway **Review** whose one Search is defined by `definition`, its doxo.toml by `fields`."""
    review = throwaway_review(case, NAME, **fields)
    (review.search(NAME) / "search.toml").write_text(definition)
    return review


def search(case, *words, **fields):
    """Run `doxo search` on such a **Review**, answering every Source with no hits.

    Returns the **Review**, what the run printed, its exit code, and the Sources it asked, in the order it
    first asked one. A host outside the four raises rather than passing unnoticed.
    """
    review = review_with(case, **fields)
    asked = []

    printed, code = run_doxo(["search", *words], review.root, empty_answers(asked))
    return review, printed, code, sources_asked(asked)


class KeylessSourceIsSkipped(unittest.TestCase):
    """A **Source** with no key set is skipped, warned about, and recorded."""

    def test_a_missing_openalex_key_skips_openalex_alone(self):
        with unset("openalex_api_key"):
            review, printed, code, asked = search(self, NAME)

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, ["semanticscholar", "core", "arxiv"], "the keyless Source was asked anyway")
        self.assertEqual(printed.splitlines(), [
            "skipped openalex: no openalex_api_key environment variable is set",
            "semanticscholar Q1_alpha 200 0 0", "core Q1_alpha 200 0 0", "arxiv Q1_alpha 200 None 0"])
        self.assertEqual((review.search(NAME) / "hits.tsv").read_text().splitlines(), [
            "source\tquery\thttp\thits_reported\trecords_kept",
            "openalex\tQ1_alpha\tskipped:openalex_api_key\tNone\t0",
            "semanticscholar\tQ1_alpha\t200\t0\t0", "core\tQ1_alpha\t200\t0\t0",
            "arxiv\tQ1_alpha\t200\tNone\t0"])

    def test_a_missing_core_key_skips_core_alone(self):
        with unset("core_api_key"):
            review, printed, code, asked = search(self, NAME)

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, ["openalex", "semanticscholar", "arxiv"], "the keyless Source was asked anyway")
        self.assertEqual(printed.splitlines(), [
            "skipped core: no core_api_key environment variable is set",
            "openalex Q1_alpha 200 0 0", "semanticscholar Q1_alpha 200 0 0", "arxiv Q1_alpha 200 None 0"])
        self.assertEqual((review.search(NAME) / "hits.tsv").read_text().splitlines(), [
            "source\tquery\thttp\thits_reported\trecords_kept",
            "openalex\tQ1_alpha\t200\t0\t0", "semanticscholar\tQ1_alpha\t200\t0\t0",
            "core\tQ1_alpha\tskipped:core_api_key\tNone\t0", "arxiv\tQ1_alpha\t200\tNone\t0"])

    def test_the_free_sources_answer_when_both_keys_are_missing(self):
        """The researcher who signs up for nothing still gets a seed search, and two warnings."""
        with unset("openalex_api_key", "core_api_key"):
            review, printed, code, asked = search(self, NAME)

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, ["semanticscholar", "arxiv"])
        self.assertEqual(printed.splitlines(), [
            "skipped openalex: no openalex_api_key environment variable is set",
            "skipped core: no core_api_key environment variable is set",
            "semanticscholar Q1_alpha 200 0 0", "arxiv Q1_alpha 200 None 0"])
        self.assertEqual((review.search(NAME) / "records.jsonl").read_text(), "")

    def test_one_warning_line_names_a_source_whose_several_families_were_skipped(self):
        """The warning is per Source, the row per query family: a warning per pair would bury the run."""
        with unset("openalex_api_key"):
            review, printed, code, _ = search(self, NAME, definition=TWO)

        self.assertEqual(code, 0, printed)
        self.assertEqual([line for line in printed.splitlines() if line.startswith("skipped")],
                         ["skipped openalex: no openalex_api_key environment variable is set"])
        self.assertEqual([row for row in (review.search(NAME) / "hits.tsv").read_text().splitlines()
                          if "skipped" in row],
                         ["openalex\tQ1_alpha\tskipped:openalex_api_key\tNone\t0",
                          "openalex\tQ2_beta\tskipped:openalex_api_key\tNone\t0"])

    def test_a_key_set_later_appends_its_row_and_keeps_the_skipped_one(self):
        """The skip is not rewritten when the key arrives: the rerun adds its row beside it."""
        review = review_with(self)
        with unset("openalex_api_key"):
            run_doxo(["search", NAME], review.root, empty_answers([]))
        run_doxo(["search", NAME, "openalex:Q1_alpha"], review.root, empty_answers([]))

        self.assertEqual((review.search(NAME) / "hits.tsv").read_text().splitlines(), [
            "source\tquery\thttp\thits_reported\trecords_kept",
            "openalex\tQ1_alpha\tskipped:openalex_api_key\tNone\t0",
            "semanticscholar\tQ1_alpha\t200\t0\t0", "core\tQ1_alpha\t200\t0\t0",
            "arxiv\tQ1_alpha\t200\tNone\t0", "openalex\tQ1_alpha\t200\t0\t0"])


class NothingLeftToAsk(unittest.TestCase):
    """A run whose every Source is keyless stops with one line, rather than writing an empty Search."""

    def test_a_review_of_keyless_sources_alone_stops_and_writes_nothing(self):
        """The free Sources are off in doxo.toml and neither of the two has a key: nothing is left to ask."""
        review = review_with(self, sources=["openalex", "core"])
        folder = review.search(NAME)
        (folder / "records.jsonl").write_text("an earlier record\n")
        (folder / "hits.tsv").write_text("an earlier row\n")
        before = tree(review.root)
        asked = []

        with credentials_home() as keys_file:  # the path the stop line names is this run's own folder
            with unset("openalex_api_key", "core_api_key"):
                printed, code = run_doxo(["search", NAME], review.root, refused(asked))

        self.assertEqual(code, 1, printed)
        # The words are #158's: a credential can now come from a file as well, so the line that says what to
        # set names both places. The stop, the code, the untouched files and the skipped asks are #162's claim.
        self.assertEqual(printed.splitlines(), [
            f'no openalex_api_key and core_api_key set: write them into {keys_file} as '
            '`name = "value"`, or set them in the environment, so nothing was written'])
        self.assertEqual(asked, [], "a Source with no key was asked anyway")
        self.assertEqual(tree(review.root), before, "a run with nothing to ask wrote into the Review")

    def test_rerunning_a_keyless_source_stops_and_writes_nothing(self):
        """A source:query asks one Source, so its missing key leaves the same nothing to ask."""
        review = review_with(self)
        folder = review.search(NAME)
        (folder / "records.jsonl").write_text("an earlier record\n")
        (folder / "hits.tsv").write_text("an earlier row\n")
        before = tree(review.root)
        asked = []

        with credentials_home() as keys_file:
            with unset("openalex_api_key"):
                printed, code = run_doxo(["search", NAME, "openalex:Q1_alpha"], review.root, refused(asked))

        self.assertEqual(code, 1, printed)
        self.assertIn("openalex_api_key", printed)
        self.assertEqual(printed.splitlines(), [
            f'no openalex_api_key set: write it into {keys_file} as `name = "value"`, or set it '
            'in the environment, so nothing was written'])
        self.assertEqual(asked, [], "the rerun asked a Source with no key")
        self.assertEqual(tree(review.root), before, "a refused rerun rewrote the Search's files")


class OffAndKeyless(unittest.TestCase):
    """A Source the **Review** turned off is not a skip: the two answers stay apart in the record."""

    def test_a_turned_off_source_is_neither_warned_of_nor_recorded(self):
        """The key is missing too, and that is beside the point: the Review already said it wants nothing."""
        review = review_with(self, sources=["semanticscholar", "core"])
        asked = []

        with unset("openalex_api_key"):
            printed, code = run_doxo(["search", NAME], review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(sources_asked(asked), ["semanticscholar", "core"])
        self.assertNotIn("openalex", printed)
        self.assertNotIn("openalex", (review.search(NAME) / "hits.tsv").read_text())


class ValuesStayOut(unittest.TestCase):
    """A skip says which variable is missing and never what any other variable holds."""

    def test_no_key_value_is_printed_or_written_by_a_skipping_run(self):
        review = review_with(self)
        asked = []

        with unset("openalex_api_key"):
            printed, code = run_doxo(["search", NAME], review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        written = printed + (review.search(NAME) / "hits.tsv").read_text()
        written += (review.search(NAME) / "records.jsonl").read_text()
        for value in ENV.values():
            self.assertNotIn(value, written, "a skip put a value in the Search's output")


class OtherStagesStillStop(unittest.TestCase):
    """The skip belongs to `doxo search` alone: a stage whose job needs a key still stops for it."""

    def test_add_stops_for_the_core_key_that_search_skips_around(self):
        review = review_with(self)
        folder = review.search(NAME)
        write(folder / "works.jsonl", [{"id": "W0001", "title": "Title of W0001", "doi": "10.1/w0001"}])
        (folder / "screening_decisions.txt").write_text("1 inc I1\n")
        before = tree(review.root)
        asked = []

        with unset("core_api_key"):
            printed, code = run_doxo(["add", NAME], review.root, refused(asked))

        self.assertEqual(code, 1, printed)
        self.assertIn("core_api_key", printed)
        self.assertIn("environment", printed)
        self.assertEqual(asked, [], "doxo add asked a source with the key unset")
        self.assertEqual(tree(review.root), before, "doxo add wrote with the key unset")


class CheckerReportsTheSkip(unittest.TestCase):
    """`doxo check` reads the skip back out of `hits.tsv`, so the audit command sees the gap as well.

    The line is a report of what the **Search** covered, not a problem: a **Review** whose only gap is a
    **Source** the researcher never had a key for stays green, and a rerun that later got results settles it.
    """

    def test_check_names_the_skipped_source_the_query_and_the_variable_and_exits_zero(self):
        review = review_with(self)
        with unset("openalex_api_key"):
            run_doxo(["search", NAME], review.root, empty_answers([]))

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed.splitlines(), [
            f"coverage: {NAME} skipped openalex for Q1_alpha: no openalex_api_key environment variable is set",
            "search data consistent: 0 included works"])

    def test_a_source_skipped_under_every_family_is_named_with_all_of_them(self):
        review = review_with(self, definition=TWO)
        with unset("openalex_api_key", "core_api_key"):
            run_doxo(["search", NAME], review.root, empty_answers([]))

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual([line for line in printed.splitlines() if line.startswith("coverage:")],
                         [f"coverage: {NAME} skipped openalex for Q1_alpha, Q2_beta: "
                          "no openalex_api_key environment variable is set",
                          f"coverage: {NAME} skipped core for Q1_alpha, Q2_beta: "
                          "no core_api_key environment variable is set"])

    def test_a_query_family_whose_name_holds_a_space_is_still_reported(self):
        """`hits.tsv` splits on tabs, and a quoted TOML key may hold a space: the row is not whitespace."""
        review = review_with(self, definition=SPACED)
        with unset("openalex_api_key"):
            run_doxo(["search", NAME], review.root, empty_answers([]))

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn(f"coverage: {NAME} skipped openalex for Q1 alpha: no openalex_api_key", printed)

    def test_two_families_sharing_their_first_word_are_both_named(self):
        """`Q1 alpha` and `Q1 beta` are two rows; read as whitespace they would be one family, `Q1`."""
        review = review_with(self, definition=SPACED_PAIR)
        with unset("openalex_api_key"):
            run_doxo(["search", NAME], review.root, empty_answers([]))

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual([line for line in printed.splitlines() if line.startswith("coverage:")],
                         [f"coverage: {NAME} skipped openalex for Q1 alpha, Q1 beta: "
                          "no openalex_api_key environment variable is set"])

    def test_a_rerun_that_answered_settles_the_coverage_line(self):
        """The skip row stays in the file as history, but the pair's last row is what the Search covers."""
        review = review_with(self)
        with unset("openalex_api_key"):
            run_doxo(["search", NAME], review.root, empty_answers([]))
        run_doxo(["search", NAME, "openalex:Q1_alpha"], review.root, empty_answers([]))

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "search data consistent: 0 included works\n"))

    def test_a_skip_does_not_hide_a_problem_or_turn_one_green(self):
        """Coverage rides along with the verdict: a real problem still exits 1, and says both."""
        review = review_with(self)
        with unset("openalex_api_key"):
            run_doxo(["search", NAME], review.root, empty_answers([]))
        write(review.search(NAME) / "included.jsonl", [work("W0001"), work("W0001", title="Another")])

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn(f"coverage: {NAME} skipped openalex for Q1_alpha", printed)
        self.assertIn("included.jsonl: ID W0001 appears 2 times", printed)


class CheckerStaysSilentWithoutASkip(unittest.TestCase):
    """A **Search** that asked everything it could prints no coverage line at all."""

    def test_a_whole_run_with_every_key_says_nothing_about_coverage(self):
        review = review_with(self)
        run_doxo(["search", NAME], review.root, empty_answers([]))

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "search data consistent: 0 included works\n"))


if __name__ == "__main__":
    unittest.main()
