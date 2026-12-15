"""Rerunning a stage keeps the IDs that screening files, PDF names and Zotero items refer to.

Each test runs the `doxo` command on a throwaway Review, with the network faked.
"""
import json, unittest

from fake_network import Response, offline, run_doxo, throwaway_review, work, write


def rows(path):
    return {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}


def ids(path, key):
    return {r[key]: r["id"] for r in map(json.loads, path.read_text().splitlines())}


def record(n, **extra):
    return {"source": "openalex", "query": "Q1", "title": f"A sufficiently long paper title number {n}",
            "year": 2025, "doi": f"10.1/{n}", "arxiv": None, "abstract": "", "authors": ["A B"], **extra}


class Dedupe(unittest.TestCase):
    """`doxo dedupe` on a Review: a rerun keeps works.jsonl's rows, IDs and stored values."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_new_records_do_not_renumber_old_works(self):
        write(self.dir / "records.jsonl", [record(1), record(2)])
        run_doxo(["dedupe", self.SEARCH], self.review.root, serve=offline)
        before = ids(self.dir / "works.jsonl", "doi")

        # Found by two queries, so it sorts ahead of the older works.
        write(self.dir / "records.jsonl", [record(1), record(2), record(0), record(0, query="Q2")])
        run_doxo(["dedupe", self.SEARCH], self.review.root, serve=offline)
        after = ids(self.dir / "works.jsonl", "doi")

        self.assertEqual({d: after[d] for d in before}, before)
        self.assertEqual(after["10.1/0"], "W0003")

    def merge(self, *records):
        write(self.dir / "records.jsonl", records)
        return run_doxo(["dedupe", self.SEARCH], self.review.root, serve=offline).printed

    def works(self):
        return rows(self.dir / "works.jsonl")

    def test_a_work_no_source_returns_stays_and_its_number_is_not_given_again(self):
        self.merge(record(1), record(2))
        earlier = self.works()["W0002"]
        self.merge(record(1))
        self.merge(record(1), record(3))
        self.merge(record(4))

        works = self.works()
        self.assertEqual(works["W0002"], earlier)
        self.assertEqual({i: w["doi"] for i, w in works.items()},
                         {"W0001": "10.1/1", "W0002": "10.1/2", "W0003": "10.1/3", "W0004": "10.1/4"})

    def test_a_rerun_with_fewer_records_does_not_lower_a_work_s_provenance(self):
        self.merge(record(1), record(1, query="Q2"))

        self.merge(record(1))

        work = self.works()["W0001"]
        self.assertEqual((work["found_by"], work["n_records"]), (["openalex:Q1", "openalex:Q2"], 2))

    def test_a_hand_repair_survives_and_the_differing_value_is_printed(self):
        self.merge(record(1, venue=None, openalex="W9"))
        repaired = {**self.works()["W0001"], "title": "The title as the publisher prints it", "doi": "10.9/right"}
        write(self.dir / "works.jsonl", [repaired])

        printed = self.merge(record(1, venue="Journal of Tests", openalex="W9", s2="abc"),
                             record(1, venue="Journal of Tests", query="Q2"))

        self.assertEqual(self.works(), {"W0001": {
            **repaired, "venue": "Journal of Tests", "s2": "abc",
            "found_by": ["openalex:Q1", "openalex:Q2"], "n_records": 2}})
        self.assertIn("W0001 doi: kept '10.9/right', found '10.1/1'", printed)
        self.assertIn("W0001 title: kept 'The title as the publisher prints it', "
                      "found 'A sufficiently long paper title number 1'", printed)

    def test_a_repaired_title_without_a_doi_does_not_become_a_second_work(self):
        self.merge(record(1, doi=None, openalex="W9"))
        write(self.dir / "works.jsonl", [{**self.works()["W0001"], "title": "A title repaired out of all recognition"}])

        self.merge(record(1, doi=None, openalex="W9"))

        self.assertEqual(list(self.works()), ["W0001"])

    def test_a_work_marked_by_hand_as_one_in_another_file_gets_no_second_row(self):
        self.merge(record(1))
        marked = {**self.works()["W0001"], "merged_into": "S1-0001"}
        write(self.dir / "works.jsonl", [marked])

        self.merge(record(1))

        self.assertEqual(self.works(), {"W0001": marked})

    def test_two_works_that_turn_out_to_be_one_both_stay(self):
        preprint = record(1, doi=None, arxiv="2501.00001", title="What the preprint of this paper was called",
                          abstract="An abstract.")
        journal = record(2, source="core")
        self.merge(preprint)
        self.merge(preprint, journal)

        # A new record carries both identifiers, which shows they are one work.
        printed = self.merge(preprint, journal, record(2, source="semanticscholar", arxiv="2501.00001"))

        works = self.works()
        self.assertEqual(sorted(works), ["W0001", "W0002"])
        self.assertEqual(works["W0002"]["merged_into"], "W0001")
        self.assertNotIn("merged_into", works["W0001"])
        self.assertEqual(works["W0001"]["doi"], "10.1/2")
        self.assertIn("W0002 is the same work as W0001", printed)

        self.merge(preprint, journal)
        self.assertEqual(sorted(self.works()), ["W0001", "W0002"])


    def marked(self):
        return {i: w["merged_into"] for i, w in self.works().items() if w.get("merged_into")}

    def test_a_rerun_on_the_same_records_finds_nothing_that_differs(self):
        # The second record is the one an identifier finds the work by.
        records = (record(1, doi=None, source="core", venue="As CORE names it"),
                   record(1, doi=None, openalex="W9", venue="As OpenAlex names it"))
        self.merge(*records)

        printed = self.merge(*records)

        self.assertNotIn("kept", printed)

    def test_a_title_alone_never_marks_two_works_as_one(self):
        title = "A sufficiently long title two different papers share"
        a, b = record(1, title=title), record(2, title=title)
        write(self.dir / "works.jsonl", [{"id": "W0001", **a}, {"id": "W0002", **b}])

        self.merge(a, b)

        self.assertEqual(self.marked(), {})
        self.assertEqual({i: w["doi"] for i, w in self.works().items()}, {"W0001": "10.1/1", "W0002": "10.1/2"})

    def test_a_record_of_the_same_title_but_another_source_id_is_another_work(self):
        title = "A sufficiently long title two different papers share"
        self.merge(record(1, title=title, doi=None, openalex="WA"))
        earlier = self.works()["W0001"]

        self.merge(record(2, title=title, openalex="WB"))

        self.assertEqual(self.works()["W0001"], earlier)
        self.assertEqual(self.works()["W0002"]["openalex"], "WB")
        self.assertEqual(self.marked(), {})

    def test_a_source_id_further_down_the_chain_still_makes_the_record_another_work(self):
        """The title finds W0003, whose own row carries no identifier. What says this record is another
        paper is W0001's OpenAlex ID, two marks up the chain: `Kept.differs` weighs the record against
        every ID of the work, not only the rows marked straight into the one the title found."""
        title = "A sufficiently long title two different papers share"
        write(self.dir / "works.jsonl", [
            {"id": "W0001", "title": title, "doi": None, "arxiv": None, "openalex": "WA", "merged_into": "W0002"},
            {"id": "W0002", "title": title, "doi": None, "arxiv": None, "merged_into": "W0003"},
            {"id": "W0003", "title": title, "doi": None, "arxiv": None}])

        printed = self.merge(record(1, title=title, doi=None, openalex="WB"))

        self.assertIn("records 1 -> works 2, new 1", printed)
        self.assertEqual(self.works()["W0003"], {"id": "W0003", "title": title, "doi": None, "arxiv": None})
        self.assertEqual(self.marked(), {"W0001": "W0002", "W0002": "W0003"})

    def test_a_short_title_does_not_put_a_record_into_a_work_that_has_a_doi(self):
        self.merge(record(1, title="Short title"))
        earlier = self.works()["W0001"]

        self.merge(record(2, title="Short title", doi=None, source="core"))

        works = self.works()
        self.assertEqual(works["W0001"], earlier)
        self.assertEqual(works["W0002"]["found_by"], ["core:Q1"])

    def test_two_new_works_with_one_source_id_are_marked_in_the_run_that_makes_them(self):
        printed = self.merge(record(1, openalex="W9"), record(2, openalex="W9"))

        self.assertEqual(self.marked(), {"W0002": "W0001"})
        self.assertIn("works 1, new 1;", printed)


class Snowball(unittest.TestCase):
    """`doxo snowball` on a Review: a rerun keeps snowball-1.jsonl's rows, IDs and stored values."""

    SEARCH = "search-2026-12-10"

    def openalex(self, references, status=200):
        def serve(request):
            url, params = request.url, request.params
            if url.endswith("/works/WSEED"):
                return Response({"referenced_works": references}, status)
            if params.get("filter", "").startswith("cites:"):
                return Response({"results": [], "meta": {}})
            wanted = params["filter"].split(":", 1)[1].split("|")
            return Response({"results": [{"id": i, "title": f"Candidate {i}"} for i in wanted]})
        return serve

    def snowball(self, serve):
        return run_doxo(["snowball", self.SEARCH, "1", str(self.dir / "seeds-1.txt")], self.review.root, serve)

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Seed", "openalex": "WSEED", "doi": None}])
        (self.dir / "seeds-1.txt").write_text("W0001\n")

    def test_rerun_keeps_candidate_ids(self):
        self.snowball(self.openalex(["W10", "W11"]))
        before = ids(self.dir / "snowball-1.jsonl", "openalex")
        self.snowball(self.openalex(["W09", "W10", "W11"]))
        after = ids(self.dir / "snowball-1.jsonl", "openalex")

        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(after["W09"], "S1-0003")

    def test_failed_request_leaves_the_round_untouched(self):
        self.snowball(self.openalex(["W10"]))
        before = (self.dir / "snowball-1.jsonl").read_text()

        printed, code = self.snowball(self.openalex([], status=500))

        self.assertEqual(code, 1, printed)
        self.assertEqual((self.dir / "snowball-1.jsonl").read_text(), before)


    def round(self, *candidates):
        """Run round 1 with OpenAlex citing candidates, each a dict of an OpenAlex work."""
        works = {c["id"]: {"title": f"A sufficiently long candidate title, {c['id']}", **c} for c in candidates}

        def serve(request):
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": list(works)})
            if request.params["filter"].startswith("cites:"):
                return Response({"results": [], "meta": {}})
            return Response({"results": [works[i] for i in request.params["filter"].split(":", 1)[1].split("|")]})

        return run_doxo(["snowball", self.SEARCH, "1", str(self.dir / "seeds-1.txt")], self.review.root,
                        serve).printed

    def candidates(self):
        return rows(self.dir / "snowball-1.jsonl")

    def test_a_candidate_no_longer_returned_stays_and_its_number_is_not_given_again(self):
        self.round({"id": "W10"}, {"id": "W11"})
        earlier = self.candidates()["S1-0002"]
        self.round({"id": "W10"})
        self.round({"id": "W10"}, {"id": "W12"})
        self.round({"id": "W13"})

        candidates = self.candidates()
        self.assertEqual(candidates["S1-0002"], earlier)
        self.assertEqual({i: c["openalex"] for i, c in candidates.items()},
                         {"S1-0001": "W10", "S1-0002": "W11", "S1-0003": "W12", "S1-0004": "W13"})

    def test_a_hand_repair_survives_and_the_differing_value_is_printed(self):
        self.round({"id": "W10", "publication_year": 2024})
        repaired = {**self.candidates()["S1-0001"], "year": 2023}
        write(self.dir / "snowball-1.jsonl", [repaired])

        printed = self.round({"id": "W10", "publication_year": 2024, "doi": "https://doi.org/10.1/x"})

        self.assertEqual(self.candidates(), {"S1-0001": {**repaired, "doi": "10.1/x"}})
        self.assertIn("S1-0001 year: kept 2023, found 2024", printed)

    def test_a_candidate_the_search_now_holds_elsewhere_stays_and_gains_its_provenance(self):
        self.round({"id": "W10"})
        write(self.dir / "works.jsonl", [
            {"id": "W0001", "title": "Seed", "openalex": "WSEED", "doi": None},
            {"id": "W0002", "title": "A sufficiently long candidate title, W10", "openalex": "W10", "doi": None}])
        (self.dir / "seeds-1.txt").write_text("W0001\nW0002\n")
        def serve(request):
            if request.url.endswith(("/works/WSEED", "/works/W10")):
                return Response({"referenced_works": ["W10"]})
            if request.params["filter"].startswith("cites:"):
                return Response({"results": [], "meta": {}})
            return Response({"results": [{"id": "W10", "title": "A sufficiently long candidate title, W10"}]})

        run_doxo(["snowball", self.SEARCH, "1", str(self.dir / "seeds-1.txt")], self.review.root, serve)

        self.assertEqual({i: c["via"] for i, c in self.candidates().items()},
                         {"S1-0001": ["back:W0001", "back:W0002"]})

    def test_two_candidates_that_turn_out_to_be_one_both_stay(self):
        self.round({"id": "W10"}, {"id": "W11", "doi": "10.1/x"})

        # OpenAlex has folded W11 into W10, which now carries its DOI.
        printed = self.round({"id": "W10", "doi": "10.1/x"})

        candidates = self.candidates()
        self.assertEqual(sorted(candidates), ["S1-0001", "S1-0002"])
        self.assertEqual(candidates["S1-0002"]["merged_into"], "S1-0001")
        self.assertIn("S1-0002 is the same work as S1-0001", printed)
        self.assertIn("candidates 1, new 0;", printed)

    def test_another_paper_of_the_same_title_does_not_take_an_earlier_candidate_s_row(self):
        title = "A sufficiently long title two different papers share"
        self.round({"id": "WA", "title": title})
        earlier = self.candidates()["S1-0001"]

        self.round({"id": "WB", "title": title, "doi": "10.1/b"})

        candidates = self.candidates()
        self.assertEqual(candidates["S1-0001"], earlier)
        self.assertEqual((candidates["S1-0002"]["openalex"], candidates["S1-0002"]["doi"]), ("WB", "10.1/b"))
        self.assertNotIn("merged_into", candidates["S1-0002"])

    def test_two_new_candidates_with_one_doi_are_marked_in_the_run_that_makes_them(self):
        printed = self.round({"id": "W10", "doi": "10.1/x"}, {"id": "W11", "doi": "10.1/x"})

        self.assertEqual(self.candidates()["S1-0002"]["merged_into"], "S1-0001")
        self.assertIn("candidates 1, new 1;", printed)


class Expand(unittest.TestCase):
    """`doxo expand` on a throwaway Review: a rerun keeps expand.jsonl's rows, IDs and stored values."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def sources(self, ssrn_titles):
        def serve(request):
            url, params = request.url, request.params
            if url.endswith("api.crossref.org/works"):
                titles = ssrn_titles if params["filter"] == "prefix:10.2139" else []
                return Response({"message": {"items": [{"title": [t], "DOI": f"10.2139/{t}"} for t in titles]}})
            if url.endswith("/paper/batch"):
                return Response([])
            if url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            if url.endswith("/search/match"):
                return Response({}, 404)
            raise AssertionError(f"unexpected request to {url}")
        return serve

    def test_rerun_keeps_rows_a_source_no_longer_returns(self):
        write(self.dir / "works.jsonl",
              [{"id": w, "title": f"Seed {w}", "doi": None, "arxiv": None} for w in ("W0035", "W0047", "W1141")])
        write(self.dir / "included.jsonl", [])
        run_doxo(["expand", self.SEARCH], self.review.root, self.sources(["first", "second"]))
        before = ids(self.dir / "expand.jsonl", "title")
        run_doxo(["expand", self.SEARCH], self.review.root, self.sources(["third"]))
        after = ids(self.dir / "expand.jsonl", "title")

        self.assertEqual(after, {**before, "third": "E-0003"})

    def expand(self, *items):
        """Run the stage with Crossref giving items, each (title, DOI) with an optional abstract."""
        def serve(request):
            if request.url.endswith("api.crossref.org/works"):
                ssrn = request.params["filter"] == "prefix:10.2139"
                return Response({"message": {"items": [
                    {"title": [t], "DOI": d, "abstract": "".join(a)} for t, d, *a in items] if ssrn else []}})
            return self.sources([])(request)

        if not (self.dir / "works.jsonl").exists():
            write(self.dir / "works.jsonl", [{"id": w, "title": f"Seed {w}", "doi": None, "arxiv": None}
                                             for w in ("W0035", "W0047", "W1141")])
            write(self.dir / "included.jsonl", [])
        return run_doxo(["expand", self.SEARCH], self.review.root, serve).printed

    def records(self):
        return rows(self.dir / "expand.jsonl")

    def test_numbers_are_not_given_again_across_runs(self):
        self.expand(("first", "10.2139/1"), ("second", "10.2139/2"))
        self.expand()
        self.expand(("third", "10.2139/3"))
        self.expand(("fourth", "10.2139/4"))

        self.assertEqual({i: r["title"] for i, r in self.records().items()},
                         {"E-0001": "first", "E-0002": "second", "E-0003": "third", "E-0004": "fourth"})

    def test_a_rerun_adds_no_row_for_a_work_only_the_records_hold(self):
        """Twice over: what the **Records** taught the stage to suppress holds, so a rerun writes nothing.

        `doxo dedupe` folds a group of records into one work row, which cannot carry every identifier of the
        group, so a DOI can live in `records*.jsonl` alone. The stage asks `doxo dedupe` for it and unions that
        answer with the one its own works rows give, both read through `Seen.of` (bautheac/doxo#138,
        bautheac/doxo#140). Drop either union and the first run below writes a row, which is the failure this
        test exists to catch: the Review would grow on every rerun of a stage that was promised not to.

        Crossref answers with a title the record does not carry, so only its DOI can suppress the row. The
        test therefore fails on a stage that stops asking the **Records**, not on one that stops reading titles.
        """
        write(self.dir / "records.jsonl", [record(7)])  # the DOI 10.1/7 lives in no works file

        first = self.expand(("The same work, as Crossref spells its title", "10.1/7"))
        second = self.expand(("The same work, as Crossref spells its title", "10.1/7"))

        self.assertIn("added 0", first)
        self.assertIn("added 0", second)
        self.assertEqual(self.records(), {}, "a rerun of doxo expand wrote a row for a work the Records already held")

    def test_a_hand_repair_survives_and_the_differing_value_is_printed(self):
        self.expand(("A sufficiently long recorded title", "10.2139/1"))
        repaired = {**self.records()["E-0001"], "title": "The title as the author gives it", "abstract": "Short."}
        write(self.dir / "expand.jsonl", [repaired])

        printed = self.expand(("A sufficiently long recorded title", "10.2139/1", "A much longer abstract."))

        self.assertEqual(self.records(), {"E-0001": repaired})
        self.assertIn("E-0001 title: kept 'The title as the author gives it', "
                      "found 'A sufficiently long recorded title'", printed)
        self.assertIn("E-0001 abstract: kept 'Short.', found 'A much longer abstract.'", printed)

    def recommended(self, *papers):
        """Run the stage with Semantic Scholar recommending papers and Crossref giving nothing."""
        def serve(request):
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": list(papers)})
            if request.url.endswith("api.crossref.org/works"):
                return Response({"message": {"items": []}})
            return self.sources([])(request)

        self.expand()
        return run_doxo(["expand", self.SEARCH], self.review.root, serve).printed

    def marked(self):
        return {i: r["merged_into"] for i, r in self.records().items() if r.get("merged_into")}

    def test_two_records_that_turn_out_to_be_one_both_stay(self):
        self.expand(("A sufficiently long title of the first record", "10.2139/1"),
                    ("Another sufficiently long title altogether", "10.2139/2"))
        first, second = self.records().values()
        write(self.dir / "expand.jsonl", [first, {**second, "arxiv": "2501.00001"}])

        # A paper that carries one row's DOI and the other's arXiv ID shows they are one work.
        printed = self.recommended({"title": "Whatever", "paperId": "p1",
                                    "externalIds": {"DOI": "10.2139/1", "ArXiv": "2501.00001"}})

        self.assertEqual(sorted(self.records()), ["E-0001", "E-0002"])
        self.assertEqual(self.marked(), {"E-0002": "E-0001"})
        self.assertIn("E-0002 is the same work as E-0001", printed)

    def test_a_title_alone_never_marks_two_rows_as_one(self):
        for title in ("Short title", "A sufficiently long title two different papers share"):
            with self.subTest(title):
                write_rows = [{"id": f"E-000{n}", "title": title, "doi": f"10.2139/{n}", "arxiv": None,
                               "abstract": "", "via": []} for n in (1, 2)]
                self.expand()
                write(self.dir / "expand.jsonl", write_rows)

                self.recommended({"title": title, "paperId": "p1"})

                self.assertEqual(self.marked(), {})

    def test_another_doi_of_the_same_title_is_another_row(self):
        for title in ("Short title", "A sufficiently long title two different papers share"):
            with self.subTest(title):
                (self.dir / "expand.jsonl").unlink(missing_ok=True)
                self.expand((title, "10.2139/1"))
                earlier = self.records()["E-0001"]

                self.expand((title, "10.2139/2"))

                self.assertEqual(self.records()["E-0001"], earlier)
                self.assertEqual(self.records()["E-0002"]["doi"], "10.2139/2")
                self.assertEqual(self.marked(), {})


class SeedSearch(unittest.TestCase):
    """A full run truncates its two files (see README.md): a rerun of one pair must not."""

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, "search-under-test")
        self.dir = self.review.search("search-under-test")

    def search(self, wid):
        def serve(request):
            return Response({"results": [{"id": wid, "title": f"Title of {wid}"}], "meta": {"count": 1}})

        run_doxo(["search", self.dir.name, "openalex:Q1_llm_analyst_report"], self.review.root, serve)

    def test_rerunning_one_pair_keeps_every_earlier_line(self):
        self.search("W10")
        records, hits = ((self.dir / name).read_text() for name in ("records.jsonl", "hits.tsv"))

        self.search("W11")

        self.assertEqual((self.dir / "records.jsonl").read_text().splitlines()[:-1], records.splitlines())
        self.assertEqual((self.dir / "hits.tsv").read_text().splitlines()[:-1], hits.splitlines())


class Adding(unittest.TestCase):
    """`doxo add` on a Review: a rerun adds the new works and leaves the earlier rows as written."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_a_rerun_adds_new_works_and_leaves_earlier_rows_as_written(self):
        write(self.dir / "works.jsonl", [{"id": f"W000{n}", "title": f"Title {n}", "arxiv": f"2501.0000{n}"}
                                         for n in (1, 2)])
        (self.dir / "screening_decisions.txt").write_text("1 inc I1\n")
        run_doxo(["add", self.SEARCH], self.review.root, offline)
        edited = (self.dir / "included.jsonl").read_text().replace("Title 1", "Repaired by hand")
        (self.dir / "included.jsonl").write_text(edited)

        (self.dir / "screening_decisions.txt").write_text("1 exc E1\n2 inc I1\n")
        run_doxo(["add", self.SEARCH], self.review.root, offline)

        after = (self.dir / "included.jsonl").read_text()
        self.assertTrue(after.startswith(edited))
        self.assertEqual(list(rows(self.dir / "included.jsonl")), ["W0001", "W0002"])


class Access(unittest.TestCase):
    """`doxo access` on a Review: a rerun keeps every row, and the route one of them was set to by hand."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_a_rerun_keeps_every_row_and_a_route_set_by_hand(self):
        by_hand = work("W0001", access_route="library", oa_url="https://library.example/1", note="mine")
        excluded = work("W0002", status="exc", code="E1")
        write(self.dir / "included.jsonl", [by_hand, excluded, work("W0003", arxiv="2501.00003")])
        run_doxo(["access", self.SEARCH], self.review.root, offline)
        once = (self.dir / "included.jsonl").read_text()

        run_doxo(["access", self.SEARCH], self.review.root, offline)

        self.assertEqual((self.dir / "included.jsonl").read_text(), once)
        after = rows(self.dir / "included.jsonl")
        self.assertEqual((after["W0001"], after["W0002"]), (by_hand, excluded))


class Versions(unittest.TestCase):
    """`doxo versions` on a Review: a rerun that finds nothing leaves every earlier row alone."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_a_rerun_that_finds_nothing_keeps_earlier_results_and_pdfs(self):
        write(self.dir / "included.jsonl", [work("W0001", access_route="none found"),
                                            work("W0002", access_route="none found")])
        (self.dir / "fulltext").mkdir()
        (self.dir / "fulltext" / "W0001.pdf").write_text("%PDF\nAs it was")
        header = "id\tresult\thost\tcandidates_tried\tscholar\turl"
        earlier = ["W0001\tfound\trepo.example\t1\t\thttps://repo.example/1",
                   "W0002\trejected\t-\t2\tby hand\t"]
        (self.dir / "versions.tsv").write_text("\n".join([header, *earlier]) + "\n")

        run_doxo(["versions", self.SEARCH], self.review.root, lambda request: Response({}))

        self.assertEqual((self.dir / "versions.tsv").read_text().splitlines(), [header, *earlier])
        self.assertEqual((self.dir / "fulltext" / "W0001.pdf").read_text(), "%PDF\nAs it was")


class Bibliography(unittest.TestCase):
    """`doxo bibliography` on a Review: a rerun writes the same keys and the same hand-made entry."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes no name: it exports every Search of the Review, so it needs a Review."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_a_rerun_keeps_every_key_and_the_entry_made_by_hand(self):
        write(self.dir / "included.jsonl", [work("W0001", doi=None), work("W0002", doi=None, arxiv="2501.00002")])
        (self.dir / "manual.bib").write_text("% W0001\n@book{W0001,\n  author = {Ada Lovelace}\n}\n")
        run_doxo(["bibliography"], self.review.root, offline)
        once = self.review.bibliography.read_text()

        run_doxo(["bibliography"], self.review.root, offline)

        self.assertEqual(self.review.bibliography.read_text(), once)
        self.assertIn("@book{W0001,", once)
        self.assertIn("@misc{W0002,", once)



class ScholarSnowball(unittest.TestCase):
    """A snowball round that asks Google Scholar keeps its rows' IDs, and records_scholar.jsonl is rewritten whole."""

    def test_a_rerun_keeps_the_scholar_candidate_s_id_even_when_scholar_gives_another_first(self):
        import test_scholar as ts
        definition = ts.DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = ts.snowball_review(self, definition, scholar_cited_by=True)
        run_doxo(ts.seeds(review), review.root, ts.openalex_unknown_then_scholar([]))
        first = (review.search(ts.NAME) / "snowball-1.jsonl").read_text()

        other = {"title": "Another sufficiently long title of a paper that also cites the seed", "result_id": "CIT0",
                 "link": "https://x.example/0"}

        def serve(request):
            if "serpapi" in request.url:
                return Response({"organic_results": [other, *ts.CITING["organic_results"]]})
            return Response({}, 404)

        run_doxo(ts.seeds(review), review.root, serve)

        got = rows(review.search(ts.NAME) / "snowball-1.jsonl")
        self.assertEqual(got["S1-0001"], json.loads(first.splitlines()[0]))
        self.assertEqual(got["S1-0002"]["scholar"], "CIT0")

if __name__ == "__main__":
    unittest.main()
