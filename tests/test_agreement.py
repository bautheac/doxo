"""`doxo agreement <search>`: the screener agreement of one **Search**, and how a Search is chosen.

The moved agreement tests keep their assertions and change only how they call the stage: they run
the `doxo` command in-process on a throwaway **Review** with the network faked. What they also
prove is the Search-name rule every stage that works on one Search calls (`doxo.search_name`,
reached through `doxo.review`'s `Review.search`): a name, never a path, and a name the Review does
not have stops with the Searches it does have.
"""
import unittest

from fake_network import offline, run_doxo, throwaway_review, write


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def sampled(search, table):
    """Give `search` this `[agreement]` table, which says how its second screener's sample was drawn."""
    head = (search / "search.toml").read_text().split("[agreement]")[0]
    (search / "search.toml").write_text(head + table)


def unsampled(search):
    """`search`'s definition with no `[agreement]` table: this Search has had no second screen."""
    (search / "search.toml").write_text((search / "search.toml").read_text().split("[agreement]")[0])


class Figures(unittest.TestCase):
    """The figures come from the Search's own files and its own definition."""

    def test_the_sample_is_drawn_as_the_definition_says(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        sampled(search, '[agreement]\nrandom_seed = 7\nabstract = 1\ntitle_excluded = 2\n'
                        'title_passed = 1\nalready_seen = ["W0001"]\n')
        write(search / "works.jsonl", [{"id": f"W000{n}"} for n in range(1, 6)])
        # W0001 was seen, so the sample is the two other drops and one of the two other passes.
        (search / "title_pass.txt").write_text("1 2 3\n")
        (search / "screening-second.txt").write_text("title 2 3 4 5\n2 inc I1\n3 exc E1\n")
        (search / "screening_decisions.txt").write_text("2 inc I1\n3 inc I1\n")

        printed, code = run_doxo(["agreement", "search-2026-12-10"], review.root, serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("title: n=3 agreement=33.3%", printed)  # the two drops were kept by the second screen
        self.assertIn("abstract: n=2 agreement=50.0%", printed)

    def test_a_search_with_no_second_screen_says_so(self):
        review = throwaway_review(self, "search-2026-12-10")
        unsampled(review.search("search-2026-12-10"))

        printed, code = run_doxo(["agreement", "search-2026-12-10"], review.root, serve=offline)

        self.assertEqual(code, 1)
        self.assertIn("lacks agreement", printed)

    def test_a_title_screen_may_name_a_work_by_an_id_that_is_not_a_number(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "works.jsonl", [{"id": f"E-{n:04d}"} for n in range(1, 4)] +
              [{"id": f"W{n:04d}"} for n in range(1, 4)])
        sampled(search, '[agreement]\nrandom_seed = 1\nabstract = 1\ntitle_excluded = 2\n'
                        'title_passed = 1\nalready_seen = []\n')
        (search / "title_pass.txt").write_text("1 E-0001 E-0002\n")
        (search / "screening-second.txt").write_text("title 1 E-0001\nE-0001 inc\n1 exc\n")
        (search / "screening_decisions.txt").write_text("E-0001 inc I1\n1 inc I1\n")

        printed, code = run_doxo(["agreement", "search-2026-12-10"], review.root, serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("abstract: n=2", printed)

    def test_the_report_is_the_old_script_s_lines_for_the_same_files(self):
        """Every line, in order, as `python3 scripts/lit_agreement.py <dir>` printed them at the
        integration tip for these files: the figures, both kinds of disagreement, and the blank-free
        tail. The script is gone; what it printed is the contract this stage must keep."""
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        sampled(search, '[agreement]\nrandom_seed = 7\nabstract = 3\ntitle_excluded = 3\n'
                        'title_passed = 2\nalready_seen = ["W0001"]\n')
        write(search / "works.jsonl", [{"id": f"W000{n}"} for n in range(1, 9)] +
              [{"id": "E-0001"}, {"id": "W0009", "merged_into": "W0002"}])  # merged rows stay in
        (search / "title_pass.txt").write_text("1 2 3 4 E-0001\n")
        (search / "screening-second.txt").write_text("title 2 3 5 6\n2 inc I1\n3 exc E1\n4 unc\n"
                                                     "6 inc I1\nE-0001 exc E1\n")
        (search / "screening_decisions.txt").write_text("1 inc I1\n2 inc I1\n3 exc E1\n4 unc\n"
                                                         "6 inc I1\nE-0001 inc I1\n")

        printed, code = run_doxo(["agreement", "search-2026-12-10"], review.root, serve=offline)

        self.assertEqual(code, 0)
        self.assertEqual(printed, "title: n=5 agreement=60.0% kappa=0.17\n"
                                  "  W0005 first=drop second=pass\n"
                                  "  E-0001 first=pass second=drop\n"
                                  "abstract: n=5 agreement=80.0% kappa=0.69\n"
                                  "abstract, both decided: n=4 agreement=75.0% kappa=0.50\n"
                                  "  E-0001 first=inc I1 second=exc E1\n")


class ChoosesASearchByName(unittest.TestCase):
    """The rule every stage that works on one **Search** calls, proven through this one.

    A name, never a path; a name the Review does not hold stops the run, listing its Searches with the
    one the typo meant at the top, having written nothing and asked nothing.
    """

    def review(self, *searches, **fields):
        """A Review with those Searches, plus things in its searches folder that are not Searches."""
        review = throwaway_review(self, *searches, **fields)
        for name in ("notes", "search"):
            (review.searches / name).mkdir()  # folders whose name is not `search-`something
        (review.searches / "search-2026-01-05.txt").write_text("a file, not a folder\n")
        return review

    def refuse(self, review, word):
        """Run the stage on that word and return what it printed, having proved nothing was written."""
        before = tree(review.root)
        printed, code = run_doxo(["agreement", word], review.root, serve=offline)
        self.assertEqual(code, 1, printed)
        self.assertEqual(tree(review.root), before, "a refused Search name writes nothing")
        return printed.splitlines()

    def test_a_path_is_refused_and_says_a_name_was_expected(self):
        review = self.review("search-2026-12-10")

        for word in ("docs/research/search-2026-12-10", f"{review.search('search-2026-12-10')}",
                     "search-2026-12-10/", "../search-2026-12-10", "./search-2026-12-10", ".", "..", ""):
            with self.subTest(word=word):
                printed = self.refuse(review, word)
                self.assertEqual(len(printed), 1, printed)
                self.assertIn("expected a Search name, not a path", printed[0])
                self.assertIn(repr(word), printed[0])
                self.assertIn("search-2026-12-10", printed[0])  # shows the shape a name has

    def test_an_unknown_name_lists_the_searches_that_exist(self):
        review = self.review("search-2027-03-01", "search-2026-12-10", "search-2026-06-30")

        printed = self.refuse(review, "search-2026-12-1")

        self.assertEqual(printed[0], f"no Search search-2026-12-1 in {review.searches}: "
                                     "name one of the Searches it holds")
        listed = [line.removeprefix("  ") for line in printed[1:]]
        self.assertEqual(listed[0], "search-2026-12-10", "the Search the typo meant leads the list")
        self.assertEqual(sorted(listed), ["search-2026-06-30", "search-2026-12-10", "search-2027-03-01"])

    def test_only_a_search_folder_counts_as_a_search(self):
        """A folder in the searches folder is a Search only under a `search-` name, and only as a folder."""
        review = self.review("search-2026-12-10")

        for word in ("notes", "search", "search-2026-01-05.txt"):
            with self.subTest(word=word):
                listed = [line.removeprefix("  ") for line in self.refuse(review, word)[1:]]
                self.assertEqual(listed, ["search-2026-12-10"])

    def test_a_review_with_no_search_says_so_without_an_empty_list(self):
        review = throwaway_review(self)

        printed = self.refuse(review, "search-2026-12-10")

        self.assertEqual(printed, [f"no Search search-2026-12-10 in {review.searches}: "
                                   "it holds no search-* folders"])

    def test_a_configured_folder_name_with_glob_characters_still_holds_searches(self):
        """The rule lists a folder's entries rather than pattern-matching it, so a searches folder
        named `papers[2026]` is the path the config means, exactly as #13 found for the checker."""
        review = throwaway_review(self, "search-a", searches="papers[2026]")
        search = review.search("search-a")
        sampled(search, '[agreement]\nrandom_seed = 7\nabstract = 1\ntitle_excluded = 2\n'
                        'title_passed = 1\nalready_seen = ["W0001"]\n')
        write(search / "works.jsonl", [{"id": f"W000{n}"} for n in range(1, 6)])
        (search / "title_pass.txt").write_text("1 2 3\n")
        (search / "screening-second.txt").write_text("title 2 3 4 5\n2 inc I1\n3 exc E1\n")
        (search / "screening_decisions.txt").write_text("2 inc I1\n3 inc I1\n")

        printed, code = run_doxo(["agreement", "search-a"], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("title: n=3 agreement=33.3%", printed)

    def test_the_name_finds_the_folder_from_anywhere_in_the_review(self):
        """The same words work from the Review root and from inside the Search, because a name is not
        a path: nothing here is taken relative to where the researcher stands."""
        review = self.review("search-2026-12-10")
        search = review.search("search-2026-12-10")
        sampled(search, '[agreement]\nrandom_seed = 7\nabstract = 1\ntitle_excluded = 2\n'
                        'title_passed = 1\nalready_seen = ["W0001"]\n')
        write(search / "works.jsonl", [{"id": f"W000{n}"} for n in range(1, 6)])
        (search / "title_pass.txt").write_text("1 2 3\n")
        (search / "screening-second.txt").write_text("title 2 3 4 5\n2 inc I1\n3 exc E1\n")
        (search / "screening_decisions.txt").write_text("2 inc I1\n3 inc I1\n")

        from_folder = search / "fulltext"
        from_folder.mkdir()
        printed, code = run_doxo(["agreement", "search-2026-12-10"], from_folder, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("title: n=3 agreement=33.3%", printed)
        self.assertIn("abstract: n=2 agreement=50.0%", printed)


class Command(unittest.TestCase):
    """What `doxo agreement` offers a researcher, and where the command lists it."""

    def test_help_names_the_search_and_says_the_stage_writes_nothing(self):
        printed, code = run_doxo(["agreement", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo agreement [-h] <search>", printed)
        self.assertIn("writes nothing", printed.lower())
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_the_command_lists_the_stage_in_stage_order(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("report how far one Search's second screener agrees with the first screen",
                      " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("agreement", listed)
        self.assertLess(listed.index("agreement"), listed.index("check"),
                        "check stays last: it is the gate a run ends on, and the stage rows go above it")


if __name__ == "__main__":
    unittest.main()
