"""Where several searches' rows are one work, the row of one speaks. The stages say when the others differ."""
import pathlib, tempfile, unittest

from fake_network import (DEFINITION, REVIEW_CONFIG, Library, offline, review_toml, run_doxo, work, write)


def preprint(wid, **extra):
    return work(wid, **{"doi": None, "arxiv": "2501.00001", "abstract": "An abstract.", **extra})


class Differing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / "doxo.toml").write_text(review_toml(REVIEW_CONFIG))
        self.first, self.second = (self.root / f"docs/research/search-{d}" for d in ("2026-12-10", "2027-03-01"))
        for folder, date in ((self.first, "2026-12-10"), (self.second, "2027-03-01")):
            folder.mkdir(parents=True)
            (folder / "search.toml").write_text(DEFINITION.read_text().replace("2026-12-10", date))

    def hold(self, first, second):
        write(self.first / "included.jsonl", [first])
        write(self.second / "included.jsonl", [second])

    def lines(self):
        printed = run_doxo(["bibliography"], self.root, offline).printed
        return [l for l in printed.splitlines() if "rows differ" in l]

    def test_rows_that_agree_give_no_line(self):
        self.hold(preprint("W0001"), preprint("W0001"))

        self.assertEqual(self.lines(), [])

    def test_a_repair_in_the_later_search_is_named_with_its_field_and_the_file_that_speaks(self):
        self.hold(preprint("W0001"), preprint("W0001", title="Title of W0001, repaired", year=2024))

        self.assertEqual(self.lines(), [
            "W0001: rows differ in title, year (search-2026-12-10/included.jsonl (W0001), "
            "search-2027-03-01/included.jsonl (W0001)); search-2026-12-10/included.jsonl speaks, "
            "so a repair goes there, or the others agree with it"])

    def test_the_row_of_the_higher_status_is_the_one_named_as_speaking(self):
        self.hold(preprint("W0001", status="unres"), preprint("W0001", venue="A Journal"))

        self.assertIn("search-2027-03-01/included.jsonl speaks", self.lines()[0])

    def test_a_field_one_row_lacks_and_another_has_is_a_difference(self):
        self.hold(preprint("W0001"), preprint("W0001", venue="A Journal"))

        self.assertIn("rows differ in venue", self.lines()[0])

    def test_spacing_year_type_and_the_spelling_of_a_doi_are_no_difference(self):
        self.hold(preprint("W0001", title="A  title", year=2025, doi="10.48550/ARXIV.2501.00001"),
                  preprint("W0001", title="A title ", year="2025", doi="https://doi.org/10.48550/arxiv.2501.00001"))

        self.assertEqual(self.lines(), [])

    def test_other_fields_are_not_compared(self):
        self.hold(preprint("W0001"), preprint("W0001", code="I2", note="n", abstract="Another."))

        self.assertEqual(self.lines(), [])

    def test_one_search_gives_no_line(self):
        write(self.first / "included.jsonl", [preprint("W0001")])

        (self.second / "included.jsonl").unlink(missing_ok=True)
        (self.second / "search.toml").unlink()
        self.second.rmdir()

        self.assertEqual(self.lines(), [])

    def test_the_line_starts_with_the_works_first_id_whichever_row_speaks(self):
        self.hold(preprint("W0002"), preprint("W0001", year=2024))
        write(self.first / "works.jsonl", [{"id": "W0002", "title": "Title of W0002", "merged_into": "W0001"}])

        self.assertEqual([l.split(":")[0] for l in self.lines()], ["W0001"])
        self.assertIn("search-2026-12-10/included.jsonl speaks", self.lines()[0])

    def test_the_bibliography_stage_prints_the_line(self):
        self.hold(preprint("W0001"), preprint("W0001", year=2024))

        printed = run_doxo(["bibliography"], self.root, offline).printed

        self.assertIn("W0001: rows differ in year", printed)

    def test_the_bibliography_stage_prints_none_where_rows_agree(self):
        self.hold(preprint("W0001"), preprint("W0001"))

        self.assertNotIn("rows differ", run_doxo(["bibliography"], self.root, offline).printed)

    def test_the_library_sync_prints_the_line(self):
        self.hold(preprint("W0001"), preprint("W0001", year=2024))

        printed = run_doxo(["sync", "--dry-run"], self.root, Library()).printed

        self.assertIn("W0001: rows differ in year", printed)


if __name__ == "__main__":
    unittest.main()
