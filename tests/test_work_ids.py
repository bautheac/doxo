"""The **First ID** of a **Work**, asked of the marks themselves rather than through a stage.

`work_ids` is a module the stages share, not a stage: no `doxo` command runs it, so there is no
command to drive here. The rule it owns — which IDs name one Work, and which of them is the First ID
— is what these tests call, through `WorkIds` itself. The stage it was written for is proved running
whole by `tests/test_access.py` and the access tests of `tests/test_merged_works.py`.
"""
import importlib, pathlib, tempfile, unittest

from fake_network import write

WorkIds = importlib.import_module("doxo.work_ids").WorkIds
one_per_id = importlib.import_module("doxo.work_ids").one_per_id
file_order = importlib.import_module("doxo.search_files").file_order


class MarksGivenDirectly(unittest.TestCase):
    """WorkIds(marks) answers from a plain {ID: the ID it was merged_into}."""

    def test_an_id_that_carries_no_mark_names_itself(self):
        ids = WorkIds({"W0002": "W0001"})

        self.assertEqual(ids.first("W0001"), "W0001")
        self.assertEqual(WorkIds({}).first("W0007"), "W0007")

    def test_a_chain_names_its_end_for_every_id_that_sits_on_it(self):
        """W0001 was merged into W0002, which was merged into W0003: all three IDs name one Work."""
        ids = WorkIds({"W0001": "W0002", "W0002": "W0003"})

        self.assertEqual([ids.first(w) for w in ("W0001", "W0002", "W0003")], ["W0003"] * 3)

    def test_marks_that_lead_to_each_other_return_rather_than_circle(self):
        """W0001 marked into W0002 and W0002 marked back into it: a hand edit, not a chain.

        The walk stops where it started, so each of the two answers itself and a third ID marked
        into the pair takes the one it was marked into. `doxo access` answered this way before
        WorkIds existed and answers so still, which is why the values are spelled out.
        """
        ids = WorkIds({"W0001": "W0002", "W0002": "W0001", "W0003": "W0001"})

        self.assertEqual(ids.first("W0001"), "W0001")
        self.assertEqual(ids.first("W0002"), "W0002")
        self.assertEqual(ids.first("W0003"), "W0001")


class MarksReadFromTheReview(unittest.TestCase):
    """WorkIds.of(search) reads the marks out of the files, where they are stored."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def search(self, name):
        """A Search folder of the Review, as a stage's `find().search(name)` hands it over."""
        folder = self.root / name
        folder.mkdir()
        return folder

    def test_the_marks_of_two_searches_are_read_as_one_set(self):
        """W0002 of the later Search was merged into W0003 of the earlier one, and W0003 into W0001,
        which carries no mark: the Searches of a Review share their IDs (docs/adr/0002), so the
        chain runs across the two folders and ends at W0001."""
        earlier, later = self.search("search-2026-12-09"), self.search("search-2026-12-10")
        write(earlier / "works.jsonl", [{"id": "W0003", "merged_into": "W0001"}])
        write(later / "works.jsonl", [{"id": "W0002", "merged_into": "W0003"}])

        ids = WorkIds.of(later)

        self.assertEqual([ids.first(w) for w in ("W0001", "W0002", "W0003")], ["W0001"] * 3)

    def test_a_row_that_marks_nothing_is_not_a_mark(self):
        """A row with no `merged_into`, one marked into nothing, one marked into an empty string and
        one with no ID at all: none of them marks a Work, so each unmarked ID still answers itself."""
        folder = self.search("search-2026-12-10")
        write(folder / "works.jsonl", [{"id": "W0001"}, {"id": "W0002", "merged_into": None},
                                       {"id": "W0005", "merged_into": ""},
                                       {"title": "a row with no ID"},
                                       {"id": "W0004", "merged_into": "W0002"}])

        ids = WorkIds.of(folder)

        self.assertEqual([ids.first(w) for w in ("W0001", "W0002", "W0004", "W0005")],
                         ["W0001", "W0002", "W0002", "W0005"])

    def test_every_file_of_the_search_holding_a_mark_is_read(self):
        """A Search writes one file of works per stage, and a mark sits in any of them."""
        folder = self.search("search-2026-12-10")
        write(folder / "works.jsonl", [{"id": "W0002", "merged_into": "W0001"}])
        write(folder / "expand.jsonl", [{"id": "W0003", "merged_into": "W0002"}])

        self.assertEqual(WorkIds.of(folder).first("W0003"), "W0001")

    def test_the_marks_are_kept_in_the_order_the_files_are_read(self):
        """Search folder by search folder, and within one, the file of the earlier stage first.

        A caller listing every mark lists them in this order, so it is the reading order of
        `doxo search_files` rather than the order the marks were written down in.
        """
        earlier = self.search("search-2026-12-09")
        folder = self.search("search-2026-12-10")
        write(folder / "expand.jsonl", [{"id": "W0009", "merged_into": "W0001"}])
        write(folder / "works.jsonl", [{"id": "W0002", "merged_into": "W0001"}])
        write(earlier / "works.jsonl", [{"id": "W0003", "merged_into": "W0001"}])

        self.assertEqual(list(WorkIds.of(folder).marks), ["W0003", "W0002", "W0009"])


class WorksFilesOrderedForReading(unittest.TestCase):
    """The order `doxo search_files` reads a Search's files of works in, asked of `file_order`.

    `search_files` is a module the stages share, not a stage: no `doxo` command runs it. What
    bautheac/doxo#113 fixed is this sort key, and every reader that takes its files from `search_files`
    reads in the order it gives. `doxo expand` is one of them and globs nothing of its own, so a stage
    about to write a file reads the earlier stages' ahead of it; `tests/test_expand.py` pins that the
    latest of those rows is the one that speaks for an ID two files hold (the order settled in
    bautheac/doxo#138, landed by bautheac/doxo#116).
    """

    def test_a_snowball_round_sorts_by_number_so_round_2_precedes_round_10(self):
        """The files of the stages, in stage order; a file of no stage keeps its place behind them."""
        names = ["hand.jsonl", "snowball-10.jsonl", "expand.jsonl", "snowball-2.jsonl",
                 "works.jsonl", "snowball-1.jsonl", "records.jsonl", "included.jsonl"]

        self.assertEqual(sorted(names, key=file_order),
                         ["works.jsonl", "snowball-1.jsonl", "snowball-2.jsonl", "snowball-10.jsonl",
                          "hand.jsonl", "expand.jsonl", "included.jsonl", "records.jsonl"])

    def test_two_names_of_one_round_and_a_round_that_is_a_word_keep_a_fixed_order(self):
        """A round is written as it was given, so "01" and "1" are two names of one round
        (tests/test_snowball.py) and a round can be a word: these four answer with four keys, which
        is what makes the sort above the order of the rounds rather than of the names."""
        names = ["snowball-1.jsonl", "snowball-late.jsonl", "snowball-01.jsonl", "snowball-2.jsonl"]

        self.assertEqual(sorted(names, key=file_order),
                         ["snowball-01.jsonl", "snowball-1.jsonl", "snowball-2.jsonl",
                          "snowball-late.jsonl"])
        self.assertEqual(len({file_order(n) for n in names}), len(names))

    def test_a_key_stays_the_pair_of_stage_and_text_a_caller_min_compares_with(self):
        """`doxo kept_rows` places the earliest works file with the literal `(0, "")` beside these
        keys: a key whose second part is not a text raises a TypeError in that comparison."""
        for name in ("works.jsonl", "snowball-1.jsonl", "snowball-01.jsonl", "snowball-10.jsonl",
                     "hand.jsonl", "expand.jsonl", "records.jsonl"):
            with self.subTest(name=name):
                key = file_order(name)
                self.assertEqual(len(key), 2)
                self.assertIsInstance(key[1], str)
                self.assertEqual(min([(0, ""), key]), (0, ""))


class RowsGivenDirectly(unittest.TestCase):
    """WorkIds.one_per_work(rows) keeps one row for each Work, and only reads the rows' IDs."""

    def test_the_row_of_the_first_id_is_kept_even_when_it_comes_second(self):
        """W0001 was merged into W0002, and both rows are here: W0002 speaks for the Work."""
        ids = WorkIds({"W0001": "W0002"})

        kept = ids.one_per_work([{"id": "W0001", "title": "the row of the merged ID"},
                                 {"id": "W0002", "title": "the row of the First ID"}])

        self.assertEqual(kept, [{"id": "W0002", "title": "the row of the First ID"}])

    def test_the_earliest_row_is_kept_when_no_row_of_the_work_is_the_first_id(self):
        """W0001 and W0002 were both merged into W0004, whose row is not here: the earlier stays."""
        ids = WorkIds({"W0001": "W0004", "W0002": "W0004"})

        kept = ids.one_per_work([{"id": "W0002"}, {"id": "W0001"}])

        self.assertEqual([r["id"] for r in kept], ["W0002"])

    def test_the_rows_of_different_works_come_back_in_the_order_they_were_given(self):
        """Not the order their Works first appear: W0003 stands alone ahead of the pair behind it,
        whose row of the First ID is the last one given."""
        ids = WorkIds({"W0002": "W0001"})

        kept = ids.one_per_work([{"id": "W0002"}, {"id": "W0003"}, {"id": "W0001"}])

        self.assertEqual([r["id"] for r in kept], ["W0003", "W0001"])


class OnePerId(unittest.TestCase):
    """one_per_id(rows) answers which row speaks for each ID, of the rows handed it, in that order.

    Three stages folded the Search's works rows into a dict of their own to ask this, so the rule lived in
    `add.py`'s comment rather than in a name (bautheac/doxo#141). Handed them in the order `doxo
    search_files` reads them, the last row of an ID is the row of the later file that holds it, which is the
    title `doxo add` writes and the identifiers `doxo snowball` resolves a seed by -- proved running those
    stages by `tests/test_add.py` and `tests/test_expand.py`.

    It settles an ID and not a **Work**, which is the difference these tests are about: `one_per_work` above
    keeps one row of a Work, and takes the earliest of them, while a work held under two IDs answers twice
    here. `doxo expand` asks both, since it takes a seed's fields from one row of one ID and the Work's row
    out of the **Shortlist**.
    """

    def test_the_later_of_two_rows_of_one_id_speaks(self):
        """W0001 is in works.jsonl and repaired in hand.jsonl: hand is read after works, so it speaks."""
        speaking = one_per_id([{"id": "W0001", "title": "the machine's row"},
                               {"id": "W0001", "title": "the row typed by hand"}])

        self.assertEqual(speaking, {"W0001": {"id": "W0001", "title": "the row typed by hand"}})

    def test_the_row_comes_back_as_it_was_handed(self):
        """Not a copy: `doxo snowball` hands the values of this dict to `doxo kept_rows`, which notes on the
        row what the run found of it, so a fold that rebuilt the row would write onto a copy."""
        row = {"id": "W0001", "title": "the machine's row"}

        self.assertIs(one_per_id([row])["W0001"], row)

    def test_the_two_ids_of_one_work_both_answer_where_one_per_work_keeps_one(self):
        """W0002 merged into W0001, one row each: the pair is one **Work**, so `one_per_work` keeps the
        First ID's row and this keeps both — which of them a stage reads is the stage's own choice, as it
        was for `add.py`'s `meta[first]` and `snowball.py`'s `known.get(first)`."""
        rows = [{"id": "W0001", "title": "the first"}, {"id": "W0002", "title": "the later"}]
        ids = WorkIds({"W0002": "W0001"})

        self.assertEqual(sorted(one_per_id(rows)), ["W0001", "W0002"])
        self.assertEqual(ids.one_per_work(rows), [rows[0]])


class AliasAmong(unittest.TestCase):
    """Which of the IDs a caller already holds is the one that speaks for the Work.

    `doxo bibliography` asks it of the entries made by hand: a hand entry is keyed by whatever ID was
    written down, so an entry made under a merged ID serves the Work, and one of them must be chosen.
    A dict is passed there and a list here, since either yields its IDs when iterated.
    """

    def test_the_id_asked_for_names_the_work_when_it_is_among_the_candidates(self):
        ids = WorkIds({"W0003": "W0001", "W0002": "W0001"})

        self.assertEqual(ids.alias_among({"W0003": "@book{W0003}", "W0002": "@book{W0002}"}, "W0003"), "W0003")

    def test_an_unmarked_id_is_used_when_it_is_the_work_itself(self):
        """W0001 carries no mark, so it names its own Work and is taken over the marked one beside it."""
        ids = WorkIds({"W0003": "W0001"})

        self.assertEqual(ids.alias_among(["W0003", "W0001"], "W0001"), "W0001")

    def test_the_first_id_names_the_work_when_the_id_asked_for_is_a_merged_one(self):
        """W0001 and W0003 were both merged into W0002, which is held but W0003 is not: among the IDs
        that name the Work, the First ID is taken over W0001 even though W0001 is the lower string.
        """
        ids = WorkIds({"W0001": "W0002", "W0003": "W0002"})

        self.assertEqual(ids.alias_among(["W0001", "W0002"], "W0003"), "W0002")

    def test_the_lowest_of_the_ids_names_the_work_when_neither_of_those_is_held(self):
        """Neither W0001 nor W0009 is the Work's own ID: of the two that name it, the lower speaks, not
        the one held first."""
        ids = WorkIds({"W0009": "W0003", "W0001": "W0003"})

        self.assertEqual(ids.alias_among(["W0009", "W0001"], "W0003"), "W0001")

    def test_an_id_of_another_work_is_excluded_even_as_the_lower_string(self):
        """W0002 names its own Work, so W0003 and W0005 answer for W0009's Work and W0002 is not chosen."""
        ids = WorkIds({"W0003": "W0009", "W0005": "W0009"})

        self.assertEqual(ids.alias_among(["W0002", "W0005", "W0003"], "W0009"), "W0003")

    def test_nothing_names_the_work(self):
        """Every ID held names some other Work, and an empty set of them answers the same way."""
        ids = WorkIds({"W0003": "W0001", "W0006": "W0005"})

        self.assertIsNone(ids.alias_among(["W0003", "W0006"], "W0002"))
        self.assertIsNone(ids.alias_among([], "W0002"))


class EveryIdOfTheWork(unittest.TestCase):
    """ids_of(wid) answers with every ID that names the Work of wid, in the order to try them."""

    def test_an_id_no_mark_names_and_that_no_mark_points_at_gives_only_itself(self):
        ids = WorkIds({"W0002": "W0001"})

        self.assertEqual(ids.ids_of("W0007"), ["W0007"])
        self.assertEqual(WorkIds({}).ids_of("W0007"), ["W0007"])

    def test_a_merged_id_leads_then_names_its_first_id_and_the_other_ids_once(self):
        """W0002 and W0003 were merged into W0001, and W0004 into W0003, so all four IDs name one
        Work. Asked with W0002, the list leads with it, then its First ID. W0002 is itself one of the
        IDs whose First ID is W0001, so the tail names it again: the whole list holds each once."""
        ids = WorkIds({"W0002": "W0001", "W0003": "W0001", "W0004": "W0003"})

        self.assertEqual(ids.ids_of("W0002"), ["W0002", "W0001", "W0003", "W0004"])

    def test_asking_with_the_first_id_names_it_once_and_first(self):
        ids = WorkIds({"W0002": "W0001", "W0003": "W0001"})

        self.assertEqual(ids.ids_of("W0001"), ["W0001", "W0002", "W0003"])

    def test_the_other_ids_come_in_the_order_the_marks_were_read(self):
        """The order is what a caller tries first, so it is the reading order of the marks: the
        numbers are not sorted, and an ID merged through a chain joins where its own mark was read."""
        ids = WorkIds({"W0009": "W0001", "W0002": "W0001", "W0003": "W0002"})

        self.assertEqual(ids.ids_of("W0009"), ["W0009", "W0001", "W0002", "W0003"])
        self.assertEqual(ids.ids_of("W0001"), ["W0001", "W0009", "W0002", "W0003"])


class IdsToLookAClashUpUnder(unittest.TestCase):
    """WorkIds.marked() answers which IDs name a marked Work, without reading a file again."""

    def test_a_chain_names_every_id_on_it_and_an_id_nothing_marks_stays_out(self):
        """W0001 was merged into W0002, which was merged into W0003, which carries no mark: the three
        IDs name one Work, so a clash is looked for under each, and the end of the chain is asked
        about although nothing marked it. W0004 carries no mark and no mark leads to it, so it is not
        asked about; the set is the IDs of the marks, never every ID the Review holds. It is handed
        over as a copy, so a caller adding to it leaves the WorkIds it came from saying the same."""
        ids = WorkIds({"W0001": "W0002", "W0002": "W0003"})
        marked = ids.marked()

        self.assertEqual(marked, {"W0001", "W0002", "W0003"})
        self.assertNotIn("W0004", marked)

        marked.add("W0004")
        self.assertEqual(ids.marked(), {"W0001", "W0002", "W0003"})


if __name__ == "__main__":
    unittest.main()
