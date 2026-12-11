"""A DOI is sent whole: "#" and "?" in one must not cut the request short."""
import unittest

from fake_network import Response, SearchDir, run, write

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

    def test_open_copy_lookup(self):
        write(self.dir / "included.jsonl", [WORK])

        urls = self.asked("lit_access.py", [str(self.dir)],
                          Response({"best_oa_location": {"url": "https://repo.example/a.pdf"}}))

        self.assertEqual(urls, [f"https://api.unpaywall.org/v2/{SENT}"])

    def test_bibliography_export(self):
        write(self.dir / "included.jsonl", [WORK])

        urls = self.asked("lit_bibtex.py", [str(self.dir), str(self.dir / "out.bib")], Response("@misc{k, title={T}}"))

        self.assertEqual(urls, [f"https://api.crossref.org/works/{SENT}/transform/application/x-bibtex"])

    def test_versions_hunt(self):
        write(self.dir / "included.jsonl", [{**WORK, "status": "unres"}])

        urls = self.asked("lit_versions.py", [str(self.dir)], Response({}))

        self.assertEqual(urls[0], f"https://api.openalex.org/works/doi:{SENT}")

    def test_snowball_seed(self):
        write(self.dir / "works.jsonl", [WORK])
        (self.dir / "seeds-1.txt").write_text("W0001\n")

        urls = self.asked("lit_snowball.py", [str(self.dir), "1", str(self.dir / "seeds-1.txt")], Response(status=404))

        self.assertEqual(urls, [f"https://api.openalex.org/works/doi:{SENT}"])


if __name__ == "__main__":
    unittest.main()
