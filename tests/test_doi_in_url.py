"""A DOI is sent whole: "#" and "?" in one must not cut the request short."""
import unittest

from fake_network import Response, SearchDir, run, run_doxo, throwaway_review, write

DOI = "10.1/(a)<1>#b?c"
SENT = "10.1/(a)%3C1%3E%23b%3Fc"
WORK = {"id": "W0001", "status": "inc", "code": "I1", "title": "A paper", "year": 2025,
        "authors": ["Ada Lovelace"], "doi": DOI, "arxiv": None}


class DoiInUrl(SearchDir):
    def asked(self, script, args, answer):
        urls = []

        def serve(request):
            urls.append(request.url)
            return answer

        run(script, args, serve)
        return urls

    def asked_doxo(self, argv, cwd, answer):
        """The urls `doxo` is asked for, run in the Review of `cwd`."""
        urls = []

        def serve(request):
            urls.append(request.url)
            return answer

        run_doxo(argv, cwd, serve)
        return urls

    def test_open_copy_lookup(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", [WORK])

        urls = self.asked_doxo(["access", "search-2026-12-10"], review.root,
                               Response({"best_oa_location": {"url": "https://repo.example/a.pdf"}}))

        self.assertEqual(urls, [f"https://api.unpaywall.org/v2/{SENT}"])

    def test_bibliography_export(self):
        write(self.dir / "included.jsonl", [WORK])

        urls = self.asked("lit_bibtex.py", [str(self.dir), str(self.dir / "out.bib")], Response("@misc{k, title={T}}"))

        self.assertEqual(urls, [f"https://api.crossref.org/works/{SENT}/transform/application/x-bibtex"])

    def test_versions_hunt(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "included.jsonl", [{**WORK, "status": "unres"}])

        urls = self.asked_doxo(["versions", "search-2026-12-10"], review.root, Response({}))

        self.assertEqual(urls[0], f"https://api.openalex.org/works/doi:{SENT}")

    def test_snowball_seed(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "works.jsonl", [WORK])
        (search / "seeds-1.txt").write_text("W0001\n")

        urls = self.asked_doxo(["snowball", "search-2026-12-10", "1", str(search / "seeds-1.txt")], review.root,
                               Response(status=404))

        self.assertEqual(urls, [f"https://api.openalex.org/works/doi:{SENT}"])


if __name__ == "__main__":
    unittest.main()
