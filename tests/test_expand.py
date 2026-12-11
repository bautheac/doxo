"""`doxo expand <search>`: what the stage offers a researcher, and how it takes its Search.

The expansion itself is proven by the cross-stage tests (test_rerun, test_several_searches,
test_work_identity, test_failed_requests, test_merged_works, test_search_definition), each of which
runs the command on a throwaway **Review** with the network faked. What is here is the surface the
stage ticket adds: its arguments, its help, its place in `doxo --help`, and the fact that it chooses
its Search with `doxo.review`'s rule before it reads a file or asks a source.
"""
import unittest

from fake_network import offline, run_doxo, throwaway_review


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class Command(unittest.TestCase):
    """What `doxo expand` offers, and what it refuses."""

    def test_help_lists_the_search_and_says_the_stage_writes_expansion(self):
        printed, code = run_doxo(["expand", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo expand [-h] <search>", printed)
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        self.assertIn("and writes <search>/expand.jsonl", " ".join(printed.split()))
        self.assertIn("stops the run before expand.jsonl is written", " ".join(printed.split()))
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_help_says_the_shortlist_it_reads_comes_from_another_stage(self):
        printed, code = run_doxo(["expand", "--help"], serve=offline)

        self.assertEqual(code, 0)
        # scripts/README.md's ordering warning: this stage reads a file another stage creates.
        self.assertIn("included.jsonl, which only doxo add creates", " ".join(printed.split()))

    def test_the_command_lists_the_stage_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("sources the earlier stages left out", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("expand", listed)
        self.assertLess(listed.index("expand"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_search_name_the_review_lacks_stops_before_reading_or_asking(self):
        review = throwaway_review(self, "search-2026-12-10")
        before = tree(review.root)

        printed, code = run_doxo(["expand", "search-2026-12-1"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn("search-2026-12-10", printed)  # lists the Search the typo meant
        self.assertEqual(tree(review.root), before, "a refused Search name writes nothing")


if __name__ == "__main__":
    unittest.main()
