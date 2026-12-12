"""`doxo dedupe <search>`: what the stage offers a researcher, and how it takes its Search.

The records-to-works behaviour itself is proven by the cross-stage tests (test_rerun,
test_several_searches, test_work_identity, test_failed_requests, test_safe_writing), each of which
runs the command on a throwaway **Review** with the network faked. What is here is the surface the
stage ticket adds: its arguments, its help, its place in `doxo --help`, and the fact that it chooses
its Search with `doxo.review`'s rule before it reads a file or asks a source.
"""
import shutil, tempfile, unittest
from unittest import mock

from fake_network import offline, run_doxo, throwaway_review, write

NAME = "search-a"
RECORD = {"source": "openalex", "query": "Q1", "title": "Analyst reports written by large language models",
          "doi": "10.1/aaa", "arxiv": None}
NEIGHBOUR = {"source": "openalex", "query": "Q2", "title": "Entirely unrelated earnings call benchmark",
             "doi": "10.1/bbb", "arxiv": None}


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class Command(unittest.TestCase):
    """What `doxo dedupe` offers, and what it refuses."""

    def test_help_lists_the_search_and_says_the_stage_writes_works(self):
        printed, code = run_doxo(["dedupe", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo dedupe [-h] <search>", printed)
        self.assertIn("writes works.jsonl", printed)
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        self.assertIn("stops the run before works.jsonl is written", " ".join(printed.split()))
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_the_command_lists_the_stage_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("merge one Search's records into works", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("dedupe", listed)
        self.assertLess(listed.index("dedupe"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_search_name_the_review_lacks_stops_before_reading_or_asking(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "A paper",
                                          "doi": "10.1/a"}])
        before = tree(review.root)

        printed, code = run_doxo(["dedupe", "search-2026-12-1"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn("search-2026-12-10", printed)  # lists the Search the typo meant
        self.assertEqual(tree(review.root), before, "a refused Search name writes nothing")


class SearchFolderPathIsReadAsAPath(unittest.TestCase):
    """The stage globs `records*.jsonl` inside the Search's folder, which `doxo.toml` names.

    Since #14 that folder reaches the stage as an absolute path, so any glob metacharacter in it -- or in any
    folder above it, which is how a researcher clones a Review into `review [2026]` -- used to be read as
    pattern syntax. `[2026]` is a character class then, and it matches nothing: the run found no Records,
    wrote an empty works.jsonl over the Review's own, printed `records 0` and exited 0. A `*` fails the other
    way: it matches the folder beside it, so a Records file belonging to another Review is merged in.
    """

    def test_a_review_cloned_under_a_folder_with_brackets_still_finds_its_records(self):
        parent = tempfile.mkdtemp(prefix="review [2026] ")
        self.addCleanup(shutil.rmtree, parent, True)
        with mock.patch.object(tempfile, "tempdir", parent):
            review = throwaway_review(self, NAME)
        self.assertTrue(str(review.root).startswith(parent + "/"), "the Review is not under that folder")
        write(review.search(NAME) / "records.jsonl", [RECORD])

        printed, code = run_doxo(["dedupe", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("records 1 -> works 1", printed)
        self.assertTrue((review.search(NAME) / "works.jsonl").read_text().strip(),
                        "works.jsonl was written empty")

    def test_a_searches_folder_with_brackets_still_finds_its_records(self):
        review = throwaway_review(self, NAME, searches="papers[2026]")
        write(review.search(NAME) / "records.jsonl", [RECORD])

        printed, code = run_doxo(["dedupe", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("records 1 -> works 1", printed)
        self.assertTrue((review.search(NAME) / "works.jsonl").read_text().strip(),
                        "works.jsonl was written empty")

    def test_a_searches_folder_with_a_star_does_not_read_the_folder_beside_it(self):
        review = throwaway_review(self, NAME, searches="papers*")
        search = review.search(NAME)
        write(search / "records.jsonl", [RECORD])
        beside = review.searches.parent / "papers2" / NAME
        beside.mkdir(parents=True)
        write(beside / "records.jsonl", [NEIGHBOUR])

        printed, code = run_doxo(["dedupe", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("records 1 -> works 1", printed)
        self.assertNotIn(NEIGHBOUR["title"], (search / "works.jsonl").read_text())


if __name__ == "__main__":
    unittest.main()
