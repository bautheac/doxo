"""Rerunning a stage keeps the IDs that screening files, PDF names and Altero items refer to.

Each test runs the real script on a small search directory, with the network faked.
"""
import json, unittest

from fake_network import Response, SearchDir, offline, run, write


def ids(path, key):
    return {r[key]: r["id"] for r in map(json.loads, path.read_text().splitlines())}


def record(n, **extra):
    return {"source": "openalex", "query": "Q1", "title": f"A sufficiently long paper title number {n}",
            "year": 2025, "doi": f"10.1/{n}", "arxiv": None, "abstract": "", "authors": ["A B"], **extra}


class Dedupe(SearchDir):
    def test_new_records_do_not_renumber_old_works(self):
        write(self.dir / "records.jsonl", [record(1), record(2)])
        run("lit_dedupe.py", [str(self.dir)], offline)
        before = ids(self.dir / "works.jsonl", "doi")

        # Found by two queries, so it sorts ahead of the older works.
        write(self.dir / "records.jsonl", [record(1), record(2), record(0), record(0, query="Q2")])
        run("lit_dedupe.py", [str(self.dir)], offline)
        after = ids(self.dir / "works.jsonl", "doi")

        self.assertEqual({d: after[d] for d in before}, before)
        self.assertEqual(after["10.1/0"], "W0003")


class Snowball(SearchDir):
    def openalex(self, references, status=200):
        def serve(request):
            url, params = request.url, request.params
            if url.endswith("/works/WSEED"):
                return Response({"referenced_works": references}, status)
            if params.get("filter", "").startswith("cites:"):
                return Response({"results": [], "meta": {}})
            wanted = params["filter"].split(":", 1)[1].split("|")
            return Response({"results": [{"id": i, "title": f"Candidate {i}"} for i in wanted]})
        return serve

    def snowball(self, serve):
        run("lit_snowball.py", [str(self.dir), "1", str(self.dir / "seeds-1.txt")], serve)

    def setUp(self):
        super().setUp()
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Seed", "openalex": "WSEED", "doi": None}])
        (self.dir / "seeds-1.txt").write_text("W0001\n")

    def test_rerun_keeps_candidate_ids(self):
        self.snowball(self.openalex(["W10", "W11"]))
        before = ids(self.dir / "snowball-1.jsonl", "openalex")
        self.snowball(self.openalex(["W09", "W10", "W11"]))
        after = ids(self.dir / "snowball-1.jsonl", "openalex")

        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(after["W09"], "S1-0003")

    def test_failed_request_leaves_the_round_untouched(self):
        self.snowball(self.openalex(["W10"]))
        before = (self.dir / "snowball-1.jsonl").read_text()
        with self.assertRaises(SystemExit):
            self.snowball(self.openalex([], status=500))

        self.assertEqual((self.dir / "snowball-1.jsonl").read_text(), before)


class Expand(SearchDir):
    def sources(self, ssrn_titles):
        def serve(request):
            url, params = request.url, request.params
            if url.endswith("api.crossref.org/works"):
                titles = ssrn_titles if params["filter"] == "prefix:10.2139" else []
                return Response({"message": {"items": [{"title": [t], "DOI": f"10.2139/{t}"} for t in titles]}})
            if url.endswith("/paper/batch"):
                return Response([])
            if url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            if url.endswith("/search/match"):
                return Response({}, 404)
            raise AssertionError(f"unexpected request to {url}")
        return serve

    def test_rerun_keeps_rows_a_source_no_longer_returns(self):
        write(self.dir / "works.jsonl",
              [{"id": w, "title": f"Seed {w}", "doi": None, "arxiv": None} for w in ("W0035", "W0047", "W1141")])
        write(self.dir / "included.jsonl", [])
        run("lit_expand.py", [str(self.dir)], self.sources(["first", "second"]))
        before = ids(self.dir / "expand.jsonl", "title")
        run("lit_expand.py", [str(self.dir)], self.sources(["third"]))
        after = ids(self.dir / "expand.jsonl", "title")

        self.assertEqual(after, {**before, "third": "E-0003"})


if __name__ == "__main__":
    unittest.main()
