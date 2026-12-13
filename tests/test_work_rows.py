"""`search_files.work_rows`: every row of a **Search**'s works files, in the order of the stages.

`search_files` is a module the stages share, not a stage: no `doxo` command runs it, so there is no
command to drive here. The rule it owns — which of a Search's files hold its works, and the order to
read them in — is what these tests call, through `work_rows` itself. The stage it was written for is
proved running whole by the last class here and by `tests/test_add.py`.

bautheac/doxo#113.
"""
import importlib, json, pathlib, tempfile, unittest

from fake_network import offline, run_doxo, throwaway_review, write

search_files = importlib.import_module("doxo.search_files")
work_rows = search_files.work_rows


class RowsOfTheWorksFiles(unittest.TestCase):
    """work_rows(search) walks the Search's works files and yields their rows."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def search(self, name="search-2026-12-10"):
        folder = self.root / name
        folder.mkdir()
        return folder

    def rows(self, name, *ids):
        return [{"id": wid, "title": f"{wid} of {name}"} for wid in ids]

    def test_the_four_kinds_come_in_the_order_of_the_stages_that_write_them(self):
        """Written here in reverse, so the order read back is the rule and not the layout on disk."""
        folder = self.search()
        write(folder / "expand.jsonl", self.rows("expand", "E-0001"))
        write(folder / "hand.jsonl", self.rows("hand", "H-0001"))
        write(folder / "snowball-1.jsonl", self.rows("snowball", "S1-0001"))
        write(folder / "works.jsonl", self.rows("works", "W0001"))

        self.assertEqual([r["id"] for r in work_rows(folder)], ["W0001", "S1-0001", "H-0001", "E-0001"])

    def test_the_snowball_rounds_come_after_the_works_and_before_the_hand_rows(self):
        folder = self.search()
        write(folder / "snowball-2.jsonl", self.rows("round 2", "S2-0001"))
        write(folder / "works.jsonl", self.rows("works", "W0001"))
        write(folder / "snowball-1.jsonl", self.rows("round 1", "S1-0001"))
        write(folder / "hand.jsonl", self.rows("hand", "H-0001"))

        self.assertEqual([r["id"] for r in work_rows(folder)], ["W0001", "S1-0001", "S2-0001", "H-0001"])

    def test_the_rows_themselves_come_back_not_a_pair_naming_the_file(self):
        """A caller keys a dict on the row's ID, so it needs the row as the file holds it."""
        folder = self.search()
        works = [{"id": "W0001", "title": "A paper", "year": 2025}]
        write(folder / "works.jsonl", works)

        self.assertEqual(list(work_rows(folder)), works)

    def test_a_row_that_carries_no_id_is_yielded_as_well(self):
        """work_rows reads the files; rows_with_ids is the reader that filters on an ID."""
        folder = self.search()
        write(folder / "works.jsonl", [{"id": "W0001"}, {"title": "a row with no ID"}])

        self.assertEqual(list(work_rows(folder)), [{"id": "W0001"}, {"title": "a row with no ID"}])

    def test_a_file_the_search_does_not_hold_gives_no_rows(self):
        """A Search need not hold all four kinds, and one may hold only the last of them."""
        folder = self.search()
        write(folder / "hand.jsonl", self.rows("hand", "H-0001", "H-0002"))

        self.assertEqual([r["id"] for r in work_rows(folder)], ["H-0001", "H-0002"])

    def test_a_search_holding_no_works_file_gives_no_rows(self):
        folder = self.search()
        (folder / "notes.txt").write_text("not a works file\n")

        self.assertEqual(list(work_rows(folder)), [])

    def test_a_folder_that_is_not_there_gives_no_rows(self):
        self.assertEqual(list(work_rows(self.root / "search-2026-12-11")), [])

    def test_the_files_that_are_not_works_stay_out(self):
        """Records, lookups and the Shortlist sit in the same folder and are not works files.

        `doxo add` writes included.jsonl itself, so reading it back as a works file would let a
        Shortlist row speak for a work the screens have not finished with.
        """
        folder = self.search()
        write(folder / "works.jsonl", self.rows("works", "W0001"))
        write(folder / "records.jsonl", [{"doi": "10.1/a", "title": "a record"}])
        write(folder / "records-core.jsonl", [{"doi": "10.1/b", "title": "a CORE record"}])
        write(folder / "lookups.jsonl", [{"asked": "W0001", "found": None}])
        write(folder / "included.jsonl", [{"id": "W0001", "status": "inc", "title": "the Shortlist row"}])

        self.assertEqual(list(work_rows(folder)), [{"id": "W0001", "title": "W0001 of works"}])

    def test_the_folder_is_read_as_a_path_and_as_text_alike(self):
        """A stage hands over `find().search(name)`; a caller with the path as text is the same Search."""
        folder = self.search()
        write(folder / "works.jsonl", self.rows("works", "W0001"))

        self.assertEqual([r["id"] for r in work_rows(str(folder))], ["W0001"])

    def test_a_search_folder_whose_path_holds_glob_characters_still_gives_its_rows(self):
        """The same trap as `doxo dedupe`: a Review's folder comes from its config, so it is a path."""
        for shape in ("papers[2026]", "papers*"):
            with self.subTest(shape=shape):
                folder = self.root / shape / "search-2026-12-10"
                folder.mkdir(parents=True)
                write(folder / "works.jsonl", self.rows("works", "W0001"))
                write(folder / "expand.jsonl", self.rows("expand", "E-0001"))

                self.assertEqual([r["id"] for r in work_rows(folder)], ["W0001", "E-0001"])


class StoppingAtABefore(unittest.TestCase):
    """work_rows(search, before=name) reads the works files the caller comes before."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.folder = self.root / "search-2026-12-10"
        self.folder.mkdir()
        write(self.folder / "works.jsonl", [{"id": "W0001"}])
        write(self.folder / "snowball-1.jsonl", [{"id": "S1-0001"}])
        write(self.folder / "snowball-2.jsonl", [{"id": "S2-0001"}])
        write(self.folder / "hand.jsonl", [{"id": "H-0001"}])
        write(self.folder / "expand.jsonl", [{"id": "E-0001"}])

    def ids(self, before):
        return [r["id"] for r in work_rows(self.folder, before=before)]

    def test_before_expand_gives_everything_but_the_rows_of_expand_jsonl(self):
        self.assertEqual(self.ids("expand"), ["W0001", "S1-0001", "S2-0001", "H-0001"])

    def test_before_snowball_2_gives_the_works_and_the_first_round_only(self):
        self.assertEqual(self.ids("snowball-2"), ["W0001", "S1-0001"])

    def test_before_works_gives_nothing_at_all(self):
        """works.jsonl is the first of the kinds, so no file of the Search comes before it."""
        self.assertEqual(self.ids("works"), [])

    def test_before_bounds_the_reading_and_does_not_have_to_name_a_file_that_exists(self):
        """`doxo snowball <search> 3` names the round it is about to write, which is not on disk yet.

        Stopping at a file whose name matched would never fire on that call, and the run would read
        hand.jsonl and expand.jsonl, which the snowball stage does not read.
        """
        self.assertEqual(self.ids("snowball-3"), ["W0001", "S1-0001", "S2-0001"])

    def test_no_before_reads_every_works_file_of_the_search(self):
        self.assertEqual([r["id"] for r in work_rows(self.folder)],
                         ["W0001", "S1-0001", "S2-0001", "H-0001", "E-0001"])


class AddReadsItsMetadataThroughWorkRows(unittest.TestCase):
    """`doxo add` takes the metadata of a row it appends from the works files, later stage winning.

    The whole command, because the point of the shared reader is that the stage no longer globs its works
    files itself: `doxo add` keeps one glob of its own, the `screening-snowball-*.txt` of the decisions, and
    takes the works from `search_files`. `tests/test_add.py` proves the same for works.jsonl and the rounds.
    """

    NAME = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.NAME)
        self.search = self.review.search(self.NAME)

    def added(self, *lines):
        (self.search / "screening_decisions.txt").write_text("".join(f"{line}\n" for line in lines))
        printed, code = run_doxo(["add", self.NAME], self.review.root, serve=offline)
        self.assertEqual((code, printed), (0, f"added {len(lines)}\n"))
        return [json.loads(l) for l in (self.search / "included.jsonl").read_text().splitlines()]

    def test_a_hand_work_takes_its_metadata_from_hand_jsonl(self):
        """hand.jsonl is one of the four kinds, and no other file holds the work."""
        write(self.search / "hand.jsonl", [{"id": "H-0001", "title": "Typed by hand", "year": 2019,
                                            "doi": None, "arxiv": "1901.00001",
                                            "authors": ["Ada Lovelace"]}])

        rows = self.added("H-0001 inc I1")

        self.assertEqual([(r["id"], r["title"], r["year"], r["access_route"]) for r in rows],
                         [("H-0001", "Typed by hand", 2019, "arXiv")])

    def test_a_work_found_by_expand_takes_its_metadata_from_expand_jsonl(self):
        write(self.search / "expand.jsonl", [{"id": "E-0001", "title": "Found by expanding", "year": 2021,
                                              "doi": None, "arxiv": "2101.00002",
                                              "authors": ["Ada Lovelace"]}])

        rows = self.added("E-0001 inc I2")

        self.assertEqual([(r["id"], r["title"], r["access_route"]) for r in rows],
                         [("E-0001", "Found by expanding", "arXiv")])

    def test_the_row_of_the_later_stage_is_the_one_that_speaks_for_the_work(self):
        """W0001 is held by works.jsonl and again by expand.jsonl: expand is the later stage, so it wins."""
        write(self.search / "works.jsonl", [{"id": "W0001", "title": "As first found", "year": 2020,
                                             "doi": None, "arxiv": "2001.00003",
                                             "authors": ["Ada Lovelace"]}])
        write(self.search / "hand.jsonl", [{"id": "W0001", "title": "Handed over again", "year": 2020,
                                            "doi": None, "arxiv": "2001.00003",
                                            "authors": ["Ada Lovelace"]}])
        write(self.search / "expand.jsonl", [{"id": "W0001", "title": "As expand found it", "year": 2020,
                                              "doi": None, "arxiv": "2001.00003",
                                              "authors": ["Ada Lovelace"]}])

        rows = self.added("W0001 inc I1")

        self.assertEqual([r["title"] for r in rows], ["As expand found it"])


if __name__ == "__main__":
    unittest.main()
