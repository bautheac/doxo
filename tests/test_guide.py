"""`doxo guide`: the workflow of the installed version, printed and nothing else.

A **Screener** working beside a researcher, and a researcher starting a **Review**, both begin here, so the
walkthrough ships inside the package (`src/doxo/guide.txt`) rather than as a repository file: an installed
doxo has no docs beside it to read. Every test runs the command the way those readers do and checks what
they see -- the printed text, the exit code, and the two things a guide must never do: ask a **Source**
anything, or write a file.
"""
import unittest

from fake_network import ENV, offline, run_doxo, throwaway_review


def tree(root):
    """Every file of the Review, by path, as bytes."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def refused(asked):
    """A `serve` that records what doxo asked and then refuses it, so a green run proves nothing was asked."""
    def serve(request):
        asked.append(request.url)
        return offline(request)
    return serve


class Guide(unittest.TestCase):
    def setUp(self):
        self.review = throwaway_review(self, "search-under-test")

    def test_guide_prints_the_walkthrough_and_exits_zero(self):
        printed, code = run_doxo(["guide"], self.review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertTrue(printed.strip(), "doxo guide printed nothing")
        steps = " ".join(printed.split())
        for expected in ("doxo.toml", "search.toml", "screening_decisions.txt"):
            self.assertIn(expected, steps, f"the walkthrough says nothing about {expected}")

    def test_guide_tells_the_reader_who_sets_keys_and_who_judges(self):
        """A guide an agent reads has to say which steps are the human's, or the agent oversteps them."""
        printed, code = run_doxo(["guide"], self.review.root, offline)

        self.assertEqual(code, 0, printed)
        steps = " ".join(printed.split())
        self.assertIn("environment variable", steps, "the walkthrough never says where a key goes")
        for name in ENV:
            self.assertIn(name, steps, f"the walkthrough omits {name}, a key doxo reads from the environment")
        self.assertIn("HUMAN", printed, "the walkthrough never marks the steps that are the researcher's own")
        for secret in ENV.values():
            self.assertNotIn(secret, printed, "the guide printed the value of a key")

    def test_guide_asks_no_source_and_writes_no_file(self):
        asked = []
        before = tree(self.review.root)

        printed, code = run_doxo(["guide"], self.review.root, refused(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, [], "doxo guide asked a source")
        self.assertEqual(tree(self.review.root), before, "doxo guide wrote into the Review")

    def test_guide_prints_before_the_review_exists(self):
        """Reading the guide is the step before writing doxo.toml, so a missing config cannot stop it."""
        bare = throwaway_review(self, no_config=True)
        self.assertFalse(bare.config.exists())

        printed, code = run_doxo(["guide"], bare.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("doxo.toml", printed)

    def test_guide_help_says_the_command_writes_nothing(self):
        printed, code = run_doxo(["guide", "--help"], self.review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("usage: doxo guide [-h]", printed)
        self.assertIn("asks nothing and writes nothing", " ".join(printed.split()))


if __name__ == "__main__":
    unittest.main()
