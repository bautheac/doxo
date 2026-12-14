"""`doxo dedupe` and `doxo snowball` say when Semantic Scholar was asked with no key.

Both stages carry on without `semantic_scholar_api_key` (bautheac/doxo#154 story 32), and both still ask
Semantic Scholar for the DOI or arXiv ID a new row lacks: without a key the request goes out anonymously.
One line each says so, where the researcher reads the run's result, so they know their lookups had no key
behind them. It is not an error and not a stop: the exit code stays 0 and the stage writes its file. Where a
key is set, the line is not printed at all.

Run through the command with the variable unset the way tests/test_credentials.py unsets it, since `faked`
overlays ENV on the environment rather than clearing it.
"""
import unittest

from fake_network import ENV, Response, offline, run_doxo, throwaway_review, write
from test_credentials import unset

NAME = "search-2026-12-10"
KEY = "semantic_scholar_api_key"
NOTICE = f"no {KEY} environment variable is set: no key was sent to Semantic Scholar"

RECORD = {"source": "openalex", "query": "Q1", "rank": 1, "title": "Analyst reports written by models",
          "year": 2024, "doi": "10.1/aaa", "arxiv": None, "openalex": "W101", "abstract": "",
          "authors": ["Ada Lovelace"]}
SEED = {"id": "W0001", "title": "Seed", "openalex": "WSEED", "doi": None}


def no_candidates(request):
    """An OpenAlex with nothing to snowball: the round is asked, and answers empty."""
    return Response({"results": [], "meta": {}, "referenced_works": []})


class Dedupe(unittest.TestCase):
    def records(self):
        review = throwaway_review(self, NAME)
        write(review.search(NAME) / "records.jsonl", [RECORD])
        return review

    def test_the_line_says_the_key_was_not_sent_and_the_run_still_writes(self):
        review = self.records()

        with unset(KEY):
            printed, code = run_doxo(["dedupe", NAME], review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, f"{NOTICE}\nrecords 1 -> works 1, new 1; flagged retracted/withdrawn 0\n")
        self.assertTrue((review.search(NAME) / "works.jsonl").read_text().strip(),
                        "the notice is not a stop: the stage still wrote its works")

    def test_a_key_costs_no_line(self):
        review = self.records()

        printed, code = run_doxo(["dedupe", NAME], review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertNotIn(KEY, printed)
        self.assertEqual(printed, "records 1 -> works 1, new 1; flagged retracted/withdrawn 0\n")

    def scholar_asked(self):
        """A Search whose Records hold a DOI work while `hand.jsonl` holds an arXiv one: the shape that
        makes the stage ask Semantic Scholar for the arXiv ID the new work lacks."""
        review = throwaway_review(self, NAME)
        write(review.search(NAME) / "records.jsonl", [RECORD])
        write(review.search(NAME) / "hand.jsonl", [{"id": "H-0001", "title": "A paper filed by hand",
                                                    "doi": None, "arxiv": "2501.00002"}])
        return review

    def scholar_serve(self, headers):
        """A serve that records the headers of every Semantic Scholar request and answers it as a paper
        whose only other identifier is the DOI already on the row."""
        def serve(request):
            if "semanticscholar" in request.url:
                headers.append({name.lower(): value for name, value in request.headers.items()})
                return Response({"paperId": "p1", "externalIds": {"DOI": "10.1/aaa"}})
            return offline(request)

        return serve

    def test_the_run_that_says_no_key_was_sent_sends_none(self):
        """The line says what the request did: the lookup still goes out, anonymously."""
        review = self.scholar_asked()
        sent = []

        with unset(KEY):
            printed, code = run_doxo(["dedupe", NAME], review.root, self.scholar_serve(sent))

        self.assertEqual(code, 0, printed)
        self.assertEqual(len(sent), 1, "the line describes a lookup this run really made")
        self.assertFalse(sent[0].get("x-api-key"), "an absent key was sent as if it were one")
        self.assertIn(NOTICE, printed)

    def test_the_run_with_its_key_sends_it_and_says_nothing(self):
        review = self.scholar_asked()
        sent = []

        printed, code = run_doxo(["dedupe", NAME], review.root, self.scholar_serve(sent))

        self.assertEqual(code, 0, printed)
        self.assertEqual([h.get("x-api-key") for h in sent], [ENV[KEY]])
        self.assertNotIn(KEY, printed)


class Snowball(unittest.TestCase):
    def round(self):
        review = throwaway_review(self, NAME)
        write(review.search(NAME) / "works.jsonl", [SEED])
        (review.search(NAME) / "seeds-1.txt").write_text("W0001\n")
        return review

    def test_the_line_says_the_key_was_not_sent_and_the_run_still_writes(self):
        """This round holds nothing to look up, so Semantic Scholar is not asked at all: the line says only
        that no key went out, which is true whether or not the round had a DOI or arXiv ID to ask about."""
        review = self.round()

        with unset(KEY):
            printed, code = run_doxo(["snowball", NAME, "1", str(review.search(NAME) / "seeds-1.txt")],
                                     review.root, no_candidates)

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, f"{NOTICE}\nseeds 1 (unresolved in OpenAlex: []); candidates 0, new 0; "
                                  "pass topic rule 0\n")

    def test_a_key_costs_no_line(self):
        review = self.round()

        printed, code = run_doxo(["snowball", NAME, "1", str(review.search(NAME) / "seeds-1.txt")],
                                 review.root, no_candidates)

        self.assertEqual(code, 0, printed)
        self.assertNotIn(KEY, printed)
        self.assertEqual(printed, "seeds 1 (unresolved in OpenAlex: []); candidates 0, new 0; "
                                  "pass topic rule 0\n")


if __name__ == "__main__":
    unittest.main()
