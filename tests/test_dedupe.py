"""`doxo dedupe <search>`: what the stage offers a researcher, and how it takes its Search.

The records-to-works behaviour itself is proven by the cross-stage tests (test_rerun,
test_several_searches, test_work_identity, test_failed_requests, test_safe_writing), each of which
runs the command on a throwaway **Review** with the network faked. What is here is the surface the
stage ticket adds: its arguments, its help, its place in `doxo --help`, the fact that it chooses
its Search with `doxo.review`'s rule before it reads a file or asks a source, and the answer the
module gives a stage that asks what its **Records** have already seen. The last is `seen_in_records`,
reached through `importlib` and tested as a unit because no `doxo` command answers with it alone:
`doxo expand` calls it partway through a run (that caller landed by bautheac/doxo#116), so what a
command makes of the answer is tests/test_expand.py's, and what the answer is belongs here.
"""
import ast, importlib, shutil, tempfile, unittest
from unittest import mock

from fake_network import ROOT, Response, offline, run_doxo, throwaway_review, write

dedupe = importlib.import_module("doxo.dedupe")

NAME = "search-a"
RECORD = {"source": "openalex", "query": "Q1", "title": "Analyst reports written by large language models",
          "doi": "10.1/aaa", "arxiv": None}
NEIGHBOUR = {"source": "openalex", "query": "Q2", "title": "Entirely unrelated earnings call benchmark",
             "doi": "10.1/bbb", "arxiv": None}


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class Command(unittest.TestCase):
    """What `doxo dedupe` offers, and what it refuses."""

    def test_help_lists_the_search_and_says_the_stage_writes_works(self):
        printed, code = run_doxo(["dedupe", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo dedupe [-h] [--retry-not-held] <search>", printed)
        self.assertIn("writes works.jsonl", printed)
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        self.assertIn("stops the run before works.jsonl is written", " ".join(printed.split()))
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_the_command_lists_the_stage_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("merge one Search's records into works", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("dedupe", listed)
        self.assertLess(listed.index("dedupe"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_search_name_the_review_lacks_stops_before_reading_or_asking(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "A paper",
                                          "doi": "10.1/a"}])
        before = tree(review.root)

        printed, code = run_doxo(["dedupe", "search-2026-12-1"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn("search-2026-12-10", printed)  # lists the Search the typo meant
        self.assertEqual(tree(review.root), before, "a refused Search name writes nothing")


class SearchFolderPathIsReadAsAPath(unittest.TestCase):
    """The stage globs `records*.jsonl` inside the Search's folder, which `doxo.toml` names.

    Since #14 that folder reaches the stage as an absolute path, so any glob metacharacter in it -- or in any
    folder above it, which is how a researcher clones a Review into `review [2026]` -- used to be read as
    pattern syntax. `[2026]` is a character class then, and it matches nothing: the run found no Records,
    wrote an empty works.jsonl over the Review's own, printed `records 0` and exited 0. A `*` fails the other
    way: it matches the folder beside it, so a Records file belonging to another Review is merged in.
    """

    def test_a_review_cloned_under_a_folder_with_brackets_still_finds_its_records(self):
        parent = tempfile.mkdtemp(prefix="review [2026] ")
        self.addCleanup(shutil.rmtree, parent, True)
        with mock.patch.object(tempfile, "tempdir", parent):
            review = throwaway_review(self, NAME)
        self.assertTrue(str(review.root).startswith(parent + "/"), "the Review is not under that folder")
        write(review.search(NAME) / "records.jsonl", [RECORD])

        printed, code = run_doxo(["dedupe", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("records 1 -> works 1", printed)
        self.assertTrue((review.search(NAME) / "works.jsonl").read_text().strip(),
                        "works.jsonl was written empty")

    def test_a_searches_folder_with_brackets_still_finds_its_records(self):
        review = throwaway_review(self, NAME, searches="papers[2026]")
        write(review.search(NAME) / "records.jsonl", [RECORD])

        printed, code = run_doxo(["dedupe", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("records 1 -> works 1", printed)
        self.assertTrue((review.search(NAME) / "works.jsonl").read_text().strip(),
                        "works.jsonl was written empty")

    def test_a_searches_folder_with_a_star_does_not_read_the_folder_beside_it(self):
        review = throwaway_review(self, NAME, searches="papers*")
        search = review.search(NAME)
        write(search / "records.jsonl", [RECORD])
        beside = review.searches.parent / "papers2" / NAME
        beside.mkdir(parents=True)
        write(beside / "records.jsonl", [NEIGHBOUR])

        printed, code = run_doxo(["dedupe", NAME], review.root, serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("records 1 -> works 1", printed)
        self.assertNotIn(NEIGHBOUR["title"], (search / "works.jsonl").read_text())


class WrittenBytes(unittest.TestCase):
    """What the stage leaves behind, byte for byte, for one Search and these records.

    Every line printed and every byte written that `git show 0d0ef17:scripts/lit_dedupe.py` left for this
    Search and these answers, which is how it was checked: that script, run with the package as it stood at
    that revision, wrote this `works.jsonl` and printed this transcript, byte for byte, and so does
    `doxo dedupe`. The script is gone; what it wrote is the contract.

    The row shapes the stage owns, in one run: a work two sources found, merged on a DOI that one of them
    gave as a URL in capitals, and so keeping the longer abstract and the first source's fields; an arXiv
    work whose title, abstract, year and authors all come from the arXiv API, whose abstract says it was
    withdrawn and so is flagged `withdrawn?`; an arXiv work known only by a DOI that repeats its arXiv ID; a
    work found by a source's own `retracted` flag; and two works of one short title that stay two. The
    records are read from two files, `records.jsonl` and `records2.jsonl`.
    """

    FEED = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2501.00001v2</id>'
            "<title>  Beta   agents\n for filings </title>"
            "<summary>This paper was withdrawn   by the\n authors.</summary>"
            "<published>2025-01-02T03:04:05Z</published>"
            "<author><name>Grace Hopper</name></author><author><name>Ada Lovelace</name></author></entry></feed>")

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        write(self.dir / "records.jsonl", [
            {"source": "openalex", "query": "Q1", "rank": 1, "title": "Alpha models for beta", "year": 2024,
             "doi": "10.1/alpha", "arxiv": None, "openalex": "W101", "venue": "Journal of Alphabets",
             "type": "article", "authors": ["Ada Lovelace", "Grace Hopper"], "abstract": "Alpha models of beta",
             "cited_by": 4, "retracted": False},
            {"source": "semanticscholar", "query": "Q2", "rank": 3, "title": "Alpha Models for Beta",
             "year": 2024, "doi": "https://doi.org/10.1/ALPHA", "arxiv": None, "s2": "p1", "venue": None,
             "type": "JournalArticle", "authors": [], "abstract": "Alpha models of beta, in a longer abstract",
             "cited_by": 9},
            {"source": "web", "query": "Q3", "arxiv": "2501.00001", "title": None},
            {"source": "openalex", "query": "Q1", "rank": 2, "title": "Gamma without identifiers", "year": 2022,
             "doi": None, "arxiv": None, "retracted": True, "abstract": "", "authors": ["Ada Lovelace"]},
            {"source": "core", "query": "Q2", "rank": 1, "title": "Gamma Without Identifiers", "year": 2022,
             "doi": None, "arxiv": None, "core": 55, "venue": "Core Press", "abstract": "kept   as  written",
             "authors": ["Ada Lovelace", ""], "cited_by": 1},
        ])
        write(self.dir / "records2.jsonl", [
            {"source": "arxiv", "query": "Q2", "rank": 1, "title": "Delta from arXiv", "year": 2025,
             "doi": "10.48550/arXiv.2502.00002", "arxiv": None, "venue": "arXiv", "type": "preprint",
             "authors": ["Grace Hopper"], "abstract": "a long abstract", "cited_by": None},
        ])

    def serve(self, request):
        """arXiv is asked once, for the one work that lacks its metadata."""
        if request.url == "https://export.arxiv.org/api/query":
            self.assertEqual(request.params, {"id_list": "2501.00001", "max_results": "50"})
            return Response(self.FEED)
        raise AssertionError(f"unexpected request to {request.url}")

    def test_the_rows_and_the_transcript_are_the_old_script_s(self):
        printed, code = run_doxo(["dedupe", NAME], self.review.root, self.serve)

        self.assertEqual((code, printed), (0, "records 6 -> works 5, new 5; flagged retracted/withdrawn 2\n"))
        self.assertEqual((self.dir / "works.jsonl").read_text(), """\
{"title": "Alpha models for beta", "year": 2024, "doi": "10.1/alpha", "arxiv": null, "openalex": \
"W101", "s2": "p1", "venue": "Journal of Alphabets", "type": "article", "authors": ["Ada Lovelace", \
"Grace Hopper"], "abstract": "Alpha models of beta, in a longer abstract", "cited_by": 4, "retracted": \
null, "found_by": ["openalex:Q1", "semanticscholar:Q2"], "n_records": 2, "id": "W0001"}
{"title": "Beta agents for filings", "year": 2025, "doi": null, "arxiv": "2501.00001", "openalex": \
null, "s2": null, "venue": null, "type": null, "authors": ["Grace Hopper", "Ada Lovelace"], "abstract": \
"This paper was withdrawn by the authors.", "cited_by": null, "retracted": "withdrawn?", "found_by": \
["web:Q3"], "n_records": 1, "id": "W0002"}
{"title": "Delta from arXiv", "year": 2025, "doi": null, "arxiv": "2502.00002", "openalex": null, "s2": \
null, "venue": "arXiv", "type": "preprint", "authors": ["Grace Hopper"], "abstract": "a long abstract", \
"cited_by": null, "retracted": null, "found_by": ["arxiv:Q2"], "n_records": 1, "id": "W0003"}
{"title": "Gamma Without Identifiers", "year": 2022, "doi": null, "arxiv": null, "openalex": null, \
"s2": null, "venue": "Core Press", "type": null, "authors": ["Ada Lovelace", ""], "abstract": "kept   \
as  written", "cited_by": 1, "retracted": null, "found_by": ["core:Q2"], "n_records": 1, "id": "W0004"}
{"title": "Gamma without identifiers", "year": 2022, "doi": null, "arxiv": null, "openalex": null, \
"s2": null, "venue": null, "type": null, "authors": ["Ada Lovelace"], "abstract": "", "cited_by": null, \
"retracted": true, "found_by": ["openalex:Q1"], "n_records": 1, "id": "W0005"}
""")


class RecordsAnswerWhatIsAlreadySeen(unittest.TestCase):
    """`dedupe.seen_in_records`: what the Records of a Search say a stage has already seen.

    `doxo expand` decides which candidates are new from the DOIs, arXiv IDs and titles of the works it
    read, and `doxo dedupe` folds a group of records into one work row, which cannot hold all of their
    identifiers (bautheac/doxo#138). So a DOI or a title can live in `records*.jsonl` alone and still
    keep a paper out of `expand.jsonl`, and the accessor is how the stage learns it without globbing
    this module's file (bautheac/doxo#140, the caller landed by bautheac/doxo#116). It is tested as a
    unit because no `doxo` command answers with it alone, which is why tests/test_work_ids.py reaches
    its module through `importlib` too.
    """

    def test_the_three_files_of_one_search_are_answered_as_normalised_keys(self):
        """Every `records*.jsonl` of the Search is asked, each value in the form `doxo work_identity` reads."""
        search = throwaway_review(self, NAME).search(NAME)
        write(search / "records.jsonl", [
            {"source": "openalex", "query": "Q1", "rank": 1, "doi": "https://doi.org/10.1/AAA",
             "title": "Analyst Reports Written by LARGE LANGUAGE models", "arxiv": None},
            {"source": "web", "query": "Q3", "rank": 9},  # a Record that carries no identifier at all
        ])
        write(search / "records2.jsonl", [
            {"source": "arxiv", "query": "Q2", "rank": 1, "doi": "10.48550/arXiv.2502.00002",
             "title": None, "arxiv": "2502.00002v3"},
        ])
        write(search / "records-backfill.jsonl", [
            {"source": "core", "query": "Q4", "rank": 1, "doi": None,
             "title": "Earnings-call transcripts, read by a model", "arxiv": None},
        ])

        seen = dedupe.seen_in_records(search)

        self.assertEqual(seen.doi, {"10.1/aaa", "10.48550/arxiv.2502.00002"})
        self.assertEqual(seen.arxiv, {"2502.00002"})
        self.assertEqual(seen.title, {"analyst reports written by large language models",
                                      "earnings call transcripts read by a model"})

    def test_a_search_with_no_records_answers_nothing(self):
        """A Search that never ran `doxo search`, or whose Records are in another file, asks for no suppression."""
        search = throwaway_review(self, NAME).search(NAME)
        write(search / "works.jsonl", [{"id": "W0001", "title": "Analyst reports written by large language models"}])

        seen = dedupe.seen_in_records(search)

        self.assertEqual((seen.doi, seen.arxiv, seen.title), (set(), set(), set()))

    def test_a_record_that_carries_an_id_lends_that_id_to_nothing(self):
        """Keys and not rows: a **Record** must never answer for the **Work** whose ID it was written with.

        `doxo expand` builds its map of work IDs from the rows it reads, the last row of an ID speaking for the
        work (bautheac/doxo#138). Handing that list records -- rows that carry an ID, when a researcher or a
        stage puts one on them -- would let a record retitle a work and decide what the stage asks a source with.
        This row is the one measured there, and no field of the answer holds it.
        """
        search = throwaway_review(self, NAME).search(NAME)
        write(search / "records.jsonl", [
            {"id": "W0047", "source": "openalex", "query": "Q1", "rank": 1, "doi": "10.2139/repeat",
             "title": "Earnings call transcripts read by a second language model", "arxiv": None},
        ])

        seen = dedupe.seen_in_records(search)

        self.assertEqual(seen.doi, {"10.2139/repeat"})
        self.assertEqual(seen.title, {"earnings call transcripts read by a second language model"})
        self.assertEqual(seen.arxiv, set())

    def test_an_arxiv_lending_doi_is_answered_as_the_doi_and_not_also_as_an_id(self):
        """What the accessor gives is what each field of a **Record** holds, read through `doxo work_identity`.

        The stage that folds a group of **Records** into one work row does take an arXiv DOI for the arXiv ID it
        repeats, and says so in the row it writes (`keys`, above). This accessor does not fold: a stage that asks
        what has been seen gets the value its own reading of a row would give it, so feeding it changes nothing
        about which candidates a Search already knows (bautheac/doxo#140).
        """
        search = throwaway_review(self, NAME).search(NAME)
        write(search / "records.jsonl", [
            {"source": "arxiv", "query": "Q1", "rank": 1, "doi": "10.48550/arXiv.2503.11111",
             "title": "Forecasting disclosures with a retrieval benchmark", "arxiv": None},
        ])

        seen = dedupe.seen_in_records(search)

        self.assertEqual(seen.doi, {"10.48550/arxiv.2503.11111"})
        self.assertEqual(seen.arxiv, set())


class RecordsFileHasOneReader(unittest.TestCase):
    """`records*.jsonl` belongs to `doxo dedupe`, the stage that merges it into works (bautheac/doxo#113).

    A second module globbing the same file is a second rule for what the **Records** are and how they are read,
    which is what the spec this accessor came out of exists to remove.
    """

    def test_no_module_of_the_package_globs_the_records_files_besides_dedupe(self):
        def globbers(path):
            """Where this file asks glob for a pattern naming the Records files."""
            for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
                if not isinstance(node, ast.Call) or getattr(node.func, "attr", "") not in ("glob", "iglob"):
                    continue
                named = [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
                if any("records" in value for value in named):
                    yield node.lineno

        globs = {path.name: sum(1 for _ in globbers(path)) for path in sorted((ROOT / "src" / "doxo").glob("*.py"))}
        self.assertEqual({name: n for name, n in globs.items() if n}, {"dedupe.py": 1},
                         "one glob of the Records files in the package, and it is dedupe's")


if __name__ == "__main__":
    unittest.main()
