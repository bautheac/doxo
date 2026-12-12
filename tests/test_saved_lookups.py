"""The keys Semantic Scholar gave for a new row are kept in the Search's lookups.jsonl.

Each test runs `doxo dedupe` on a throwaway Review with the network faked. The Search's hand.jsonl
holds two works with an arXiv ID and no DOI, and the records bring the same two works with a DOI and
no arXiv ID, so each new work is looked up once, by its DOI.
"""
import json
import unittest

from fake_network import Response, offline, run_doxo, throwaway_review, write

SEARCH = "search-2026-12-10"
ONE = ("10.1/one", "2401.00001")
TWO = ("10.1/two", "2401.00002")


class SavedLookups(unittest.TestCase):
    def setUp(self):
        self.review = throwaway_review(self, SEARCH)
        self.dir = self.review.search(SEARCH)
        write(self.dir / "hand.jsonl", [
            {"id": "H-0001", "title": "First hand work", "arxiv": ONE[1]},
            {"id": "H-0002", "title": "Second hand work", "arxiv": TWO[1]}])
        write(self.dir / "records.jsonl", [
            {"source": "openalex", "query": "Q1", "title": f"Record of {doi}", "doi": doi, "arxiv": None,
             "year": 2024, "authors": ["Qianqian Xie"], "abstract": "x"} for doi, _ in (ONE, TWO)])
        self.asked = []  # what the stage asked Semantic Scholar for

    def dedupe(self, held=(ONE, TWO), fail_on=None, flags=()):
        """Run the stage where Semantic Scholar holds the works of `held` and is down for the key `fail_on`."""
        def serve(request):
            key = request.url.split("/graph/v1/paper/")[1]
            self.asked.append(key)
            if key == fail_on:
                return Response("down", 503)
            for doi, arxiv in held:
                if key == f"DOI:{doi}":
                    return Response({"paperId": "p", "externalIds": {"DOI": doi, "ArXiv": arxiv}})
            return Response({}, 404)

        return run_doxo(["dedupe", SEARCH, *flags], self.review.root, serve)

    def lookups(self):
        path = self.dir / "lookups.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def merged(self):
        return [r.get("merged_into") for r in map(json.loads, (self.dir / "works.jsonl").read_text().splitlines())]

    def rerun_with_rows_made_anew(self, **kwargs):
        (self.dir / "works.jsonl").unlink()
        self.asked.clear()
        return self.dedupe(**kwargs)

    def test_an_answer_is_saved_with_the_key_asked(self):
        self.dedupe()

        self.assertEqual(sorted(self.lookups(), key=lambda r: r["asked"]), [
            {"asked": "doi:10.1/one", "found": ["doi:10.1/one", "arxiv:2401.00001", "s2:p"]},
            {"asked": "doi:10.1/two", "found": ["doi:10.1/two", "arxiv:2401.00002", "s2:p"]}])

    def test_a_rerun_with_rows_created_anew_asks_nothing(self):
        self.dedupe()

        self.rerun_with_rows_made_anew()

        self.assertEqual(self.asked, [])
        self.assertEqual(self.merged(), ["H-0001", "H-0002"])

    def test_the_file_is_the_same_bytes_after_a_rerun(self):
        self.dedupe()
        saved = (self.dir / "lookups.jsonl").read_bytes()

        self.rerun_with_rows_made_anew()

        self.assertEqual((self.dir / "lookups.jsonl").read_bytes(), saved)

    def test_a_lookup_that_fails_keeps_the_answers_already_got(self):
        printed, code = self.dedupe(fail_on="DOI:10.1/two")

        self.assertEqual(code, 1, printed)
        self.assertFalse((self.dir / "works.jsonl").exists())
        self.assertEqual([r["asked"] for r in self.lookups()], ["doi:10.1/one"])

    def test_the_rerun_after_a_failure_asks_only_the_keys_unanswered(self):
        self.dedupe(fail_on="DOI:10.1/two")
        self.asked.clear()

        printed, code = self.dedupe()

        self.assertEqual(code, 0, printed)
        self.assertEqual(self.asked, ["DOI:10.1/two"])
        self.assertEqual(len(self.lookups()), 2)
        self.assertEqual(self.merged(), ["H-0001", "H-0002"])

    def test_a_work_not_held_is_saved_and_not_asked_again(self):
        self.dedupe(held=())
        self.assertEqual(sorted(self.lookups(), key=lambda r: r["asked"]),
                         [{"asked": "doi:10.1/one", "found": None}, {"asked": "doi:10.1/two", "found": None}])

        self.rerun_with_rows_made_anew(held=(ONE, TWO))

        self.assertEqual(self.asked, [])
        self.assertEqual(self.merged(), [None, None])

    def test_the_flag_asks_again_for_the_keys_not_held_only(self):
        self.dedupe(held=(TWO,))
        saved = (self.dir / "lookups.jsonl").read_bytes()

        self.rerun_with_rows_made_anew(flags=["--retry-not-held"])

        self.assertEqual(self.asked, ["DOI:10.1/one"])
        self.assertEqual(self.merged(), ["H-0001", "H-0002"])
        self.assertTrue((self.dir / "lookups.jsonl").read_bytes().startswith(saved))

    def test_the_flag_leaves_the_file_as_it_was_where_the_answer_is_still_not_held(self):
        self.dedupe(held=())
        saved = (self.dir / "lookups.jsonl").read_bytes()

        self.rerun_with_rows_made_anew(held=(), flags=["--retry-not-held"])

        self.assertEqual(len(self.asked), 2)
        self.assertEqual((self.dir / "lookups.jsonl").read_bytes(), saved)

    def test_check_reads_a_search_that_holds_the_file_as_it_did_without_it(self):
        without, code = run_doxo(["check"], self.review.root, serve=offline)
        self.dedupe()
        (self.dir / "lookups.jsonl").touch()

        printed, after = run_doxo(["check"], self.review.root, serve=offline)

        self.assertTrue((self.dir / "lookups.jsonl").stat().st_size)
        self.assertEqual((after, printed), (code, without))

    def test_snowball_and_expand_take_the_flag_too(self):
        for stage in ("dedupe", "snowball", "expand"):
            with self.subTest(stage):
                printed, code = run_doxo([stage, "--help"])
                self.assertIn("--retry-not-held", printed)


if __name__ == "__main__":
    unittest.main()
