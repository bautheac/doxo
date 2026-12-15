"""`doxo import`: an export file of a database searched by hand becomes the Records of a Source.

Each test runs the command on a throwaway Review, with the network faked to answer nothing, against the small
golden exports in tests/fixtures/exports.
"""
import json, pathlib, shutil, unittest

from fake_network import offline, run_doxo, throwaway_review

NAME = "search-a"
EXPORTS = pathlib.Path(__file__).parent / "fixtures" / "exports"
QUERY = 'TITLE-ABS("language model" AND "analyst report")'
SMITH = {"source": "scopus", "query": QUERY, "rank": 1, "title": "Large language models write analyst reports",
         "year": 2024, "doi": "10.1234/jfd.2024.001", "arxiv": None, "venue": "Journal of Financial Data",
         "type": "article", "authors": ["Smith, J.", "Doe, A.B."],
         "abstract": "We study whether language models can write analyst reports that investors trust.",
         "cited_by": None, "retracted": None, "eid": "2-s2.0-85000000001"}


class Import(unittest.TestCase):
    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.search = self.review.search(NAME)

    def run_import(self, name, source="scopus", query=QUERY):
        return run_doxo(["import", NAME, source, str(EXPORTS / name), "--query", query],
                        cwd=self.review.root, serve=offline)

    def records(self, source="scopus"):
        return [json.loads(l) for l in (self.search / f"records_{source}.jsonl").read_text().splitlines()]

    def hits(self):
        return [l.split("\t") for l in (self.search / "hits.tsv").read_text().splitlines()]

    def test_ris_golden_records(self):
        printed, code = self.run_import("scopus.ris")

        self.assertEqual(code, 0, printed)
        first, second = self.records()
        self.assertEqual(first, SMITH)
        self.assertEqual(second, {**SMITH, "rank": 2, "title": "Earnings calls as a benchmark", "year": 2023,
                                  "doi": None, "venue": "Proceedings of FinNLP", "type": "proceedings-article",
                                  "authors": ["Roe, P."], "abstract": "", "eid": "2-s2.0-85000000002"})

    def test_scopus_csv_golden_records(self):
        printed, code = self.run_import("scopus.csv")

        self.assertEqual(code, 0, printed)
        first, second = self.records()
        self.assertEqual(first, {**SMITH, "authors": ["Smith, John", "Doe, Anna B."], "cited_by": 7,
                                 "type": "article", "abstract": "We study whether\nlanguage models write reports."})
        self.assertEqual((second["abstract"], second["doi"], second["cited_by"], second["type"]),
                         ("", None, None, "conference paper"))

    def test_wos_text_golden_records(self):
        printed, code = self.run_import("wos.txt", source="wos")

        self.assertEqual(code, 0, printed)
        first, second = self.records("wos")
        self.assertEqual(first, {
            "source": "wos", "query": QUERY, "rank": 1, "title": "Large language models write analyst reports",
            "year": 2024, "doi": "10.1234/jfd.2024.001", "arxiv": None, "venue": "JOURNAL OF FINANCIAL DATA",
            "type": "article", "authors": ["Smith, John", "Doe, Anna B."],
            "abstract": "We study whether language models write reports.", "cited_by": 7, "retracted": None,
            "ut": "WOS:000900000000001"})
        self.assertEqual((second["authors"], second["type"], second["ut"]),
                         (["Roe, P"], "proceedings-article", "WOS:000900000000002"))

    def test_wos_ris_keeps_its_ut(self):
        self.run_import("wos.ris", source="wos")

        self.assertEqual(self.records("wos")[0]["ut"], "WOS:000900000000001")

    def test_hits_row_logs_date_query_counts_and_hash(self):
        self.run_import("scopus.ris")

        header, row = self.hits()
        self.assertEqual(header[-2:], ["date", "sha256"])
        source, query, http, reported, kept, date, digest = row
        self.assertEqual((source, query, http, reported, kept), ("scopus", QUERY, "imported", "2", "2"))
        self.assertRegex(date, r"^\d{4}-\d\d-\d\d$")
        self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_the_same_file_again_changes_nothing(self):
        self.run_import("scopus.ris")
        before = {p.name: p.read_bytes() for p in self.search.iterdir()}

        printed, code = self.run_import("scopus.ris")

        self.assertEqual(code, 0, printed)
        self.assertIn("already imported", printed)
        self.assertEqual({p.name: p.read_bytes() for p in self.search.iterdir()}, before)

    def test_a_second_file_adds_only_its_new_entries(self):
        self.run_import("scopus.ris")
        printed, code = self.run_import("scopus.csv")  # the same two entries by EID, in another format

        self.assertEqual(code, 0, printed)
        self.assertEqual([r["rank"] for r in self.records()], [1, 2])
        self.assertEqual(self.hits()[-1][3:5], ["2", "0"])
        extra = self.review.root / "more.ris"
        extra.write_text("TY  - JOUR\nTI  - A third paper\nPY  - 2022\nDO  - https://doi.org/10.9/x\nER  - \n")

        run_doxo(["import", NAME, "scopus", str(extra), "--query", QUERY], cwd=self.review.root, serve=offline)

        self.assertEqual([(r["rank"], r["title"], r["doi"]) for r in self.records()[2:]],
                         [(1, "A third paper", "10.9/x")])

    def test_the_union_is_the_same_in_either_order(self):
        extra = self.review.root / "more.ris"
        extra.write_text("TY  - JOUR\nTI  - A third paper\nPY  - 2022\nER  - \n")
        for path in (EXPORTS / "scopus.ris", extra):
            run_doxo(["import", NAME, "scopus", str(path), "--query", QUERY], cwd=self.review.root, serve=offline)

        self.assertEqual([r["title"] for r in self.records()],
                         ["Large language models write analyst reports", "Earnings calls as a benchmark",
                          "A third paper"])

    def test_an_entry_with_no_title_stops_the_run_and_names_its_line(self):
        bad = self.review.root / "bad.ris"
        bad.write_text("TY  - JOUR\nTI  - Fine\nER  - \n\nTY  - JOUR\nAU  - Nobody\nER  - \n")

        printed, code = run_doxo(["import", NAME, "scopus", str(bad), "--query", QUERY],
                                 cwd=self.review.root, serve=offline)

        self.assertEqual(code, 1)
        self.assertIn("line 5", printed)
        self.assertIn("no title", printed)
        self.assertEqual(sorted(p.name for p in self.search.iterdir()), ["search.toml"])

    def test_an_entry_missing_its_end_line_stops_the_run(self):
        bad = self.review.root / "open.ris"
        bad.write_text("TY  - JOUR\nAU  - Nobody\n\nTY  - JOUR\nTI  - Fine\nER  - \n")

        printed, code = run_doxo(["import", NAME, "scopus", str(bad), "--query", QUERY],
                                 cwd=self.review.root, serve=offline)

        self.assertEqual(code, 1)
        self.assertIn("line 1", printed)
        self.assertEqual(sorted(p.name for p in self.search.iterdir()), ["search.toml"])

    def test_two_entries_with_one_title_and_different_identifiers_are_both_kept(self):
        twins = self.review.root / "twins.ris"
        twins.write_text("TY  - JOUR\nTI  - Editorial\nPY  - 2024\nDO  - 10.1/a\nER  - \n"
                         "TY  - JOUR\nTI  - Editorial\nPY  - 2024\nDO  - 10.1/b\nER  - \n")

        run_doxo(["import", NAME, "scopus", str(twins), "--query", QUERY], cwd=self.review.root, serve=offline)

        self.assertEqual([r["doi"] for r in self.records()], ["10.1/a", "10.1/b"])

    def import_text(self, name, text):
        path = self.review.root / name
        path.write_text(text)
        return run_doxo(["import", NAME, "scopus", str(path), "--query", QUERY], cwd=self.review.root, serve=offline)

    def test_an_entry_with_no_id_meets_its_twin_with_one_in_either_order(self):
        bare = "TY  - JOUR\nTI  - Editorial\nPY  - 2024\nER  - \n"
        named = "TY  - JOUR\nTI  - Editorial\nPY  - 2024\nDO  - 10.1/a\nUR  - https://x/?eid=e1&y=2\nER  - \n"
        for first, second in ((bare, named), (named, bare)):
            shutil.rmtree(self.search); self.search.mkdir()
            self.import_text("one.ris", first)
            self.import_text("two.ris", second)

            rows = self.records()
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]["doi"], rows[0]["eid"]), ("10.1/a", "e1"))

    def test_a_repaired_title_keeps_the_work_of_an_entry_with_no_doi(self):
        text = "TY  - JOUR\nTI  - A long enough title about analyst reports\nPY  - 2024\n" \
               "UR  - https://x/?eid=2-s2.0-1&y=2\nER  - \n"
        self.import_text("one.ris", text)
        works = self.search / "works.jsonl"

        def dedupe():
            printed, code = run_doxo(["dedupe", NAME], cwd=self.review.root, serve=offline)
            self.assertEqual(code, 0, printed)
            return [json.loads(l) for l in works.read_text().splitlines()]

        (first,) = dedupe()
        self.assertEqual(first["eid"], "2-s2.0-1")
        works.write_text(json.dumps({**first, "title": "A hand-repaired and different title"}) + "\n")

        (again,) = dedupe()

        self.assertEqual(again["id"], first["id"])
        self.assertEqual(again["title"], "A hand-repaired and different title")

    def test_an_unterminated_quote_in_a_csv_stops_the_run_and_writes_nothing(self):
        self.run_import("scopus.csv")
        before = {p.name: p.read_bytes() for p in self.search.iterdir()}

        printed, code = self.import_text(
            "bad.csv", 'Authors,Title,Year,EID\nA B,Fine,2024,e1\nC D,"Broken,2023,e2\nE F,Third,2022,e3\n')

        self.assertEqual(code, 1)
        self.assertIn("Nothing written", printed)
        self.assertEqual({p.name: p.read_bytes() for p in self.search.iterdir()}, before)

    def test_a_csv_row_with_too_few_fields_stops_the_run(self):
        printed, code = self.import_text("short.csv", "Authors,Title,Year,EID\nA B,Fine,2024\n")

        self.assertEqual(code, 1)
        self.assertIn("line 2", printed)
        self.assertFalse((self.search / "records_scopus.jsonl").exists())

    def test_a_scopus_csv_row_with_no_title_names_its_line(self):
        bad = self.review.root / "bad.csv"
        bad.write_text("Authors,Title,Year,EID\nA B,Fine,2024,e1\nC D,,2023,e2\n")

        printed, code = run_doxo(["import", NAME, "scopus", str(bad), "--query", QUERY],
                                 cwd=self.review.root, serve=offline)

        self.assertEqual(code, 1)
        self.assertIn("line 3", printed)

    def test_an_unknown_format_is_refused(self):
        bad = self.review.root / "bad.bib"
        bad.write_text("@article{a, title={x}}\n")

        printed, code = run_doxo(["import", NAME, "scopus", str(bad), "--query", QUERY],
                                 cwd=self.review.root, serve=offline)

        self.assertEqual(code, 1)
        self.assertIn("no export doxo reads", printed)

    def test_a_source_name_of_the_ones_doxo_asks_is_refused(self):
        printed, code = self.run_import("scopus.ris", source="openalex")

        self.assertEqual(code, 1)
        self.assertIn("openalex", printed)
        self.assertFalse((self.search / "records_openalex.jsonl").exists())

    def test_scholar_is_refused_as_doxo_search_writes_its_records_file(self):
        printed, code = self.run_import("scopus.ris", source="scholar")

        self.assertEqual(code, 1)
        self.assertIn("scholar", printed)
        self.assertFalse((self.search / "records_scholar.jsonl").exists())

    def test_dedupe_merges_the_imported_records(self):
        self.run_import("scopus.ris")
        self.run_import("wos.ris", source="wos")

        def serve(request):
            raise AssertionError(f"unexpected request to {request.url}")

        printed, code = run_doxo(["dedupe", NAME], cwd=self.review.root, serve=serve)

        self.assertEqual(code, 0, printed)
        works = [json.loads(l) for l in (self.search / "works.jsonl").read_text().splitlines()]
        found = {w["title"]: w["found_by"] for w in works}
        self.assertEqual(found["Large language models write analyst reports"],
                         [f"scopus:{QUERY}", f"wos:{QUERY}"])


if __name__ == "__main__":
    unittest.main()
