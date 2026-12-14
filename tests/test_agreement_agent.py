"""`doxo agreement --agent`: how far the agent **Screener** agrees with the researcher's own lines.

An agent's screen is one decision per **Work**, with no title/abstract split, so the comparison a researcher can
honestly report (bautheac/doxo#154, story 70) is of the **Works** both screens name: `screening-agent.txt` against
the lines of `screening_decisions.txt` that are the researcher's own. Every test here runs the command the way a
researcher does and asserts what they see -- the printed counts, the figures, the disagreements, the exit code --
and never a function of the stage.

Four rules decide what the numbers mean, so each is proved rather than assumed. An accepted agent line carries
`screen.MARKER` and must not count as the researcher's, or the agent is scored against its own copy. Each side is
settled the way `doxo add` settles it -- the last line for an ID, then the strongest of `inc`, `unres` and `exc`
among the IDs of one **Work**, with `unc` and `unres` one judgment -- because a report that re-decided that for
itself would disagree with the shortlist the same files produce, and one test runs `doxo add` beside this command
to show they do not. Cohen's kappa has no value for a comparison with nothing in it, or with one decision on both
sides of everything, which an agent screen that barely overlaps a person's hits constantly: both states print a
figure, not a traceback. And "both decided" means what it says, so a **Work** one screen left unresolved is counted
in the wide figures and kept out of the decided ones.

The report without `--agent` is a different question, and the existing second-screener report must not move because
the draft file exists. `tests/test_agreement.py` pins that report line for line; the last class here pins it
unchanged over a **Search** that also holds an agent screen.
"""
import unittest

from fake_network import ENV, offline, run_doxo, throwaway_review, write

NAME = "search-2026-12-10"
DRAFT = "screening-agent.txt"
DECISIONS = "screening_decisions.txt"

# A work as `doxo dedupe` leaves it: with an arXiv ID, so no stage has to ask anything to read it.
PAPER = {"title": "A paper", "year": 2025, "doi": None, "arxiv": "2501.00001", "authors": ["Ada Lovelace"]}


def tree(root):
    """Every file under root, with its bytes: what a read-only run must leave untouched."""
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
    folder = built.search(NAME)
    write(folder / "works.jsonl", [{"id": wid, **PAPER} for wid in ids])
    return built, folder


def six_works(case):
    """A **Review** with **Works** W0001 to W0006, the folder to write two screens into."""
    return review(case, *[f"W000{n}" for n in range(1, 7)])


def unsampled(folder):
    """The **Search**'s definition with no `[agreement]` table: it has never had a second screener sampled."""
    (folder / "search.toml").write_text((folder / "search.toml").read_text().split("[agreement]")[0])


class ReportsTheTwoScreens(unittest.TestCase):
    """The counts and the figures, over the **Works** both the agent and the researcher decided."""

    def setUp(self):
        # Five human decisions and five agent ones over six works: four works both of them named, of which two
        # they both settled. W0006 is the agent's alone and W0005 the researcher's.
        self.review, self.folder = six_works(self)
        (self.folder / DECISIONS).write_text("# my own screen\n1 inc I1\n2 exc E1\n3 unc\n"
                                            "4 inc I1 worth a look\n5 exc E1\n")
        (self.folder / DRAFT).write_text("1 inc I1\n2 inc I2\n3 exc E1\n4 unc - maybe\n6 inc I1\n")

    def agreement(self, *words):
        return run_doxo(["agreement", *words, NAME], self.review.root, serve=offline)

    def test_the_whole_report(self):
        """The counts, both figures, and every disagreement, worked out from those two screens by hand.

        On the four works both named the pair set is (inc,inc) (inc,exc) (exc,unc) (unc,inc): one of four agree,
        so 25.0%; the marginals are inc 2 / exc 1 / unc 1 on each side, so pe = (2*2 + 1*1 + 1*1) / 16 = 0.375 and
        kappa = (0.25 - 0.375) / (1 - 0.375) = -0.2. Dropping the pairs holding an `unc` leaves (inc,inc) and
        (inc,exc): 50.0%, pe = (2*1 + 0*1) / 4 = 0.5, kappa = (0.5 - 0.5) / 0.5 = 0.
        """
        printed, code = self.agreement("--agent")

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "works: agent=5 human=5 both=4\n"
                                  "agent vs human: n=4 agreement=25.0% kappa=-0.20\n"
                                  "agent vs human, both decided: n=2 agreement=50.0% kappa=0.00\n"
                                  "  W0002 agent=inc I2 human=exc E1\n"
                                  "  W0003 agent=exc E1 human=unc\n"
                                  "  W0004 agent=unc - maybe human=inc I1 worth a look\n")

    def test_it_needs_no_agreement_table_and_no_second_screener(self):
        """The agent screen is compared with the person's own file, so a never-sampled Search can be reported."""
        unsampled(self.folder)

        printed, code = self.agreement("--agent")

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=5 human=5 both=4", printed)
        self.assertNotIn("lacks agreement", printed)

    def test_the_flag_can_follow_the_search_name(self):
        """An agent building the argv one word at a time gets the same report."""
        first, _ = self.agreement("--agent")
        second, code = run_doxo(["agreement", NAME, "--agent"], self.review.root, serve=offline)

        self.assertEqual(code, 0, second)
        self.assertEqual(second, first)


class CountsTheAgentLinesAsNotYours(unittest.TestCase):
    """`screen.MARKER` is what separates the researcher's lines from the agent ones `doxo screen --accept` copied."""

    def agree(self, review):
        return run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)

    def test_an_accepted_agent_line_is_not_a_human_decision(self):
        """W0002's only human-file line is the agent's own, copied in and marked: it decides nothing for a person.

        Taking it as the researcher's would score the agent against its own line, and the count would say a person
        had decided two works where they had decided one.
        """
        review, folder = six_works(self)
        (folder / DECISIONS).write_text("1 inc I1\n2 exc E1 agent\n")
        (folder / DRAFT).write_text("1 inc I1\n2 inc I2\n")

        printed, code = self.agree(review)

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed.splitlines()[0], "works: agent=2 human=1 both=1")
        self.assertNotIn("W0002", printed)

    def test_your_earlier_line_beside_an_accepted_one_still_counts_as_yours(self):
        """Two lines for one work, yours first and the agent's accepted one last: the last is not automatically it."""
        review, folder = six_works(self)
        (folder / DECISIONS).write_text("1 exc E1\n1 inc I1 agent\n")
        (folder / DRAFT).write_text("1 inc I1\n")

        printed, code = self.agree(review)

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=1 human=1 both=1", printed)
        self.assertIn("  W0001 agent=inc I1 human=exc E1", printed)

    def test_a_note_naming_an_agent_is_still_yours(self):
        """The marker is one word standing last, which a note ending some other way cannot imitate."""
        review, folder = six_works(self)
        (folder / DECISIONS).write_text("1 inc I1 an agent suggested it\n")
        (folder / DRAFT).write_text("1 exc E9\n")

        printed, code = self.agree(review)

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=1 human=1 both=1", printed)

    def test_a_line_that_ends_with_the_marker_word_is_read_as_the_agents(self):
        """The cost of a positional marker, stated rather than hidden: nothing in the file says otherwise.

        `doxo screen --accept` writes the marker last and never earlier, so it cannot tell this line from an
        accepted one, and the honest report is that the work has no human decision to compare.
        """
        review, folder = six_works(self)
        (folder / DECISIONS).write_text("1 inc I1 flagged by an agent\n")
        (folder / DRAFT).write_text("1 exc E9\n")

        printed, code = self.agree(review)

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed.splitlines()[0], "works: agent=1 human=0 both=0")

    def test_the_agent_file_is_read_whether_or_not_the_agent_marked_it(self):
        """A **Screener** that marked its own draft is not marked twice, so its marked lines are still its screen."""
        review, folder = six_works(self)
        (folder / DECISIONS).write_text("1 inc I1\n")
        (folder / DRAFT).write_text("1 exc E9 agent\n2 inc I2 agent\n")

        printed, code = self.agree(review)

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=2 human=1 both=1", printed)


class OneWorkHoweverItIsNamed(unittest.TestCase):
    """The **Work**, not the ID, is the unit the two screens are matched on."""

    def aliased(self):
        """A **Review** in which `doxo dedupe` recorded W0002 as the same work as W0001."""
        built, folder = review(self, "W0001", "W0002")
        write(folder / "works.jsonl", [{"id": "W0001", **PAPER},
                                       {"id": "W0002", "merged_into": "W0001", **PAPER}])
        return built, folder

    def test_the_agent_can_answer_a_work_you_screened_under_its_other_id(self):
        review, folder = self.aliased()
        (folder / DECISIONS).write_text("1 exc E1\n")
        (folder / DRAFT).write_text("2 inc I2\n")

        printed, code = run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=1 human=1 both=1", printed)
        self.assertIn("  W0001 agent=inc I2 human=exc E1", printed)  # named once, by its First ID

    def test_two_ids_of_one_work_on_the_same_side_count_once(self):
        """Otherwise the agent's two lines look like two works and the researcher's like two more."""
        review, folder = self.aliased()
        (folder / DECISIONS).write_text("1 exc E1\n2 exc E1\n")
        (folder / DRAFT).write_text("1 inc I1\n2 inc I2\n")

        printed, code = run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=1 human=1 both=1", printed)

    def test_a_second_id_only_disagreeing_does_not_lose_the_works_own_decision(self):
        """`1 inc I1` beside `2 exc E1 duplicate` is one **Work** the person passed, in either file order.

        The alias line says which ID is the duplicate; `doxo add` and `doxo status` settle competing IDs of one
        **Work** by `inc` over `unres` over `exc`, and last-line-wins only within an ID. Taking the later line
        across IDs would report this as a person who excluded the work, and the figures would move when someone
        reordered two lines without changing either judgment.
        """
        for human in ("1 inc I1\n2 exc E1 duplicate\n", "2 exc E1 duplicate\n1 inc I1\n"):
            with self.subTest(heads=human.splitlines()[0]):
                review, folder = self.aliased()
                (folder / DECISIONS).write_text(human)
                (folder / DRAFT).write_text("1 inc I1\n")

                printed, code = run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)

                self.assertEqual(code, 0, printed)
                self.assertEqual(printed, "works: agent=1 human=1 both=1\n"
                                          "agent vs human: n=1 agreement=100.0% kappa=undefined\n"
                                          "agent vs human, both decided: n=1 agreement=100.0% kappa=undefined\n")

    def test_the_two_commands_settle_a_conflicting_alias_the_same_way(self):
        """The cross-check C43 asks for: the decision this report counts is the one `doxo add` puts on the list.

        Not equal decisions on the two sides this time -- `exc` written last on the duplicate ID -- so the report
        is only right if it ranked rather than took the last line, and `doxo add` says which of the two it took.
        """
        review, folder = self.aliased()
        (folder / DECISIONS).write_text("1 inc I1\n2 exc E1 duplicate\n")
        (folder / DRAFT).write_text("1 exc E9\n")

        printed, code = run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)
        added, added_code = run_doxo(["add", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("  W0001 agent=exc E9 human=inc I1", printed)  # the person's inc is what speaks
        self.assertEqual(added_code, 0, added)
        self.assertIn("are one work, screened inc and exc: taken as inc", added)
        self.assertIn('"id": "W0001", "status": "inc"', (folder / "included.jsonl").read_text())


class UnresolvedIsNotADecision(unittest.TestCase):
    """`unc` and `unres` are one judgment, and neither of them is a decision the two screens can agree on."""

    def agree(self, human, agent):
        review, folder = six_works(self)
        (folder / DECISIONS).write_text(human)
        (folder / DRAFT).write_text(agent)
        return run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)

    def test_the_two_spellings_of_unresolved_are_one_judgment_not_a_disagreement(self):
        """`add` and `doxo status` read `unc` as `unres`, so scoring them apart invents a disagreement."""
        printed, code = self.agree("1 unc\n", "1 unres - same judgment\n")

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "works: agent=1 human=1 both=1\n"
                                  "agent vs human: n=1 agreement=100.0% kappa=undefined\n"
                                  "agent vs human, both decided: n=0 agreement=undefined kappa=undefined\n")
        self.assertNotIn("W0001 agent=", printed)

    def test_a_work_one_side_left_out_is_counted_but_not_as_both_decided(self):
        """The wide line still shows the pair -- and the disagreement it is -- while the decided line has n=0."""
        printed, code = self.agree("1 unres - held over\n", "1 inc I1\n")

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "works: agent=1 human=1 both=1\n"
                                  "agent vs human: n=1 agreement=0.0% kappa=0.00\n"
                                  "agent vs human, both decided: n=0 agreement=undefined kappa=undefined\n"
                                  "  W0001 agent=inc I1 human=unres - held over\n")

    def test_both_sides_leaving_it_out_is_agreement_and_still_not_a_decision(self):
        """Two screens that both say "cannot tell" agree, and neither of them has decided the work."""
        printed, code = self.agree("1 unc\n", "1 unc\n")

        self.assertEqual(code, 0, printed)
        self.assertIn("agent vs human: n=1 agreement=100.0% kappa=undefined", printed)
        self.assertIn("agent vs human, both decided: n=0 agreement=undefined kappa=undefined", printed)


class MeasuresWhatItCan(unittest.TestCase):
    """The states Cohen's kappa has no answer for, reported instead of raised."""

    def agree(self, review):
        return run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)

    def screened(self, human, agent):
        review, folder = six_works(self)
        (folder / DECISIONS).write_text(human)
        (folder / DRAFT).write_text(agent)
        return review

    def test_no_work_in_common_has_no_figure_and_no_traceback(self):
        """The agent screened works the researcher has not looked at yet: nothing to agree or disagree with."""
        printed, code = self.agree(self.screened("1 inc I1\n2 exc E1\n", "3 inc I1\n4 exc E2\n"))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "works: agent=2 human=2 both=0\n"
                                  "agent vs human: n=0 agreement=undefined kappa=undefined\n"
                                  "agent vs human, both decided: n=0 agreement=undefined kappa=undefined\n")

    def test_agreeing_on_one_decision_everywhere_has_no_kappa_and_no_traceback(self):
        """Every work both named, both sides said `inc`: agreement is 100.0% and kappa has no value."""
        printed, code = self.agree(self.screened("1 inc I1\n2 inc I1\n3 inc I2\n", "1 inc I1\n2 inc I9\n"))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "works: agent=2 human=3 both=2\n"
                                  "agent vs human: n=2 agreement=100.0% kappa=undefined\n"
                                  "agent vs human, both decided: n=2 agreement=100.0% kappa=undefined\n")

    def test_perfect_agreement_over_two_decisions_still_gives_a_kappa(self):
        """Not the guard above: agreeing on `inc` and on `exc` is pe of 0.5, so kappa is 1.00 and prints as one."""
        printed, code = self.agree(self.screened("1 inc I1\n2 exc E1\n", "1 inc I1\n2 exc E2\n"))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "works: agent=2 human=2 both=2\n"
                                  "agent vs human: n=2 agreement=100.0% kappa=1.00\n"
                                  "agent vs human, both decided: n=2 agreement=100.0% kappa=1.00\n")

    def test_the_last_line_for_a_work_is_the_one_compared(self):
        """`1 inc` then `1 exc`: the researcher changed their mind, and the report reads the change."""
        printed, code = self.agree(self.screened("1 inc I1\n1 exc E1 changed my mind\n2 inc I1\n",
                                                 "1 inc I9\n2 inc I1\n"))

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=2 human=2 both=2", printed)
        self.assertIn("  W0001 agent=inc I9 human=exc E1 changed my mind", printed)
        self.assertIn("agent vs human: n=2 agreement=50.0% kappa=0.00", printed)

    def test_a_line_with_no_decision_is_not_counted_as_one(self):
        """One word on a line decides nothing, the way `doxo add` reads it: neither screen holds a work there."""
        printed, code = self.agree(self.screened("1 inc I1\nstray\n", "1 inc I1\n2\n"))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed.splitlines()[0], "works: agent=1 human=1 both=1")

    def test_a_decision_word_doxo_does_not_know_is_compared_as_written(self):
        """Only "unc" is renamed. `add` puts neither this word nor that judgment on the Shortlist, and this
        report keeps them apart instead of folding anything else into `inc`, `unres` or `exc`."""
        printed, code = self.agree(self.screened("1 maybe - undecided\n", "1 inc I9\n"))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "works: agent=1 human=1 both=1\n"
                                  "agent vs human: n=1 agreement=0.0% kappa=0.00\n"
                                  "agent vs human, both decided: n=1 agreement=0.0% kappa=0.00\n"
                                  "  W0001 agent=inc I9 human=maybe - undecided\n")


class ReadsTheReviewAndStops(unittest.TestCase):
    """What the command spares, and what it says when there is nothing to read."""

    def test_a_search_with_no_agent_file_stops_and_names_it(self):
        review, folder = six_works(self)
        (folder / DECISIONS).write_text("1 inc I1\n")
        before = tree(review.root)

        printed, code = run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("nothing to compare", printed)
        self.assertIn(DRAFT, printed)
        self.assertIn("--agent", printed)
        self.assertEqual(len(printed.splitlines()), 1, printed)
        self.assertEqual(tree(review.root), before, "a refused run wrote something")

    def test_a_search_with_no_human_file_reports_zero_and_exits_clean(self):
        """A missing screening_decisions.txt is an empty human screen, not a crash: nothing is both decided."""
        review, folder = six_works(self)
        (folder / DRAFT).write_text("1 inc I1\n")

        printed, code = run_doxo(["agreement", "--agent", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=1 human=0 both=0", printed)

    def test_takes_a_search_name_and_not_a_path(self):
        review, folder = six_works(self)
        (folder / DECISIONS).write_text("1 inc I1\n")
        (folder / DRAFT).write_text("1 inc I1\n")

        printed, code = run_doxo(["agreement", "--agent", f"./{NAME}"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("not a path", printed)

    def test_an_unknown_search_name_lists_the_searches_that_exist(self):
        review, folder = six_works(self)
        (folder / DRAFT).write_text("1 inc I1\n")

        printed, code = run_doxo(["agreement", "--agent", "search-2026-12-1"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn(NAME, printed)


class WritesNothingAsksNothing(unittest.TestCase):
    """`--agent` keeps the promise the stage's own help text makes."""

    def setUp(self):
        self.review, self.folder = six_works(self)
        (self.folder / DECISIONS).write_text("1 inc I1\n2 exc E1\n")
        (self.folder / DRAFT).write_text("1 exc E9\n2 inc I2\n")

    def test_writes_no_file_and_changes_no_byte(self):
        before = tree(self.review.root)

        printed, code = run_doxo(["agreement", "--agent", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual(tree(self.review.root), before, "the report wrote to the Review")

    def test_asks_no_source(self):
        asked = []

        printed, code = run_doxo(["agreement", "--agent", NAME], self.review.root, serve=refused(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, [], f"the command asked a Source: {asked}")

    def test_prints_no_credential(self):
        printed, code = run_doxo(["agreement", "--agent", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)


class LeavesTheSecondScreenerReportAlone(unittest.TestCase):
    """Without `--agent` the stage reports the second screener exactly as it did before an agent screened."""

    def setUp(self):
        """The sample `tests/test_agreement.py` pins its figures from: five works, three title passes, two screens."""
        self.review, self.folder = review(self, *[f"W000{n}" for n in range(1, 6)])
        (self.folder / "search.toml").write_text(
            (self.folder / "search.toml").read_text().split("[agreement]")[0]
            + '[agreement]\nrandom_seed = 7\nabstract = 1\ntitle_excluded = 2\n'
              'title_passed = 1\nalready_seen = ["W0001"]\n')
        (self.folder / "title_pass.txt").write_text("1 2 3\n")
        (self.folder / "screening-second.txt").write_text("title 2 3 4 5\n2 inc I1\n3 exc E1\n")
        (self.folder / DECISIONS).write_text("2 inc I1\n3 inc I1\n")

    def without_flag(self):
        return run_doxo(["agreement", NAME], self.review.root, serve=offline)

    def test_the_draft_file_changes_the_second_screener_report_not_at_all(self):
        plain, code = self.without_flag()
        self.assertEqual(code, 0, plain)
        (self.folder / DRAFT).write_text("2 exc E7\n3 inc I1\n4 unc\n")

        printed, code = self.without_flag()

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, plain, "the agent draft reached the second-screener report")

    def test_the_second_screener_is_not_the_agent(self):
        """`screening-second.txt` is a second person's sample: `--agent` must compare against the draft, not it."""
        (self.folder / DRAFT).write_text("4 inc I9\n")  # the agent decided a work no human line covers

        printed, code = run_doxo(["agreement", "--agent", NAME], self.review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("works: agent=1 human=2 both=0", printed)

    def test_the_two_reports_answer_different_questions(self):
        """Asking with `--agent` prints the agent's figures and no `title:` line, and the plain way cannot see it."""
        (self.folder / DRAFT).write_text("2 exc E7 the agent disagrees\n3 inc I1\n")

        agent_run, code = run_doxo(["agreement", "--agent", NAME], self.review.root, serve=offline)
        plain_run, _ = self.without_flag()

        self.assertEqual(code, 0, agent_run)
        self.assertIn("works: agent=2 human=2 both=2", agent_run)
        self.assertIn("  W0002 agent=exc E7 the agent disagrees human=inc I1", agent_run)
        self.assertNotIn("title:", agent_run)
        self.assertIn("title: n=3 agreement=33.3%", plain_run)
        self.assertNotIn("works:", plain_run)


if __name__ == "__main__":
    unittest.main()
