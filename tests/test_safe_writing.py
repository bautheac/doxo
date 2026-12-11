"""A write that stops halfway leaves the file as it was. Each stage runs whole, on a full disk."""
import builtins, contextlib, json, pathlib, unittest
from unittest import mock

from fake_network import Response, SearchDir, offline, run, run_doxo, throwaway_review, work, write


@contextlib.contextmanager
def full_disk(folder):
    """Every write to a file under folder stores half of its text, then fails."""
    real_open = builtins.open

    def opening(file, mode="r", *args, **kwargs):
        f = real_open(file, mode, *args, **kwargs)
        if set(mode) & set("wax") and str(file).startswith(str(folder)):
            real_write = f.write

            def fail(text):
                real_write(text[:len(text) // 2])
                raise OSError(28, "No space left on device")

            f.write = fail
            f.writelines = lambda lines: fail("".join(lines))
        return f

    with mock.patch.object(builtins, "open", opening):
        yield


class FullDisk(SearchDir):
    def assert_kept(self, name, script, args, serve):
        path = self.dir / name
        before, files = path.read_text(), sorted(p.name for p in self.dir.iterdir())
        with full_disk(self.dir), self.assertRaises(OSError):
            run(script, args, serve)
        self.assertEqual(path.read_text(), before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), files)  # no part file left behind

    def assert_kept_doxo(self, folder, name, argv, cwd, serve):
        """The same for a run of the `doxo` command in the Review of `cwd`, working on `folder`."""
        path = folder / name
        before, files = path.read_text(), sorted(p.name for p in folder.iterdir())
        with full_disk(folder), self.assertRaises(OSError):
            run_doxo(argv, cwd, serve)
        self.assertEqual(path.read_text(), before)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), files)  # no part file left behind

    def test_access_keeps_the_shortlist(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", [work("W0001", arxiv="2501.00001")])

        self.assert_kept_doxo(search, "included.jsonl", ["access", "search-2026-12-10"], review.root, offline)

    def test_add_keeps_the_shortlist(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", [work("W0001")])
        write(search / "works.jsonl", [work("W0002", arxiv="2501.00001")])
        (search / "screening-extra.txt").write_text("W0002 inc I1\n")

        self.assert_kept_doxo(search, "included.jsonl", ["add", "search-2026-12-10"], review.root, offline)

    def test_merge_keeps_the_works(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "A paper", "doi": "10.1/a"}])
        write(search / "works.jsonl", [{"id": "W0001", "title": "A paper", "doi": "10.1/a"}])

        self.assert_kept_doxo(search, "works.jsonl", ["dedupe", "search-2026-12-10"], review.root, offline)

    def test_snowball_keeps_the_round(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "works.jsonl", [{"id": "W0001", "title": "Seed", "openalex": "WSEED"}])
        write(search / "snowball-1.jsonl", [{"id": "S1-0001", "openalex": "W10"}])
        (search / "seeds-1.txt").write_text("W0001\n")

        def serve(request):
            if request.url.endswith("/works/WSEED"):
                return Response({"referenced_works": ["W10"]})
            if request.params["filter"].startswith("cites:"):
                return Response({"results": []})
            return Response({"results": [{"id": "W10", "title": "Candidate"}]})

        self.assert_kept_doxo(search, "snowball-1.jsonl",
                              ["snowball", "search-2026-12-10", "1", str(search / "seeds-1.txt")], review.root, serve)

    def test_export_keeps_the_bibliography(self):
        write(self.dir / "included.jsonl", [work("W0001", doi=None, arxiv="2501.00001")])
        (self.dir / "references.bib").write_text("% W0001 I1\n@misc{W0001, title={Good entry}}\n")

        self.assert_kept("references.bib", "lit_bibtex.py", [str(self.dir), str(self.dir / "references.bib")], offline)


class Downloading(SearchDir):
    def test_a_download_cut_short_leaves_no_copy(self):
        # The class stays a SearchDir for the stages that still take a folder path, so this run
        # builds the Review it names its Search in.
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", [work("W0001", access_route="none found")])

        def serve(request):
            if "openalex" in request.url:
                return Response({"locations": [{"pdf_url": "https://host.example/paper.pdf"}]})
            if request.url == "https://host.example/paper.pdf":
                return Response("%PDF\nTitle of W0001 Ada Lovelace")
            return Response({})

        with full_disk(search), self.assertRaises(OSError):
            run_doxo(["versions", "search-2026-12-10"], review.root, serve)

        self.assertEqual(list((search / "fulltext").iterdir()), [])


class Adding(unittest.TestCase):
    """`doxo add` on a Review: the rows already in the Shortlist keep the bytes they had."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)

    def test_a_shortlist_saved_without_a_final_newline_keeps_its_last_row(self):
        old = json.dumps(work("W0001"))
        (self.dir / "included.jsonl").write_text(old)  # as some editors save it
        write(self.dir / "works.jsonl", [work("W0002", arxiv="2501.00001")])
        (self.dir / "screening-extra.txt").write_text("W0002 inc I1\n")

        run_doxo(["add", self.SEARCH], self.review.root, offline)

        first, second = pathlib.Path(self.dir / "included.jsonl").read_text().splitlines()
        self.assertEqual((first, json.loads(second)["id"]), (old, "W0002"))


if __name__ == "__main__":
    unittest.main()
