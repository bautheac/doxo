"""Google Scholar through SerpAPI as a fifth Source: `doxo search` and the forward direction of `doxo snowball`.

Every answer is a hand-written file of `tests/fixtures`, shaped like SerpAPI's `organic_results`, so no test
reaches SerpAPI and none spends a credit. The runs are whole commands on a throwaway Review, read back the way
a researcher and an auditor would: the printed lines, `hits.tsv`, `records_scholar.jsonl`, `scholar_log.tsv`
and the requests the run sent.
"""
import json, pathlib, unittest

from fake_network import ENV, Response, run_doxo, throwaway_review, write
from test_credentials import unset
from test_sources_off import empty_answers

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
PAGE = json.loads((FIXTURES / "serpapi_scholar_page.json").read_text())
NAME = "search-under-test"
DEFINITION = '''tag = "lit-search-golden"
log = "docs/research/search-log-golden.md"
from_year = 2018
semantic_scholar_seeds = []

[queries.Q1_alpha]
query = "alpha"
scholar = '"alpha" OR intitle:beta'

[queries.Q2_plain]
query = "gamma"
'''
ON = {"sources": ["scholar"]}


def serpapi(pages):
    """A serve that answers every SerpAPI request with the next of `pages`, and keeps the params it was sent."""
    sent = []

    def serve(request):
        assert "serpapi.com" in request.url, request.url
        sent.append(request.params)
        return Response(pages[min(len(sent), len(pages)) - 1])

    return sent, serve


def review_with(case, definition=DEFINITION, **fields):
    review = throwaway_review(case, NAME, **fields)
    (review.search(NAME) / "search.toml").write_text(definition)
    return review


def full_page(n):
    """A page of 20 results, so the run asks for the next one."""
    return {"search_information": {"total_results": 999}, "organic_results": [
        {"title": f"Result {n} {i}", "result_id": f"R{n}-{i}", "link": f"https://x.example/{n}/{i}"} for i in range(20)]}


class SearchAsksScholar(unittest.TestCase):
    def test_it_writes_what_scholar_gives_and_leaves_out_what_it_does_not(self):
        review = review_with(self, **ON)
        sent, serve = serpapi([PAGE])

        printed, code = run_doxo(["search", NAME], review.root, serve)

        self.assertEqual(code, 0, printed)
        rows = [json.loads(line) for line in (review.search(NAME) / "records_scholar.jsonl").read_text().splitlines()]
        self.assertEqual(rows, [
            {"source": "scholar", "query": "Q1_alpha", "rank": 1, "title": "Large language models and the analyst report",
             "year": 2024, "doi": "10.1111/jofi.12345", "authors": ["A Lovelace", "G Hopper"],
             "venue": "The Journal of Finance",
             "snippet": "We ask whether large language models can write the equity research report that analysts write ...",
             "link": "https://onlinelibrary.wiley.com/doi/10.1111/JOFI.12345", "scholar": "AAAAAAAAAAAA",
             "scholar_cluster": "11111111111111111", "cited_by": 42},
            {"source": "scholar", "query": "Q1_alpha", "rank": 2, "title": "Reading earnings calls with machine learning",
             "year": 2023, "authors": ["A Smith", "B Jones"], "venue": "Working paper",
             "snippet": "This working paper reads earnings calls ...",
             "link": "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4000000", "scholar": "BBBBBBBBBBBB",
             "scholar_cluster": "22222222222222222"},
            {"source": "scholar", "query": "Q1_alpha", "rank": 3, "title": "[BOOK] Equity research in the age of AI",
             "year": 2021, "authors": ["J Doe"], "link": "https://books.example/equity", "scholar": "CCCCCCCCCCCC"},
        ])
        for row in rows:
            self.assertNotIn("abstract", row)

    def test_the_query_is_the_scholar_string_as_written_with_the_year_floor_and_one_credit(self):
        review = review_with(self, **ON)
        sent, serve = serpapi([PAGE])

        printed, code = run_doxo(["search", NAME], review.root, serve)

        self.assertEqual(sent, [{"q": '"alpha" OR intitle:beta', "as_ylo": "2018", "num": "20",
                                 "engine": "google_scholar", "api_key": ENV["serpapi_key"]}])
        self.assertEqual(printed.splitlines(), [
            "scholar Q1_alpha 200 1230 3 pages 1",
            "scholar: 1 SerpAPI credits spent, one per page; see scholar_log.tsv"])
        self.assertNotIn(ENV["serpapi_key"], printed)

    def test_hits_has_one_row_per_query_and_a_family_without_a_scholar_string_is_not_asked(self):
        review = review_with(self, **ON)
        sent, serve = serpapi([PAGE])

        run_doxo(["search", NAME], review.root, serve)

        self.assertEqual((review.search(NAME) / "hits.tsv").read_text().splitlines(), [
            "source\tquery\thttp\thits_reported\trecords_kept",
            "scholar\tQ1_alpha\t200\t1230\t3", "scholar\tQ2_plain\tno_scholar_query\tNone\t0"])
        self.assertEqual(len(sent), 1)

    def test_it_stops_paging_at_the_reviews_depth_and_logs_each_page(self):
        review = review_with(self, scholar_pages=2, **ON)
        sent, serve = serpapi([full_page(n) for n in range(5)])

        printed, code = run_doxo(["search", NAME], review.root, serve)

        self.assertEqual([p.get("start") for p in sent], [None, "20"])
        self.assertIn("scholar Q1_alpha 200 999 40 pages 2", printed)
        log = (review.search(NAME) / "scholar_log.tsv").read_text().splitlines()
        self.assertEqual(log[0], "date\tkind\tquery\tasked\tfrom_year\tpage\tstart\tresults")
        self.assertEqual([line.split("\t")[1:] for line in log[1:]],
                         [["search", "Q1_alpha", '"\\"alpha\\" OR intitle:beta"', "2018", "1", "0", "20"],
                          ["search", "Q1_alpha", '"\\"alpha\\" OR intitle:beta"', "2018", "2", "20", "20"]])

    def test_a_changed_scholar_string_is_told_apart_in_the_log(self):
        review = review_with(self, **ON)
        run_doxo(["search", NAME], review.root, serpapi([PAGE])[1])
        (review.search(NAME) / "search.toml").write_text(DEFINITION.replace("intitle:beta", "intitle:gamma"))
        run_doxo(["search", NAME], review.root, serpapi([PAGE])[1])

        asked = [line.split("\t")[3] for line in (review.search(NAME) / "scholar_log.tsv").read_text().splitlines()[1:]]
        self.assertEqual(asked, ['"\\"alpha\\" OR intitle:beta"', '"\\"alpha\\" OR intitle:gamma"'])

    def test_the_default_depth_is_two_pages_and_a_short_page_ends_it_early(self):
        review = review_with(self, **ON)
        sent, serve = serpapi([full_page(0), full_page(1), full_page(2)])
        run_doxo(["search", NAME], review.root, serve)
        self.assertEqual(len(sent), 2)

        review = review_with(self, scholar_pages=5, **ON)
        sent, serve = serpapi([full_page(0), PAGE, full_page(2)])
        run_doxo(["search", NAME], review.root, serve)
        self.assertEqual(len(sent), 2, "a page of fewer than 20 results was followed by another request")

    def test_a_rerun_gives_the_same_file(self):
        review = review_with(self, **ON)
        run_doxo(["search", NAME], review.root, serpapi([PAGE])[1])
        first = (review.search(NAME) / "records_scholar.jsonl").read_bytes()

        run_doxo(["search", NAME], review.root, serpapi([PAGE])[1])
        run_doxo(["search", NAME, "scholar:Q1_alpha"], review.root, serpapi([PAGE])[1])

        self.assertEqual((review.search(NAME) / "records_scholar.jsonl").read_bytes(), first)

    def test_a_pair_rerun_replaces_that_query_and_keeps_the_others(self):
        review = review_with(self, DEFINITION + "\n[queries.Q3_more]\nquery = 'delta'\nscholar = 'delta'\n", **ON)
        run_doxo(["search", NAME], review.root, serpapi([PAGE, {"organic_results": [PAGE["organic_results"][2]]}])[1])
        run_doxo(["search", NAME, "scholar:Q1_alpha"], review.root, serpapi([{"organic_results": [PAGE["organic_results"][1]]}])[1])

        rows = [json.loads(line) for line in (review.search(NAME) / "records_scholar.jsonl").read_text().splitlines()]
        self.assertEqual([(r["query"], r["rank"], r["scholar"]) for r in rows],
                         [("Q1_alpha", 1, "BBBBBBBBBBBB"), ("Q3_more", 1, "CCCCCCCCCCCC")])

    def test_an_error_inside_a_200_is_a_failed_row_and_no_results_is_not(self):
        review = review_with(self, **ON)
        error = json.loads((FIXTURES / "serpapi_scholar_error.json").read_text())
        printed, code = run_doxo(["search", NAME], review.root, serpapi([error])[1])
        self.assertEqual(code, 0, printed)
        self.assertIn("scholar\tQ1_alpha\tfailed:error answer\tNone\t0", (review.search(NAME) / "hits.tsv").read_text())
        self.assertNotIn("Invalid API key", printed)

        none = json.loads((FIXTURES / "serpapi_scholar_none.json").read_text())
        review = review_with(self, **ON)
        printed, code = run_doxo(["search", NAME], review.root, serpapi([none])[1])
        self.assertIn("scholar\tQ1_alpha\t200\tNone\t0", (review.search(NAME) / "hits.tsv").read_text())

    def test_it_is_off_unless_the_review_names_it(self):
        review = review_with(self)
        asked = []

        printed, code = run_doxo(["search", NAME], review.root, empty_answers(asked))

        self.assertEqual(code, 0, printed)
        self.assertFalse([url for url in asked if "serpapi" in url])
        self.assertFalse((review.search(NAME) / "records_scholar.jsonl").exists())
        self.assertNotIn("\nscholar\t", (review.search(NAME) / "hits.tsv").read_text())

    def test_a_missing_key_skips_scholar_beside_other_sources_and_stops_when_it_is_alone(self):
        review = review_with(self, sources=["arxiv", "scholar"])
        with unset("serpapi_key"):
            printed, code = run_doxo(["search", NAME], review.root, empty_answers([]))
        self.assertEqual(code, 0, printed)
        self.assertIn("skipped scholar: no serpapi_key environment variable is set", printed)
        self.assertIn("scholar\tQ1_alpha\tskipped:serpapi_key\tNone\t0", (review.search(NAME) / "hits.tsv").read_text())
        self.assertFalse((review.search(NAME) / "records_scholar.jsonl").exists())

        review = review_with(self, **ON)
        with unset("serpapi_key"):
            printed, code = run_doxo(["search", NAME], review.root, empty_answers([]))
        self.assertEqual(code, 1)
        self.assertIn("serpapi_key", printed)
        self.assertFalse((review.search(NAME) / "hits.tsv").exists())

    def test_a_scholar_string_that_is_not_text_stops_before_any_request(self):
        review = review_with(self, DEFINITION.replace("scholar = '\"alpha\" OR intitle:beta'", "scholar = 3"), **ON)
        printed, code = run_doxo(["search", NAME], review.root, serpapi([PAGE])[1])
        self.assertEqual(code, 1)
        self.assertIn("[queries.Q1_alpha] has scholar = 3", printed)

    def test_dedupe_reads_the_scholar_records_and_keeps_the_cluster(self):
        review = review_with(self, **ON)
        run_doxo(["search", NAME], review.root, serpapi([PAGE])[1])

        printed, code = run_doxo(["dedupe", NAME], review.root, lambda r: Response({}, 404))

        self.assertEqual(code, 0, printed)
        works = [json.loads(line) for line in (review.search(NAME) / "works.jsonl").read_text().splitlines()]
        self.assertEqual([(w["title"], w.get("scholar_cluster")) for w in works], [
            ("Large language models and the analyst report", "11111111111111111"),
            ("Reading earnings calls with machine learning", "22222222222222222"),
            ("[BOOK] Equity research in the age of AI", None)])


class TitleRepairRerun(unittest.TestCase):
    def test_a_scholar_only_work_whose_title_was_repaired_keeps_its_id_on_a_rerun(self):
        review = review_with(self, **ON)
        search = review.search(NAME)
        run_doxo(["search", NAME], review.root, serpapi([PAGE])[1])
        run_doxo(["dedupe", NAME], review.root, lambda r: Response({}, 404))
        works = [json.loads(line) for line in (search / "works.jsonl").read_text().splitlines()]
        second = next(w for w in works if w["scholar"] == "BBBBBBBBBBBB")
        second["title"] = "Repaired title of the earnings call paper"
        write(search / "works.jsonl", works)

        run_doxo(["dedupe", NAME], review.root, lambda r: Response({}, 404))

        again = [json.loads(line) for line in (search / "works.jsonl").read_text().splitlines()]
        self.assertEqual([w["id"] for w in again], [w["id"] for w in works])


class PartialRerunAfterAnEdit(unittest.TestCase):
    def test_a_query_the_definition_no_longer_holds_keeps_its_rows_when_another_is_rerun(self):
        review = review_with(self, DEFINITION + "\n[queries.Q3_more]\nquery = 'delta'\nscholar = 'delta'\n", **ON)
        run_doxo(["search", NAME], review.root, serpapi([PAGE, {"organic_results": [PAGE["organic_results"][2]]}])[1])
        (review.search(NAME) / "search.toml").write_text(DEFINITION)

        printed, code = run_doxo(["search", NAME, "scholar:Q1_alpha"], review.root, serpapi([PAGE])[1])

        self.assertEqual(code, 0, printed)
        rows = [json.loads(line) for line in (review.search(NAME) / "records_scholar.jsonl").read_text().splitlines()]
        self.assertEqual([r["query"] for r in rows], ["Q1_alpha"] * 3 + ["Q3_more"])


class RecordAuthors(unittest.TestCase):
    def test_the_linked_authors_do_not_replace_the_ones_named_in_the_summary(self):
        review = review_with(self, **ON)
        page = {"organic_results": [{"title": "T", "publication_info": {
            "summary": "A Smith, B Jones, C Lee - Journal, 2024 - publisher", "authors": [{"name": "A Smith"}]}}]}

        run_doxo(["search", NAME], review.root, serpapi([page])[1])

        row = json.loads((review.search(NAME) / "records_scholar.jsonl").read_text())
        self.assertEqual(row["authors"], ["A Smith", "B Jones", "C Lee"])


class ReviewConfig(unittest.TestCase):
    def test_depth_must_be_a_whole_number_of_pages(self):
        for bad in ("0", "-1", "true", '"2"'):
            review = throwaway_review(self, NAME)
            text = review.config.read_text() + f"scholar_pages = {bad}\n"
            review.config.write_text(text)
            printed, code = run_doxo(["check"], review.root)
            self.assertEqual(code, 1, bad)
            self.assertIn(f"scholar_pages = {bad}", printed)

    def test_cited_by_must_be_true_or_false(self):
        review = throwaway_review(self, NAME)
        review.config.write_text(review.config.read_text() + "scholar_cited_by = 1\n")
        printed, code = run_doxo(["check"], review.root)
        self.assertEqual(code, 1)
        self.assertIn("scholar_cited_by = 1: doxo reads true or false", printed)


SEED = {"id": "W0001", "title": "Seed paper", "doi": None}
CITING = {"organic_results": [
    {"title": "A sufficiently long title of a working paper that cites the seed", "result_id": "CIT1",
     "link": "https://papers.ssrn.com/x", "snippet": "analyst language model",
     "publication_info": {"summary": "A Smith - Working paper, 2024 - ssrn.com"},
     "inline_links": {"cited_by": {"total": 2, "cites_id": "99999999999999999"}}}]}


def snowball_review(case, definition=DEFINITION, seed=SEED, **fields):
    review = review_with(case, definition, **fields)
    write(review.search(NAME) / "works.jsonl", [seed])
    (review.search(NAME) / "seeds-1.txt").write_text("W0001\n")
    return review


def seeds(review):
    return ["snowball", NAME, "1", str(review.search(NAME) / "seeds-1.txt")]


def openalex_unknown_then_scholar(sent):
    """OpenAlex does not know the seed (404), SerpAPI answers CITING."""
    def serve(request):
        if "serpapi" in request.url:
            sent.append(request.params)
            return Response(CITING)
        return Response({}, 404)
    return serve


class SnowballForwardThroughScholar(unittest.TestCase):
    def test_it_asks_who_cites_a_seed_named_in_search_toml(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, scholar_cited_by=True)
        sent = []

        printed, code = run_doxo(seeds(review), review.root, openalex_unknown_then_scholar(sent))

        self.assertEqual(code, 0, printed)
        self.assertEqual(sent, [{"cites": "99999999999999999", "as_ylo": "2018", "num": "20",
                                 "engine": "google_scholar", "api_key": ENV["serpapi_key"]}])
        rows = [json.loads(line) for line in (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines()]
        self.assertEqual(rows, [{
            "title": "A sufficiently long title of a working paper that cites the seed", "year": 2024,
            "authors": ["A Smith"], "venue": "Working paper", "snippet": "analyst language model",
            "link": "https://papers.ssrn.com/x", "scholar": "CIT1", "scholar_cluster": "99999999999999999",
            "cited_by": 2, "via": ["fwd-scholar:W0001"], "passes_rule": "none", "id": "S1-0001"}])
        self.assertIn("scholar cited by: 1 SerpAPI credits spent", printed)
        self.assertIn('\tcited_by\tW0001\t"99999999999999999"\t2018\t1\t0\t1', (review.search(NAME) / "scholar_log.tsv").read_text())

    def test_a_candidate_both_sources_give_keeps_the_cluster_for_the_next_round(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, seed={**SEED, "openalex": "WSEED"}, scholar_cited_by=True)
        found = {"id": "https://openalex.org/W77", "title": CITING["organic_results"][0]["title"]}

        def serve(request):
            if "serpapi" in request.url:
                return Response(CITING)
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": []})
            if request.params.get("filter", "").startswith("cites:"):
                return Response({"results": [found], "meta": {}})
            return Response({"results": [found]})

        printed, code = run_doxo(seeds(review), review.root, serve)

        self.assertEqual(code, 0, printed)
        rows = [json.loads(line) for line in (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines()]
        self.assertEqual([(r["openalex"], r["scholar_cluster"], r["via"]) for r in rows],
                         [("W77", "99999999999999999", ["fwd-scholar:W0001", "fwd:W0001"])])

    def test_equal_short_titles_and_conflicting_dois_stay_distinct_works(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, seed={**SEED, "openalex": "WSEED"}, scholar_cited_by=True)
        same = "A sufficiently long title shared by two different works"
        found = [{"id": "https://openalex.org/W1", "title": "Editorial", "doi": "https://doi.org/10.1234/a"},
                 {"id": "https://openalex.org/W2", "title": same, "doi": "https://doi.org/10.1234/a"}]
        scholar_answer = {"organic_results": [
            {"title": "Editorial", "result_id": "S1", "link": "https://x.example/1"},
            {"title": "Editorial", "result_id": "S2", "link": "https://x.example/2"},
            {"title": same, "result_id": "S3", "link": "https://doi.org/10.1234/b"}]}

        def serve(request):
            if "serpapi" in request.url:
                return Response(scholar_answer)
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": []})
            if request.params.get("filter", "").startswith("cites:"):
                return Response({"results": found, "meta": {}})
            return Response({"results": found})

        printed, code = run_doxo(seeds(review), review.root, serve)

        self.assertEqual(code, 0, printed)
        rows = [json.loads(line) for line in (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines()]
        self.assertEqual(sorted(((r.get("openalex") or ""), (r.get("scholar") or "")) for r in rows),
                         [("", "S1"), ("", "S2"), ("", "S3"), ("W1", ""), ("W2", "")])

    def test_two_results_of_one_title_keep_their_own_ids_whatever_order_a_rerun_gives_them(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, scholar_cited_by=True)
        title = "A sufficiently long title shared by two different results"
        one = {"title": title, "result_id": "S1", "link": "https://x.example/1"}
        two = {"title": title, "result_id": "S2", "link": "https://x.example/2"}

        def serve(results):
            return lambda request: Response({"organic_results": results}) if "serpapi" in request.url else Response({}, 404)

        run_doxo(seeds(review), review.root, serve([one, two]))
        first = {r["scholar"]: r["id"] for r in map(json.loads, (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines())}
        run_doxo(seeds(review), review.root, serve([two, one]))
        again = {r["scholar"]: r["id"] for r in map(json.loads, (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines())}

        self.assertEqual(sorted(first), ["S1", "S2"])
        self.assertEqual(again, first)

    def test_two_scholar_results_of_a_title_openalex_also_gave_stay_distinct(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, seed={**SEED, "openalex": "WSEED"}, scholar_cited_by=True)
        title = "A sufficiently long title shared by three different results"
        found = [{"id": "https://openalex.org/W5", "title": title}]
        answer = {"organic_results": [{"title": title, "result_id": "S1", "link": "https://x.example/1"},
                                      {"title": title, "result_id": "S2", "link": "https://x.example/2"}]}

        def serve(request):
            if "serpapi" in request.url:
                return Response(answer)
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": []})
            if request.params.get("filter", "").startswith("cites:"):
                return Response({"results": found, "meta": {}})
            return Response({"results": found})

        run_doxo(seeds(review), review.root, serve)

        rows = [json.loads(line) for line in (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines()]
        self.assertEqual(sorted(r.get("scholar", "") for r in rows), ["", "S1", "S2"])

    def test_a_title_two_openalex_candidates_share_takes_no_scholar_id(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        title = "A sufficiently long title shared by two OpenAlex works"
        for found in ([{"id": "https://openalex.org/W5", "title": title, "doi": "https://doi.org/10.1234/a"},
                       {"id": "https://openalex.org/W6", "title": title, "doi": "https://doi.org/10.1234/b"}],
                      [{"id": "https://openalex.org/W6", "title": title, "doi": "https://doi.org/10.1234/b"},
                       {"id": "https://openalex.org/W5", "title": title, "doi": "https://doi.org/10.1234/a"}]):
            review = snowball_review(self, definition, seed={**SEED, "openalex": "WSEED"}, scholar_cited_by=True)
            answer = {"organic_results": [{"title": title, "result_id": "S1", "link": "https://x.example/1"}]}

            def serve(request):
                if "serpapi" in request.url:
                    return Response(answer)
                if request.url.endswith("/works/WSEED"):
                    return Response({"referenced_works": []})
                if request.params.get("filter", "").startswith("cites:"):
                    return Response({"results": found, "meta": {}})
                return Response({"results": found})

            run_doxo(seeds(review), review.root, serve)

            rows = [json.loads(line) for line in (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines()]
            self.assertEqual(sorted((r.get("openalex", ""), r.get("scholar", "")) for r in rows),
                             [("", "S1"), ("W5", ""), ("W6", "")])

    def test_a_rerun_with_other_results_does_not_merge_rows_that_hold_different_scholar_ids(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, seed={**SEED, "openalex": "WSEED"}, scholar_cited_by=True)
        title = "A sufficiently long title shared by a stored row and a new result"
        found = [{"id": "https://openalex.org/W5", "title": title}]

        def serve(results):
            def answer(request):
                if "serpapi" in request.url:
                    return Response({"organic_results": results})
                if request.url.endswith("/works/WSEED"):
                    return Response({"referenced_works": []})
                if request.params.get("filter", "").startswith("cites:"):
                    return Response({"results": found, "meta": {}})
                return Response({"results": found})
            return answer

        run_doxo(seeds(review), review.root, serve([{"title": title, "result_id": "S0", "link": "https://x.example/0"}]))
        run_doxo(seeds(review), review.root, serve([{"title": title, "result_id": "S1", "link": "https://x.example/1"}]))

        rows = [json.loads(line) for line in (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines()]
        self.assertEqual(sorted((r.get("openalex", ""), r.get("scholar", "")) for r in rows),
                         [("", "S1"), ("W5", "S0")])
        self.assertFalse(any("merged_into" in r for r in rows))

    def test_turning_scholar_on_for_a_round_openalex_ran_alone_adds_no_second_row(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, seed={**SEED, "openalex": "WSEED"})
        title = "A sufficiently long title an OpenAlex-only round already holds"
        found = [{"id": "https://openalex.org/W5", "title": title}]

        def serve(request):
            if "serpapi" in request.url:
                return Response({"organic_results": [{"title": title, "result_id": "S0", "link": "https://x.example/0"}]})
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": []})
            if request.params.get("filter", "").startswith("cites:"):
                return Response({"results": found, "meta": {}})
            return Response({"results": found})

        run_doxo(seeds(review), review.root, serve)
        review.config.write_text(review.config.read_text() + "scholar_cited_by = true\n")
        run_doxo(seeds(review), review.root, serve)

        rows = [json.loads(line) for line in (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines()]
        self.assertEqual([(r["id"], r["openalex"], r.get("scholar")) for r in rows], [("S1-0001", "W5", "S0")])

    def test_scholar_s_doi_fills_an_openalex_candidate_that_has_none(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, seed={**SEED, "openalex": "WSEED"}, scholar_cited_by=True)
        title = "A sufficiently long title OpenAlex gives without a DOI"
        found = [{"id": "https://openalex.org/W5", "title": title}]
        answer = {"organic_results": [{"title": title, "result_id": "S0", "link": "https://doi.org/10.1234/Found"}]}

        def serve(request):
            if "serpapi" in request.url:
                return Response(answer)
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": []})
            if request.params.get("filter", "").startswith("cites:"):
                return Response({"results": found, "meta": {}})
            return Response({"results": found})

        run_doxo(seeds(review), review.root, serve)

        rows = [json.loads(line) for line in (review.search(NAME) / "snowball-1.jsonl").read_text().splitlines()]
        self.assertEqual([(r["openalex"], r["doi"]) for r in rows], [("W5", "10.1234/found")])

    def test_the_cluster_of_the_works_row_is_enough(self):
        review = snowball_review(self, seed={**SEED, "scholar_cluster": "99999999999999999"}, scholar_cited_by=True)
        sent = []
        printed, code = run_doxo(seeds(review), review.root, openalex_unknown_then_scholar(sent))
        self.assertEqual((code, len(sent)), (0, 1), printed)

    def test_a_seed_with_no_cluster_is_not_asked_and_the_run_says_so(self):
        review = snowball_review(self, scholar_cited_by=True)
        sent = []
        printed, code = run_doxo(seeds(review), review.root, openalex_unknown_then_scholar(sent))
        self.assertEqual((code, sent), (0, []), printed)
        self.assertIn("no cluster ID for ['W0001']", printed)

    def test_it_is_off_unless_the_review_turns_it_on(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, sources=["scholar"])
        sent = []
        printed, code = run_doxo(seeds(review), review.root, openalex_unknown_then_scholar(sent))
        self.assertEqual((code, sent), (0, []), printed)
        self.assertNotIn("scholar", printed)

    def test_it_stops_before_any_request_without_the_key(self):
        review = snowball_review(self, scholar_cited_by=True)
        asked = []
        with unset("serpapi_key"):
            printed, code = run_doxo(seeds(review), review.root, lambda r: asked.append(r.url) or Response({}, 404))
        self.assertEqual((code, asked), (1, []))
        self.assertIn("serpapi_key", printed)

    def test_a_scholar_answer_that_fails_stops_the_round_unwritten(self):
        definition = DEFINITION + '\n[scholar_seeds]\nW0001 = "99999999999999999"\n'
        review = snowball_review(self, definition, scholar_cited_by=True)
        error = json.loads((FIXTURES / "serpapi_scholar_error.json").read_text())

        def serve(request):
            return Response(error) if "serpapi" in request.url else Response({}, 404)

        printed, code = run_doxo(seeds(review), review.root, serve)
        self.assertEqual(code, 1)
        self.assertIn("not written", printed)
        self.assertFalse((review.search(NAME) / "snowball-1.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
