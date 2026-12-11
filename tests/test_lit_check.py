"""lit_check.py reports a bibliography that does not hold a real entry for each included work."""
import json, pathlib, sys, tempfile, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from lit_check import check  # noqa: E402

ENTRY = "@misc{W0001,\n  title = {T},\n  author = {Ada Lovelace},\n  year = {2025}\n}\n"


class Bibliography(unittest.TestCase):
    def problems(self, body, before=""):
        with tempfile.TemporaryDirectory() as tmp:
            research = pathlib.Path(tmp, "docs/research")
            (research / "search-x").mkdir(parents=True)
            work = {"id": "W0001", "status": "inc", "code": "I1", "title": "T", "authors": ["Ada Lovelace"]}
            (research / "search-x/included.jsonl").write_text(json.dumps(work) + "\n")
            (research / "references.bib").write_text(before + "% W0001 I1\n" + body)
            return check(tmp)[0]

    def test_whole_entry_passes(self):
        self.assertEqual(self.problems(ENTRY), [])

    def test_a_new_search_with_no_shortlist_yet_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            research = pathlib.Path(tmp, "docs/research")
            (research / "search-new").mkdir(parents=True)
            (research / "search-new/search.toml").write_text('tag = "new"\n')
            (research / "references.bib").write_text("")

            self.assertEqual(check(tmp), ([], 0))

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


if __name__ == "__main__":
    unittest.main()
