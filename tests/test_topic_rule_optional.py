"""A **Search** with no `[topic_rule]` still snowballs, and says so in its own output.

The topic rule is a set of regular expressions, and most researchers have none (bautheac/doxo#154).
Each test runs a whole `doxo` stage on a throwaway **Review** with the network faked, and reads what
the researcher sees: the printed line, the exit code and the rows of `snowball-<round>.jsonl`.

What a rule does is sort and count, never drop: `doxo snowball` writes every new candidate whatever it
thinks of it. So with no rule the observable differences are that the run does not stop, that no
candidate is numbered ahead of another for a rule it never had, and that the round records that there
was no rule to apply.
"""
import json, unittest

from fake_network import Library, Response, run_doxo, throwaway_review, work, write

NAME = "search-2026-12-10"
SEED = {"id": "W0001", "title": "Seed", "openalex": "WSEED", "doi": None}
EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'

# A rule is a table of three patterns, so this definition without that table is the case here. It holds
# every key the other stages read, so a stage that stops over one of those says so and is not mistaken
# for a stage that stopped over the rule.

DEFINITION = '''tag = "lit-search-2030-01-02"
log = "docs/research/search-log-2030-01-02.md"
from_year = 2030
semantic_scholar_seeds = []

[queries.Q1_tides]
boolean = '("tide" OR "tidal") AND moon'
plain = "tides and the moon"
arxiv = 'abs:tide AND abs:moon'
'''

RULE = '''
[topic_rule]
topic = 'analyst'
ai = 'language model'
role = 'predict'
'''

# Two candidates: `PASSES` is the one the RULE above matches, `DROPPED` the one it does not. `DROPPED`
# is also the one reached by two routes, so without a rule it sorts ahead on via count alone.
PASSES = {"id": "W10", "title": "A sufficiently long title about analyst reports and language models, one"}
DROPPED = {"id": "W11", "title": "A sufficiently long title about tidal harbours and predictions, two"}


def round_serve(request):
    """The answers of one round: both candidates are references of the seed, and `DROPPED` cites it too."""
    url, params = request.url, request.params
    flt = params.get("filter", "")
    if url.endswith("/works/WSEED"):
        return Response({"referenced_works": [PASSES["id"], DROPPED["id"]]})
    if flt.startswith("cites:"):
        return Response({"results": [{"id": f"https://openalex.org/{DROPPED['id']}"}], "meta": {}})
    if flt.startswith("openalex_id:"):
        wanted = flt.split(":", 1)[1].split("|")
        return Response({"results": [c for c in (PASSES, DROPPED) if c["id"] in wanted]})
    raise AssertionError(f"unexpected request to {url}")


def round_one(case, definition):
    """A throwaway **Review** whose **Search** holds `definition`, with the seed work and a seed file."""
    review = throwaway_review(case, NAME)
    search = review.search(NAME)
    (search / "search.toml").write_text(definition)
    write(search / "works.jsonl", [SEED])
    (search / "seeds-1.txt").write_text("W0001\n")
    return review


def snowball(review, *words):
    return run_doxo(["snowball", *words], review.root, round_serve)


def rows(search):
    """The rows of the first round's file, in the order the stage wrote them."""
    return [json.loads(line) for line in (search / "snowball-1.jsonl").read_text().splitlines()]


class NoTopicRule(unittest.TestCase):
    """`doxo snowball` on a **Search** whose `search.toml` holds no `[topic_rule]`."""

    def setUp(self):
        self.review = round_one(self, DEFINITION)
        self.search = self.review.search(NAME)
        self.words = (NAME, "1", str(self.search / "seeds-1.txt"))

    def test_the_round_runs_and_keeps_the_candidate_a_rule_would_not_match(self):
        printed, code = snowball(self.review, *self.words)

        self.assertEqual(code, 0, printed)
        self.assertEqual(sorted(r["openalex"] for r in rows(self.search)), ["W10", "W11"])

    def test_the_round_records_that_no_topic_rule_was_applied(self):
        """In the style the rule result is recorded in: one field on every row and one clause on the
        last line. `none` rather than a blank, because the next run fills in a stored blank."""
        printed, code = snowball(self.review, *self.words)

        self.assertEqual(code, 0, printed)
        self.assertEqual([r["passes_rule"] for r in rows(self.search)], ["none", "none"])
        self.assertEqual(printed, "seeds 1 (unresolved in OpenAlex: []); candidates 2, new 2; "
                                  "topic rule: none\n")

    def test_the_record_that_no_rule_applied_survives_a_rerun_that_adds_a_rule(self):
        """A researcher who writes a rule later does not rewrite what the earlier round said it did."""
        printed, code = snowball(self.review, *self.words)
        self.assertEqual(code, 0, printed)
        (self.search / "search.toml").write_text(DEFINITION + RULE)

        printed, code = snowball(self.review, *self.words)

        self.assertEqual(code, 0, printed)
        self.assertEqual([r["passes_rule"] for r in rows(self.search)], ["none", "none"])
        self.assertIn("passes_rule: kept 'none', found", printed)

    def test_a_topic_rule_half_written_still_stops_before_any_request(self):
        """Optional means no table at all. A table the researcher started and left without its patterns
        is a mistake, and the run names it and asks nothing, as it did before."""
        asked = []

        def serve(request):
            asked.append(request.url)
            return round_serve(request)

        (self.search / "search.toml").write_text(DEFINITION + "[topic_rule]\ntopic = 'analyst'\n")

        printed, code = run_doxo(["snowball", *self.words], self.review.root, serve)

        self.assertEqual(code, 1, printed)
        self.assertIn("lacks topic_rule.ai, topic_rule.role", printed)
        self.assertEqual(asked, [], "a round that stops asks no source")

    def test_a_topic_rule_that_is_no_regular_expression_still_stops(self):
        (self.search / "search.toml").write_text(
            DEFINITION + "[topic_rule]\ntopic = '('\nai = 'moon'\nrole = 'predict'\n")

        printed, code = snowball(self.review, *self.words)

        self.assertEqual(code, 1, printed)
        self.assertIn("topic_rule:", printed)


class Ordering(unittest.TestCase):
    """Which candidate takes the lower ID. A rule sorts the candidates that pass it into the low
    numbers; with none the round has no such claim to make, and orders by how a candidate was reached."""

    def numbered(self, definition):
        review = round_one(self, definition)
        printed, code = snowball(review, NAME, "1", str(review.search(NAME) / "seeds-1.txt"))
        self.assertEqual(code, 0, printed)
        return {r["openalex"]: r["id"] for r in rows(review.search(NAME))}

    def test_a_candidate_is_not_numbered_ahead_of_another_for_a_rule_the_search_never_had(self):
        """One round, answered the same way, on the two definitions: with the rule the passing candidate
        is S1-0001; without it the candidate reached by two routes is."""
        self.assertEqual(self.numbered(DEFINITION + RULE), {"W10": "S1-0001", "W11": "S1-0002"})
        self.assertEqual(self.numbered(DEFINITION), {"W10": "S1-0002", "W11": "S1-0001"})


class EveryStageTakesIt(unittest.TestCase):
    """The stages of a Review whose **Search** has no `[topic_rule]`.

    Only `doxo snowball` ever read the rule, so the others took the definition as it came and still do:
    this runs them in stage order and says plainly that none of them stops over the absent table.
    """

    def setUp(self):
        self.review = round_one(self, DEFINITION)
        self.search = self.review.search(NAME)
        write(self.search / "included.jsonl", [work("W0001", doi=None, arxiv="2501.00001")])
        self.library = Library()

    def answered(self, request):
        """Nothing found anywhere, and the in-memory library where the run points at one."""
        url = request.url
        if "library.example" in url:
            return self.library(request)
        if "export.arxiv.org" in url:
            return Response(EMPTY_FEED)
        if url.endswith("/paper/batch"):
            return Response([None])
        if url.endswith("/papers/"):
            return Response({"recommendedPapers": []})
        if "api.semanticscholar.org" in url:
            return Response({"total": 0, "data": []})
        if "api.crossref.org" in url:
            return Response({"message": {"items": []}})
        if "api.unpaywall.org" in url:
            return Response({"is_oa": False})
        return Response({"results": [], "meta": {"count": 0}, "total": 0})

    def test_no_stage_of_the_run_stops_for_want_of_a_topic_rule(self):
        rounds = [
            ["search", NAME],
            ["dedupe", NAME],
            ["snowball", NAME, "1", str(self.search / "seeds-1.txt")],
            ["expand", NAME],
            ["add", NAME],
            ["access", NAME],
            ["bibliography"],
            ["sync", "--dry-run"],
            ["check"],
        ]
        for argv in rounds:
            printed, code = run_doxo(argv, self.review.root, self.answered)
            self.assertNotIn("topic_rule", printed, f"doxo {argv[0]} stopped over the definition:\n{printed}")
            self.assertNotIn("Traceback", printed, f"doxo {argv[0]} crashed:\n{printed}")

        self.assertTrue((self.search / "snowball-1.jsonl").exists(), "the ruleless round wrote its file")


if __name__ == "__main__":
    unittest.main()
