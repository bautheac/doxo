"""`doxo screen --accept`: an agent's screening decisions, brought into the file the run trusts.

An agent **Screener** writes `screening-agent.txt`, and the researcher accepts from it into
`screening_decisions.txt` (bautheac/doxo#154, stories 64-69). Everything here runs the `doxo` command the way a
researcher does and asserts what they would see: the two counts printed, and the bytes of the two files before
and after. Two claims hold the feature up, so each is proved by running the stage it belongs to rather than by
reading this command back.

One is that an accepted line is still a line `doxo add`, `doxo check` and `doxo agreement` parse the same way.
The marker sits after the inclusion code, and a **Work** whose line has no code cannot be accepted, because the
marker would land in the code's place and `doxo add` would export it as that **Work**'s code. The tests run all
three commands over a marked file.

The other is that the draft decides nothing until it is accepted. `doxo add` never reads `screening-agent.txt`,
and `doxo check` -- whose glob for screening files would otherwise sweep the draft up -- is told to leave it out,
so a **Review** consistent without it stays green, and a **Work** the agent named that has no record is reported
only once the researcher has taken the line into the file it counts from. Both states are tested, so the
exclusion cannot quietly become a blind spot.
"""
import unittest

from fake_network import ENV, assert_stopped, offline, run_doxo, throwaway_review, write

NAME = "search-2026-12-10"
DRAFT = "screening-agent.txt"
DECISIONS = "screening_decisions.txt"

# A work as `doxo dedupe` leaves it: with an arXiv ID, so `doxo add` settles its route without asking anything.
PAPER = {"title": "A paper", "year": 2025, "doi": None, "arxiv": "2501.00001", "authors": ["Ada Lovelace"]}


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def refused(asked):
    """A `serve` that records what doxo asked and then refuses it, so a green run proves nothing was asked."""
    def serve(request):
        asked.append(request.url)
        return offline(request)
    return serve


def review(case, *ids):
    """A throwaway **Review** whose one **Search** holds these **Works**; its screens are the test's to write."""
    built = throwaway_review(case, NAME)
    write(built.search(NAME) / "works.jsonl", [{"id": wid, **PAPER} for wid in ids])
    return built, built.search(NAME)


class CopiesTheUndecidedWorks(unittest.TestCase):
    """What `--accept` puts in the human file, and what it keeps out of it."""

    def setUp(self):
        self.review, self.folder = review(self, "W0001", "W0002", "W0003")
        (self.folder / DECISIONS).write_text("# id decision code\n0001 inc I1\n")
        (self.folder / DRAFT).write_text("# the agent's first pass\n0002 inc I2\n\n0003 exc E3\n")

    def accept(self):
        return run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

    def lines(self):
        return (self.folder / DECISIONS).read_text().splitlines()

    def test_appends_each_undecided_work_and_marks_it(self):
        printed, code = self.accept()

        self.assertEqual(code, 0, printed)
        self.assertEqual(self.lines(), ["# id decision code", "0001 inc I1",
                                        "0002 inc I2 agent", "0003 exc E3 agent"])

    def test_says_how_many_it_added_and_how_many_it_skipped(self):
        (self.folder / DRAFT).write_text("0001 exc E9\n0002 inc I2\n0003 exc E3\n")

        printed, code = self.accept()

        self.assertEqual(code, 0, printed)
        self.assertIn("accepted 2", printed)
        self.assertIn("skipped 1", printed)
        self.assertIn(str(self.folder / DECISIONS), printed)

    def test_keeps_a_work_the_researcher_already_decided_out(self):
        (self.folder / DRAFT).write_text("0001 exc E9 the agent disagrees\n")

        printed, code = self.accept()

        self.assertEqual(code, 0, printed)
        self.assertEqual(self.lines(), ["# id decision code", "0001 inc I1"])
        self.assertIn("accepted 0", printed)
        self.assertIn("skipped 1", printed)

    def test_writes_the_human_file_as_it_stands_with_the_new_lines_after_it(self):
        before = (self.folder / DECISIONS).read_bytes()

        self.accept()

        self.assertTrue((self.folder / DECISIONS).read_bytes().startswith(before), "an existing line was changed")

    def test_supplies_the_newline_a_file_without_one_is_missing_and_no_other_byte(self):
        (self.folder / DECISIONS).write_text("0001 inc I1")
        (self.folder / DRAFT).write_text("0002 inc I2\n")

        printed, code = self.accept()

        self.assertEqual(code, 0, printed)
        self.assertEqual((self.folder / DECISIONS).read_bytes(), b"0001 inc I1\n0002 inc I2 agent\n")

    def test_leaves_a_line_the_agent_marked_itself_from_gaining_a_second_marker(self):
        (self.folder / DRAFT).write_text("0002 exc E2 agent\n")

        self.accept()

        self.assertEqual(self.lines()[-1], "0002 exc E2 agent")

    def test_creates_the_human_file_when_only_the_agent_has_screened(self):
        (self.folder / DECISIONS).unlink()
        (self.folder / DRAFT).write_text("0002 inc I2\n")

        printed, code = self.accept()

        self.assertEqual(code, 0, printed)
        self.assertEqual((self.folder / DECISIONS).read_text(), "0002 inc I2 agent\n")

    def test_adds_nothing_when_run_again(self):
        self.accept()
        once = (self.folder / DECISIONS).read_bytes()

        printed, code = self.accept()

        self.assertEqual(code, 0, printed)
        self.assertEqual((self.folder / DECISIONS).read_bytes(), once, "a rerun changed the file")
        self.assertIn("accepted 0", printed)
        self.assertIn("skipped 2", printed)

    def test_a_work_decided_under_another_of_its_ids_is_still_the_researchers(self):
        """W0002 is the same work as W0001, so the agent's line for W0001 must not be written beside it.

        `doxo add` settles the IDs of one **Work** by rank, not by which line came last, so an appended `inc`
        here would beat the person's `exc` and put the **Work** on the **Shortlist** against their judgment. The
        comparison is by **Work** for that reason, through `doxo work_ids`.
        """
        write(self.folder / "works.jsonl", [{"id": "W0001", **PAPER},
                                            {"id": "W0002", "merged_into": "W0001", **PAPER}])
        (self.folder / DECISIONS).write_text("2 exc E1\n")
        (self.folder / DRAFT).write_text("1 inc I9\n")

        printed, code = self.accept()

        self.assertEqual(code, 0, printed)
        self.assertEqual((self.folder / DECISIONS).read_text(), "2 exc E1\n")
        self.assertIn("skipped 1", printed)
        self.assertIn("nothing to add", run_doxo(["add", NAME], self.review.root, serve=offline)[0])


class RefusesWithoutReachingAnything(unittest.TestCase):
    """The states the command stops on, and the file it leaves alone."""

    def setUp(self):
        self.review, self.folder = review(self, "W0001")
        (self.folder / DECISIONS).write_text("0001 inc I1\n")

    def test_a_search_with_no_agent_file_is_one_line_and_writes_nothing(self):
        assert_stopped(self, ["screen", "--accept", NAME], self.review.root, self.folder / DECISIONS,
                       offline, "nothing accepted", DRAFT)

    def test_a_line_with_no_code_is_refused_because_the_marker_would_take_its_place(self):
        (self.folder / DRAFT).write_text("0002 inc I2\n0003 exc\n")

        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn(f"{DRAFT}:2", printed)
        self.assertIn("not written", printed)
        self.assertEqual((self.folder / DECISIONS).read_text(), "0001 inc I1\n")

    def test_a_decided_work_is_skipped_before_its_line_is_asked_about(self):
        (self.folder / DRAFT).write_text("0001 inc\n")

        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)  # nothing was going to be appended for it
        self.assertIn("skipped 1", printed)

    def test_takes_a_search_name_and_not_a_path(self):
        printed, code = run_doxo(["screen", "--accept", f"./{NAME}"], self.review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("not a path", printed)

    def test_wants_to_be_told_to_accept(self):
        printed, code = run_doxo(["screen", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 2, printed)
        self.assertIn("--accept", printed)


class TheStagesStillReadTheFile(unittest.TestCase):
    """`doxo add`, `doxo check` and `doxo agreement` over an accepted line, and over a draft nobody took."""

    def setUp(self):
        self.review, self.folder = review(self, "W0001", "W0002", "W0003")
        (self.folder / DECISIONS).write_text("0001 exc E1\n")
        (self.folder / DRAFT).write_text("0002 inc I2\n")

    def accept(self):
        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)
        self.assertEqual(code, 0, printed)

    def codes(self):
        return [line.split('"code": "')[-1].split('"')[0]
                for line in (self.folder / "included.jsonl").read_text().splitlines() if line.strip()]

    def test_add_ignores_the_agent_file_until_its_lines_are_accepted(self):
        printed, code = run_doxo(["add", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 1, printed)  # the human screen says exc, and the agent says nothing to add
        self.assertIn("nothing to add", printed)

        self.accept()
        printed, code = run_doxo(["add", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("added 1", printed)
        self.assertIn('"id": "W0002", "status": "inc"', (self.folder / "included.jsonl").read_text())

    def test_a_line_whose_code_is_the_marker_is_refused_too(self):
        """Copying `0002 inc agent` as it stands would put the marker in the code's place, not after it."""
        (self.folder / DRAFT).write_text("0002 inc agent\n")

        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn(f"{DRAFT}:1", printed)
        self.assertEqual((self.folder / DECISIONS).read_text(), "0001 exc E1\n")

    def test_a_humans_later_screen_keeps_the_work_out_of_the_append(self):
        """A line in a screen read after the first decides the Work, so nothing is appended for it."""
        (self.folder / "screening-rescreen.txt").write_text("0002 exc E7 changed my mind\n")

        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual((self.folder / DECISIONS).read_text(), "0001 exc E1\n")
        self.assertIn("skipped 1", printed)
        self.assertIn("nothing to add", run_doxo(["add", NAME], self.review.root, serve=offline)[0])

    def test_a_humans_line_on_another_of_the_works_ids_in_a_later_screen_keeps_it_out_too(self):
        """The case file order does not cover: W0002 is merged into W0001, and the rescreen names W0002.

        `doxo add` settles the IDs of one **Work** by rank, so an appended `W0001 inc` would beat the person's
        `W0002 exc` written later, and put the **Work** on the **Shortlist** against their judgment.
        """
        write(self.folder / "works.jsonl", [{"id": "W0001", **PAPER},
                                            {"id": "W0002", "merged_into": "W0001", **PAPER}])
        (self.folder / DECISIONS).write_text("")
        (self.folder / "screening-rescreen.txt").write_text("2 exc E1\n")
        (self.folder / DRAFT).write_text("1 inc I9\n")

        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual((self.folder / DECISIONS).read_text(), "")
        self.assertIn("skipped 1", printed)
        self.assertIn("nothing to add", run_doxo(["add", NAME], self.review.root, serve=offline)[0])

    def test_a_snowball_round_a_person_screened_counts_as_their_decision(self):
        (self.folder / "screening-snowball-1.txt").write_text("0002 unres - held over\n")

        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual((self.folder / DECISIONS).read_text(), "0001 exc E1\n")
        self.assertIn("skipped 1", printed)

    def test_the_second_screeners_sample_is_not_a_human_screen(self):
        """`screening-second.txt` is the agreement sample, which `doxo add` never reads, so it decides nothing."""
        (self.folder / "screening-second.txt").write_text("0002 exc E1\n")

        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("0002 inc I2 agent", (self.folder / DECISIONS).read_text().splitlines())
        self.assertIn("accepted 1", printed)

    def test_the_marker_never_becomes_the_works_inclusion_code(self):
        self.accept()
        run_doxo(["add", NAME], self.review.root, serve=offline)

        self.assertEqual(self.codes(), ["I2"], "the marker reached the Shortlist as a code")

    def test_check_says_nothing_about_a_draft_and_reports_the_same_line_once_accepted(self):
        """The behaviour this ticket chooses: an unaccepted agent file cannot redden a consistent **Review**.

        `check.py` globs `screening*.txt`, so `screening-agent.txt` is in the sweep and is taken back out of it
        on purpose. A **Work** the agent named that the **Search** holds no record of is a proposal, and nothing a
        run acts on reads it; once the researcher accepts the line it is a decision, and `doxo check` asks for its
        record there and only there -- so the exclusion is no blind spot, and one bad ID is not reported twice.
        """
        (self.folder / DRAFT).write_text("0002 inc I2\n9999 inc I9\n")

        printed, code = run_doxo(["check"], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)  # the draft's unknown Work costs the Review nothing
        self.assertNotIn("9999", printed)

        self.accept()
        printed, code = run_doxo(["check"], self.review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn(f"{DECISIONS}: W9999 has no record", printed)
        self.assertNotIn(f"{DRAFT}: W9999", printed)

    def test_agreement_reads_a_marked_line_as_the_decision_it_is(self):
        """`doxo agreement` compares token two and prints the rest, so a marker changes its figures not at all."""
        def screened(marked):
            built, folder = review(self, *[f"W000{n}" for n in range(1, 6)])
            head = (folder / "search.toml").read_text().split("[agreement]")[0]
            (folder / "search.toml").write_text(
                head + '[agreement]\nrandom_seed = 7\nabstract = 1\ntitle_excluded = 2\n'
                       'title_passed = 1\nalready_seen = ["W0001"]\n')
            (folder / "title_pass.txt").write_text("1 2 3\n")
            (folder / "screening-second.txt").write_text("title 2 3 4 5\n2 inc I1\n3 exc E1\n")
            (folder / DECISIONS).write_text("2 inc I1\n" + ("" if marked else "3 inc I1\n"))
            if marked:
                (folder / DRAFT).write_text("3 inc I1\n")
                printed, code = run_doxo(["screen", "--accept", NAME], built.root, serve=offline)
                self.assertEqual(code, 0, printed)
            self.assertEqual((folder / DECISIONS).read_text().splitlines()[-1],
                             "3 inc I1 agent" if marked else "3 inc I1")
            return run_doxo(["agreement", NAME], built.root, serve=offline)

        plain, marked = screened(marked=False), screened(marked=True)

        self.assertEqual(plain[1], 0, plain[0])
        self.assertEqual(marked[1], 0, marked[0])
        figures = [line for line in plain[0].splitlines() if "agreement=" in line]
        self.assertEqual(figures, [line for line in marked[0].splitlines() if "agreement=" in line],
                         "a marker changed what doxo agreement counted")
        self.assertIn("abstract: n=2 agreement=50.0%", marked[0])
        self.assertIn("W0003 first=inc I1 agent second=exc E1", marked[0])  # read, not skipped


class IsASetupCommand(unittest.TestCase):
    """`doxo screen` sits beside `doxo status` and `doxo keys`, not in the stage order (bautheac/doxo#154)."""

    def setUp(self):
        self.review, self.folder = review(self, "W0001", "W0002")
        (self.folder / DECISIONS).write_text("0001 inc I1\n")
        (self.folder / DRAFT).write_text("0002 inc I2\n")

    def test_is_listed_under_setup_commands_and_not_as_a_stage(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0, printed)
        stages, setup = printed.split("setup commands:", 1)
        self.assertIn("\n  screen ", setup)
        self.assertNotIn("\n    screen ", stages)

    def test_asks_no_source_and_writes_the_one_file_it_appends_to(self):
        asked, before = [], tree(self.review.root)

        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=refused(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, [], f"the command asked a Source: {asked}")
        after = tree(self.review.root)
        self.assertEqual(set(after), set(before), "the command made or removed a file")
        self.assertEqual({name for name in after if after[name] != before[name]},
                         {f"docs/research/{NAME}/{DECISIONS}"})

    def test_prints_no_credential(self):
        printed, code = run_doxo(["screen", "--accept", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)


if __name__ == "__main__":
    unittest.main()
