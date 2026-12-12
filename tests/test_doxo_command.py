"""The `doxo` command, run in-process the way a researcher runs it, with the network faked."""
import importlib, os, sys, tomllib, unittest, urllib.request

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
        self.assertIn("one subcommand per stage, in stage order", " ".join(printed.split()))

    def test_a_bare_doxo_asks_for_a_stage(self):
        printed, code = run_doxo([], serve=offline)
        self.assertEqual(code, 2)
        self.assertIn("the following arguments are required: <stage>", printed)

    def test_a_stage_doxo_does_not_have_is_named(self):
        printed, code = run_doxo(["bogus"], serve=offline)
        self.assertEqual(code, 2)
        self.assertIn("no stage bogus", printed)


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
    unanswered request fails, `requests` cannot be imported, nothing stays faked after a run.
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

