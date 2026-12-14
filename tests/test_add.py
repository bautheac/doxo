"""`doxo add <search>`: what the stage offers a researcher, and how it takes its Search.

The appending is proved by the cross-stage tests (test_shortlist, test_rerun, test_access,
test_several_searches, test_merged_works, test_safe_writing), each of which runs the command on a
throwaway **Review** with the network faked. What is here is the surface the stage ticket adds: its
arguments, its help, its place in `doxo --help`, the fact that it reads nothing at import and chooses
its Search with `doxo.review`'s rule before it opens a file or asks a source, the first
**Shortlist** of a new **Search** -- the file `doxo expand` reads -- byte for byte, and which of the four
works files gives a row its fields.
"""
import importlib, json, os, sys, unittest
from unittest import mock

from fake_network import ENV, Response, offline, run_doxo, throwaway_review, work, write

NAME = "search-2026-12-10"
PAPER = {"title": "A paper", "year": 2025, "doi": None, "arxiv": "2501.00001", "authors": ["Ada Lovelace"]}
REPAIRED = "A paper, retitled by hand"
SNOWBALL = {"id": "S1-0001", "title": "Another paper entirely", "year": 2024, "doi": None,
            "arxiv": "2501.00099", "authors": ["Ada Lovelace"]}

# What the add stage wrote for a new Search at the base commit, as
# `git show 403136d:scripts/lit_add.py` ran it: the two
# included works and the snowball candidate, the excluded one absent, in the order the screens named
# them, with the row's fields in shortlist.FROM_RECORD's order and an arXiv route asked for by nobody.
FIRST_SHORTLIST = (
    '{"id": "W0001", "status": "inc", "code": "I3", "title": "A paper", "year": 2025, "doi": null, '
    '"arxiv": "2501.00001", "openalex": null, "venue": null, "authors": ["Ada Lovelace"], '
    '"abstract": null, "retracted": null, "access_route": "arXiv", '
    '"oa_url": "https://arxiv.org/abs/2501.00001"}\n'
    '{"id": "W0003", "status": "inc", "code": "I1", "title": "A paper", "year": 2025, "doi": null, '
    '"arxiv": "2501.00001", "openalex": null, "venue": null, "authors": ["Ada Lovelace"], '
    '"abstract": null, "retracted": null, "access_route": "arXiv", '
    '"oa_url": "https://arxiv.org/abs/2501.00001"}\n'
    '{"id": "S1-0001", "status": "inc", "code": "I2", "title": "Another paper entirely", "year": 2024, '
    '"doi": null, "arxiv": "2501.00099", "openalex": null, "venue": null, "authors": ["Ada Lovelace"], '
    '"abstract": null, "retracted": null, "access_route": "arXiv", '
    '"oa_url": "https://arxiv.org/abs/2501.00099"}\n'
)


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def new_search(case):
    """A throwaway Review whose Search has works, one snowball round and their screens, and no Shortlist."""
    review = throwaway_review(case, NAME)
    search = review.search(NAME)
    write(search / "works.jsonl", [{"id": f"W000{n}", **PAPER} for n in (1, 2, 3)])
    write(search / "snowball-1.jsonl", [{"id": "S1-0001", "title": "Another paper entirely", "year": 2024,
                                         "doi": None, "arxiv": "2501.00099", "authors": ["Ada Lovelace"]}])
    (search / "screening_decisions.txt").write_text("# id decision code\n0001 inc I3\n0002 exc E2\n0003 inc I1\n")
    (search / "screening-snowball-1.txt").write_text("S1-0001 inc I2\n")
    return review


class Command(unittest.TestCase):
    """What `doxo add` offers, and what it refuses."""

    def test_help_lists_the_search_and_says_the_stage_writes_the_shortlist(self):
        printed, code = run_doxo(["add", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo add [-h] <search>", printed)
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        self.assertIn("write <search>/included.jsonl", " ".join(printed.split()))
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_help_says_the_rules_a_researcher_needs_from_the_usage_header(self):
        printed, code = run_doxo(["add", "--help"], serve=offline)

        self.assertEqual(code, 0)
        words = " ".join(printed.split())
        # docs/reference.md's ordering warning: expand reads the file only this stage creates.
        self.assertIn("A new Search has no such file, so this creates it", words)
        self.assertIn("doxo expand reads it", words)
        self.assertIn("an existing row is never changed", words)
        self.assertIn("every screen is read again on each run", words)
        self.assertIn("disagree on excluding a work", words)
        self.assertIn("stops the run and adds nothing", words)

    def test_the_command_lists_the_stage_after_expand_and_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("append the works one Search's screens judge eligible", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("add", listed)
        self.assertLess(listed.index("expand"), listed.index("add"))
        self.assertLess(listed.index("add"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_search_name_the_review_lacks_stops_before_reading_or_asking(self):
        review = new_search(self)
        before = tree(review.root)

        printed, code = run_doxo(["add", "search-2026-12-1"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn(NAME, printed)  # lists the Search the typo meant
        self.assertEqual(tree(review.root), before, "a refused Search name writes nothing")

    def test_a_path_is_refused_where_a_Search_name_is_asked_for(self):
        review = new_search(self)
        before = tree(review.root)

        printed, code = run_doxo(["add", f"docs/research/{NAME}"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("expected a Search name, not a path", printed)
        self.assertEqual(tree(review.root), before, "a refused path writes nothing")


class ImportSaysNothing(unittest.TestCase):
    """The stage takes its words in main(argv): importing the module neither reads nor writes."""

    def test_the_module_imports_without_arguments_without_the_review_or_any_key(self):
        with mock.patch.object(sys, "argv", ["doxo"]), mock.patch.dict(os.environ, {}, clear=True):
            module = importlib.reload(importlib.import_module("doxo.add"))

        self.assertTrue(callable(module.main))


class FirstShortlistOfANewSearch(unittest.TestCase):
    """A new Search has no included.jsonl: this stage is what creates it, and expand then reads it."""

    def test_the_first_rows_of_a_new_search_are_the_old_script_s_bytes(self):
        review = new_search(self)

        printed, code = run_doxo(["add", NAME], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "added 3\n"))
        self.assertEqual((review.search(NAME) / "included.jsonl").read_text(), FIRST_SHORTLIST)

    def test_a_rerun_only_appends_and_leaves_an_existing_row_as_it_was(self):
        review = new_search(self)
        search = review.search(NAME)
        run_doxo(["add", NAME], review.root, serve=offline)
        before = (search / "included.jsonl").read_text()
        (search / "screening-extra.txt").write_text("W0002 unres - no abstract yet\n")

        printed, code = run_doxo(["add", NAME], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "added 1\n"))
        after = (search / "included.jsonl").read_text()
        self.assertTrue(after.startswith(before), "no existing row is rewritten")
        rows = [json.loads(l) for l in after.splitlines()]
        self.assertEqual([r["id"] for r in rows], ["W0001", "W0003", "S1-0001", "W0002"])
        self.assertEqual((rows[-1]["status"], rows[-1]["code"]), ("unres", "-"))
        self.assertEqual(rows[-1]["note"], "Added after the first run (screening-extra.txt).")

    def test_a_screen_that_changes_nothing_says_so_and_writes_nothing(self):
        review = new_search(self)
        run_doxo(["add", NAME], review.root, serve=offline)
        before = (review.search(NAME) / "included.jsonl").read_text()
        (review.search(NAME) / "screening-extra.txt").write_text("W0003 exc E7 on a closer look\n")

        printed, code = run_doxo(["add", NAME], review.root, serve=offline)

        self.assertEqual(code, 1, printed)  # the old script raised SystemExit("nothing to add")
        self.assertIn("nothing to add", printed)
        self.assertEqual((review.search(NAME) / "included.jsonl").read_text(), before)


class AFailedLookupStopsTheRun(unittest.TestCase):
    """The route lookup runs only on the new rows, and a source that keeps failing adds nothing."""

    def test_a_request_that_still_fails_after_retries_leaves_the_shortlist_unwritten(self):
        review = throwaway_review(self, NAME)
        search = review.search(NAME)
        write(search / "works.jsonl", [work("W0001", arxiv=None), work("W0002", arxiv=None)])
        (search / "screening_decisions.txt").write_text("1 inc I1\n2 inc I2\n")

        def serve(request):
            if request.url.endswith("w0001"):
                return Response({"best_oa_location": {"host_type": "repository",
                                                      "url": "https://repo.example/1.pdf"}})
            return Response(status=503)

        printed, code = run_doxo(["add", NAME], review.root, serve=serve)

        self.assertEqual(code, 1, printed)
        self.assertFalse((search / "included.jsonl").exists(), "a run that stops creates no shortlist")
        self.assertIn("Unpaywall failed: HTTP 503 on W0002", printed)
        self.assertIn("included.jsonl not written", printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)


class SearchFolderPathIsReadAsAPath(unittest.TestCase):
    """The stage's folder comes from `doxo.toml`, so it is a path before it is ever a pattern.

    Same trap as `doxo dedupe`: since #14 the folder reaches the stage as an absolute path, and the reads that
    took it interpolated it unescaped -- `snowball-*.jsonl` for the metadata and `screening-snowball-*.txt` for
    the decisions. A `[` in any folder above the Search made both answer nothing, so the snowball work vanished
    from the Shortlist the stage writes; a `*` took the metadata of the folder beside it in its place. The
    decisions glob is still the stage's own; the metadata now comes from `doxo search_files`'s one reader, which
    escapes the folder there instead (bautheac/doxo#113). Two globs, two modules, and each of the shapes that
    went wrong is still what one of the tests below asks for.
    """

    def test_a_searches_folder_with_brackets_adds_the_snowball_work_it_screened(self):
        review = throwaway_review(self, NAME, searches="papers[2026]")
        search = review.search(NAME)
        write(search / "works.jsonl", [{"id": "W0001", **PAPER}])
        write(search / "snowball-1.jsonl", [SNOWBALL])
        (search / "screening_decisions.txt").write_text("0001 inc I1\n")
        (search / "screening-snowball-1.txt").write_text("S1-0001 inc I2\n")

        printed, code = run_doxo(["add", NAME], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "added 2\n"))
        self.assertIn("S1-0001", (search / "included.jsonl").read_text())

    def test_a_searches_folder_with_a_star_does_not_take_the_metadata_of_the_folder_beside_it(self):
        review = throwaway_review(self, NAME, searches="papers*")
        search = review.search(NAME)
        write(search / "snowball-1.jsonl", [SNOWBALL])
        (search / "screening_decisions.txt").write_text("S1-0001 inc I2\n")
        beside = review.searches.parent / "papers2" / NAME
        beside.mkdir(parents=True)
        write(beside / "snowball-1.jsonl", [{**SNOWBALL, "title": "A paper from the folder beside it"}])

        printed, code = run_doxo(["add", NAME], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "added 1\n"))
        rows = [json.loads(l) for l in (search / "included.jsonl").read_text().splitlines()]
        self.assertEqual([r["title"] for r in rows], [SNOWBALL["title"]])


class OneIdInTwoFiles(unittest.TestCase):
    """Which of the Search's files gives a new row its fields, when one ID stands in two of them.

    `doxo add` reads the four works files through `doxo search_files`, in the order of the stages that wrote
    them, and asks `doxo work_ids` which row of an ID speaks, so a repair typed into `hand.jsonl` under a
    machine's row is the one whose title reaches `included.jsonl` and then the library (bautheac/doxo#141,
    the order settled in bautheac/doxo#138). `tests/test_expand.py` pins the same order for the stage that
    asks Semantic Scholar with it.

    It is a row per ID rather than a row per **Work** that this stage wants, and the fixture says why: W0001
    and W0003 are one work that the screens judged twice, so the repaired title belongs to the one ID typed
    by hand and not to the work's other name.
    """

    def test_the_row_of_the_later_file_gives_the_new_row_its_fields(self):
        review = new_search(self)
        write(review.search(NAME) / "hand.jsonl", [{**PAPER, "id": "W0001", "title": REPAIRED}])

        printed, code = run_doxo(["add", NAME], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "added 3\n"))
        rows = {r["id"]: r for r in map(json.loads,
                                        (review.search(NAME) / "included.jsonl").read_text().splitlines())}
        self.assertEqual(rows["W0001"]["title"], REPAIRED)
        self.assertEqual(rows["W0003"]["title"], PAPER["title"], "the work's other ID keeps its own row")


if __name__ == "__main__":
    unittest.main()
