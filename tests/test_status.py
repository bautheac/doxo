"""`doxo status`: where each **Search** stands, read from the files its stages wrote.

A researcher who has not memorised the stage order, and an agent that has not read it yet, both run this to
find out what is owed next. Everything the report says comes from a file, so two things about the command are
contract rather than detail: it asks no **Source**, and it writes no file. Both are proved the way
`tests/test_guide.py` proves them for `doxo guide` -- a `serve` that records what doxo asked and then refuses it,
so a green run says nothing was asked twice over, and the **Review**'s bytes compared before and after.

The points a **Search** is met at are made by running the stages that make them, not by typing their output out:
which file says a stage ran is the claim under test, and a fixture that guessed the name would pass a report
reading that guess. `doxo search` answers through the faked network `tests/test_search.py` already pins its
bytes against, and `doxo dedupe` needs only the arXiv check it makes about a **Work** that names an arXiv ID.
Later tickets extend this file: `--json` (bautheac/doxo#175), the missing credentials of the next stage
(bautheac/doxo#176), and the decisions an agent screen is waiting to have accepted (bautheac/doxo#180).
"""
import json, os, re, shutil, shlex, tempfile, time, unittest
from unittest import mock

import test_search
from fake_network import ENV, Response, offline, run_doxo, throwaway_review, write

NAME = "search-under-test"

# The two files a researcher writes, named the way the report names them.
DECISIONS, SEEDS = "screening_decisions.txt", "seeds-1.txt"

# The agent Screener's own screen: a proposal no stage reads until `doxo screen --accept` takes it up.
AGENT = "screening-agent.txt"

# A PDF as `doxo inbox` will read it: the marker one starts with and the trailer one ends with. A download cut
# off before the trailer stays in the inbox, so it is nobody's next step.
PDF, CUT_OFF = b"%PDF-1.7\nTitle of W0001\n%%EOF\n", b"%PDF-1.7\nstopped mid-page"

# The head of each of the lines `doxo status` prints under a Search's name.
RUN = "  stages run: "
UNSCREENED = "  unscreened: "
UNACCEPTED = "  unaccepted: "
NEXT = "  next: "


def tree(root):
    """Every file of the Review, by path, as bytes."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def refused(asked):
    """A `serve` that records what doxo asked and then refuses it, so a green run proves nothing was asked."""
    def serve(request):
        asked.append(request.url)
        return offline(request)
    return serve


def dedupe_answer(request):
    """The one answer `doxo dedupe` needs for records that each carry a DOI: arXiv, finding nothing."""
    if "arxiv" in request.url:
        return Response(test_search.EMPTY_FEED)
    return offline(request)


def subcommands():
    """Every name `doxo --help` offers, stage or setup command."""
    printed, code = run_doxo(["--help"], serve=offline)
    assert code == 0, printed
    stages, setup = printed.split("setup commands:\n", 1)
    return ({m.group(1) for m in re.finditer(r"^ {4}(\S+)\s", stages, re.M)}
            | {m.group(1) for m in re.finditer(r"^ {2}(\S+) {2,}", setup, re.M)})


def status(case, review, cwd=None):
    """What `doxo status` prints for this Review, proved safe on the way: no request, no write, no key.

    The two things the command is contracted to do are checked on every run of it, the way
    `tests/test_guide.py` checks them for `doxo guide`: a `serve` that records and then refuses, so a green run
    says nothing was asked twice over, and the **Review**'s bytes compared before and after.
    """
    asked = []
    before = tree(review.root)

    printed, code = run_doxo(["status"], cwd or review.root, refused(asked))

    case.assertEqual(code, 0, printed)
    case.assertEqual(asked, [], "doxo status asked a source")
    case.assertEqual(tree(review.root), before, "doxo status wrote into the Review")
    for secret in ENV.values():
        case.assertNotIn(secret, printed, "doxo status printed the value of a key")
    case.assertNotIn("Traceback", printed)
    return printed


class ReviewWithNothingYet(unittest.TestCase):
    """What `doxo status` says before any Search exists, and what its help promises."""

    def test_a_review_with_no_search_points_at_new_search(self):
        review = throwaway_review(self)

        printed = status(self, review)

        self.assertIn("no Search", printed)
        self.assertIn("doxo new-search", printed, "a researcher with no Search is sent somewhere else")

    def test_the_new_search_it_asks_for_is_a_command_doxo_has(self):
        """For an empty Review the suggestion is the whole report, so it has to be a command that runs."""
        review = throwaway_review(self)

        said = status(self, review)

        printed, code = run_doxo(["new-search", "large language models as equity analysts"], review.root, offline)
        self.assertEqual(code, 0, f"doxo status reported {said!r}, and the command it suggests failed: {printed}")
        made = [p.name for p in review.searches.iterdir() if p.name.startswith("search-")]
        self.assertEqual(len(made), 1, f"doxo new-search created {made}")
        self.assertIn(NEXT + f"doxo search {made[0]}", status(self, review),
                      "the report does not move on once the Search it asked for exists")

    def test_a_search_folder_that_holds_no_search_is_an_empty_review(self):
        review = throwaway_review(self, "notes-on-the-topic")  # not a search-* folder, so not a Search

        printed = status(self, review)

        self.assertIn("doxo new-search", printed)

    def test_help_says_the_command_asks_nothing_and_writes_nothing(self):
        printed, code = run_doxo(["status", "--help"], serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("usage: doxo status [-h]", printed)
        steps = " ".join(printed.split())
        self.assertIn("asks no source and writes no file", steps)
        self.assertIn("screening_decisions.txt", steps, "the help never says what the count is taken from")


class OneSearch(unittest.TestCase):
    """The report of one Search, met at each point its files say it has reached."""

    def setUp(self):
        self.review = test_search.golden(self)
        self.search = self.review.search(NAME)

    def status(self):
        return status(self, self.review)

    def search_the_sources(self):
        """Run the real seed search, so records.jsonl and hits.tsv are that stage's own bytes."""
        printed, code = run_doxo(["search", NAME], self.review.root, test_search.served())
        self.assertEqual(code, 0, printed)

    def dedupe_the_records(self):
        """Run the real dedupe, so works.jsonl holds the Works the report counts, and name them."""
        self.search_the_sources()
        printed, code = run_doxo(["dedupe", NAME], self.review.root, dedupe_answer)
        self.assertEqual(code, 0, printed)
        rows = (self.search / "works.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line)["id"] for line in rows]

    def screen(self, ids, decision="inc"):
        """Write the Search's own screening_decisions.txt, one line for each ID named."""
        (self.search / "screening_decisions.txt").write_text(
            "".join(f"{wid} {decision} I1\n" for wid in ids), encoding="utf-8")

    def test_a_fresh_search_owes_the_seed_search(self):
        printed = self.status()

        self.assertIn(f"{NAME}:", printed)
        self.assertIn(RUN + "none", printed)
        self.assertIn(UNSCREENED + "0 works with no line in screening_decisions.txt", printed)
        self.assertIn(NEXT + f"doxo search {NAME}", printed)

    def test_after_the_seed_search_the_file_that_shows_it_ran_is_records(self):
        self.search_the_sources()

        printed = self.status()

        self.assertIn(RUN + "search\n", printed)
        self.assertIn(NEXT + f"doxo dedupe {NAME}", printed)

    def test_works_from_the_real_stages_wait_for_a_screener(self):
        """After `doxo search` and `doxo dedupe`, every Work of the Search is the researcher's to judge."""
        works = self.dedupe_the_records()
        self.assertGreater(len(works), 1, "dedupe left this test no Works to count")

        printed = self.status()

        self.assertIn(RUN + "search, dedupe\n", printed)
        self.assertIn(UNSCREENED + f"{len(works)} works with no line in screening_decisions.txt", printed)
        self.assertIn(NEXT + f"screen {len(works)} works into {self.search / DECISIONS}",
                      printed, "the step owed does not name the file the Screener writes")

    def test_screening_the_works_moves_the_next_step_to_the_seed_list(self):
        works = self.dedupe_the_records()
        self.screen(works)

        printed = self.status()

        self.assertIn(UNSCREENED + "0 works with no line in screening_decisions.txt", printed)
        self.assertIn(NEXT + f"write the included ids of {NAME} into {self.search / SEEDS}", printed)

    def test_a_file_the_report_names_the_stage_can_open_from_wherever_status_ran(self):
        """A `next:` line is copied into a command, so its path has to reach the file from any folder.

        `doxo snowball` opens its seed list relative to the folder the researcher stands in, and `doxo status`
        runs from any folder of the **Review** at all: a path written relative to the Review root is one that
        fails for the researcher who was standing in the **Search** when the report told them to use it.
        """
        works = self.dedupe_the_records()
        self.screen(works)
        (self.search / SEEDS).write_text("W0001\n", encoding="utf-8")

        printed, code = run_doxo(["status"], self.search, offline)

        self.assertEqual(code, 0, printed)
        said = [line[len(NEXT):] for line in printed.splitlines() if line.startswith(NEXT)]
        self.assertEqual(said, [f"doxo snowball {NAME} 1 {self.search / SEEDS}"], printed)
        self.assertTrue(os.path.exists(said[0].split()[-1]), "the report points at a seed list that is not there")

    def test_the_seed_list_is_asked_for_once_and_a_round_moves_past_it(self):
        """A Search with a round behind it is not asked to write a second seed list (docs/reference.md, step 3)."""
        works = self.dedupe_the_records()
        self.screen(works)
        (self.search / "seeds-1.txt").write_text("W0001\n", encoding="utf-8")

        self.assertIn(NEXT + f"doxo snowball {NAME} 1 {self.search / SEEDS}", self.status())
        write(self.search / "snowball-1.jsonl", [{"id": "S1-0001", "title": "Snowballed", "passes_rule": True}])

        printed = self.status()

        self.assertIn(RUN + "search, dedupe, snowball\n", printed)
        self.assertIn(UNSCREENED + "1 work", printed)  # the candidate the round found is the next one to screen

    def test_a_work_is_counted_once_whichever_of_its_ids_the_screen_names(self):
        """`doxo dedupe` may mark a Work merged_into an earlier one; a screen speaks for the Work, not the row."""
        write(self.search / "works.jsonl", [
            {"id": "W0001", "title": "One work", "doi": "10.1/one"},
            {"id": "W0002", "title": "Another version of it", "doi": "10.1/two", "merged_into": "W0001"}])
        for named in ("W0001 inc I1\n", "2 inc I1\n", "W0002 inc I1\n"):
            with self.subTest(screen=named.strip()):
                (self.search / "screening_decisions.txt").write_text(named, encoding="utf-8")
                self.assertIn(UNSCREENED + "0 works with no line in screening_decisions.txt", self.status())

    def test_add_is_owed_again_when_a_later_screen_includes_a_work_it_has_no_row_for(self):
        """docs/reference.md, step 5: run `doxo expand`, screen, and run `doxo add` again."""
        works = self.dedupe_the_records()
        self.screen(works)
        write(self.search / "snowball-1.jsonl", [])
        write(self.search / "included.jsonl", [
            {"id": "W0001", "status": "inc", "code": "I1", "title": "One", "access_route": "publisher"}])

        printed = self.status()

        self.assertIn(RUN + "search, dedupe, snowball, add\n", printed)
        self.assertIn(NEXT + f"doxo add {NAME}", printed, "a screened-in Work with no Shortlist row goes unreported")

    def test_a_row_access_would_skip_does_not_hold_access_open(self):
        """`doxo access` looks at one row per Work, and at no excluded one, so neither can leave it owed.

        A Shortlist row carrying `exc`, and the second row of a Work already on the list, are both rows the stage
        passes by (docs/reference.md, "Data traps"). Counting them would keep the report on `doxo access` for a
        **Search** whose every following stage had run, and following the recommendation would change nothing.
        """
        write(self.search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "One",
                                              "doi": "10.1/one", "arxiv": None}])
        write(self.search / "works.jsonl", [
            {"id": "W0001", "title": "One work", "doi": "10.1/one"},
            {"id": "W0002", "title": "Two work", "doi": "10.1/two"}])
        (self.search / "screening_decisions.txt").write_text("W0001 inc I1\nW0002 exc E2\n", encoding="utf-8")
        write(self.search / "snowball-1.jsonl", [])
        write(self.search / "expand.jsonl", [])
        write(self.search / "included.jsonl", [
            {"id": "W0001", "status": "inc", "code": "I1", "title": "One", "access_route": "none found"},
            {"id": "W0002", "status": "exc", "code": "E2", "title": "Two"},  # excluded: never looked up
            {"id": "W0003", "status": "inc", "code": "I1", "title": "One again", "merged_into": "W0001"}])

        printed = self.status()

        self.assertIn(NEXT + f"doxo versions {NAME}", printed)
        self.assertNotIn("doxo access", printed, "a row doxo access skips is holding the report on it")

    def test_a_finished_search_is_pointed_at_the_library_it_was_never_synced_to(self):
        """Nothing of the Search is owed, so the report names the first stage that leaves no file to show."""
        self.search_the_sources()
        write(self.search / "works.jsonl", [{"id": "W0001", "title": "One work", "doi": "10.1/one"}])
        self.screen(["W0001"])
        (self.search / "seeds-1.txt").write_text("W0001\n", encoding="utf-8")
        write(self.search / "snowball-1.jsonl", [])
        write(self.search / "included.jsonl", [
            {"id": "W0001", "status": "inc", "code": "I1", "title": "One", "access_route": "publisher"}])
        write(self.search / "expand.jsonl", [])
        hunted(self.search, "W0001")
        self.review.bibliography.write_text("@article{W0001,\n title = {One work}\n}\n", encoding="utf-8")

        printed = self.status()

        self.assertIn(RUN + "search, dedupe, snowball, add, expand, versions, bibliography\n", printed)
        self.assertIn(NEXT + "doxo sync --dry-run", printed)

    def test_a_pdf_left_for_doxo_inbox_is_the_step_owed(self):
        """`doxo versions` ends by telling the researcher to download by hand; until one lands, nothing is owed."""
        self.search_the_sources()
        write(self.search / "works.jsonl", [{"id": "W0001", "title": "One work", "doi": "10.1/one"}])
        self.screen(["W0001"])
        write(self.search / "snowball-1.jsonl", [])
        write(self.search / "included.jsonl", [
            {"id": "W0001", "status": "inc", "code": "I1", "title": "One", "access_route": "none found"}])
        write(self.search / "expand.jsonl", [])
        hunted(self.search, "W0001")
        self.review.bibliography.write_text("@article{W0001,\n title = {One work}\n}\n", encoding="utf-8")
        self.assertIn(NEXT + "doxo sync --dry-run", self.status())

        (self.search / "fulltext" / "inbox").mkdir(parents=True, exist_ok=True)
        (self.search / "fulltext" / "inbox" / "download-W0001.pdf").write_bytes(PDF)

        self.assertIn(NEXT + f"doxo inbox {NAME}", self.status())


class RecommendationsThatCanRun(unittest.TestCase):
    """A `next:` line is copied into a command, so that command has to run on the state being reported.

    `doxo add` writes no `included.jsonl` when its screens include nothing, and the stages after it open that file
    without looking first, so an all-excluded **Search** is one no later stage can be recommended to. The screens
    are read the way `doxo add` reads them for the same reason: a **Work** that a later file takes back out is one
    the stage will not add, so recommending the stage names a run that changes nothing, and the report says the
    same thing forever -- which is precisely what an agent obeying it would do (bautheac/doxo#154, story 62).
    """

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.search = self.review.search(NAME)
        write(self.search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "One work",
                                              "doi": "10.1/one", "arxiv": "2401.00001"}])
        # Both works name an arXiv copy, so `doxo add` settles their route without asking a source at all.
        write(self.search / "works.jsonl", [
            {"id": "W0001", "title": "One work", "doi": "10.1/one", "arxiv": "2401.00001"},
            {"id": "W0002", "title": "Two work", "doi": "10.1/two", "arxiv": "2401.00002"}])

    def screen(self, main, later=None):
        """Write the Search's screens: the authoritative file, and the rescreen file if there is one."""
        (self.search / DECISIONS).write_text(main, encoding="utf-8")
        if later:
            (self.search / "screening-rescreen.txt").write_text(later, encoding="utf-8")

    def snowball_round(self):
        """Give the Search its first round: docs/reference.md runs the seed list and `doxo snowball` before
        `doxo add`, so a report that is meant to reach the Shortlist stages needs one behind it."""
        (self.search / SEEDS).write_text("W0001\nW0002\n", encoding="utf-8")
        write(self.search / "snowball-1.jsonl", [])

    def test_add_is_owed_until_the_stage_has_written_the_shortlist(self):
        self.screen("W0001 inc I1\nW0002 inc I1\n")
        self.snowball_round()

        first = status(self, self.review)

        self.assertIn(NEXT + f"doxo add {NAME}", first)
        printed, code = run_doxo(["add", NAME], self.review.root, offline)
        self.assertEqual(code, 0, printed)

        again = status(self, self.review)
        self.assertIn(RUN + "search, dedupe, snowball, add\n", again)
        self.assertNotIn(NEXT + f"doxo add {NAME}", again, "the report still says add after add wrote the file")
        self.assertIn(NEXT + f"doxo expand {NAME}", again, "the Shortlist now exists, so expand is what is owed")

    def test_a_work_a_later_screen_takes_back_out_does_not_keep_add_owed(self):
        """`screening-rescreen.txt` replaces the authoritative line for a Work, as it does for `doxo add`."""
        self.screen("W0001 inc I1\nW0002 inc I1\n", "W0001 exc E1\nW0002 exc E1\n")
        self.snowball_round()

        printed = status(self, self.review)

        self.assertIn(NEXT + "doxo check", printed)
        self.assertNotIn("doxo add", printed, "a Work every screen takes back out is reported as owed a row")
        said, code = run_doxo(["add", NAME], self.review.root, offline)  # the stage agrees with the report
        self.assertIn("nothing to add", said)
        self.assertEqual(code, 1, said)
        self.assertFalse((self.search / "included.jsonl").exists())

    def test_the_stronger_decision_between_two_ids_of_one_work_is_the_one_that_counts(self):
        """`doxo add` takes inc over unres over exc between the IDs of one Work, whichever order they were written.

        A "duplicate" line on the second ID of a Work the first ID includes must not read here as the Work being
        taken back out: the stage adds it all the same, and a report that thought otherwise would keep naming a
        command that has nothing left to do for it (add.py settles this with kept_rows.RANK).
        """
        write(self.search / "works.jsonl", [
            {"id": "W0001", "title": "One work", "doi": "10.1/one", "arxiv": "2401.00001"},
            {"id": "W0002", "title": "The same work again", "doi": "10.1/two", "arxiv": "2401.00002",
             "merged_into": "W0001"}])
        self.screen("W0002 exc E1\nW0001 inc I1\n")
        self.snowball_round()

        printed = status(self, self.review)

        self.assertIn(NEXT + f"doxo add {NAME}", printed)
        said, code = run_doxo(["add", NAME], self.review.root, offline)
        self.assertEqual(code, 0, said)
        self.assertIn("are one work, screened exc and inc: taken as inc", " ".join(said.split()))
        self.assertNotIn(NEXT + f"doxo add {NAME}", status(self, self.review),
                         "the report names doxo add after the run took the Work in")

    def test_a_work_with_no_open_copy_is_still_sent_to_versions(self):
        """The gate is the stage's own list, not a blanket refusal: `none found` is a copy still to hunt."""
        self.screen("W0001 inc I1\nW0002 inc I1\n")
        self.snowball_round()
        write(self.search / "included.jsonl", [
            {"id": "W0001", "status": "inc", "code": "I1", "title": "One", "access_route": "none found"},
            {"id": "W0002", "status": "inc", "code": "I1", "title": "Two", "access_route": "none found"}])
        write(self.search / "expand.jsonl", [])

        printed = status(self, self.review)

        self.assertIn(NEXT + f"doxo versions {NAME}", printed)

    def test_a_shortlist_with_copies_known_is_not_sent_to_hunt_versions(self):
        """`doxo versions` writes versions.tsv only for the works it hunts, and here it hunts none.

        With every included Work already on an open route, `hunt()` has nothing to select, prints
        `found 0 of 0` and never reaches the one call that writes the file. A report that keyed the step on the
        missing file alone would name the same no-op for the rest of the **Search**'s life, which is what an agent
        following it would do (docs/reference.md, "Starting a new Search", step 6).
        """
        self.screen("W0001 inc I1\nW0002 inc I1\n")
        self.snowball_round()
        write(self.search / "expand.jsonl", [])
        write(self.search / "included.jsonl", [
            {"id": wid, "status": "inc", "code": "I1", "title": f"Title of {wid}", "arxiv": f"2401.0000{n}",
             "access_route": "arXiv", "doi": f"10.1/{wid.lower()}"}
            for n, wid in enumerate(("W0001", "W0002"), start=1)])

        printed = status(self, self.review)

        self.assertIn(NEXT + "doxo bibliography", printed)
        self.assertNotIn("doxo versions", printed, "every copy is known, so there is nothing left to hunt")
        said, code = run_doxo(["versions", NAME], self.review.root, offline)
        self.assertEqual(code, 0, said)
        self.assertIn("found 0 of 0", said)
        self.assertFalse((self.search / "versions.tsv").exists(), "the no-op run wrote versions.tsv after all")
        self.assertIn(NEXT + "doxo bibliography", status(self, self.review),
                      "the report went back to doxo versions after running it changed nothing")

    def test_a_round_screen_alone_is_counted_as_unscreened_but_decides_the_next_step(self):
        """The count is the authoritative file alone; the step is what a run acts on. Two facts, two readings."""
        self.screen("W0001 unres U1\n", None)
        (self.search / "screening-snowball-1.txt").write_text("W0002 exc E2\n", encoding="utf-8")

        printed = status(self, self.review)

        self.assertIn(UNSCREENED + "1 work", printed, "the count is the authoritative file alone: W0002 stays owed a line")
        self.assertIn(NEXT + f"screen 1 works into {self.search / DECISIONS}", printed)

    def hand_round(self, route, pdf="someone-elses-copy.pdf", versions=True):
        """Bring the Search to step 6 of the flow: a round done, a Shortlist with that route, and a stray PDF."""
        self.screen("W0001 inc I1\nW0002 inc I1\n")
        self.snowball_round()
        write(self.search / "expand.jsonl", [])
        write(self.search / "included.jsonl", [
            {"id": wid, "status": "inc", "code": "I1", "title": f"Title of {wid}", "doi": f"10.1/{wid.lower()}",
             "arxiv": f"2401.0000{n}", "access_route": route}
            for n, wid in enumerate(("W0001", "W0002"), start=1)])
        if versions:
            hunted(self.search, "W0001", "W0002")
        if pdf:
            (self.search / "fulltext" / "inbox").mkdir(parents=True, exist_ok=True)
            (self.search / "fulltext" / "inbox" / pdf).write_bytes(PDF)

    def test_a_copy_waiting_without_a_pdf_suffix_is_still_the_inbox_step(self):
        """`doxo inbox` reads every entry of the folder, so the report counts them the same way.

        A PDF downloaded by hand arrives as `paper.PDF`, or as `paper`, as often as it arrives with the lowercase
        extension the stage's own message shows. An extension filter skipped it and sent the researcher to
        `doxo bibliography` with the copy still sitting unfiled (docs/reference.md, step 6).
        """
        for named in ("One_Work.PDF", "downloaded-copy", "one-more.pdf"):
            with self.subTest(inbox=named):
                self.hand_round("none found", pdf=named)
                self.assertIn(NEXT + f"doxo inbox {NAME}", status(self, self.review))

    def test_a_download_cut_off_before_its_trailer_is_not_a_step_owed(self):
        """A truncated PDF is left in the inbox by the reader, so recommending a run over it goes nowhere."""
        self.hand_round("none found", pdf="half-a-paper.pdf")
        (self.search / "fulltext" / "inbox" / "half-a-paper.pdf").write_bytes(CUT_OFF)

        printed = status(self, self.review)

        self.assertNotIn("doxo inbox", printed, "the stage leaves a PDF it cannot read, so the report loops")
        self.assertIn(NEXT + "doxo bibliography", printed)

    def test_a_second_search_screened_in_after_the_export_owes_the_bibliography_again(self):
        """The bibliography is the **Review**'s one file, so its presence cannot settle a later **Search**.

        docs/reference.md: "After changing `included.jsonl`, run `doxo bibliography` and `doxo sync`". Exported
        for one **Search** and then screened in a second, the file is there but stale, and the next step is the
        re-export -- not the sync, which would push a library built from half the **Review**.
        """
        first = self.review.search(NAME)
        (first / "screening_decisions.txt").write_text("W0001 inc I1\nW0002 inc I1\n", encoding="utf-8")
        self.snowball_round()
        write(first / "expand.jsonl", [])
        write(first / "included.jsonl", [
            {"id": wid, "status": "inc", "code": "I1", "title": f"Title of {wid}", "doi": f"10.1/{wid.lower()}",
             "arxiv": f"2401.0000{n}", "access_route": "arXiv"}
            for n, wid in enumerate(("W0001", "W0002"), start=1)])
        self.review.bibliography.write_text("@article{W0001,\n title = {One work}\n}\n", encoding="utf-8")
        self.assertIn(NEXT + "doxo sync --dry-run", status(self, self.review))

        later = self.review.search("search-b")
        later.mkdir()
        write(later / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "Brand new",
                                        "doi": "10.1/new", "arxiv": None}])
        write(later / "works.jsonl", [{"id": "W0003", "title": "Brand new", "doi": "10.1/new"}])
        write(later / "included.jsonl", [
            {"id": "W0003", "status": "inc", "code": "I1", "title": "Brand new", "access_route": "arXiv"}])
        os.utime(later / "included.jsonl", (time.time() + 5, time.time() + 5))

        printed = status(self, self.review)

        self.assertIn(NEXT + "doxo bibliography", printed, "a Shortlist newer than the bibliography is not noticed")
        self.assertIn(f"{NAME}:", printed)

    def test_a_work_shortlisted_after_the_hunt_is_owed_one(self):
        """`versions.tsv` is read for the works it names, not just for being there.

        `doxo versions` records each work as it attempts it, so a file from an earlier run says nothing about a
        work screened in since -- nor about the works a run cut short never reached. Keying the step on the file's
        presence sent the **Review** to the export with that copy never hunted, and the hunt is the step the docs
        put before it (docs/reference.md, "Starting a new Search", step 6).
        """
        self.hand_round("none found", pdf=None)
        (self.search / "screening_decisions.txt").write_text(
            "W0001 inc I1\nW0002 inc I1\nW0003 inc I1\n", encoding="utf-8")
        with open(self.search / "included.jsonl", "a", encoding="utf-8") as f:
            f.write('{"id": "W0003", "status": "inc", "code": "I1", "title": "Three",'
                    ' "doi": "10.1/w0003", "access_route": "none found"}\n')

        self.assertIn(NEXT + f"doxo versions {NAME}", status(self, self.review),
                      "a work on the Shortlist with no row in versions.tsv is not owed a hunt")

    def test_a_failed_hunt_is_owed_another(self):
        """`failed` in versions.tsv is not a hunt: the stage printed what failed and went on.

        docs/reference.md, "Data traps": "`doxo versions` tries each download once, with no retry, goes on, and
        records the **Work** as `failed` unless it found a copy or the row already read `found` or `rejected`.
        Rerun it to settle those works." A report that read the row as coverage would send the **Review** to the
        export and never retry, even after the **Source** recovers.
        """
        self.hand_round("none found", pdf=None, versions=False)
        hunted(self.search, "W0001", "W0002", result="failed")

        self.assertIn(NEXT + f"doxo versions {NAME}", status(self, self.review))

    def test_a_settled_hunt_is_not_owed_another(self):
        """The other side of the same column: `none` is an answer, and `toolarge` is the hand download's turn."""
        for result in ("none", "toolarge", "found"):
            with self.subTest(result=result):
                self.hand_round("none found", pdf=None, versions=False)
                hunted(self.search, "W0001", "W0002", result=result)

                self.assertNotIn(NEXT + f"doxo versions {NAME}", status(self, self.review))

    def test_a_hand_written_bibliography_entry_owes_the_export_again(self):
        """`manual.bib` is one of the two files `doxo bibliography` reads, and no stage ever rewrites it.

        The export is owed when the entry made by hand is newer than it, not only when a **Shortlist** is: a
        **Work** with no DOI and no arXiv ID is only in the bibliography because someone wrote its entry, and a
        correction to that entry would otherwise never be exported.
        """
        self.hand_round("none found", pdf=None)
        hunted(self.search, "W0001", "W0002", result="none")
        write(self.search / "expand.jsonl", [])
        self.review.bibliography.write_text("@article{W0001,\n title = {One work}\n}\n", encoding="utf-8")
        self.assertNotIn(NEXT + "doxo bibliography", status(self, self.review))

        (self.search / "manual.bib").write_text("% W0002\n@article{W0002,\n title = {Two work}\n}\n",
                                                encoding="utf-8")
        os.utime(self.search / "manual.bib", (time.time() + 5, time.time() + 5))

        self.assertIn(NEXT + "doxo bibliography", status(self, self.review),
                      "a manual entry newer than the bibliography is not noticed")

    def test_an_entry_the_reader_refuses_is_not_counted_as_a_waiting_copy(self):
        """A login page saved into the inbox stays there by design, and `doxo inbox` says so and moves on."""
        self.hand_round("none found", pdf=None)
        (self.search / "fulltext" / "inbox").mkdir(parents=True, exist_ok=True)
        (self.search / "fulltext" / "inbox" / "paywall-login.html").write_text("<html>login</html>", encoding="utf-8")

        printed = status(self, self.review)

        self.assertNotIn("doxo inbox", printed, "a file that is not a PDF is not work for doxo inbox")
        self.assertIn(NEXT + "doxo bibliography", printed)

    def test_a_pdf_no_work_wants_does_not_hold_the_report_on_inbox(self):
        """`doxo inbox` files only the works still needing a copy and deliberately leaves the rest in the folder.

        So an inbox with a leftover PDF is not a step owed when every included **Work** already has its copy
        known: the run prints `no match, left in inbox`, removes nothing, and the report would name the same no-op
        forever instead of reaching `doxo bibliography` and the library (bautheac/doxo#154, story 61).
        """
        self.hand_round("arXiv")

        printed = status(self, self.review)

        self.assertIn(NEXT + "doxo bibliography", printed)
        self.assertNotIn("doxo inbox", printed, "a PDF of a work already filed is not work for doxo inbox")

    def test_a_pdf_still_wanted_is_the_inbox_step_owed(self):
        """The gate is the stage's own list, not a refusal: with a work still needing a copy, inbox is owed."""
        self.hand_round("none found")

        printed = status(self, self.review)

        self.assertIn(NEXT + f"doxo inbox {NAME}", printed)

    def test_one_id_naming_two_works_is_reported_rather_than_ending_the_report(self):
        """`shortlist.needing_copy` stops a run on a clash; a report answers it and carries on.

        The selector reads every **Shortlist** of the **Review** as one, and one ID naming two different **Works**
        ends it with `sys.exit`. Taken literally that kills the whole of `doxo status` -- every **Search**,
        including ones whose next step is only the screening -- on data the researcher has to fix by hand. The
        clash is the state of the two **Searches** that hold it, and `doxo check` is the command that names the ID
        and the files (docs/reference.md, "Data traps").
        """
        other, untouched = self.review.search("search-b"), self.review.search("search-c")
        other.mkdir()
        untouched.mkdir()
        self.screen("W0001 inc I1\nW0002 inc I1\n")
        self.snowball_round()
        write(self.search / "expand.jsonl", [])
        write(self.search / "included.jsonl", [
            {"id": "W0001", "status": "inc", "code": "I1", "title": "One work", "doi": "10.1/aaa",
             "access_route": "none found"},
            {"id": "W0002", "status": "inc", "code": "I1", "title": "Two work", "doi": "10.1/two",
             "access_route": "none found"}])
        # The same ID on the two Shortlists, for two works that share no identifier and no title.
        write(other / "included.jsonl", [
            {"id": "W0001", "status": "inc", "code": "I1", "title": "A different work", "doi": "10.1/bbb",
             "access_route": "none found"}])

        printed = status(self, self.review)  # exits 0: the clash is reported, not fatal

        blocks = [block.splitlines()[0] for block in printed.strip().split("\n\n")]
        self.assertEqual(blocks, ["search-b:", "search-c:", f"{NAME}:"],
                         "the report died on the clashing Searches instead of listing all three")
        self.assertIn(NEXT + "doxo check", printed, "the clashing Search was not sent to the gate that names it")
        self.assertIn(NEXT + "doxo search search-c", printed, "the unaffected Search lost its own next step")

    def test_a_search_with_nothing_included_names_no_stage_that_needs_a_shortlist(self):
        self.screen("W0001 exc E1\nW0002 exc E2\n")

        printed = status(self, self.review)

        for stage in ("add", "expand", "access", "versions", "inbox", "bibliography", "sync"):
            self.assertNotIn(f"doxo {stage}", printed, f"the report names doxo {stage} on a no-Shortlist Search")
        self.assertNotIn("write the included ids", printed, "nothing was included, so there is no seed list to write")
        self.assertIn(NEXT + "doxo check", printed)
        said, code = run_doxo(["check"], self.review.root, offline)
        self.assertNotIn("Traceback", said)
        self.assertIn(code, (0, 1), said)

    def test_another_search_with_a_shortlist_lets_the_review_wide_stages_be_named(self):
        """`doxo bibliography` and `doxo sync` read the Shortlists that exist, not one Search's own."""
        other = self.review.search("search-b")
        other.mkdir()
        write(other / "included.jsonl", [
            {"id": "W0003", "status": "inc", "code": "I1", "title": "Three", "access_route": "arXiv"}])
        self.screen("W0001 exc E1\nW0002 exc E2\n")

        printed = status(self, self.review)

        block = [b for b in printed.strip().split("\n\n") if b.startswith(f"{NAME}:")][0]
        self.assertIn(NEXT + "doxo bibliography", block, "the Review has rows to export, so bibliography is owed")


class ReportNamesOnlyWhatDoxoOffers(unittest.TestCase):
    """Every stage and every command the report prints is one the installed doxo actually has.

    The report is prose about a stage list, and a stage list moves: a ticket renames a stage, or a hand step
    starts to look like a command, and the line a researcher is told to run is a line that fails. Both halves of
    it are read back from `doxo --help`, which is where a reader of the report checks them anyway.
    """

    def report(self, review, cwd=None):
        printed, code = run_doxo(["status"], cwd or review.root, offline)
        self.assertEqual(code, 0, printed)
        return printed

    def test_every_stage_the_report_lists_is_a_stage_doxo_lists(self):
        review = throwaway_review(self, NAME)
        write(review.search(NAME) / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "One",
                                                      "doi": "10.1/one", "arxiv": None}])
        write(review.search(NAME) / "works.jsonl", [{"id": "W0001", "title": "One", "doi": "10.1/one"}])
        (review.search(NAME) / "screening_decisions.txt").write_text("W0001 inc I1\n", encoding="utf-8")
        offered = subcommands()

        printed = self.report(review)

        listed = [line[len(RUN):] for line in printed.splitlines() if line.startswith(RUN)]
        self.assertEqual(len(listed), 1, printed)
        self.assertNotEqual(listed[0], "none", "nothing was listed as run, so this test proved nothing")
        for stage in listed[0].split(", "):
            self.assertIn(stage, offered, f"doxo status lists {stage} as a stage; doxo --help does not")

    def test_every_command_doxo_status_recommends_is_a_command_doxo_has(self):
        """A `next:` line that starts with doxo has to name a subcommand, or the report sends a reader nowhere."""
        review = throwaway_review(self, NAME)
        write(review.search(NAME) / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "One",
                                                      "doi": "10.1/one", "arxiv": None}])
        write(review.search(NAME) / "works.jsonl", [{"id": "W0001", "title": "One", "doi": "10.1/one"}])
        (review.search(NAME) / "screening_decisions.txt").write_text("W0001 inc I1\n", encoding="utf-8")
        write(review.search(NAME) / "expand.jsonl", [])
        offered = subcommands()

        said = [line[len(NEXT):] for line in self.report(review).splitlines() if line.startswith(NEXT)]

        self.assertTrue(said, "the report recommends nothing at all")
        for line in said:
            if line.startswith("doxo "):
                self.assertIn(line.split()[1], offered, f"doxo status says to run {line!r}, which is no command")


def empty(request):
    """An answer with nothing found, from any source, so a stage runs to the end of its queries."""
    if "arxiv" in request.url:
        return Response('<feed xmlns="http://www.w3.org/2005/Atom"></feed>')
    return Response({"results": [], "meta": {"count": 0}, "total": 0})


def hunted(folder, *ids, result="found"):
    """A versions.tsv that has hunted those works, in the shape `doxo versions` writes: header, then one row."""
    header = "id\tresult\thost\tcandidates_tried\tscholar\turl"
    (folder / "versions.tsv").write_text(
        header + "".join(f"\n{wid}\t{result}\tpublisher.example\t2\t\t" for wid in ids) + "\n", encoding="utf-8")


def recommended(printed):
    """The `next:` lines of a report, one per **Search**, as printed."""
    return [line[len(NEXT):] for line in printed.splitlines() if line.startswith(NEXT)]


class RecommendationsAreCopyable(unittest.TestCase):
    """A `next:` line is meant to be pasted back, so it has to split into the words the stage takes.

    The **Search**'s folder reaches the line as an absolute path, and `doxo.toml` may sit under one with a space
    in it: a researcher's `My Review` folder, a drive named for a sentence. A path interpolated raw is then two
    words where the stage wants one, and the command the report told the researcher to run dies in argparse
    before it reads anything. `shlex.split` of the printed line against the words the report meant is the
    assertion that says the line is executable; searching it for a quote character passes on a line quoted in the
    wrong place, and an empty **Review** or a Search name alone cannot reach the case at all.
    """

    def setUp(self):
        parent = tempfile.mkdtemp(prefix="My Review ")
        self.addCleanup(shutil.rmtree, parent, True)
        with mock.patch.object(tempfile, "tempdir", parent):
            self.review = throwaway_review(self, NAME)
        self.search = self.review.search(NAME)
        self.assertIn(" ", str(self.review.root), "the Review did not land under a folder with a space")
        write(self.search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "One",
                                              "doi": "10.1/one", "arxiv": None}])
        # The work carries its OpenAlex ID, so `doxo snowball` resolves the seed without asking which ID a DOI
        # maps to, and the only request the run makes is for the works it cites.
        write(self.search / "works.jsonl", [{"id": "W0001", "title": "One work", "doi": "10.1/one",
                                            "arxiv": "2401.00001", "openalex": "W42"}])
        (self.search / DECISIONS).write_text("W0001 inc I1\n", encoding="utf-8")

    def test_the_snowball_line_it_prints_splits_into_the_words_the_stage_takes(self):
        (self.search / SEEDS).write_text("W0001\n", encoding="utf-8")

        said = recommended(status(self, self.review))

        self.assertEqual(len(said), 1, said)
        self.assertEqual(shlex.split(said[0]), ["doxo", "snowball", NAME, "1", str(self.search / SEEDS)],
                         "the recommended command does not split into what doxo snowball takes")

    def test_the_same_line_reaches_the_stage_instead_of_argparse(self):
        """Code 2 is argparse refusing the words; the stage itself may stop for its own reasons and that is fine."""
        (self.search / SEEDS).write_text("W0001\n", encoding="utf-8")
        words = shlex.split(recommended(status(self, self.review))[0])

        printed, code = run_doxo(words[1:], self.review.root, empty)

        self.assertNotEqual(code, 2, f"doxo refused the line doxo status printed {words}: {printed}")
        self.assertNotIn("Traceback", printed)
        self.assertTrue((self.search / "snowball-1.jsonl").exists(), "the round the line asked for did not happen")

    def test_the_file_a_hand_step_names_is_one_word_to_copy(self):
        said = recommended(status(self, self.review))

        self.assertEqual(shlex.split(said[0])[-1], str(self.search / SEEDS),
                         "the seed list in the hand step splits in two, so it is not one path to copy")

    def test_a_search_name_needing_quotes_is_one_word_in_the_hand_step_too(self):
        """The seed sentence names a Search as well as a file, and the name is quoted the same way.

        A folder may be called `search-a b`: a name is not a path, and `doxo new-search --name` asks nothing else
        of it. That name is the word every stage takes on the command line, so the report has to hand it over as
        one token -- the promise `docs/reference.md` makes for both halves of those sentences, and the case a
        Review under a spaced folder does not reach, because its Search is named `search-<date>`.
        """
        review = throwaway_review(self, "search-a b")
        search = review.search("search-a b")
        write(search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "One",
                                         "doi": "10.1/one", "arxiv": None}])
        write(search / "works.jsonl", [{"id": "W0001", "title": "One work", "doi": "10.1/one",
                                        "arxiv": "2401.00001"}])
        (search / DECISIONS).write_text("W0001 inc I1\n", encoding="utf-8")

        said = recommended(status(self, review))

        self.assertEqual(len(said), 1, said)
        self.assertIn("write the included ids of", said[0],
                      f"the step owed for a screened-in Search is the seed list: {said[0]!r}")
        words = shlex.split(said[0])
        self.assertEqual(words[words.index("of") + 1:words.index("into")], ["search-a b"],
                         f"the Search name is not one word in the line a person is told to act on: {said[0]!r}")


class SeveralSearches(unittest.TestCase):
    """Each Search of the Review is reported on its own, and each by the name a stage takes."""

    def test_each_search_gets_its_own_block_in_the_order_of_its_name(self):
        review = throwaway_review(self, "search-b", "search-a")
        write(review.search("search-a") / "records.jsonl", [{"source": "openalex", "query": "Q1",
                                                            "title": "One", "doi": "10.1/one", "arxiv": None}])

        printed, code = run_doxo(["status"], review.root, offline)

        self.assertEqual(code, 0, printed)
        blocks = [block.splitlines()[0] for block in printed.strip().split("\n\n")]
        self.assertEqual(blocks, ["search-a:", "search-b:"], "the two Searches are not reported one each")
        self.assertIn(RUN + "search\n", printed)
        self.assertIn(UNSCREENED + "0 works", printed)
        self.assertIn(NEXT + "doxo search search-b", printed)

    def test_status_runs_from_a_folder_inside_the_review(self):
        """Every subcommand finds doxo.toml by walking up, and so does this one."""
        review = throwaway_review(self, NAME)

        printed, code = run_doxo(["status"], review.search(NAME), offline)

        self.assertEqual(code, 0, printed)
        self.assertIn(f"{NAME}:", printed)


class AgentDecisionsAwaitingAcceptance(unittest.TestCase):
    """The lines of the agent **Screener**'s own screen that no screen has taken up (story 71).

    A researcher who lets an agent judge **Works** forgets the draft is sitting there, and nothing else says so:
    `doxo add` ignores `screening-agent.txt` until it is accepted, and `doxo check` is told in its own code to say
    nothing about it (bautheac/doxo#178). So the report states the number, on the same reading the stage that
    takes the draft up uses -- the **Work** rather than the ID, and every screen `doxo add` reads rather than the
    authoritative file alone.
    """

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.search = self.review.search(NAME)
        write(self.search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "One work",
                                              "doi": "10.1/one", "arxiv": "2401.00001"}])
        write(self.search / "works.jsonl", [
            {"id": "W0001", "title": "One work", "doi": "10.1/one", "arxiv": "2401.00001"},
            {"id": "W0002", "title": "Two work", "doi": "10.1/two", "arxiv": "2401.00002"}])

    def draft(self, *lines):
        """Write the agent's screen, the file `doxo screen --accept` reads, holding these lines."""
        (self.search / AGENT).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")

    def decide(self, *lines):
        """Write the researcher's own screen, the file `doxo add` trusts."""
        (self.search / DECISIONS).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")

    def test_the_draft_awaiting_acceptance_is_counted_by_line(self):
        self.draft("W0001 inc I1 first pass", "W0002 exc E2 off topic")

        printed = status(self, self.review)

        self.assertIn(UNACCEPTED + "2 lines of screening-agent.txt", printed,
                      "the report says nothing about a draft nobody has accepted")

    def test_a_search_with_no_draft_says_nothing(self):
        """No file, no line: the count is left off rather than printed as a zero, as the keys line is.

        Almost every **Search** of almost every **Review** has never had an agent screener, and a line saying so
        on each of them is noise that teaches the reader to ignore the report.
        """
        self.decide("W0001 inc I1")

        printed = status(self, self.review)

        self.assertNotIn(UNACCEPTED, printed)

    def test_a_work_decided_in_a_later_screen_awaits_nothing(self):
        """Decided is asked of every screen `doxo add` reads, not of `screening_decisions.txt` alone.

        The ticket's wording is narrower than the truth, and the narrower reading is the one that sends a
        researcher to run a command over a decision the run already made: `add.py` settles the IDs of one **Work**
        by which decision is strongest, not by which file was written last, so the `exc` below already beats the
        agent's `inc` wherever it is appended to (bautheac/doxo#178, the class of defect bautheac/doxo#174 spent
        its review rounds on).
        """
        self.decide("W0001 inc I1")
        (self.search / "screening-rescreen.txt").write_text("W0002 exc E2\n", encoding="utf-8")
        self.draft("W0002 inc I1 looks relevant")

        printed = status(self, self.review)

        self.assertNotIn(UNACCEPTED, printed, "a Work the rescreen file settled is offered up for acceptance")
        self.assertIn(NEXT + f"screen 1 works into {self.search / DECISIONS}", printed,
                      "the step owed is the person's own line for the Work, not a run over the draft")

    def test_a_work_decided_under_its_other_id_awaits_nothing(self):
        """The same **Work** by any of its IDs: a draft for an alias is the one decision already taken.

        `doxo dedupe` marks a duplicate `merged_into` an earlier **Work**, and a person screening from the
        **Shortlist** writes whichever ID was in front of them.
        """
        write(self.search / "works.jsonl", [
            {"id": "W0001", "title": "One work", "doi": "10.1/one", "arxiv": "2401.00001"},
            {"id": "W0002", "title": "The same work again", "doi": "10.1/two", "arxiv": "2401.00002",
             "merged_into": "W0001"}])
        self.decide("W0001 exc E2")
        self.draft("W0002 inc I1 the agent did not notice the duplicate")

        printed = status(self, self.review)

        self.assertNotIn(UNACCEPTED, printed, "an agent line for a Work a person excluded gains a second decision")

    def test_a_work_decided_in_a_round_alone_awaits_nothing_yet_is_still_unscreened(self):
        """The two counts read different files, on purpose, so they can and do disagree.

        A **Work** judged in `screening-snowball-1.txt` has no line in the authoritative file, so it is still owed
        one, and its draft is still nothing `doxo add` will read: the draft line drops out, the screening line stays.
        """
        self.decide("W0001 inc I1")
        (self.search / "screening-snowball-1.txt").write_text("W0002 exc E2\n", encoding="utf-8")
        self.draft("W0002 exc E2 the round agrees")

        printed = status(self, self.review)

        self.assertNotIn(UNACCEPTED, printed, "a draft the round already settled was counted as waiting")
        self.assertIn(UNSCREENED + "1 work", printed, "the authoritative file alone is what the other line counts")

    def test_the_draft_comes_before_the_hand_screening_and_the_stage_agrees_with_the_number(self):
        """The step is owed first, and the count is the number `doxo screen --accept` then appends.

        Run for real, not restated: the report and the stage read the same draft through different code, and the
        two spellings of "awaiting acceptance" have to be the same lines. A `#` line is in neither count, as it is
        in no screen (bautheac/doxo#178).
        """
        self.draft("W0001 inc I1 first pass", "W0002 exc E2 off topic", "# a note the screener left")

        printed = status(self, self.review)

        self.assertIn(UNACCEPTED + "2 lines of screening-agent.txt no screen has a decision for", printed)
        self.assertIn(NEXT + f"a person accepts 2 agent lines: doxo screen --accept {NAME}", printed,
                      "the report does not hand the draft over as the researcher's own step")

        said, code = run_doxo(["screen", "--accept", NAME], self.review.root, offline)

        self.assertEqual(code, 0, said)
        self.assertIn("accepted 2 agent decisions, skipped 0", said,
                      f"doxo screen --accept disagrees with the {printed!r} report on what was waiting: {said}")
        again = status(self, self.review)
        self.assertNotIn(UNACCEPTED, again, "the report still counts lines the run has already taken up")
        self.assertIn(NEXT + f"write the included ids of {NAME} into", again,
                      "accepting the draft settled both Works, so the screening step is gone")

    def test_a_draft_the_command_refuses_to_take_up_awaits_nothing(self):
        """A line `doxo screen --accept` stops on is not a backlog, because the run appends nothing at all.

        Counting it made the report recommend a command that writes no file, and recommend it forever: the line
        said one work awaited acceptance while the stage answered "is not a decision line" and changed nothing,
        which is the class bautheac/doxo#174 spent its review rounds on. So the count is the stage's own answer
        -- what it appends -- and a draft holding a line it cannot mark is not owed a step. What the researcher
        still owes is the hand screening, which does move the **Search** on, and the stage names the row when run.
        """
        for label, line in (("no reason code after the decision", "W0001 inc"),
                            ("the marker standing in for the code", "W0001 inc agent")):
            with self.subTest(line=label):
                self.draft(line)

                printed = status(self, self.review)

                self.assertNotIn(UNACCEPTED, printed, f"{line}: a line the command refuses was counted as waiting")
                self.assertNotIn("a person accepts", printed, printed)
                self.assertIn(NEXT + "screen 2 works into", printed,
                              f"{line}: with nothing to take up, the hand screening is the step owed")

                said, code = run_doxo(["screen", "--accept", NAME], self.review.root, offline)

                self.assertEqual(code, 1, said)
                self.assertIn("is not a decision line", said, said)

    def test_one_unmarkable_line_stands_the_whole_draft_down(self):
        """The refusal is not confined to its own row: a file holding one stops with nothing appended.

        The good lines beside it are still waiting for a person to fix the bad one, so counting them would
        recommend a run that changes no file, exactly as the single malformed line does. The stage's own tally is
        the number to report, and it is zero until the row is right -- after which both of them go in.
        """
        self.draft("W0001 inc I1 first pass", "W0002 exc", "# a note the screener left")

        printed = status(self, self.review)

        self.assertNotIn(UNACCEPTED, printed, printed)
        self.assertNotIn("a person accepts", printed, printed)

        (self.search / AGENT).write_text("W0001 inc I1 first pass\nW0002 exc E2 off topic\n"
                                         "# a note the screener left\n", encoding="utf-8")
        mended = status(self, self.review)
        self.assertIn(UNACCEPTED + "2 lines of screening-agent.txt", mended,
                      "the draft waits for nothing once its row is fixed, so the step never comes back")

        said, code = run_doxo(["screen", "--accept", NAME], self.review.root, offline)

        self.assertEqual(code, 0, said)
        self.assertIn("accepted 2 agent decisions, skipped 0", said,
                      f"the report said 2 where the stage said {said!r}")

    def test_the_report_never_runs_the_acceptance_itself(self):
        """`doxo status` is a report: it states the draft and stops, and accepting it is what a person then does.

        The line above asks a person to run the command, so the report must not answer its own request: this run
        goes through `test_status.status`, which diffs every byte of the **Review** before and after.
        """
        self.draft("W0001 inc I1 first pass", "W0002 exc E2 off topic")
        before = tree(self.review.root)

        printed = status(self, self.review)

        self.assertEqual(tree(self.review.root), before, "the report accepted the draft it was only to report")
        self.assertFalse((self.search / DECISIONS).exists(),
                         "the authoritative file appeared without a person deciding anything")
        self.assertIn(NEXT + "a person accepts 2 agent lines:", printed)


if __name__ == "__main__":
    unittest.main()
