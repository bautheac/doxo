"""The Review config: found by walking up, read, validated. Proven through `doxo check`, the first
stage to read it, because that is the seam a researcher uses.

A config error stops the stage before it reads a data file or asks anything, so each test here runs
on a Review whose data files are absent or unreadable: the config's own message is all the command
can say, and anything else it printed or wrote is a failure.
"""
import unittest

from fake_network import offline, run_doxo, throwaway_review


def tree(root):
    """Every file under root, with its bytes: what a run must leave untouched on a config error."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class Found(unittest.TestCase):
    """Where doxo.toml is, and what it points at."""

    def test_a_review_whose_searches_folder_is_not_docs_research_is_checked_where_it_is(self):
        review = throwaway_review(self, "search-a", searches="papers", bibliography="papers/library.bib")
        review.bibliography.write_text("")

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 0)
        self.assertEqual(printed, "search data consistent: 0 included works\n")

    def test_the_config_is_found_from_a_folder_deep_inside_the_review(self):
        review = throwaway_review(self, "search-a")
        nested = review.search("search-a") / "fulltext"
        nested.mkdir()
        review.bibliography.write_text("")

        printed, code = run_doxo(["check"], nested, serve=offline)

        self.assertEqual(code, 0)
        self.assertEqual(printed, "search data consistent: 0 included works\n")


def unreadable_data(review):
    """Data the checker could not get through, so a run that survives it read the config first.

    The bibliography is left absent, as the helper leaves it: the checker opens it, so a run that read
    data before the config would raise instead of naming what is wrong with the file.
    """
    (review.searches / "search-a" / "included.jsonl").write_text("{ no such thing\n")


class ConfigErrors(unittest.TestCase):
    """Every way a doxo.toml can be wrong: one line saying so, nothing written, no request made."""

    def assert_stops(self, review, expected):
        before = tree(review.root)
        printed, code = run_doxo(["check"], review.root, serve=offline)
        self.assertEqual(printed.splitlines(), [expected], "a config error prints one line, only that")
        self.assertEqual(code, 1)
        self.assertEqual(tree(review.root), before)

    def test_no_config_names_the_file_it_looked_for(self):
        review = throwaway_review(self, "search-a", no_config=True)
        unreadable_data(review)

        self.assert_stops(review, f"no doxo.toml in {review.root} or any folder above it: "
                                  "write one at the root of the Review")

    def test_a_field_doxo_does_not_know_is_named(self):
        review = throwaway_review(self, "search-a", collection_name="Test")
        unreadable_data(review)

        self.assert_stops(review, f"{review.config} holds collection_name: a Review config holds "
                                  "format, searches, bibliography and collection")

    def test_a_missing_field_is_named(self):
        review = throwaway_review(self, "search-a", collection=None)
        unreadable_data(review)

        self.assert_stops(review, f"{review.config} lacks collection: a Review config holds format, "
                                  "searches, bibliography and collection")

    def test_every_missing_field_is_named_in_one_line(self):
        review = throwaway_review(self, "search-a", searches=None, collection="")
        unreadable_data(review)

        self.assert_stops(review, f"{review.config} lacks searches, collection: a Review config holds "
                                  "format, searches, bibliography and collection")

    def test_a_missing_format_says_what_this_doxo_reads_and_what_to_do(self):
        review = throwaway_review(self, "search-a", format=None)
        unreadable_data(review)

        self.assert_stops(review, f"{review.config} has no format: doxo reads format 1; add format = 1 "
                                  "to say how this Review's files are laid out")

    def test_a_format_this_doxo_does_not_read_names_the_format_found_and_to_pin(self):
        review = throwaway_review(self, "search-a", format=2)
        unreadable_data(review)

        self.assert_stops(review, f"{review.config} has format = 2: doxo reads format 1; "
                                  "pin a doxo version that reads format 2")

    def test_a_format_that_is_not_an_integer_is_named(self):
        review = throwaway_review(self, "search-a", format="1")
        unreadable_data(review)

        self.assert_stops(review, f'{review.config} has format = "1": doxo reads an integer')

    def test_a_field_that_is_not_text_is_named(self):
        review = throwaway_review(self, "search-a", collection=["Digital Financial Analyst"])
        unreadable_data(review)

        self.assert_stops(review, f'{review.config} has collection = ["Digital Financial Analyst"]: '
                                  "doxo reads a name")

    def assert_unreadable_file(self, review, contents):
        """A doxo.toml doxo cannot read at all: one line naming the file, exit 1, nothing written."""
        review.config.write_bytes(contents)
        before = tree(review.root)

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 1)
        self.assertEqual(len(printed.splitlines()), 1, printed)
        self.assertTrue(printed.startswith(f"{review.config}: "), printed)
        self.assertEqual(tree(review.root), before)

    def test_a_config_that_is_not_toml_names_the_file(self):
        review = throwaway_review(self, "search-a")
        unreadable_data(review)

        self.assert_unreadable_file(review, b"format = = 1\n")

    def test_a_config_that_is_not_utf8_names_the_file(self):
        """A file saved in another encoding is a config error, not a traceback out of the reader."""
        review = throwaway_review(self, "search-a")
        unreadable_data(review)

        self.assert_unreadable_file(review, b'collection = "caf\xe9"\nformat = 1\n'
                                           b'searches = "docs/research"\n'
                                           b'bibliography = "docs/research/references.bib"\n')

    def test_a_toml_date_where_an_integer_belongs_is_named(self):
        """TOML reads a bare date as a value JSON has no spelling for; the error must not crash on it."""
        review = throwaway_review(self, "search-a")
        unreadable_data(review)
        review.config.write_text('format = 2026-12-11\nsearches = "docs/research"\n'
                                 'bibliography = "docs/research/references.bib"\ncollection = "Test"\n')

        self.assert_stops(review, f'{review.config} has format = "2026-12-11": doxo reads an integer')

    def test_a_toml_date_where_text_belongs_is_named(self):
        review = throwaway_review(self, "search-a")
        unreadable_data(review)
        review.config.write_text('format = 1\nsearches = "docs/research"\n'
                                 'bibliography = "docs/research/references.bib"\ncollection = 2026-12-11\n')

        self.assert_stops(review, f'{review.config} has collection = "2026-12-11": doxo reads a name')


if __name__ == "__main__":
    unittest.main()
