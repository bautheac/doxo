"""`doxo inbox <search>`: what the stage offers a researcher, and what it does with a PDF.

The filing itself is also proved by the cross-stage tests (test_shortlist, test_merged_works,
test_work_identity, test_several_searches), each of which runs the command on a throwaway **Review**
with the network faked. What is here is the surface the stage ticket adds -- its arguments, its help,
its place in `doxo --help`, the fact that it reads nothing at import and chooses its **Search** with
`doxo.review`'s rule before it opens a file -- plus the lines and bytes of one filing, and the two
ways the stage stops: one ID naming two works, and a Search with no inbox to read.

The stage asks no source, so every run here answers `offline`, which fails on any request.
"""
import unittest

from fake_network import faked, offline, run_doxo, throwaway_review, work, write

NAME = "search-2026-12-10"
# Longer than the 60 characters the stage prints after an ID, so the cut is proved with it.
TITLE = ("Analyst reports written by large language models in financial forecast drafting, "
         "and what they miss")


def tree(root):
    """Every file and folder under root, with its bytes: what a stopped run must leave untouched."""
    found = {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
    found.update({str(p.relative_to(root)): "<DIR>" for p in sorted(root.rglob("*")) if p.is_dir()})
    return found


def row(wid, **extra):
    return work(wid, **{"title": TITLE, **extra})


def search_of(case, *names):
    """A throwaway Review holding these Searches, and its first Search's inbox, ready for downloads."""
    review = throwaway_review(case, *(names or (NAME,)))
    (review.search(names[0] if names else NAME) / "fulltext" / "inbox").mkdir(parents=True)
    return review


class Command(unittest.TestCase):
    """What `doxo inbox` offers, and what it refuses."""

    def test_help_lists_the_search_and_says_the_stage_writes_fulltext_pdfs(self):
        printed, code = run_doxo(["inbox", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo inbox [-h] <search>", printed)
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        self.assertIn("file each one as <search>/fulltext/<work id>.pdf", " ".join(printed.split()))
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_help_says_the_rules_a_researcher_needs_from_the_usage_header(self):
        printed, code = run_doxo(["inbox", "--help"], serve=offline)

        self.assertEqual(code, 0)
        words = " ".join(printed.split())
        self.assertIn("only where its first 3 pages identify the work", words)
        self.assertIn("A title quoted in another paper is not enough", words)
        self.assertIn("filed under the first work's ID", words)
        self.assertIn("Exact byte duplicates are removed", words)
        self.assertIn("stay in the inbox", words)
        self.assertIn("Asks no source", words)  # so a run needs no key, and nothing can fail on a retry

    def test_the_command_lists_the_stage_after_access_and_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("hand-downloaded PDFs", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("inbox", listed)
        self.assertLess(listed.index("access"), listed.index("inbox"))
        self.assertLess(listed.index("inbox"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_search_name_the_review_lacks_stops_before_reading_or_asking(self):
        review = search_of(self)
        (review.search(NAME) / "fulltext" / "inbox" / "download.pdf").write_text(f"%PDF\n{TITLE} Ada Lovelace")
        before = tree(review.root)

        printed, code = run_doxo(["inbox", "search-2026-12-1"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn(NAME, printed)  # lists the Search the typo meant
        self.assertEqual(tree(review.root), before, "a refused Search name files and removes nothing")

    def test_a_path_is_refused_where_a_Search_name_is_asked_for(self):
        review = search_of(self)
        before = tree(review.root)

        printed, code = run_doxo(["inbox", f"docs/research/{NAME}"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("expected a Search name, not a path", printed)
        self.assertEqual(tree(review.root), before)


class ImportSaysNothing(unittest.TestCase):
    """The stage takes its words in main(argv): importing the module neither reads nor writes."""

    def test_the_module_imports_without_arguments_without_the_review_or_any_key(self):
        """Only the PDF reader is stood in for, as it is in every other run here: pypdf ships with the
        package from the versions ticket, and this test must not depend on that having landed."""
        import importlib, os, sys
        from unittest import mock

        with faked(offline), mock.patch.object(sys, "argv", ["doxo"]), \
                mock.patch.dict(os.environ, {}, clear=True):
            module = importlib.reload(importlib.import_module("doxo.inbox"))

        self.assertTrue(callable(module.main))


class Filing(unittest.TestCase):
    """The lines and the bytes of one run over a Search's inbox."""

    def test_a_pdf_that_identifies_a_work_is_moved_and_named_for_it(self):
        review = search_of(self)
        search = review.search(NAME)
        write(search / "included.jsonl", [row("W0001", access_route="none found")])
        blob = f"%PDF\n{TITLE} Ada Lovelace"
        (search / "fulltext" / "inbox" / "download.pdf").write_text(blob)

        printed, code = run_doxo(["inbox", NAME], review.root, serve=offline)

        self.assertEqual((code, printed), (0, f"download.pdf\t-> W0001\t{TITLE[:60]}\nstill missing: none\n"))
        self.assertEqual((search / "fulltext" / "W0001.pdf").read_text(), blob)
        self.assertEqual(sorted(p.name for p in (search / "fulltext").iterdir()), ["W0001.pdf", "inbox"])

    def test_identical_bytes_twice_removes_the_later_copy_and_files_the_work_once(self):
        review = search_of(self)
        search = review.search(NAME)
        write(search / "included.jsonl", [row("W0001", access_route="none found")])
        for name in ("a-download.pdf", "b-copy.pdf"):
            (search / "fulltext" / "inbox" / name).write_text(f"%PDF\n{TITLE} Ada Lovelace")

        printed, code = run_doxo(["inbox", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed.splitlines()[:2], ["b-copy.pdf\tduplicate bytes, removed",
                                                    f"a-download.pdf\t-> W0001\t{TITLE[:60]}"])
        self.assertEqual(sorted(p.name for p in (search / "fulltext").iterdir()), ["W0001.pdf", "inbox"])

    def test_a_pdf_of_a_work_whose_copy_another_search_holds_stays_in_the_inbox(self):
        review = search_of(self, NAME, "search-2027-03-01")
        search, other = review.search(NAME), review.search("search-2027-03-01")
        write(search / "included.jsonl", [row("W0001", access_route="none found")])
        write(other / "included.jsonl", [row("W0001", access_route="none found")])
        (other / "fulltext").mkdir()
        (other / "fulltext" / "W0001.pdf").write_text(f"%PDF\n{TITLE} Ada Lovelace")
        (search / "fulltext" / "inbox" / "download.pdf").write_text(f"%PDF\n{TITLE} Ada Lovelace")

        printed, code = run_doxo(["inbox", NAME], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "download.pdf\tno match, left in inbox\nstill missing: none\n"))
        self.assertEqual([p.name for p in (search / "fulltext").iterdir()], ["inbox"])
        self.assertEqual([p.name for p in (other / "fulltext").iterdir()], ["W0001.pdf"])


class Stops(unittest.TestCase):
    """The two ways this stage stops, and what each leaves behind."""

    def test_one_id_naming_two_works_stops_before_anything_is_filed(self):
        review = search_of(self, NAME, "search-2027-03-01")
        write(review.search(NAME) / "included.jsonl", [row("W0001", access_route="none found")])
        write(review.search("search-2027-03-01") / "included.jsonl",
              [row("W0001", title="A quite different work", doi="10.9/other", access_route="arXiv")])
        (review.search(NAME) / "fulltext" / "inbox" / "download.pdf").write_text(f"%PDF\n{TITLE} Ada Lovelace")
        before = tree(review.root)

        printed, code = run_doxo(["inbox", NAME], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("W0001 names different works", printed)
        self.assertIn("Nothing written", printed)
        self.assertEqual(tree(review.root), before, "a clashing ID files and removes nothing")

    def test_a_search_with_no_inbox_stops_the_way_the_script_did(self):
        """A Search with no fulltext/inbox/ folder stops the run with FileNotFoundError: the stage lists
        the folder and never creates it. This test pins that behaviour as it is today; making the stage
        create the folder instead is a change this test does not ask for."""
        review = throwaway_review(self, NAME)
        write(review.search(NAME) / "included.jsonl", [row("W0001", access_route="none found")])
        before = tree(review.root)

        with self.assertRaises(FileNotFoundError) as stopped:
            run_doxo(["inbox", NAME], review.root, serve=offline)

        self.assertIn("fulltext", str(stopped.exception))
        self.assertEqual(tree(review.root), before, "a run that dies writes nothing")


if __name__ == "__main__":
    unittest.main()
