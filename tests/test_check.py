"""`doxo check` reports a bibliography that does not hold a real entry for each included work, and
every other way a Review's committed data disagrees with itself.

The checker's tests, moved off `git show ca0bbaa:scripts/lit_check.py` onto the `doxo check` command with their
assertions unchanged, plus the exit codes the script never had. What a Review config must hold, and what it points the checker at, is in
tests/test_review.py.
"""
import unittest

from fake_network import offline, run_doxo, throwaway_review, write

ENTRY = "@misc{W0001,\n  title = {T},\n  author = {Ada Lovelace},\n  year = {2025}\n}\n"
SHORTLIST = {"id": "W0001", "status": "inc", "code": "I1", "title": "T", "authors": ["Ada Lovelace"]}


class Bibliography(unittest.TestCase):
    """One Search's shortlist against the bibliography, the two files the config names."""

    def review(self, body, before=""):
        review = throwaway_review(self, "search-x")
        write(review.search("search-x") / "included.jsonl", [SHORTLIST])
        review.bibliography.write_text(before + "% W0001 I1\n" + body)
        return review

    def problems(self, body, before=""):
        printed, code = run_doxo(["check"], self.review(body, before).root, serve=offline)
        self.assertEqual(code, 1, printed)  # a problem is a failing run, as it was for the script
        return printed.splitlines()

    def test_whole_entry_passes(self):
        printed, code = run_doxo(["check"], self.review(ENTRY).root, serve=offline)
        self.assertEqual(code, 0)
        self.assertEqual(printed, "search data consistent: 1 included works\n")

    def test_marker_without_an_entry(self):
        self.assertEqual(self.problems(""), ["references.bib: W0001 needs one entry keyed W0001, found none"])

    def test_entry_for_another_work(self):
        self.assertEqual(self.problems(ENTRY.replace("W0001", "W0002")),
                         ["references.bib: W0001 needs one entry keyed W0001, found W0002"])

    def test_entry_without_an_author(self):
        self.assertEqual(self.problems(ENTRY.replace("  author = {Ada Lovelace},\n", "")),
                         ["references.bib: W0001 entry has no author"])

    def test_block_pasted_twice(self):
        self.assertEqual(self.problems(ENTRY + "\n% W0001 I1\n" + ENTRY),
                         ["references.bib: W0001 has 2 marker lines"])

    def test_entry_above_the_first_marker(self):
        self.assertEqual(self.problems(ENTRY, before=ENTRY),
                         ["references.bib: an entry sits above the first marker line"])

    def test_a_new_search_with_no_shortlist_yet_passes(self):
        review = throwaway_review(self, "search-new")
        review.bibliography.write_text("")

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 0)
        self.assertEqual(printed, "search data consistent: 0 included works\n")

    def test_a_bibliography_that_was_never_written_names_the_run_that_would_write_it(self):
        """A Review with included works and no bibliography is a run short, not a file to open.

        The old code opened the path and let the OSError reach the researcher as a traceback, which is what
        a fresh Review got from its first `doxo check`. The folder is there -- tests/test_review.py refuses
        the config when it is not -- so the one thing worth saying is the command to run.
        """
        review = throwaway_review(self, "search-x")
        write(review.search("search-x") / "included.jsonl", [SHORTLIST])

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertEqual(printed.splitlines(), ["references.bib: not written yet: run doxo bibliography"])

    def test_a_review_that_has_exported_nothing_yet_needs_no_bibliography(self):
        """With nothing included there is nothing the file should hold, so its absence is not a problem."""
        review = throwaway_review(self, "search-x")

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "search data consistent: 0 included works\n"))

    def test_it_checks_the_searches_and_bibliography_the_config_names(self):
        """Nothing in the checker knows about docs/research: both paths come from doxo.toml, and a problem
        names the file the config does, not the default one."""
        review = throwaway_review(self, "search-a", searches="papers", bibliography="papers/library.bib")
        write(review.search("search-a") / "included.jsonl", [SHORTLIST])
        review.bibliography.write_text("")

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 1)
        self.assertEqual(printed.splitlines(), ["library.bib: no entry for included work W0001"])

    def test_a_search_folder_path_with_glob_characters_is_read_as_a_path(self):
        """A configured folder name is a path, not a pattern: a `[` in it must not hide the Records."""
        review = throwaway_review(self, "search-a", "search-b", searches="papers[2026]")
        write(review.search("search-a") / "works.jsonl",
              [{"id": "W0001", "title": "Analyst reports written by large language models", "year": 2024,
                "doi": "10.1/aaa", "arxiv": None, "authors": ["Ada Lovelace"]}])
        write(review.search("search-b") / "works.jsonl",
              [{"id": "W0001", "title": "Entirely unrelated earnings call forecast benchmark", "year": 2025,
                "doi": "10.1/bbb", "arxiv": None, "authors": ["Grace Hopper"]}])
        review.bibliography.write_text("")

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("W0001 names different works in search-a and search-b", printed.splitlines())


class Command(unittest.TestCase):
    """What `doxo check` offers a researcher: no arguments, and a help line of its own."""

    def test_help_says_what_the_stage_writes_and_how_it_exits(self):
        printed, code = run_doxo(["check", "--help"], serve=offline)
        self.assertEqual(code, 0)
        self.assertIn("usage: doxo check", printed)
        self.assertIn("writes nothing", printed.lower())

    def test_the_command_takes_no_path(self):
        printed, code = run_doxo(["check", "docs/research"], serve=offline)
        self.assertEqual(code, 2)
        self.assertIn("unrecognized arguments: docs/research", printed)

    def test_help_lists_the_stage_with_its_one_line(self):
        printed, code = run_doxo(["--help"], serve=offline)
        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("check that the committed search data of the Review agrees with itself",
                      " ".join(printed.split()))


if __name__ == "__main__":
    unittest.main()


class SharedKeys(unittest.TestCase):
    """Two included rows of one Search that share an identifier are one paper held twice."""

    def check(self, *rows):
        review = throwaway_review(self, "search-x")
        write(review.search("search-x") / "included.jsonl", [
            {"status": "inc", "code": "I1", "authors": ["Ada Lovelace"], **row} for row in rows])
        review.bibliography.write_text("")
        printed, code = run_doxo(["check"], review.root, serve=offline)
        return printed.splitlines(), code

    def test_an_arxiv_id_and_an_arxiv_doi_of_it_are_refused_with_both_ids_and_the_key(self):
        lines, code = self.check(
            {"id": "W0109", "title": "EvasionBench: A Large-Scale Benchmark", "arxiv": "2601.09142v2"},
            {"id": "E-1150", "title": "EvasionBench: Detecting Evasive Answers",
             "doi": "10.48550/arXiv.2601.09142"})
        self.assertEqual(code, 1, lines)
        self.assertIn("included.jsonl: W0109, E-1150 share arxiv 2601.09142", lines)

    def test_a_shared_source_id_is_refused(self):
        lines, code = self.check({"id": "W0001", "title": "One", "s2": "abc"},
                                 {"id": "H-0001", "title": "Another", "s2": "abc"})
        self.assertEqual(code, 1, lines)
        self.assertIn("included.jsonl: W0001, H-0001 share s2 abc", lines)

    def test_a_shared_scopus_eid_is_refused(self):
        lines, code = self.check({"id": "W0001", "title": "One", "eid": "2-s2.0-1"},
                                 {"id": "H-0001", "title": "Another", "eid": "2-s2.0-1"})
        self.assertEqual(code, 1, lines)
        self.assertIn("included.jsonl: W0001, H-0001 share eid 2-s2.0-1", lines)

    def test_one_id_with_one_eid_and_two_repaired_titles_in_two_searches_passes(self):
        review = throwaway_review(self, "search-a", "search-b")
        for name, title in (("search-a", "Repaired one way"), ("search-b", "Quite another repair")):
            write(review.search(name) / "works.jsonl", [{"id": "W0001", "title": title, "eid": "2-s2.0-1"}])
        review.bibliography.write_text("")

        printed, code = run_doxo(["check"], review.root, serve=offline)

        self.assertNotIn("names different works", printed)

    def test_a_shared_scholar_id_is_refused(self):
        lines, code = self.check({"id": "W0001", "title": "One", "scholar": "AAAA"},
                                 {"id": "H-0001", "title": "Another", "scholar": "AAAA"})
        self.assertEqual(code, 1, lines)
        self.assertIn("included.jsonl: W0001, H-0001 share scholar AAAA", lines)

    def test_a_mark_on_either_row_clears_the_pair(self):
        lines, code = self.check({"id": "W0001", "title": "One", "arxiv": "2601.09142"},
                                 {"id": "E-0001", "title": "Two", "doi": "10.48550/arxiv.2601.09142",
                                  "merged_into": "W0001"})
        self.assertNotIn("share", "\n".join(lines))

    def test_two_works_that_only_share_a_title_are_not_refused(self):
        lines, code = self.check({"id": "W0001", "title": "Introduction", "arxiv": "2601.00001"},
                                 {"id": "W0002", "title": "Introduction", "arxiv": "2601.00002"})
        self.assertNotIn("share arxiv", "\n".join(lines))


class SharedTitles(unittest.TestCase):
    """Two included works that share a title are refused unless a hand mark says they differ."""

    def check(self, **searches):
        review = throwaway_review(self, *searches)
        for name, rows in searches.items():
            write(review.search(name) / "included.jsonl", [
                {"status": "inc", "code": "I1", "authors": ["Ada Lovelace"], **row} for row in rows])
        review.bibliography.write_text("")
        printed, code = run_doxo(["check"], review.root, serve=offline)
        return [l for l in printed.splitlines() if not l.startswith("references.bib")], code

    def two(self, a=None, b=None):
        return self.check(**{"search-x": [
            {"id": "W0001", "title": "Introduction", **(a or {})},
            {"id": "W0002", "title": "Introduction", **(b or {})}]})

    def test_a_shared_title_is_refused(self):
        lines, code = self.two()
        self.assertEqual(code, 1, lines)
        self.assertIn("included.jsonl: W0001, W0002 share a title", lines)

    def test_a_mark_on_either_row_accepts_the_pair(self):
        for a, b in [({"distinct_from": ["W0002"]}, None), (None, {"distinct_from": ["W0001"]})]:
            lines, code = self.two(a, b)
            self.assertNotIn("share a title", "\n".join(lines))

    def test_a_mark_works_across_searches(self):
        lines, code = self.check(**{
            "search-x": [{"id": "W0001", "title": "Introduction", "distinct_from": ["W0002"]}],
            "search-y": [{"id": "W0002", "title": "Introduction"}]})
        self.assertNotIn("share a title", "\n".join(lines))

    def test_a_group_of_three_needs_every_pair_marked(self):
        rows = [{"id": "W0001", "title": "Introduction", "distinct_from": ["W0002", "W0003"]},
                {"id": "W0002", "title": "Introduction"},
                {"id": "W0003", "title": "Introduction"}]
        lines, code = self.check(**{"search-x": rows})
        self.assertEqual(code, 1, lines)
        self.assertIn("included.jsonl: W0002, W0003 share a title", lines)
        self.assertNotIn("included.jsonl: W0001, W0002 share a title", lines)
        rows[1]["distinct_from"] = ["W0003"]
        lines, code = self.check(**{"search-x": rows})
        self.assertNotIn("share a title", "\n".join(lines))

    def test_a_mark_does_not_clear_a_shared_key(self):
        lines, code = self.two({"arxiv": "2601.00001", "distinct_from": ["W0002"]}, {"arxiv": "2601.00001"})
        self.assertEqual(code, 1, lines)
        self.assertIn("included.jsonl: W0001, W0002 share arxiv 2601.00001", lines)

    def test_a_mark_that_is_not_a_list_of_ids_is_refused_and_clears_nothing(self):
        for bad in ("W0002", [2], None):
            lines, code = self.two({"distinct_from": bad})
            self.assertEqual(code, 1, lines)
            self.assertIn("included.jsonl: W0001 distinct_from must be a list of IDs", lines)
            self.assertIn("included.jsonl: W0001, W0002 share a title", lines)

    def test_a_mark_that_names_an_unknown_id_is_refused(self):
        lines, code = self.two({"distinct_from": ["W0002", "W9999"]})
        self.assertEqual(code, 1, lines)
        self.assertIn("included.jsonl: W0001 distinct_from names W9999, which has no record", lines)

    def test_a_mark_on_a_row_that_merged_into_an_earlier_id_still_accepts_the_pair(self):
        review = throwaway_review(self, "search-x")
        write(review.search("search-x") / "works.jsonl", [{"id": "W0001", "title": "Introduction"}])
        write(review.search("search-x") / "included.jsonl", [
            {"status": "inc", "code": "I1", "authors": ["Ada Lovelace"], "id": "W0002", "title": "Introduction",
             "merged_into": "W0001", "distinct_from": ["W0003"]},
            {"status": "inc", "code": "I1", "authors": ["Ada Lovelace"], "id": "W0003", "title": "Introduction"}])
        review.bibliography.write_text("")
        printed, _ = run_doxo(["check"], review.root, serve=offline)
        self.assertNotIn("share a title", printed)
