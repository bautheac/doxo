"""The bibliography export, run whole, with the DOI registry faked."""
import unittest

from fake_network import ENV, Response, SearchDir, run, write

GOOD = "% a good bibliography from an earlier run\n"


def work(wid, **extra):
    return {"id": wid, "status": "inc", "code": "I1", "title": f"Title of {wid}", "year": 2025,
            "authors": ["Ada Lovelace"], "doi": f"10.1/{wid.lower()}", "arxiv": None, **extra}


def entry(title):
    return Response(f"@article{{Key_2025, title={{{title}}}, author={{Lovelace, Ada}}, year={{2025}} }}")


class Bibtex(SearchDir):
    def setUp(self):
        super().setUp()
        self.bib = self.dir / "references.bib"
        self.bib.write_text(GOOD)
        write(self.dir / "included.jsonl", [work("W0001"), work("W0002")])

    def export(self, serve):
        return run("lit_bibtex.py", [str(self.dir), str(self.bib)], serve)

    def assert_stops(self, serve):
        with self.assertRaises(SystemExit) as stopped:
            self.export(serve)
        self.assertEqual(self.bib.read_text(), GOOD)
        return str(stopped.exception.code)

    def test_failure_that_survives_retries_writes_nothing_and_names_source_and_status(self):
        def serve(request):
            if request.url.endswith("w0001/transform/application/x-bibtex"):
                return entry("First")
            return Response(status=429)

        message = self.assert_stops(serve)

        for expected in ("Crossref", "429", "W0002", "not written"):
            self.assertIn(expected, message)
        for secret in ENV.values():
            self.assertNotIn(secret, message)

    def test_server_error_that_clears_on_retry_gives_the_registry_entry(self):
        answers = iter([Response(status=503), entry("First"), entry("Second")])

        self.export(lambda request: next(answers))

        self.assertIn("title={First}", self.bib.read_text())
        self.assertNotIn("@misc", self.bib.read_text())

    def test_dropped_connection_writes_nothing(self):
        def serve(request):
            raise ConnectionResetError(f"while reading {request.url} {request.params}")

        message = self.assert_stops(serve)

        self.assertIn("Crossref failed: ConnectionResetError", message)
        self.assertNotIn(ENV["crossref_mailto"], message)

    def test_answer_that_is_not_an_entry_writes_nothing(self):
        message = self.assert_stops(lambda request: Response("<html>Down for maintenance</html>"))

        self.assertIn("Crossref", message)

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
