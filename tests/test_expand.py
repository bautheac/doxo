"""`doxo expand <search>`: what the stage offers a researcher, and how it takes its Search.

The expansion itself is proven by the cross-stage tests (test_rerun, test_several_searches,
test_work_identity, test_failed_requests, test_merged_works, test_search_definition), each of which
runs the command on a throwaway **Review** with the network faked. What is here is the surface the
stage ticket adds: its arguments, its help, its place in `doxo --help`, and the fact that it chooses
its Search with `doxo.review`'s rule before it reads a file or asks a source.
"""
import json, unittest

from fake_network import Response, offline, run_doxo, throwaway_review, work, write

NAME = "search-a"

# The seeds a Search's own search.toml names, as works.jsonl holds them. `doxo expand` reads the Search's
# works through `doxo search_files`, and needs their rows to tell a record it already holds from one it
# has not.
SEEDS = [{"id": "W0035", "title": "Analyst reports written by large language models", "doi": "10.1/aaa",
          "arxiv": None},
         {"id": "W0047", "title": "Earnings call transcripts read by language models", "doi": None,
          "arxiv": None},
         {"id": "W1141", "title": "Forecasting disclosures with a financial language model", "doi": None,
          "arxiv": None}]
NEIGHBOUR = "A neighbour Review's earnings call disclosure study"


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def sources(*titles):
    """A serve that answers Crossref with these titles and every other source with nothing.

    Crossref is asked once per query family and prefix, and only its answer decides what the stage adds.
    Semantic Scholar is answered empty, so a run is about the files the stage reads rather than what it is
    told about the papers in them.
    """
    def serve(request):
        url = request.url
        if url.endswith("api.crossref.org/works"):
            return Response({"message": {"items": [{"title": [t], "DOI": f"10.2139/{n}"}
                                                   for n, t in enumerate(titles, 1)]}})
        if url.endswith("/paper/batch"):
            return Response([])
        if url.endswith("/papers/"):
            return Response({"recommendedPapers": []})
        if url.endswith("/search/match"):
            return Response({}, 404)
        raise AssertionError(f"unexpected request to {url}")
    return serve


class Command(unittest.TestCase):
    """What `doxo expand` offers, and what it refuses."""

    def test_help_lists_the_search_and_says_the_stage_writes_expansion(self):
        printed, code = run_doxo(["expand", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo expand [-h] [--retry-not-held] <search>", printed)
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        self.assertIn("and writes <search>/expand.jsonl", " ".join(printed.split()))
        self.assertIn("stops the run before expand.jsonl is written", " ".join(printed.split()))
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_help_says_the_shortlist_it_reads_comes_from_another_stage(self):
        printed, code = run_doxo(["expand", "--help"], serve=offline)

        self.assertEqual(code, 0)
        # README.md's ordering warning: this stage reads a file another stage creates.
        self.assertIn("included.jsonl, which only doxo add creates", " ".join(printed.split()))

    def test_the_command_lists_the_stage_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("sources the earlier stages left out", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("expand", listed)
        self.assertLess(listed.index("expand"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_search_name_the_review_lacks_stops_before_reading_or_asking(self):
        review = throwaway_review(self, "search-2026-12-10")
        before = tree(review.root)

        printed, code = run_doxo(["expand", "search-2026-12-1"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn("search-2026-12-10", printed)  # lists the Search the typo meant
        self.assertEqual(tree(review.root), before, "a refused Search name writes nothing")


class SearchFolderPathIsReadAsAPath(unittest.TestCase):
    """The stage lists the files of the Search's folder, which `doxo.toml` names, so that name is a path.

    `doxo search_files` does that listing for the stage and escapes the folder's name before it globs. A
    metacharacter in the folder's name, or in any folder above it, made the stage read none of its works --
    so a record the Search already held came back as a new row -- or read the folder beside it, so a work of
    another Review suppressed a record this one had never seen.
    """

    def test_a_searches_folder_with_brackets_still_knows_the_works_it_wrote(self):
        review = throwaway_review(self, NAME, searches="papers[2026]")
        search = review.search(NAME)
        write(search / "works.jsonl", SEEDS)
        write(search / "included.jsonl", [work(w["id"], title=w["title"]) for w in SEEDS])

        printed, code = run_doxo(["expand", NAME], review.root, serve=sources(SEEDS[0]["title"]))

        self.assertEqual(code, 0, printed)
        self.assertIn("added 0", printed)
        self.assertEqual((search / "expand.jsonl").read_text(), "",
                         "a record the Search already holds came back as a new row")

    def test_a_searches_folder_with_a_star_does_not_know_the_folder_beside_it(self):
        review = throwaway_review(self, NAME, searches="papers*")
        search = review.search(NAME)
        write(search / "works.jsonl", SEEDS)
        write(search / "included.jsonl", [work(w["id"], title=w["title"]) for w in SEEDS])
        beside = review.searches.parent / "papers2" / NAME
        beside.mkdir(parents=True)
        write(beside / "works.jsonl", [{"id": "W0900", "title": NEIGHBOUR, "doi": None, "arxiv": None}])

        printed, code = run_doxo(["expand", NAME], review.root, serve=sources(NEIGHBOUR))

        self.assertEqual(code, 0, printed)
        self.assertIn("added 1", printed)
        rows = [json.loads(l) for l in (search / "expand.jsonl").read_text().splitlines()]
        self.assertEqual([r["title"] for r in rows], [NEIGHBOUR])


def paper(pid, title, year=None, abstract=None, authors=(), venue=None, **ids):
    """A paper as Semantic Scholar answers with it."""
    return {"paperId": pid, "title": title, "year": year, "abstract": abstract,
            "authors": [{"name": n} for n in authors], "venue": venue, "externalIds": ids}


class WrittenBytes(unittest.TestCase):
    """What the stage leaves behind, byte for byte, for one Search and these answers.

    Every line printed and every byte written that `git show a8c6d74:scripts/lit_expand.py` left for this
    Search and these answers, which is how it was checked: that script, run with the package as it stood at
    that revision, wrote this `expand.jsonl` and printed this transcript, byte for byte, and so does
    `doxo expand`. The script is gone; what it wrote is the contract.

    The row shapes the stage owns, in one run: an SSRN row that eight query families found, with its
    markup kept in the title and stripped from the abstract, its DOI lowercased and a part of the authors
    given only by family name; an NBER row with no year, authors or abstract; a recommendation found for the
    whole shortlist and again for one work, whose later, longer abstract and DOI replace the first; a
    recommendation with nothing but a title; the references of a seed, over two pages; and a citation. Of
    the seeds, one has nothing to cite, one has both, and one that Semantic Scholar does not know.
    """

    SEEDS = ("Analyst reports written by large language models",
             "Earnings call transcripts read by language models",
             "Forecasting disclosures with a financial language model")

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        write(self.dir / "works.jsonl", [{"id": wid, "title": title, "doi": None, "arxiv": None}
                                         for wid, title in zip(("W0035", "W0047", "W1141"), self.SEEDS)])
        write(self.dir / "included.jsonl", [
            work("W0035", title=self.SEEDS[0], doi="10.1/aaa"),
            work("W0047", title=self.SEEDS[1], doi=None, arxiv="2401.00047"),
            work("W1141", title=self.SEEDS[2], doi=None)])

    def serve(self, request):
        """Crossref, then Semantic Scholar: the answers that make every row shape above."""
        url, params = request.url, request.params
        if url.endswith("api.crossref.org/works"):
            self.assertEqual((params["mailto"], params["rows"]), ("SECRET-crossref_mailto", "50"))
            if params["filter"] == "prefix:10.2139":
                return Response({"message": {"items": [
                    {"title": ["Ledger  agents <i>for</i> auditors"], "DOI": "10.2139/SSRN.111",
                     "issued": {"date-parts": [[2024, 3]]},
                     "author": [{"given": "Ada", "family": "Lovelace"}, {"family": "Hopper"}],
                     "abstract": "<jats:p>Agents &amp; audits.</jats:p>"}]}})
            if params["query.bibliographic"].startswith("large language model analyst"):
                return Response({"message": {"items": [
                    {"title": ["Working paper on analysts"], "DOI": "10.3386/w999"},
                    {"title": [], "DOI": "10.3386/w998", "issued": {"date-parts": [[None]]}}]}})
            return Response({"message": {"items": []}})
        if url.endswith("/paper/batch"):
            self.assertEqual(json.loads(request.body), {"ids": ["DOI:10.1/aaa", "ARXIV:2401.00047"]})
            return Response([{"paperId": "p35"}, {"paperId": "p47"}])
        if url.endswith("/recommendations/v1/papers/"):
            self.assertEqual(json.loads(request.body), {"positivePaperIds": ["p35", "p47"]})
            return Response({"recommendedPapers": [
                paper("r1", "Recommended filings reader", 2025, "short", ["Grace Hopper"], "WEF",
                      DOI="10.1/REC1", ArXiv="2503.00001"),
                paper("r2", self.SEEDS[0], DOI="10.1/aaa")]})
        if "/forpaper/" in url:
            if url.endswith("p35"):
                return Response({"recommendedPapers": [
                    paper("r1", "Recommended filings reader", 2025, "a longer abstract than before",
                          DOI="10.1/rec1"),
                    paper("r3", "Third recommendation")]})
            return Response({}, 404)
        if url.endswith("/search/match"):
            return Response({}, 404)
        if url.endswith("/p47/references"):
            if params["offset"] == "0":
                return Response({"data": [{"citedPaper": paper("c1", "Cited by the seed", 2019, DOI="10.1/c1")},
                                          {"citedPaper": paper("c0", None)}], "next": 2})
            return Response({"data": [{"citedPaper": paper("c2", "Cited second page")}]})
        if url.endswith("/p47/citations"):
            return Response({"data": [{"citingPaper": paper("d1", "Citing the seed", 2026, None,
                                                            ["Ada Lovelace"], ArXiv="2601.00001")}]})
        if url.endswith(("/p35/references", "/p35/citations")):
            return Response({"data": []})
        raise AssertionError(f"unexpected request to {url}")

    def test_the_rows_and_the_transcript_are_the_old_script_s(self):
        printed, code = run_doxo(["expand", NAME], self.review.root, self.serve)

        self.assertEqual((code, printed), (0, "included 3, known to Semantic Scholar 2\n"
                                           "W0035 references: 0\n"
                                           "W0035 citations: 0\n"
                                           "W0047 references: 2\n"
                                           "W0047 citations: 1\n"
                                           "W1141: not in Semantic Scholar\n"
                                           "records by route {'ssrn': 8, 'nber': 2, 's2rec': 4, 'references': 2, 'citations': 1} | added 7 | rows 7\n"))
        self.assertEqual((self.dir / "expand.jsonl").read_text(), """\
{"id": "E-0001", "title": "Ledger  agents <i>for</i> auditors", "doi": "10.2139/ssrn.111", "year": \
2024, "authors": ["Ada Lovelace", "Hopper"], "abstract": "Agents &amp; audits.", "venue": "SSRN", \
"arxiv": null, "via": ["ssrn:Q1", "ssrn:Q2", "ssrn:Q3", "ssrn:Q4", "ssrn:Q5", "ssrn:Q6", "ssrn:Q7", \
"ssrn:Q8"]}
{"id": "E-0002", "title": "Working paper on analysts", "doi": "10.3386/w999", "year": null, "authors": \
[], "abstract": "", "venue": "NBER", "arxiv": null, "via": ["nber:Q1"]}
{"id": "E-0003", "title": "Recommended filings reader", "year": 2025, "abstract": "a longer abstract \
than before", "authors": ["Grace Hopper"], "venue": "WEF", "doi": "10.1/rec1", "arxiv": "2503.00001", \
"s2": "r1", "via": ["s2rec:all", "s2rec:W0035"]}
{"id": "E-0004", "title": "Third recommendation", "year": null, "abstract": "", "authors": [], "venue": \
null, "doi": null, "arxiv": null, "s2": "r3", "via": ["s2rec:W0035"]}
{"id": "E-0005", "title": "Cited by the seed", "year": 2019, "abstract": "", "authors": [], "venue": \
null, "doi": "10.1/c1", "arxiv": null, "s2": "c1", "via": ["references:W0047"]}
{"id": "E-0006", "title": "Cited second page", "year": null, "abstract": "", "authors": [], "venue": \
null, "doi": null, "arxiv": null, "s2": "c2", "via": ["references:W0047"]}
{"id": "E-0007", "title": "Citing the seed", "year": 2026, "abstract": "", "authors": ["Ada Lovelace"], \
"venue": null, "doi": null, "arxiv": "2601.00001", "s2": "d1", "via": ["citations:W0047"]}
""")


SEED_IN_HAND = "Analyst reports, as the row typed by hand titles them"
REFERENCE = "Disclosure timelines drawn from earnings calls by a retrieval agent"
RECORDED = "Earnings call transcripts read by a second language model"
RECORDED_DOI = "10.2139/repeat"
UNTITLED = "Forecasting disclosures with a retrieval benchmark nobody retyped"


class OneIdInTwoFiles(unittest.TestCase):
    """Which of the Search's rows speaks for an ID that two of its files hold.

    The stage reads the Search's works through `doxo search_files`'s one reader, in the order of the
    stages that write them, and takes the last row of an ID it reads. So the row typed in `hand.jsonl`
    speaks for a work `works.jsonl` holds too, and the stage asks Semantic Scholar to match the seed by
    that row's title (bautheac/doxo#116, the order settled in bautheac/doxo#138): what a researcher
    typed is what the stage asks with, as it already is for `doxo add` and `doxo snowball`.

    Which row speaks is not cosmetic: only a seed the match finds gives up the works behind it, and it is
    found by that one title. A hand-typed title no source holds is therefore worth less here than a
    machine's, and this fixture measures that cost rather than hiding it -- nothing is written.

    The stage once globbed every `*.jsonl` of the Search but its own output and the shortlist and read
    them in the order of their names, which put `works.jsonl` last, so the machine's row spoke. That
    assertion is what bautheac/doxo#138 was opened to settle, and it is reversed here.
    """

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        write(self.dir / "works.jsonl", SEEDS)
        write(self.dir / "included.jsonl", [])

    def test_the_hand_row_of_an_id_two_files_hold_is_the_one_the_stage_asks_with(self):
        write(self.dir / "hand.jsonl", [{"id": "W0035", "title": SEED_IN_HAND, "doi": None, "arxiv": None}])
        matched = []

        def serve(request):
            url, params = request.url, request.params
            if url.endswith("api.crossref.org/works"):
                return Response({"message": {"items": []}})
            if url.endswith("/papers/") or "/forpaper/" in url:
                return Response({"recommendedPapers": []})
            if url.endswith("/search/match"):
                matched.append(params["query"])
                # Semantic Scholar knows the seed under the title of one row only.
                return (Response({"data": [{"paperId": "p35"}]}) if params["query"] == SEEDS[0]["title"]
                        else Response({}, 404))
            if url.endswith("/p35/references"):
                return Response({"data": [{"citedPaper": paper("c1", REFERENCE)}]})
            return Response({"data": []})

        printed, code = run_doxo(["expand", NAME], self.review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(matched[0], SEED_IN_HAND, "the hand row, not the works row, was asked with")
        self.assertNotIn(SEEDS[0]["title"], matched, "the works row of that ID never reaches a query")
        self.assertEqual([json.loads(l)["title"] for l in (self.dir / "expand.jsonl").read_text().splitlines()],
                         [], "the seed the hand row retitles gives up no work, so no reference row for it")
        self.assertIn("W0035: not in Semantic Scholar", printed)
        self.assertIn("added 0", printed)


class ShortlistRowSpeaksForAnIncludedSeed(unittest.TestCase):
    """For a seed on the **Shortlist**, its `included.jsonl` row speaks, not the works files' row.

    `doxo add` writes a work's row into `included.jsonl` once and never changes it, and `doxo bibliography` and
    `doxo sync` export that row. So a title repaired in `hand.jsonl` after the work was shortlisted reaches
    neither the library nor the title this stage asks Semantic Scholar to match the seed with: the repair goes
    in `included.jsonl`, the one row every later stage reads (bautheac/doxo#143). The stage says so when the
    two titles differ, since nothing else would.

    The match is asked only for a seed OpenAlex lacks whose identifiers Semantic Scholar did not resolve, so
    the fixture's batch lookup answers nothing.
    """

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        write(self.dir / "works.jsonl", SEEDS)
        write(self.dir / "hand.jsonl", [{"id": "W0035", "title": SEED_IN_HAND, "doi": None, "arxiv": None}])
        self.matched = []

    def serve(self, request):
        url, params = request.url, request.params
        if url.endswith("api.crossref.org/works"):
            return Response({"message": {"items": []}})
        if url.endswith("/paper/batch"):
            return Response([None for _ in json.loads(request.body)["ids"]])
        if url.endswith("/papers/") or "/forpaper/" in url:
            return Response({"recommendedPapers": []})
        if url.endswith("/search/match"):
            self.matched.append(params["query"])
            return Response({}, 404)
        raise AssertionError(f"unexpected request to {url}")

    def test_a_hand_repair_after_shortlisting_does_not_reach_the_match_request(self):
        write(self.dir / "included.jsonl", [work("W0035", title=SEEDS[0]["title"])])

        printed, code = run_doxo(["expand", NAME], self.review.root, self.serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(self.matched[0], SEEDS[0]["title"], "the Shortlist row, not the hand row, was asked with")
        self.assertNotIn(SEED_IN_HAND, self.matched)
        self.assertIn("W0035: asked with the title included.jsonl holds, not the one the works files give it; "
                      "a repair goes in included.jsonl", printed)

    def test_a_repair_typed_into_the_shortlist_reaches_the_match_request(self):
        write(self.dir / "included.jsonl", [work("W0035", title=SEED_IN_HAND)])

        printed, code = run_doxo(["expand", NAME], self.review.root, self.serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(self.matched[0], SEED_IN_HAND)
        self.assertNotIn("a repair goes in included.jsonl", printed, "the titles agree, so nothing to say")


class RecordsFileTeachesTheStageWhatItKnows(unittest.TestCase):
    """A work held only in the Records is still a work the stage knows, and is not written again.

    `doxo dedupe` folds a group of records into one work row, and one row cannot hold the titles and the
    DOIs of all of them: a record whose identifier no works file repeats is ordinary. So the stage asks
    `doxo dedupe` what its **Records** carry and unions that with the keys of the works rows it read,
    both read through `dedupe.Seen.of` (bautheac/doxo#113, the accessor of bautheac/doxo#140, the order
    settled in bautheac/doxo#138). Values and not rows: a **Record** thereby suppresses a new row without
    ever entering the map of work IDs the seeds are looked up in.

    Guards, one per claim: this test for a single run, `test_a_rerun_adds_no_row_for_a_work_only_the_records_hold`
    for the rerun a researcher gets by running the stage again, and tests/test_dedupe.py for the
    `records*.jsonl` glob staying `doxo dedupe`'s alone. `lookups.jsonl` reaches no key set: its rows are
    `{asked, found}` lookup answers, which name no work, and the stage reads that file only as its cache.
    """

    def setUp(self):
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        write(self.dir / "works.jsonl", SEEDS)
        write(self.dir / "included.jsonl", [])
        write(self.dir / "records.jsonl", [
            {"source": "openalex", "query": "Q1", "title": RECORDED, "doi": RECORDED_DOI, "arxiv": None,
             "year": 2024, "authors": ["Ada Lovelace"], "abstract": ""},
            {"source": "core", "query": "Q2", "title": UNTITLED, "doi": "10.2139/other-record", "arxiv": None,
             "year": 2023, "authors": ["Grace Hopper"], "abstract": ""}])

    def test_a_record_no_works_file_holds_is_not_written_as_a_new_row(self):
        def serve(request):
            url, params = request.url, request.params
            if url.endswith("api.crossref.org/works"):
                return Response({"message": {"items": [
                    {"title": ["The same work, as Crossref spells its title"], "DOI": RECORDED_DOI.upper()},
                    {"title": [UNTITLED], "DOI": "10.2139/retyped"}] if params["filter"] == "prefix:10.2139"
                    else []}})
            if url.endswith("/paper/batch"):
                return Response([])
            if url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            if url.endswith("/search/match"):
                return Response({}, 404)  # no seed is needed here: the question is the Crossref answer
            raise AssertionError(f"unexpected request to {url}")

        printed, code = run_doxo(["expand", NAME], self.review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertIn("added 0", printed)
        self.assertEqual((self.dir / "expand.jsonl").read_text(), "",
                         "a record the Search holds only in records.jsonl came back as a new work")


if __name__ == "__main__":
    unittest.main()
