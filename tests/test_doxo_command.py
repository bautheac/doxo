"""The `doxo` command, run in-process the way a researcher runs it, with the network faked."""
import importlib, os, sys, tomllib, unittest, urllib.request
from unittest import mock

from fake_network import DEFINITION, REVIEW_CONFIG, ROOT, faked, offline, run_doxo, throwaway_review


class Version(unittest.TestCase):
    def test_version_prints_the_package_version(self):
        """Against `pyproject.toml`, not a literal.

        `doxo --version` is what a search log records as the version that produced committed data, so the
        two must agree. A hard-coded number would make every release edit a test, and would pass on a day
        when they had drifted apart -- which is the mistake worth catching.
        """
        declared = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
        printed, code = run_doxo(["--version"], serve=offline)
        self.assertEqual(code, 0)
        self.assertEqual(printed.strip(), f"doxo {declared}")


class Help(unittest.TestCase):
    def test_help_prints_the_purpose_of_the_command(self):
        printed, code = run_doxo(["--help"], serve=offline)
        self.assertEqual(code, 0)
        self.assertIn("usage: doxo", printed)
        # argparse wraps the help at its own width, so the sentence is read back unwrapped.
        self.assertIn("the stages in stage order, and the setup commands around them", " ".join(printed.split()))

    def test_a_bare_doxo_asks_for_a_stage(self):
        printed, code = run_doxo([], serve=offline)
        self.assertEqual(code, 2)
        self.assertIn("the following arguments are required: <stage>", printed)

    def test_a_stage_doxo_does_not_have_is_named(self):
        printed, code = run_doxo(["bogus"], serve=offline)
        self.assertEqual(code, 2)
        self.assertIn("no command bogus", printed)

    def test_a_misspelt_setup_command_names_both_lists(self):
        """`inits` is a stage-less word, and a line that only knows the stages sends the reader nowhere.

        Listing the setup commands under their own heading is worth nothing to someone who mistyped one if
        the answer they get says no stage of that name exists, as if the list they wanted did not.
        """
        printed, code = run_doxo(["inits"], serve=offline)

        self.assertEqual(code, 2, printed)
        line = " ".join(printed.split())
        self.assertIn("no command inits", line)
        self.assertIn("stages", line, f"the one line never points at the stages: {line}")
        self.assertIn("setup commands", line, f"the one line never points at the setup commands: {line}")


class WorkingDirectory(unittest.TestCase):
    """A run happens where the researcher stands, and only while it lasts."""

    def test_the_run_from_inside_a_review_leaves_the_test_standing_where_it_was(self):
        review = throwaway_review(self, "search-2026-12-10")
        standing = os.getcwd()
        printed, code = run_doxo(["--version"], review.search("search-2026-12-10"), serve=offline)
        self.assertEqual(code, 0)
        self.assertEqual(os.getcwd(), standing)


class Network(unittest.TestCase):
    """The offline world a run works in: faked(serve) is what run_doxo installs around the command.

    The stages that ask a source come in later tickets, so this proves the world itself: an
    unanswered request fails, `requests` cannot be imported, nothing stays faked after a run, and
    the help comes back at the width the assertions were written against.
    """

    def test_a_request_with_no_answer_fails_a_run(self):
        with self.assertRaises(AssertionError) as stopped:
            with faked(offline):
                urllib.request.urlopen("https://sources.example/no-answer")
        self.assertIn("unexpected request to https://sources.example/no-answer", str(stopped.exception))

    def test_requests_cannot_reach_the_network(self):
        with faked(offline):
            self.assertIn("requests", sys.modules)  # blocked by the fake, not by absence
            with self.assertRaises(ImportError):
                importlib.import_module("requests")

    def test_the_run_leaves_nothing_faked_behind(self):
        printed, code = run_doxo(["--version"], serve=offline)
        self.assertEqual(code, 0)
        self.assertNotIn("pypdf", sys.modules)
        self.assertNotIn("requests", sys.modules)

    def test_the_help_a_run_prints_does_not_depend_on_the_terminal(self):
        """The width a run prints at is the one CI gets, not the one the suite was launched from.

        A GitHub runner has no terminal, so argparse takes shutil's 80x24 fallback; a person's shell and an
        agent's are attached to a pty of whatever width it happens to be, and an exported COLUMNS is read
        ahead of that. The same untouched tree therefore failed eleven help assertions at 42 columns and
        passed at 80, which is why the help the stage tests quote is read back at one width: without the
        pin, a local run and CI prove different things.
        """
        with mock.patch.dict(os.environ, {"COLUMNS": "42", "LINES": "24"}):
            narrow, code = run_doxo(["snowball", "--help"], serve=offline)
        with mock.patch.dict(os.environ, {"COLUMNS": "120", "LINES": "24"}):
            wide, _ = run_doxo(["snowball", "--help"], serve=offline)

        self.assertEqual(code, 0, narrow)
        self.assertEqual(narrow, wide, "the help a run prints changed with the width of the terminal")
        self.assertIn("usage: doxo snowball [-h] [--retry-not-held] <search> <round> <seed file>", narrow,
                      "a run does not print at the width CI sees, where the usage line fits on one row")

    def test_the_width_a_run_prints_at_does_not_outlast_the_run(self):
        found = {name: os.environ.get(name) for name in ("COLUMNS", "LINES")}

        run_doxo(["--help"], serve=offline)

        self.assertEqual({name: os.environ.get(name) for name in found}, found,
                         "the width a run pins for its help is left set afterwards")


class ThrowawayReview(unittest.TestCase):
    """The one fixture every stage test builds its Review with."""

    def fields(self, review):
        return tomllib.loads(review.config.read_text())

    def test_the_review_is_the_shape_the_spec_gives(self):
        review = throwaway_review(self, "search-2026-12-10", "search-2027-01-05")
        self.assertEqual(self.fields(review), REVIEW_CONFIG)
        # The relative fields of the config are this Review's folders, and the folders are there.
        self.assertEqual(review.searches, review.root / "docs/research")
        self.assertEqual(review.bibliography, review.root / "docs/research/references.bib")
        self.assertEqual((review.collection, review.format), ("Digital Financial Analyst", 1))
        self.assertTrue(review.bibliography.parent.is_dir())
        self.assertFalse(review.bibliography.exists())
        for name in ("search-2026-12-10", "search-2027-01-05"):
            self.assertEqual((review.search(name) / "search.toml").read_bytes(), DEFINITION.read_bytes())

    def test_the_caller_overrides_a_field(self):
        review = throwaway_review(self, "search-a", format=2, collection="Other", searches="papers")
        self.assertEqual(self.fields(review), {**REVIEW_CONFIG, "format": 2, "collection": "Other",
                                              "searches": "papers"})
        self.assertEqual(review.searches, review.root / "papers")
        self.assertEqual((review.search("search-a") / "search.toml").read_bytes(), DEFINITION.read_bytes())

    def test_a_field_can_be_left_out(self):
        review = throwaway_review(self, "search-a", collection=None)
        self.assertNotIn("collection", self.fields(review))
        self.assertTrue(review.search("search-a").is_dir())

    def test_a_field_doxo_does_not_know_can_be_written(self):
        review = throwaway_review(self, "search-a", collection_name="Test")
        self.assertEqual(self.fields(review)["collection_name"], "Test")

    def test_the_config_can_be_absent(self):
        review = throwaway_review(self, "search-a", no_config=True)
        self.assertFalse(review.config.exists())
        self.assertTrue(review.search("search-a").is_dir())


if __name__ == "__main__":
    unittest.main()

