"""`doxo bibliography`: what the stage offers a researcher, and what it writes.

The export itself is also proved by the cross-stage tests -- the ones below, and test_merged_works,
test_search_definition, test_several_searches, test_work_identity -- each of which runs the command on a
throwaway **Review** with the network faked. What is here is the surface the stage ticket adds: that it
takes no arguments, what its help says it writes, its place in `doxo --help`, that it reads nothing at
import, and that the file lands on the path the **Review** config names. Plus the failures that must
leave an existing bibliography unwritten: a request that still fails after retries, and one ID naming two
different works.

The stage asks Crossref for every DOI, so a run answers a `serve`; `offline` answers none of them.
"""
import importlib, os, shutil, sys, unittest
from unittest import mock

from fake_network import ENV, Response, faked, offline, run_doxo, throwaway_review, work, write

GOOD = "% a good bibliography from an earlier run\n"
NAME = "search-2026-12-10"


def entry(title):
    return Response(f"@article{{Key_2025, title={{{title}}}, author={{Lovelace, Ada}}, year={{2025}} }}")


class Command(unittest.TestCase):
    """What `doxo bibliography` offers, and where it puts the file."""

    def test_help_takes_no_arguments_and_names_the_path_in_the_config(self):
        printed, code = run_doxo(["bibliography", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo bibliography [-h]", printed)
        self.assertNotIn("<search>", printed)  # the Searches and the output come from doxo.toml
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        words = " ".join(printed.split())
        self.assertIn("every included work of every Search, as BibTeX", words)
        self.assertIn("the file doxo.toml names as bibliography", words)

    def test_help_says_the_rules_a_researcher_needs_from_the_usage_header(self):
        printed, code = run_doxo(["bibliography", "--help"], serve=offline)

        self.assertEqual(code, 0)
        words = " ".join(printed.split())
        self.assertIn("a work is exported when any Search includes it, from the earliest row that does", words)
        self.assertIn("an arXiv-only work as @misc", words)
        self.assertIn("manual.bib, the earliest that has one", words)
        self.assertIn('names the "log" of each Search', words)
        self.assertIn("A request that still fails after retries stops the run", words)
        self.assertIn("one ID naming two different works", words)
        self.assertIn("crossref_mailto", words)  # the variable it asks with, never a store or a path

    def test_the_command_lists_the_stage_after_inbox_and_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("one bibliography of the included works", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("bibliography", listed)
        self.assertLess(listed.index("inbox"), listed.index("bibliography"))
        self.assertLess(listed.index("bibliography"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_the_bibliography_goes_to_the_path_the_config_names(self):
        review = throwaway_review(self, NAME, bibliography="cited/worksonly.bib")
        write(review.search(NAME) / "included.jsonl", [work("W0001", doi=None, arxiv="2501.00001")])

        printed, code = run_doxo(["bibliography"], review.root, serve=offline)

        self.assertEqual((code, printed), (0, "1 entries; failed: []\n"))
        self.assertEqual(review.bibliography, review.root / "cited/worksonly.bib")
        self.assertIn("@misc{W0001,", review.bibliography.read_text())
        self.assertFalse((review.searches / "references.bib").exists())  # never a constant of the package

    def test_a_review_with_no_search_writes_nothing(self):
        review = throwaway_review(self)
        review.bibliography.write_text(GOOD)

        printed, code = run_doxo(["bibliography"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("nothing to export", printed)
        self.assertIn(str(review.searches), printed)
        self.assertEqual(review.bibliography.read_text(), GOOD)

    def test_a_bibliography_that_could_never_be_written_stops_before_any_request(self):
        """The old run asked Crossref for every work, then died in the write with a traceback to show for it.

        `offline` answers no request, so had the stage still gone exporting, the run would have failed on the
        request instead of on this line. The config is what is wrong, and the field is named.
        """
        review = throwaway_review(self, NAME, bibliography="cited/library.bib")
        write(review.search(NAME) / "included.jsonl", [work("W0001")])
        review.bibliography.parent.rmdir()

        printed, code = run_doxo(["bibliography"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertEqual(printed.splitlines(), [
            f"{review.config} points bibliography at {review.bibliography}, which doxo cannot write: "
            f"{review.bibliography.parent} is not a folder"])
        self.assertFalse((review.root / "cited").exists())

    def test_a_searches_folder_that_is_not_there_stops_before_any_request(self):
        """A folder the config names that was never made is said as such, not as a Review holding no Search."""
        review = throwaway_review(self, NAME)
        shutil.rmtree(review.searches)

        printed, code = run_doxo(["bibliography"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertEqual(printed.splitlines(), [f"{review.config} points searches at {review.searches}, "
                                                "which is not a folder: make it, or fix the field"])


class WrittenBytes(unittest.TestCase):
    """What the stage leaves behind, byte for byte, for one Review and these answers.

    Story 36, for the stage that writes the Review's committed bibliography. #23 proved the export by running
    the old script and the new command side by side and diffing the two files it wrote, in a harness that was
    throwaway and is gone, so nothing in the repo pinned a written byte: only fragments (`assertIn`) and one
    printed line. What stands in for the harness here is that the stage module's `clean`, `clean_fields` and
    `by_hand` are that script's, character for character, which makes these bytes the ones the old run wrote.

    Three works, because the file has three kinds of entry: a DOI answered by Crossref, which is rewritten,
    unescaped and deduplicated; an arXiv-only work, which needs no request; and a work with neither, whose
    entry was made by hand in manual.bib and is copied through untouched.
    """

    CROSSREF = ("@article{Key_2025, title = {Analyst reports & <i>earnings</i>  calls 100% of them}, "
                "author = {Lovelace, Ada and Lovelace, Ada}, year = {2025}, publisher = {Crossref} }")

    def setUp(self):
        """One Search, three included works, and a library that answers only the DOI it is given."""
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        write(self.dir / "included.jsonl", [
            work("W0001", title="Analyst reports and earnings calls"),
            work("W0002", title="A preprint on the bench", doi=None, arxiv="2501.00002"),
            work("W0003", title="Made by hand", doi=None, arxiv=None)])
        (self.dir / "manual.bib").write_text("% W0003\n@book{W0003,\n  author = {Ada Lovelace},\n"
                                             "  title = {Made by hand}\n}\n")

    def serve(self, request):
        assert request.url.endswith("w0001/transform/application/x-bibtex"), request.url
        return Response(self.CROSSREF)

    def test_the_file_and_the_printed_line_are_the_old_script_s(self):
        printed, code = run_doxo(["bibliography"], self.review.root, self.serve)

        self.assertEqual((code, printed), (0, "3 entries; failed: []\n"))
        self.assertEqual(self.review.bibliography.read_text(), """\
% Included set of the literature search logged in docs/research/search-log-2026-12-10.md
% Keys are the work ids in docs/research/search-2026-12-10/included.jsonl

% W0001 I1
@article{W0001, title = {Analyst reports \\& earnings calls 100\\% of them}, author = {Lovelace, Ada}, \
year = {2025}, publisher = {Crossref} }

% W0002 I1
@misc{W0002,
  title = {A preprint on the bench},
  author = {Ada Lovelace},
  year = {2025},
  eprint = {2501.00002},
  archivePrefix = {arXiv},
  url = {https://arxiv.org/abs/2501.00002}
}

% W0003 I1
@book{W0003,
  author = {Ada Lovelace},
  title = {Made by hand}
}
""")


class ImportSaysNothing(unittest.TestCase):
    """The stage takes its words in main(argv): importing the module neither reads nor writes."""

    def test_the_module_imports_without_arguments_without_the_review_or_any_key(self):
        """Nothing is stood in for but the offline world: the stage opens no file and asks nothing
        until main() runs, so a bare import must survive no credentials and no Review."""
        with faked(offline), mock.patch.object(sys, "argv", ["doxo"]), \
                mock.patch.dict(os.environ, {}, clear=True):
            module = importlib.reload(importlib.import_module("doxo.bibliography"))

        self.assertTrue(callable(module.main))


class Bibtex(unittest.TestCase):
    """The export over one Search, with the DOI registry faked."""

    def setUp(self):
        """The stage takes no name: it exports every Search of the Review, so it needs a Review."""
        self.review = throwaway_review(self, NAME)
        self.dir = self.review.search(NAME)
        self.bib = self.review.bibliography
        self.bib.write_text(GOOD)
        write(self.dir / "included.jsonl", [work("W0001"), work("W0002")])

    def export(self, serve):
        return run_doxo(["bibliography"], self.review.root, serve)

    def export_stops(self, serve, *named):
        """The stage exits, leaves the bibliography as it was and names what failed, without keys."""
        before = self.bib.read_text() if self.bib.exists() else None

        printed, code = self.export(serve)

        self.assertEqual(code, 1, printed)
        self.assertEqual(self.bib.read_text() if self.bib.exists() else None, before)
        for expected in (*named, self.bib.name, "not written"):
            self.assertIn(expected, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

    def test_failure_that_survives_retries_writes_nothing_and_names_source_and_status(self):
        def serve(request):
            if request.url.endswith("w0001/transform/application/x-bibtex"):
                return entry("First")
            return Response(status=429)

        self.export_stops(serve, "Crossref", "429", "W0002")

    def test_server_error_that_clears_on_retry_gives_the_registry_entry(self):
        answers = iter([Response(status=503), entry("First"), entry("Second")])

        self.export(lambda request: next(answers))

        self.assertIn("title={First}", self.bib.read_text())
        self.assertNotIn("@misc", self.bib.read_text())

    def test_dropped_connection_writes_nothing(self):
        def serve(request):
            raise ConnectionResetError(f"while reading {request.url} {request.params}")

        self.export_stops(serve, "Crossref failed: ConnectionResetError")

    def test_answer_that_is_not_an_entry_writes_nothing(self):
        self.export_stops(lambda request: Response("<html>Down for maintenance</html>"), "Crossref")

    def test_work_the_registry_does_not_have_gets_the_bare_entry(self):
        def serve(request):
            return Response("Resource not found.", 404) if "w0002" in request.url else entry("First")

        self.export(serve)

        self.assertIn("@misc{W0002,\n  title = {Title of W0002},\n  author = {Ada Lovelace},\n"
                      "  year = {2025},\n  doi = {10.1/w0002},\n  url = {https://doi.org/10.1/w0002}\n}",
                      self.bib.read_text())
        self.assertIn("title={First}", self.bib.read_text())


if __name__ == "__main__":
    unittest.main()
