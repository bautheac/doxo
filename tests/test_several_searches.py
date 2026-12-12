"""All searches share one set of work IDs, one bibliography and one library collection (ADR 0002).

Each test runs whole stages on a throwaway docs/research with a first and a second search
folder, with the network faked.
"""
import hashlib, json, pathlib, tempfile, unittest

from fake_network import (DEFINITION, REVIEW_CONFIG, Library, Response, offline, review_toml,
                          run_doxo, work, write)

KNOWN = "A sufficiently long title that both searches find"


def rows(path):
    return {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}


def record(n, **extra):
    return {"source": "openalex", "query": "Q1", "title": f"A sufficiently long paper title number {n}",
            "year": 2025, "doi": f"10.1/{n}", "arxiv": None, "abstract": "", "authors": ["Ada Lovelace"], **extra}


class Searches(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / "doxo.toml").write_text(review_toml(REVIEW_CONFIG))
        self.research = self.root / "docs/research"
        self.first = self.search("2026-12-10")
        self.second = self.search("2027-03-01")

    def search(self, date):
        folder = self.research / f"search-{date}"
        folder.mkdir(parents=True)
        (folder / "search.toml").write_text(DEFINITION.read_text().replace("2026-12-10", date))
        return folder

    def merge(self, folder, *records):
        write(folder / "records.jsonl", records)
        return run_doxo(["dedupe", folder.name], self.root, serve=offline).printed


class Merging(Searches):
    def test_a_known_paper_keeps_its_id_and_a_new_one_takes_the_next_free_number(self):
        self.merge(self.first, record(1), record(2))
        before = (self.first / "works.jsonl").read_text()

        self.merge(self.second, record(2, query="Q2"), record(3))

        self.assertEqual({i: (w["doi"], w["found_by"]) for i, w in rows(self.second / "works.jsonl").items()},
                         {"W0002": ("10.1/2", ["openalex:Q2"]), "W0003": ("10.1/3", ["openalex:Q1"])})
        self.assertEqual((self.first / "works.jsonl").read_text(), before)

    def test_what_the_first_search_stores_wins_over_what_the_second_finds(self):
        self.merge(self.first, record(1))
        write(self.first / "works.jsonl", [{**rows(self.first / "works.jsonl")["W0001"], "year": 2024}])

        printed = self.merge(self.second, record(1))

        self.assertEqual(rows(self.second / "works.jsonl")["W0001"]["year"], 2024)
        self.assertIn("W0001 year: kept 2024, found 2025", printed)

    def test_a_repair_made_on_the_first_search_s_shortlist_comes_with_the_work(self):
        self.merge(self.first, record(1))
        write(self.first / "included.jsonl", [work("W0001", title="Repaired by hand", doi="10.1/1")])

        self.merge(self.second, record(1))

        self.assertEqual(rows(self.second / "works.jsonl")["W0001"]["title"], "Repaired by hand")

    def test_a_title_finds_the_work_only_where_no_identifier_differs(self):
        self.merge(self.first, record(1, title=KNOWN), record(2, title=KNOWN + " too", doi=None, openalex="WA"))

        self.merge(self.second, record(9, title=KNOWN), record(8, title=KNOWN + " too", doi=None))

        held = rows(self.second / "works.jsonl")
        self.assertEqual({i: w["doi"] for i, w in held.items()}, {"W0002": None, "W0003": "10.1/9"})
        self.assertFalse(any(w.get("merged_into") for w in held.values()))

    def test_a_paper_the_first_search_holds_outside_its_merge_keeps_that_id(self):
        self.merge(self.first, record(1))
        write(self.first / "snowball-1.jsonl", [{"id": "S1-0007", "title": "Snowballed", "doi": "10.1/s"}])
        write(self.first / "expand.jsonl", [{"id": "E-0004", "title": "Expanded", "doi": "10.1/e"}])
        write(self.first / "hand.jsonl", [{"id": "H-0002", "title": "By hand", "doi": "10.1/h"}])

        self.merge(self.second, record(1, doi="10.1/s"), record(2, doi="10.1/e"), record(3, doi="10.1/h"),
                   record(4))

        self.assertEqual(sorted(rows(self.second / "works.jsonl")), ["E-0004", "H-0002", "S1-0007", "W0002"])

    def test_of_two_ids_the_first_search_holds_for_one_paper_the_shortlisted_one_is_reused(self):
        write(self.first / "works.jsonl", [{"id": "W0001", "title": "As merged", "doi": "10.1/x"}])
        write(self.first / "expand.jsonl", [{"id": "E-0004", "title": "As expanded", "doi": "10.1/x"}])
        write(self.first / "included.jsonl", [work("E-0004", title="As expanded", doi="10.1/x")])

        printed = self.merge(self.second, record(1, doi="10.1/x"))

        held = rows(self.second / "works.jsonl")
        self.assertEqual(held["E-0004"]["found_by"], ["openalex:Q1"])
        self.assertNotIn("merged_into", held["E-0004"])
        self.assertEqual(held["W0001"]["merged_into"], "E-0004")
        self.assertIn("W0001 is the same work as E-0004", printed)

    def test_a_rerun_of_the_first_search_does_not_take_a_number_the_second_gave(self):
        self.merge(self.first, record(1))
        self.merge(self.second, record(2))

        self.merge(self.first, record(1), record(2), record(3))

        self.assertEqual({i: w["doi"] for i, w in rows(self.first / "works.jsonl").items()},
                         {"W0001": "10.1/1", "W0002": "10.1/2", "W0003": "10.1/3"})

    def test_a_rerun_of_the_first_search_does_not_merge_its_own_work_into_one_only_the_second_has(self):
        self.merge(self.first, record(1), record(2), record(3))
        write(self.second / "expand.jsonl", [{"id": "E-0001", "title": "Expanded later", "arxiv": "2501.00001"}])

        self.merge(self.first, record(3, arxiv="2501.00001", abstract="An abstract."))

        held = rows(self.first / "works.jsonl")
        self.assertEqual(held["E-0001"]["merged_into"], "W0003")
        self.assertNotIn("merged_into", held["W0003"])

    def test_a_rerun_of_the_second_search_changes_nothing(self):
        self.merge(self.first, record(1), record(2))
        self.merge(self.second, record(2), record(3))
        before = (self.second / "works.jsonl").read_text()

        self.merge(self.second, record(2), record(3))

        self.assertEqual((self.second / "works.jsonl").read_text(), before)


class Snowballing(Searches):
    """The second search's round cites W10, which the first search holds, and W12, which it does not."""

    def setUp(self):
        super().setUp()
        write(self.first / "works.jsonl", [{"id": "W0001", "title": "Seed", "openalex": "WSEED", "doi": None}])
        write(self.first / "snowball-1.jsonl", [
            {"id": "S1-0001", "title": "A sufficiently long candidate title W10", "openalex": "W10", "doi": None, "year": 2020, "via": ["x"]},
            {"id": "S1-0002", "title": "A sufficiently long candidate title W11", "openalex": "W11", "doi": None, "via": ["x"]}])
        write(self.second / "works.jsonl", [{"id": "W0002", "title": "Another seed", "openalex": "WSEED2"}])
        (self.second / "seeds-1.txt").write_text("W0002\n")

    def snowball(self, *references):
        def serve(request):
            if request.url.endswith("/works/WSEED2"):
                return Response({"referenced_works": list(references)})
            if request.params["filter"].startswith("cites:"):
                return Response({"results": [], "meta": {}})
            return Response({"results": [{"id": i, "title": f"A sufficiently long candidate title {i}"}
                                         for i in request.params["filter"].split(":", 1)[1].split("|")]})

        return run_doxo(["snowball", self.second.name, "1", str(self.second / "seeds-1.txt")], self.root,
                        serve).printed

    def test_a_known_candidate_keeps_its_id_and_a_new_one_takes_the_next_free_number(self):
        self.snowball("W10", "W12")

        held = rows(self.second / "snowball-1.jsonl")
        self.assertEqual({i: (c["openalex"], c["via"]) for i, c in held.items()},
                         {"S1-0001": ("W10", ["back:W0002"]), "S1-0003": ("W12", ["back:W0002"])})
        self.assertEqual(held["S1-0001"]["year"], 2020)

    def test_a_candidate_the_second_search_already_holds_is_not_listed_again(self):
        write(self.second / "works.jsonl", [
            {"id": "W0002", "title": "Another seed", "openalex": "WSEED2"},
            {"id": "W0003", "title": "A sufficiently long candidate title W10", "doi": None}])

        self.snowball("W10")

        self.assertEqual((self.second / "snowball-1.jsonl").read_text(), "")


class Expanding(Searches):
    def setUp(self):
        super().setUp()
        write(self.first / "works.jsonl", [{"id": "W0001", "title": KNOWN, "doi": "10.2139/1", "arxiv": None}])
        write(self.first / "expand.jsonl", [{"id": "E-0005", "title": "Expanded before", "doi": "10.2139/5",
                                             "arxiv": None, "via": ["ssrn:Q1"]}])
        write(self.second / "works.jsonl", [{"id": w, "title": f"Seed {w}", "doi": None, "arxiv": None}
                                            for w in ("W0035", "W0047", "W1141")])
        write(self.second / "included.jsonl", [])

    def test_known_works_keep_their_ids_and_a_new_one_takes_the_next_free_number(self):
        def serve(request):
            if request.url.endswith("api.crossref.org/works"):
                ssrn = request.params["filter"] == "prefix:10.2139"
                return Response({"message": {"items": [
                    {"title": [t], "DOI": f"10.2139/{n}"} for n, t in
                    ((1, KNOWN), (5, "Expanded before"), (6, "Never seen"))] if ssrn else []}})
            if request.url.endswith("/paper/batch"):
                return Response([])
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            return Response({}, 404)

        run_doxo(["expand", self.second.name], self.root, serve)

        self.assertEqual({i: r["doi"] for i, r in rows(self.second / "expand.jsonl").items()},
                         {"W0001": "10.2139/1", "E-0005": "10.2139/5", "E-0006": "10.2139/6"})


class TitleAlone(Searches):
    """The first search holds W0001, known by an OpenAlex ID only. The second finds a paper
    of the same title that carries a DOI."""

    def first_holds(self, title, **extra):
        write(self.first / "works.jsonl", [{"id": "W0001", "title": title, "year": 2019, "authors": ["Old Author"],
                                            "openalex": "WOLD", "doi": None, "arxiv": None, "venue": None, **extra}])
        write(self.second / "works.jsonl", [{"id": "W0002", "title": "Seed", "openalex": "WSEED2"}])
        write(self.second / "included.jsonl", [])

    def expand(self, title, authors=("New Person",), year=2025):
        def serve(request):
            if request.url.endswith("api.crossref.org/works"):
                ssrn = request.params["filter"] == "prefix:10.2139"
                names = [dict(zip(("given", "family"), a.split())) for a in authors]
                return Response({"message": {"items": [
                    {"title": [title], "DOI": "10.2139/new", "author": names,
                     "issued": {"date-parts": [[year]]}}] if ssrn else []}})
            if request.url.endswith("/paper/batch"):
                return Response([])
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            return Response({}, 404)

        toml = self.second / "search.toml"
        toml.write_text(toml.read_text().replace('["W0035", "W0047", "W1141"]', "[]"))
        run_doxo(["expand", self.second.name], self.root, serve)
        return {i: r["doi"] for i, r in rows(self.second / "expand.jsonl").items()}

    def test_a_short_title_does_not_give_another_search_s_id_to_a_new_paper(self):
        self.first_holds("Financial Analysts")

        self.assertEqual(self.expand("Financial Analysts"), {"E-0001": "10.2139/new"})

    def test_a_long_title_with_other_authors_is_another_paper(self):
        self.first_holds(KNOWN)

        self.assertEqual(self.expand(KNOWN), {"E-0001": "10.2139/new"})

    def test_a_long_title_with_an_author_in_common_is_the_same_paper_years_apart(self):
        self.first_holds(KNOWN)

        self.assertEqual(self.expand(KNOWN, authors=("Old Author", "New Person")), {"W0001": "10.2139/new"})

    def test_a_long_title_with_no_authors_to_compare_needs_years_close_together(self):
        self.first_holds(KNOWN)

        self.assertEqual(self.expand(KNOWN, authors=()), {"E-0001": "10.2139/new"})

    def test_a_short_title_and_year_do_not_join_another_search_s_work_of_other_authors(self):
        self.first_holds("Financial Analysts")

        self.merge(self.second, record(1, title="Financial Analysts", doi=None, year=2019, authors=["New Person"]))

        self.assertEqual(rows(self.second / "works.jsonl")["W0003"]["authors"], ["New Person"])

    def test_a_snowball_candidate_of_the_same_long_title_and_other_authors_is_new(self):
        self.first_holds(KNOWN, openalex=None, s2="S2OLD")
        (self.second / "seeds-1.txt").write_text("W0002\n")

        def serve(request):
            if request.url.endswith("/works/WSEED2"):
                return Response({"referenced_works": ["WNEW"]})
            if request.params["filter"].startswith("cites:"):
                return Response({"results": [], "meta": {}})
            return Response({"results": [{"id": "WNEW", "title": KNOWN, "publication_year": 2025,
                                          "authorships": [{"author": {"display_name": "New Person"}}]}]})

        run_doxo(["snowball", self.second.name, "1", str(self.second / "seeds-1.txt")], self.root, serve)

        self.assertEqual(sorted(rows(self.second / "snowball-1.jsonl")), ["S1-0001"])


class SharedTitle(Searches):
    """The first search holds W0001 with a DOI. The second already holds another paper of
    the same title, with a DOI of its own."""

    def setUp(self):
        super().setUp()
        write(self.first / "works.jsonl", [{"id": "W0001", "title": KNOWN, "doi": "10.2139/x", "arxiv": None}])
        write(self.second / "works.jsonl", [
            {"id": "W0002", "title": "Seed", "openalex": "WSEED2", "doi": None, "arxiv": None},
            {"id": "W0003", "title": KNOWN, "doi": "10.2139/y", "arxiv": None}])
        write(self.second / "included.jsonl", [])

    def expand(self, doi):
        def serve(request):
            if request.url.endswith("api.crossref.org/works"):
                ssrn = request.params["filter"] == "prefix:10.2139"
                return Response({"message": {"items": [{"title": [KNOWN], "DOI": doi}] if ssrn else []}})
            if request.url.endswith("/paper/batch"):
                return Response([])
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            return Response({}, 404)

        toml = self.second / "search.toml"
        toml.write_text(toml.read_text().replace('["W0035", "W0047", "W1141"]', "[]"))
        run_doxo(["expand", self.second.name], self.root, serve)
        return {i: r["doi"] for i, r in rows(self.second / "expand.jsonl").items()}

    def snowball(self, **candidate):
        (self.second / "seeds-1.txt").write_text("W0002\n")

        def serve(request):
            if request.url.endswith("/works/WSEED2"):
                return Response({"referenced_works": ["WNEW"]})
            if request.params["filter"].startswith("cites:"):
                return Response({"results": [], "meta": {}})
            return Response({"results": [{"id": "WNEW", "title": KNOWN, **candidate}]})

        run_doxo(["snowball", self.second.name, "1", str(self.second / "seeds-1.txt")], self.root, serve)
        return {i: r["doi"] for i, r in rows(self.second / "snowball-1.jsonl").items()}

    def test_expansion_lists_the_first_search_s_paper_under_its_id(self):
        self.assertEqual(self.expand("10.2139/x"), {"W0001": "10.2139/x"})

    def test_snowballing_lists_the_first_search_s_paper_under_its_id(self):
        self.assertEqual(self.snowball(doi="10.2139/x"), {"W0001": "10.2139/x"})

    def test_expansion_does_not_list_the_paper_the_second_search_holds(self):
        self.assertEqual(self.expand("10.2139/y"), {})

    def test_a_candidate_that_only_the_title_tells_is_taken_for_the_one_held_here(self):
        self.assertEqual(self.snowball(), {})


def preprint(n):
    """A record whose work needs no request to be added or exported."""
    return record(n, doi=None, arxiv=f"2501.0000{n}", abstract="An abstract.")


class Screened(Searches):
    """Both searches run to their shortlists. The first includes W0001 and W0002; the second
    finds W0002 again, and the new W0003, and includes both."""

    def setUp(self):
        super().setUp()
        self.bib = self.research / "references.bib"
        self.library = Library()
        self.shortlist(self.first, "1 inc I1\n2 inc I2\n", preprint(1), preprint(2))

    def shortlist(self, folder, screen, *records):
        self.merge(folder, *records)
        (folder / "screening_decisions.txt").write_text(screen)
        run_doxo(["add", folder.name], self.root, offline)

    def run_second(self, screen="2 inc I1\n3 inc I1\n"):
        self.shortlist(self.second, screen, preprint(2), preprint(3))

    def export(self, folder=None):
        """The bibliography of the whole Review, run standing in `folder`: the stage names no Search."""
        run_doxo(["bibliography"], folder or self.second, offline)
        return self.bib.read_text()

    def pdf(self, folder, wid, n):
        (folder / "fulltext").mkdir(exist_ok=True)
        (folder / "fulltext" / f"{wid}.pdf").write_text(f"%PDF\nA sufficiently long paper title number {n}")

    def sync(self, *options):
        return run_doxo(["sync", *options], self.root, self.library).printed

    def checked(self):
        """`doxo check` on this Review: the lines it printed, and the code it exited with.

        The gate's whole contract, as the researcher and CI see it: one line per problem and exit 1, or one
        line counting the included works and exit 0.
        """
        printed, code = run_doxo(["check"], self.root, serve=offline)
        return printed.splitlines(), code

    def assert_consistent(self, works):
        """The check finds nothing wrong, and counts that many included works."""
        self.assertEqual(self.checked(), ([f"search data consistent: {works} included works"], 0))

    def items(self):
        return {d["extra"].splitlines()[0][8:]: d for d in self.library.items.values() if "extra" in d}


class Bibliography(Screened):
    def test_it_holds_the_included_works_of_every_search_and_the_data_check_passes(self):
        self.run_second()

        text = self.export()

        self.assertEqual([l for l in text.splitlines() if l.startswith("% W")],
                         ["% W0001 I1", "% W0002 I2", "% W0003 I1"])
        self.assert_consistent(3)
        self.assertEqual(text.splitlines()[:2], [
            "% Included set of the literature searches logged in docs/research/search-log-2026-12-10.md, "
            "docs/research/search-log-2027-03-01.md",
            "% Keys are the work ids in docs/research/search-2026-12-10/included.jsonl, "
            "docs/research/search-2027-03-01/included.jsonl"])

    def test_it_is_the_same_whichever_search_it_is_run_on(self):
        self.run_second()

        self.assertEqual(self.export(self.first), self.export(self.second))

    def test_a_work_one_search_excludes_and_another_includes_is_in_it(self):
        (self.first / "included.jsonl").write_text(
            (self.first / "included.jsonl").read_text().replace('"inc", "code": "I2"', '"exc", "code": "E1"'))
        self.run_second()

        self.assertIn("% W0002 I1\n", self.export())
        self.assert_consistent(3)

    def test_an_entry_made_by_hand_in_an_earlier_search_is_used(self):
        write(self.second / "included.jsonl", [work("W0009", doi=None)])
        (self.first / "manual.bib").write_text("% W0001\n@book{W0001,\n  author = {Ada Lovelace}\n}\n")
        write(self.first / "included.jsonl", [work("W0001", doi=None)])
        (self.second / "manual.bib").write_text("% W0009\n@book{W0009,\n  author = {Ada Lovelace}\n}\n")

        text = self.export()

        self.assertIn("@book{W0001,", text)
        self.assertIn("@book{W0009,", text)

    def test_the_data_check_reports_a_work_of_the_second_search_the_bibliography_lacks(self):
        self.export(self.first)
        self.run_second()

        self.assertEqual(self.checked(), (["references.bib: no entry for included work W0003"], 1))


class Clashes(Screened):
    """One ID for two different works, as folders numbered apart, or a careless hand ID, would give."""

    def setUp(self):
        super().setUp()
        write(self.second / "hand.jsonl", [{"id": "W0001", "title": "Quite another paper", "doi": "10.9/other"}])
        write(self.second / "included.jsonl", [work("W0001", title="Quite another paper", doi="10.9/other")])

    def test_the_data_check_reports_it(self):
        self.bib.write_text("")

        lines, code = self.checked()
        self.assertIn("W0001 names different works in search-2026-12-10 and search-2027-03-01", lines)
        self.assertEqual(code, 1, "\n".join(lines))

    def test_neither_the_bibliography_nor_the_library_is_written(self):
        self.pdf(self.first, "W0001", 1)
        printed, code = run_doxo(["bibliography"], self.second, self.library)

        self.assertEqual(code, 1, printed)
        self.assertIn("W0001 names different works", printed)

        with self.subTest("library sync"):
            printed, code = run_doxo(["sync"], self.root, self.library)

            self.assertEqual(code, 1, printed)
            self.assertIn("W0001 names different works", printed)

        self.assertFalse(self.bib.exists())
        self.assertEqual((self.library.items, self.library.collections), ({}, {}))


class ClashUnderTheEndOfAMark(Screened):
    """One ID for two different works, where that ID carries no `merged_into` of its own: it is only the
    end of one, and no shortlist lists it, so it joins the IDs a clash is looked for under with the marks."""

    def setUp(self):
        super().setUp()
        # W0004 is merged into W0005, which each of the two searches numbers a different paper. W0005 is
        # held by neither shortlist and marks nothing itself: only being a mark's target gets it asked.
        write(self.first / "hand.jsonl", [
            {"id": "W0004", "title": KNOWN, "doi": "10.9/one", "authors": ["Ada Lovelace"],
             "merged_into": "W0005"},
            {"id": "W0005", "title": KNOWN, "doi": "10.9/one", "authors": ["Ada Lovelace"]}])
        write(self.second / "hand.jsonl", [
            {"id": "W0005", "title": KNOWN, "doi": "10.9/two", "authors": ["Alan Turing"]}])

    def test_the_bibliography_stops_under_an_id_that_carries_no_mark(self):
        printed, code = run_doxo(["bibliography"], self.second, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("W0005 names different works in search-2026-12-10 and search-2027-03-01", printed)
        self.assertFalse(self.bib.exists())


class SharedTitleUnderOneId(Screened):
    """Both searches number a work H-0001 and give the two the same title."""

    LONG = KNOWN

    def hold(self, title, first=(), second=()):
        for folder, doi, extra in ((self.first, "10.9/one", first), (self.second, "10.9/two", second)):
            row = {**work("H-0001", title=title, doi=doi, access_route="none found"), **dict(extra)}
            write(folder / "hand.jsonl", [row])
            write(folder / "included.jsonl", [row])
        self.bib.unlink(missing_ok=True)

    def serve(self, request):
        return Response({}, 404) if "crossref" in request.url else self.library(request)

    def assert_two_works(self):
        printed, code = run_doxo(["bibliography"], self.second, self.serve)
        self.assertEqual(code, 1, printed)
        self.assertIn("H-0001 names different works", printed)

        printed, code = run_doxo(["sync"], self.root, self.serve)

        self.assertEqual(code, 1, printed)
        self.assertIn("H-0001 names different works", printed)

        self.assertFalse(self.bib.exists())
        self.assertEqual((self.library.items, self.library.collections), ({}, {}))
        self.bib.write_text("")
        lines, code = self.checked()
        self.assertIn("H-0001 names different works in search-2026-12-10 and search-2027-03-01", lines)
        self.assertEqual(code, 1, "\n".join(lines))

    def assert_one_work(self):
        run_doxo(["bibliography"], self.second, self.serve)
        run_doxo(["sync"], self.root, self.serve)
        self.assertEqual(list(self.items()), ["H-0001"])
        self.assert_consistent(1)

    def test_other_authors_make_two_works_of_a_short_title(self):
        self.hold("Introduction", second={"authors": ["Alan Turing"]})
        self.assert_two_works()

    def test_other_authors_make_two_works_of_a_long_title(self):
        self.hold(self.LONG, second={"authors": ["Alan Turing"]})
        self.assert_two_works()

    def test_with_no_authors_years_apart_make_two_works(self):
        self.hold(self.LONG, second={"authors": [], "year": 2019})
        self.assert_two_works()

    def test_a_short_title_does_not_outweigh_two_dois(self):
        self.hold("Introduction")
        self.assert_two_works()

    def test_a_short_title_does_not_outweigh_two_years(self):
        self.hold("Introduction", second={"doi": None, "year": 2024})
        self.assert_two_works()

    def test_a_long_title_and_an_author_pass_a_doi_repaired_in_one_search(self):
        self.hold(self.LONG, second={"authors": ["Lovelace, Ada", "Alan Turing"], "year": 2019})
        self.assert_one_work()

    def test_a_short_title_passes_with_the_year_and_author_and_one_doi(self):
        self.hold("Introduction", second={"doi": None})
        self.assert_one_work()

    def test_a_shared_doi_outweighs_authors_and_years(self):
        self.hold("Introduction", second={"doi": "10.9/one", "authors": ["Alan Turing"], "year": 2019})
        self.assert_one_work()

    def test_rows_of_an_id_and_a_title_alone_raise_nothing(self):
        for folder in (self.first, self.second):
            write(folder / "hand.jsonl", [{"id": "H-0001", "title": "Introduction"}])
        write(self.first / "included.jsonl", [work("H-0001", title="Introduction", access_route="none found")])

        self.assert_one_work()

    def test_a_route_is_not_taken_from_the_other_work(self):
        self.hold("Introduction", first={"access_route": "ACL Anthology", "oa_url": "https://example.org/1.pdf"},
                  second={"authors": ["Alan Turing"]})
        before = (self.second / "included.jsonl").read_text()

        printed, code = run_doxo(["access", self.second.name], self.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("H-0001 names different works", printed)
        self.assertEqual((self.second / "included.jsonl").read_text(), before)

        (self.second / "included.jsonl").unlink()
        (self.second / "screening-extra.txt").write_text("H-0001 inc I1\n")
        printed, code = run_doxo(["add", self.second.name], self.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("H-0001 names different works", printed)
        self.assertFalse((self.second / "included.jsonl").exists())

    def test_a_clash_under_an_id_merged_into_a_listed_work_stops_the_export(self):
        self.hold("Introduction", second={"authors": ["Alan Turing"]})
        for folder in (self.first, self.second):
            row = work("W0001")
            write(folder / "included.jsonl", [row])
        write(self.first / "works.jsonl", [{"id": "H-0001", "title": "Introduction", "authors": ["Ada Lovelace"],
                                            "merged_into": "W0001"}])

        printed, code = run_doxo(["bibliography"], self.second, self.serve)

        self.assertEqual(code, 1, printed)
        self.assertIn("H-0001 names different works", printed)


class Duplicates(Screened):
    def test_the_data_check_reports_one_paper_included_under_two_ids(self):
        write(self.second / "hand.jsonl", [{"id": "H-0001", "title": "By hand", "doi": "10.9/same"}])
        write(self.second / "included.jsonl", [work("H-0001", title="By hand", doi="10.9/same")])
        write(self.first / "included.jsonl", [work("W0001", title="By another name", doi="10.9/same")])
        self.bib.write_text("")

        lines, code = self.checked()
        self.assertIn("included.jsonl: W0001, H-0001 share DOI 10.9/same", lines)
        self.assertEqual(code, 1, "\n".join(lines))


class LibrarySync(Screened):
    def setUp(self):
        super().setUp()
        for wid, n in (("W0001", 1), ("W0002", 2)):
            self.pdf(self.first, wid, n)
        self.sync()

    def tags(self):
        return {i: [t["tag"] for t in d["tags"]] for i, d in self.items().items()}

    def test_a_sync_after_a_second_search_overwrites_no_other_work_s_item(self):
        before = {i: d["title"] for i, d in self.items().items()}
        self.run_second()
        self.pdf(self.second, "W0003", 3)

        printed = self.sync()

        self.assertEqual({i: d["title"] for i, d in self.items().items()},
                         {**before, "W0003": "A sufficiently long paper title number 3"})
        self.assertNotIn("unknown lit-id", printed)

    def test_each_item_is_tagged_with_every_search_that_has_the_work(self):
        self.run_second()
        self.pdf(self.second, "W0003", 3)

        self.sync()

        self.assertEqual(self.tags(), {
            "W0001": ["lit-search-2026-12-10", "has-fulltext"],
            "W0002": ["lit-search-2026-12-10", "has-fulltext", "lit-search-2027-03-01"],
            "W0003": ["lit-search-2027-03-01", "has-fulltext"]})
        self.assertIn("items synced 0", self.sync())

    def test_a_dry_run_shows_the_tag_an_item_would_gain(self):
        self.run_second()

        printed = self.sync("--dry-run").splitlines()

        self.assertIn('  tags: "...-12-10; has-fulltext" -> "...-12-10; has-fulltext; lit-search-2027-03-01"',
                      printed)

    def test_the_owner_s_tags_stay_and_a_removed_tag_of_a_work_one_search_has_stays_removed(self):
        for d in self.items().values():
            d["tags"] = [{"tag": "mine"}]
        self.run_second()

        self.sync()

        self.assertEqual((self.tags()["W0001"], self.tags()["W0002"]),
                         (["mine"], ["mine", "lit-search-2026-12-10", "lit-search-2027-03-01"]))

    def test_a_search_that_excludes_the_work_adds_no_tag_and_leaves_the_item(self):
        self.run_second("2 exc E1\n3 inc I1\n")
        write(self.second / "included.jsonl",
              [*rows(self.second / "included.jsonl").values(), work("W0002", status="exc", code="E1", doi=None,
                                                                    arxiv="2501.00002", title="Excluded here")])
        before = dict(self.items()["W0002"])

        self.sync()

        self.assertEqual(self.items()["W0002"], before)

    def test_a_pdf_two_searches_hold_goes_up_from_the_earliest(self):
        """The stage names no Search, so a work two Searches hold a different copy of goes up as the
        earliest Search's, the same rule that picks which row speaks for a shared work."""
        self.pdf(self.second, "W0001", 7)  # another file of the same work, in the later Search
        self.library = Library()
        mine = hashlib.md5((self.first / "fulltext" / "W0001.pdf").read_bytes()).hexdigest()
        theirs = hashlib.md5((self.second / "fulltext" / "W0001.pdf").read_bytes()).hexdigest()
        self.assertNotEqual(mine, theirs)

        self.sync()

        attached = {d["md5"] for d in self.library.items.values() if d.get("md5")}
        self.assertIn(mine, attached)
        self.assertNotIn(theirs, attached)


class ExcludedUnderItsFirstId(Screened):
    """The first search's W0001 reached the library. The second includes W0002, marked as the
    same work, and the first then excludes it."""

    def setUp(self):
        super().setUp()
        write(self.first / "included.jsonl", [work("W0001", access_route="none found")])
        write(self.first / "works.jsonl", [{"id": "W0001", "title": "Title of W0001", "doi": "10.1/w0001"},
                                           {"id": "W0002", "title": "As published", "merged_into": "W0001"}])
        self.sync()
        write(self.first / "included.jsonl", [work("W0001", status="exc", code="E1", access_route="none found")])
        write(self.second / "works.jsonl", [{"id": "W0002", "title": "As published", "merged_into": "W0001"}])
        write(self.second / "included.jsonl",
              [work("W0002", title="As published", doi="10.1/published", access_route="none found")])

    def test_the_item_takes_the_included_row_its_tag_and_its_pdf_and_keeps_its_id(self):
        self.pdf(self.second, "W0002", 2)

        self.sync()

        self.assertEqual(list(self.items()), ["W0001"])
        item = self.items()["W0001"]
        self.assertEqual((item["title"], item["extra"].splitlines()[:2], [t["tag"] for t in item["tags"]]), (
            "As published", ["lit-id: W0001", "lit-status: inc I1"],
            ["lit-search-2026-12-10", "needs-fulltext", "lit-search-2027-03-01"]))
        self.assertEqual([d["filename"] for d in self.library.items.values() if d.get("md5")], ["W0002.pdf"])
        self.assertIn("items synced 0", self.sync())

    def test_an_entry_made_by_hand_under_the_first_id_serves_the_work(self):
        write(self.second / "included.jsonl", [work("W0002", title="As published", doi=None)])
        (self.first / "manual.bib").write_text("% W0001\n@book{W0001,\n  author = {Ada Lovelace}\n}\n")

        text = self.export()

        self.assertIn("% W0001 I1\n@book{W0001,\n  author = {Ada Lovelace}\n}\n", text)
        self.assert_consistent(1)

    def test_the_bibliography_keys_the_work_by_its_first_id_as_the_library_item_is(self):
        write(self.second / "included.jsonl", [work("W0002", title="As published", doi=None, arxiv="2501.00001",
                                                    access_route="none found")])
        self.sync()

        text = self.export()

        self.assertEqual([l for l in text.splitlines() if l.startswith("% W")], ["% W0001 I1"])
        self.assertIn("@misc{W0001,", text)
        self.assertNotIn("W0002", text)
        self.assertEqual(list(self.items()), ["W0001"])
        self.assert_consistent(1)

    def test_the_check_wants_the_first_id_as_the_key_not_the_speaking_rows(self):
        write(self.second / "included.jsonl", [work("W0002", title="As published", doi=None, arxiv="2501.00001")])
        self.export()
        self.bib.write_text(self.bib.read_text().replace("W0001", "W0002"))

        lines, code = self.checked()

        self.assertEqual(code, 1, lines)
        self.assertIn("references.bib: W0002 is not an included work", lines)
        self.assertIn("references.bib: no entry for included work W0001", lines)

    def test_an_item_created_after_the_merge_carries_the_first_id_too(self):
        self.library = Library()

        self.sync()

        self.assertEqual(list(self.items()), ["W0001"])
        self.assertEqual(self.items()["W0001"]["title"], "As published")


class AccessRoutes(Screened):
    """The first search's shortlist has a route set by hand for W0001."""

    def setUp(self):
        super().setUp()
        write(self.first / "included.jsonl",
              [work("W0001", access_route="ACL Anthology", oa_url="https://example.org/1.pdf")])
        write(self.second / "works.jsonl", [{"id": "W0001", "title": "Title of W0001", "doi": "10.1/w0001"}])

    def route(self):
        w = rows(self.second / "included.jsonl")["W0001"]
        return w["access_route"], w["oa_url"]

    def test_adding_the_work_to_another_search_takes_the_route_and_asks_nothing(self):
        (self.second / "screening_decisions.txt").write_text("1 inc I1\n")

        run_doxo(["add", self.second.name], self.root, offline)

        self.assertEqual(self.route(), ("ACL Anthology", "https://example.org/1.pdf"))

    def test_the_lookup_takes_the_route_too(self):
        write(self.second / "included.jsonl", [work("W0001", access_route="none found")])

        run_doxo(["access", self.second.name], self.root, serve=offline)

        self.assertEqual(self.route(), ("ACL Anthology", "https://example.org/1.pdf"))

    def test_the_inbox_and_the_sync_agree_that_it_needs_no_copy(self):
        write(self.second / "included.jsonl", [work("W0001", access_route="none found")])
        (self.second / "fulltext" / "inbox").mkdir(parents=True)

        for folder in (self.first, self.second):
            with self.subTest(folder.name):
                (folder / "fulltext" / "inbox").mkdir(parents=True, exist_ok=True)
                self.assertEqual(run_doxo(["inbox", folder.name], self.root, offline).printed,
                                 "still missing: none\n")
        self.assertIn("targets=0", self.sync("--dry-run"))


class Disagreements(Screened):
    def test_adding_a_work_another_search_excludes_says_so(self):
        write(self.first / "included.jsonl", [work("W0001", status="exc", code="E1", doi=None, arxiv="2501.00001")])
        self.merge(self.second, preprint(1))
        (self.second / "screening_decisions.txt").write_text("1 inc I1\n")

        printed = run_doxo(["add", self.second.name], self.root, offline).printed

        self.assertIn("W0001: excluded in search-2026-12-10, inc here: it counts as inc", printed)

    def test_excluding_a_work_another_search_includes_says_so(self):
        self.merge(self.second, preprint(1), preprint(3))
        (self.second / "screening_decisions.txt").write_text("1 exc E1\n3 inc I1\n")

        printed = run_doxo(["add", self.second.name], self.root, offline).printed

        self.assertIn("W0001: inc in search-2026-12-10, excluded here: it counts as inc", printed)


class ReusedIds(Searches):
    def test_a_work_counts_as_shortlisted_by_its_best_row(self):
        write(self.first / "works.jsonl", [
            {"id": "W0001", "title": "As merged", "doi": "10.1/x"},
            {"id": "W0002", "title": "Merged by hand", "merged_into": "W0001"}])
        write(self.first / "expand.jsonl", [{"id": "E-0004", "title": "Judged apart", "doi": "10.1/x"}])
        write(self.first / "included.jsonl", [
            work("W0001", doi="10.1/x"), work("E-0004", status="unres", doi="10.1/x"),
            work("W0002", status="exc", doi=None)])

        self.merge(self.second, record(1, doi="10.1/x"))

        self.assertEqual(rows(self.second / "works.jsonl")["W0001"]["found_by"], ["openalex:Q1"])


class FullText(Screened):
    """A PDF the first search holds is the work's, so the second does not look for another."""

    def setUp(self):
        super().setUp()
        self.run_second()
        for folder in (self.first, self.second):
            held = rows(folder / "included.jsonl").values()
            write(folder / "included.jsonl", [{**w, "access_route": "none found"} for w in held])
        self.pdf(self.first, "W0002", 2)

    def test_version_hunting_and_the_inbox_leave_the_work_alone(self):
        (self.second / "fulltext" / "inbox").mkdir(parents=True)

        printed = run_doxo(["inbox", self.second.name], self.root, offline).printed

        self.assertEqual(printed, "still missing: W0003\n")

    def test_the_sync_attaches_it_once(self):
        self.sync()

        self.assertEqual([d["filename"] for d in self.library.items.values() if d.get("md5")], ["W0002.pdf"])


class LaterStages(Searches):
    def test_a_screen_on_an_id_marked_into_a_work_of_another_search_adds_the_row_this_search_has(self):
        write(self.first / "works.jsonl", [{"id": "W0001", "title": "First", "arxiv": "2501.00001"}])
        write(self.second / "works.jsonl", [
            {"id": "W0002", "title": "Second", "arxiv": "2501.00002", "merged_into": "W0001"}])
        (self.second / "screening_decisions.txt").write_text("2 inc I1\n")

        run_doxo(["add", self.second.name], self.root, offline)

        self.assertEqual([(w["id"], w["title"]) for w in rows(self.second / "included.jsonl").values()],
                         [("W0002", "Second")])


if __name__ == "__main__":
    unittest.main()
