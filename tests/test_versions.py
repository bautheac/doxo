"""`doxo versions <search>`: what the stage offers, how it takes its Search, and its two rows.

The hunting is proved by the cross-stage tests (test_failed_requests, test_rerun, test_merged_works,
test_shortlist, test_work_identity, test_safe_writing, test_doi_in_url), each running the command on
a throwaway **Review** with the network faked and every PDF read by the fake reader. What is here is
the surface the stage ticket adds: its arguments, its help, its place in `doxo --help`, that it reads
nothing at import, and the rows this stage owns -- a "failed" one a rerun settles, and a "found" one
a rerun leaves alone.
"""
import importlib, os, sys, unittest
from unittest import mock

from fake_network import ENV, Response, faked, offline, run_doxo, throwaway_review, work, write

COPY = "https://repo.example/copy.pdf"
REFUSED = "https://othersite.example/preprint.pdf"  # a host that answers, and refuses the download
PDF = "%PDF\nTitle of W0001 Ada Lovelace"  # the fake reader gives this back as the page's text
HEADER = "id\tresult\thost\tcandidates_tried\tscholar\turl"


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def no_copy_anywhere(request):
    """Every source answers, and holds no copy."""
    if "openalex" in request.url:
        return Response({"locations": []})
    if "semanticscholar" in request.url:
        return Response({})
    if "serpapi" in request.url:
        return Response({"organic_results": []})
    raise AssertionError(f"unexpected request to {request.url}")


def copy_at_the_repo(request):
    """OpenAlex lists one candidate and the host serves it as the work's own PDF."""
    if "openalex" in request.url:
        return Response({"locations": [{"pdf_url": COPY}]})
    if request.url == COPY:
        return Response(PDF)
    return no_copy_anywhere(request)


def the_repo_refuses_the_download(request):
    """The same listing, with the download answered by a server error that never clears."""
    if request.url == COPY:
        return Response("", 503)
    return copy_at_the_repo(request)


class Command(unittest.TestCase):
    """What `doxo versions` offers, and what it refuses."""

    def test_help_lists_the_search_and_says_the_stage_writes_versions_and_copies(self):
        printed, code = run_doxo(["versions", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo versions [-h] <search>", printed)
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        words = " ".join(printed.split())
        self.assertIn("Writes <search>/versions.tsv, one row per work", words)
        self.assertIn("<search>/fulltext/<id>.pdf", words)
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_help_says_the_rules_a_researcher_needs_from_the_usage_header(self):
        printed, code = run_doxo(["versions", "--help"], serve=offline)

        self.assertEqual(code, 0)
        words = " ".join(printed.split())
        # README.md's failure rule for this stage, and the order the sources are tried in.
        self.assertIn("OpenAlex", words)
        self.assertIn("Semantic Scholar", words)
        self.assertIn("Google Scholar", words)
        self.assertIn('a "found" or "rejected" row is never replaced by "none" or "failed"', words)
        self.assertIn("Shadow libraries are skipped", words)
        self.assertIn("never prints a key", words)

    def test_help_says_the_run_goes_on_when_a_download_fails(self):
        printed, code = run_doxo(["versions", "--help"], serve=offline)

        self.assertEqual(code, 0)
        words = " ".join(printed.split())
        self.assertIn('is "failed", not "none"', words)
        self.assertIn("the run goes on", words)
        self.assertIn("tried once", words)  # no retry, unlike the stages that stop

    def test_the_command_lists_the_stage_after_access_and_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("still lacks full text", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("versions", listed)
        self.assertLess(listed.index("access"), listed.index("versions"))
        self.assertLess(listed.index("versions"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_search_name_the_review_lacks_stops_before_reading_or_asking(self):
        review = throwaway_review(self, "search-2026-12-10")
        write(review.search("search-2026-12-10") / "included.jsonl", [work("W0001", access_route="none found")])
        before = tree(review.root)

        printed, code = run_doxo(["versions", "search-2026-12-1"], review.root, serve=no_copy_anywhere)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn("search-2026-12-10", printed)  # lists the Search the typo meant
        self.assertEqual(tree(review.root), before, "a refused Search name writes nothing")

    def test_a_path_is_refused_where_a_Search_name_is_asked_for(self):
        review = throwaway_review(self, "search-2026-12-10")
        before = tree(review.root)

        printed, code = run_doxo(["versions", "docs/research/search-2026-12-10"], review.root,
                                 serve=no_copy_anywhere)

        self.assertEqual(code, 1, printed)
        self.assertIn("expected a Search name, not a path", printed)
        self.assertEqual(tree(review.root), before, "a refused path writes nothing")


class ImportSaysNothing(unittest.TestCase):
    """The stage takes its words in main(argv): importing the module neither reads nor writes."""

    def test_the_module_imports_without_arguments_without_the_review_or_any_key(self):
        # Inside faked, as every run imports it: the module then holds the fake PDF reader, and the
        # patch forgets the module again on the way out, so a later run imports it the same fresh way.
        with faked(offline), mock.patch.object(sys, "argv", ["doxo"]), mock.patch.dict(os.environ, {}, clear=True):
            module = importlib.reload(importlib.import_module("doxo.versions"))

        self.assertTrue(callable(module.main))


class WrittenBytes(unittest.TestCase):
    """What the stage leaves behind, byte for byte, for one Search and these answers.

    The three row shapes this stage owns, in one run: a copy found and filed, a host that refused its
    download, and a work no source had anything for. The hunt was proved end to end when it moved, but every
    assertion here since has read `versions.tsv` back through `FailedRows.results()`, which keeps the id and
    the result and drops the host, the candidates tried, the scholar note and the url -- so no test pinned a
    written byte of the file, nor the PDF, nor the whole transcript.
    """

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "included.jsonl", [work(wid, access_route="none found")
                                            for wid in ("W0001", "W0002", "W0003")])

    def serve(self, request):
        """OpenAlex lists one candidate for each of the first two works, and Scholar has nothing to add."""
        url = request.url
        if "api.openalex.org" in url:
            if url.endswith("doi:10.1/w0001"):
                return Response({"locations": [{"pdf_url": COPY}]})
            if url.endswith("doi:10.1/w0002"):
                return Response({"locations": [{"pdf_url": REFUSED}]})
            return Response({"locations": []})
        if "semanticscholar" in url:
            return Response({})
        if url == COPY:
            return Response(PDF)  # the page text is W0001's title and author, and no other work's
        if url == REFUSED:
            return Response("", 503)
        if "serpapi" in url:
            return Response({"organic_results": []})
        raise AssertionError(f"unexpected request to {url}")

    def test_the_rows_the_transcript_and_the_filed_pdf_are_the_old_script_s(self):
        printed, code = run_doxo(["versions", self.SEARCH], self.review.root, self.serve)

        self.assertEqual((code, printed), (0, "W0001\tfound\trepo.example\t1\t\n"
                                             "W0002\tfailed\t-\t1\tno scholar match\n"
                                             "W0002: othersite.example failed: HTTP 503\n"
                                             "W0003\tnone\t-\t0\tno scholar match\n"
                                             "found 1 of 3; failed 1\n"))
        self.assertEqual((self.dir / "versions.tsv").read_text(),
                         f"{HEADER}\n"
                         f"W0001\tfound\trepo.example\t1\t\t{COPY}\n"
                         "W0002\tfailed\t-\t1\tno scholar match\t\n"
                         "W0003\tnone\t-\t0\tno scholar match\t\n")
        self.assertEqual([p.name for p in (self.dir / "fulltext").iterdir()], ["W0001.pdf"])
        self.assertEqual((self.dir / "fulltext" / "W0001.pdf").read_bytes(), PDF.encode())


class FailedRows(unittest.TestCase):
    """The stage's own failure behaviour: note it, go on, and let a rerun settle what it noted."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def hunt(self, serve):
        return run_doxo(["versions", self.SEARCH], self.review.root, serve)

    def results(self):
        rows = (self.dir / "versions.tsv").read_text().splitlines()[1:]
        return {r.split("\t")[0]: r.split("\t")[1] for r in rows}

    def test_a_download_that_fails_records_failed_and_a_rerun_that_works_settles_it(self):
        write(self.dir / "included.jsonl", [work("W0001", access_route="none found")])

        printed, code = self.hunt(the_repo_refuses_the_download)

        self.assertEqual(code, 0, printed)  # the run goes on: a failure is a row, not a stop
        self.assertEqual(self.results(), {"W0001": "failed"})
        self.assertIn("repo.example failed: HTTP 503", printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

        printed, code = self.hunt(copy_at_the_repo)

        self.assertEqual(code, 0, printed)
        self.assertEqual(self.results(), {"W0001": "found"})
        self.assertTrue((self.dir / "fulltext" / "W0001.pdf").exists())
        self.assertEqual((self.dir / "versions.tsv").read_text().splitlines()[0], HEADER)

    def test_a_found_row_is_not_replaced_by_a_later_run_that_finds_nothing(self):
        write(self.dir / "included.jsonl", [work("W0001", access_route="none found")])
        found = f"W0001\tfound\trepo.example\t1\t\t{COPY}"
        (self.dir / "versions.tsv").write_text(f"{HEADER}\n{found}\n")

        printed, code = self.hunt(no_copy_anywhere)

        self.assertEqual(code, 0, printed)
        self.assertEqual(self.results(), {"W0001": "found"})
        self.assertEqual((self.dir / "versions.tsv").read_text(), f"{HEADER}\n{found}\n")
        self.assertIn("found 0 of 1; failed 0", printed)


if __name__ == "__main__":
    unittest.main()


class TooLargeDownloads(unittest.TestCase):
    """A body over 60 MB is never saved, and the run says which work it skipped and where the link is."""

    SEARCH = "search-2026-12-10"
    OVER = b"%PDF\nTitle of W0001 Ada Lovelace" + b" " * 60_000_000

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "included.jsonl", [work("W0001", access_route="none found")])

    def run_with(self, headers):
        def serve(request):
            if request.url == COPY:
                return Response(self.OVER, headers=headers)
            return copy_at_the_repo(request)
        return run_doxo(["versions", self.SEARCH], self.review.root, serve)

    def check(self, printed, code, size):
        self.assertEqual(code, 0, printed)
        self.assertFalse((self.dir / "fulltext" / "W0001.pdf").exists())
        row = (self.dir / "versions.tsv").read_text().splitlines()[1].split("\t")
        self.assertEqual(row[:2], ["W0001", "toolarge"])
        self.assertIn(f"W0001\t{COPY}\t{size}", printed)
        self.assertIn("fulltext/inbox", printed)

    def test_a_body_whose_length_the_server_states_is_listed_with_its_size(self):
        printed, code = self.run_with({"Content-Length": str(len(self.OVER))})
        self.check(printed, code, f"{len(self.OVER)} bytes")

    def test_a_body_whose_length_the_server_does_not_state_is_listed_without_one(self):
        printed, code = self.run_with({})
        self.check(printed, code, "size not stated")
