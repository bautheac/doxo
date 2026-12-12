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
# .jsonl files with a glob, and needs their rows to tell a record it already holds from one it has not.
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
        self.assertIn("usage: doxo expand [-h] <search>", printed)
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
    """The stage globs `*.jsonl` in the Search's folder, which `doxo.toml` names, so that name is a path.

    This is the glob `doxo expand` learns the Search's own works from. A metacharacter in the folder's name,
    or in any folder above it, made it read none of them -- so a record the Search already held came back as
    a new row -- or read the folder beside it, so a work of another Review suppressed a record this one had
    never seen.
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


if __name__ == "__main__":
    unittest.main()
