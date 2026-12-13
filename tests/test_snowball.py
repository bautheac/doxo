"""`doxo snowball <search> <round> <seed file>`: one snowball round, run whole through the command.

The moved tests keep their assertions and change only how they call the stage. What is new here is the
stage's own contract at this seam: the printed line and the bytes the old script left behind, the round
number that names both the file and the ids inside it, the seed file that stays a path, a request that
still failing stops the run with nothing written, a Search name refused before a file is read or a
source asked, and the rounds a round is built on: a round that is missing one, or that is not a number,
stops before anything is asked of OpenAlex (bautheac/doxo#113 reads the rounds through one reader).
"""
import unittest

from fake_network import ENV, Response, offline, run_doxo, throwaway_review, write

NAME = "search-2026-12-10"
SEED = {"id": "W0001", "title": "Seed", "openalex": "WSEED", "doi": None}


def title(candidate):
    """The title a candidate answers with: long enough to be a merge key, and passing the topic rule."""
    return f"A sufficiently long candidate title about analysts and language models, {candidate}"


def openalex(candidates, citing=(), status=200):
    """A serve for one whole round: the seed's references are `candidates`, and `citing` cite the seed."""
    rows = {c["id"]: {"title": title(c["id"]), **c} for c in candidates}

    def serve(request):
        url, params = request.url, request.params
        flt = params.get("filter", "")
        if url.endswith("/works/WSEED"):
            return Response({"referenced_works": [c["id"] for c in candidates]}, status)
        if flt.startswith("cites:"):
            return Response({"results": [{"id": f"https://openalex.org/{i}"} for i in citing], "meta": {}})
        if flt.startswith("openalex_id:"):
            wanted = flt.split(":", 1)[1].split("|")
            return Response({"results": [rows[w] for w in wanted if w in rows]})
        return Response({}, 404)

    return serve


def asked_of(serve):
    """`serve` wrapped to record every url it answered, so a test can say that none were asked.

    Wrapping the serve of a round that would otherwise go through is what makes "before any request"
    a fact the test can see: had the stage asked, it would have been answered and written its file.
    """
    asked = []

    def track(request):
        asked.append(request.url)
        return serve(request)

    return asked, track


def round_one(case, **fields):
    """A throwaway Review whose Search holds the seed work and a seed file naming it."""
    review = throwaway_review(case, NAME, **fields)
    search = review.search(NAME)
    write(search / "works.jsonl", [SEED])
    (search / "seeds-1.txt").write_text("W0001\n")
    return review


def snowball(review, *words, serve=offline):
    return run_doxo(["snowball", *words], review.root, serve)


class WrittenBytes(unittest.TestCase):
    """What the stage leaves behind, byte for byte, for one Search and these answers."""

    def test_the_printed_line_and_the_round_file_are_the_old_script_s(self):
        """Every line and byte `git show a8c6d74:scripts/lit_snowball.py` left for these answers,
        including the order: a candidate that passes the topic rule sorts first, and the one with no
        title long enough to merge on is the last row."""
        found = [{"id": "W10", "publication_year": 2024, "doi": "10.1/x", "type": "article", "cited_by_count": 7,
                  "is_retracted": False, "abstract_inverted_index": {"Analyst": [0], "reports": [1], "by": [2],
                                                                     "LLMs": [3]},
                  "authorships": [{"author": {"display_name": "Ada Lovelace"}}, {"author": {"display_name": ""}}],
                  "primary_location": {"source": {"display_name": "Journal of Alphabets"}}},
                 {"id": "W11", "title": "Short title"},
                 {"id": "W12", "doi": "https://doi.org/10.2139/ssrn.1", "abstract_inverted_index": {"no": [0]}}]
        review = round_one(self)
        before = (review.search(NAME) / "works.jsonl").read_bytes()

        printed, code = snowball(review, NAME, "1", str(review.search(NAME) / "seeds-1.txt"),
                                 serve=openalex(found))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "seeds 1 (unresolved in OpenAlex: []); candidates 3, new 3; pass topic rule 2\n")
        self.assertEqual((review.search(NAME) / "snowball-1.jsonl").read_text(),
                         f'{{"openalex": "W10", "title": "{title("W10")}", "year": 2024, "doi": "10.1/x", '
                         '"authors": ["Ada Lovelace", ""], "venue": "Journal of Alphabets", "type": "article", '
                         '"cited_by": 7, "retracted": false, "abstract": "Analyst reports by LLMs", '
                         '"via": ["back:W0001"], "passes_rule": true, "id": "S1-0001"}\n'
                         f'{{"openalex": "W12", "title": "{title("W12")}", "year": null, "doi": "10.2139/ssrn.1", '
                         '"authors": [], "venue": null, "type": null, "cited_by": null, "retracted": null, '
                         '"abstract": "no", "via": ["back:W0001"], "passes_rule": true, "id": "S1-0002"}\n'
                         '{"openalex": "W11", "title": "Short title", "year": null, "doi": null, "authors": [], '
                         '"venue": null, "type": null, "cited_by": null, "retracted": null, "abstract": "", '
                         '"via": ["back:W0001"], "passes_rule": false, "id": "S1-0003"}\n')
        self.assertEqual((review.search(NAME) / "works.jsonl").read_bytes(), before, "the round writes no other file")

    def test_the_seed_file_stays_a_path_and_skips_comments_and_blank_lines(self):
        """The seed file is the one argument that is a path, not a Search name: as the old script had it."""
        review = round_one(self)
        (review.search(NAME) / "works.jsonl").write_text('{"id": "W0001", "title": "Seed", "openalex": null, '
                                                          '"doi": "10.1/seed"}\n')
        # Relative to the folder the researcher stands in, which is how the old script read it.
        (review.searches / NAME / "seeds-1.txt").write_text("# taken from works.jsonl\n\nW0001 \n")

        printed, code = snowball(review, NAME, "1", f"docs/research/{NAME}/seeds-1.txt", serve=openalex([]))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "seeds 1 (unresolved in OpenAlex: ['W0001']); "
                                  "candidates 0, new 0; pass topic rule 0\n")

    def test_no_key_value_is_printed(self):
        review = round_one(self)

        printed, code = snowball(review, NAME, "1", str(review.search(NAME) / "seeds-1.txt"),
                                 serve=openalex([{"id": "W10"}]))

        self.assertEqual(code, 0, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)


class RoundsStayComparable(unittest.TestCase):
    """The round argument is the round: it names the file and every id in it, and reads the rounds before it."""

    def test_a_later_round_writes_its_own_file_and_ids_and_leaves_the_earlier_one(self):
        review = round_one(self)
        write(review.search(NAME) / "snowball-1.jsonl", [
            {"id": "S1-0001", "openalex": "W10", "doi": None, "via": ["back:W0001"],
             "title": "An earlier candidate, repaired by hand"}])
        earlier = (review.search(NAME) / "snowball-1.jsonl").read_text()

        printed, code = snowball(review, NAME, "2", str(review.search(NAME) / "seeds-1.txt"),
                                 serve=openalex([{"id": "W13"}, {"id": "W10"}]))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "seeds 1 (unresolved in OpenAlex: []); candidates 1, new 1; pass topic rule 1\n")
        self.assertEqual((review.search(NAME) / "snowball-1.jsonl").read_text(), earlier,
                         "a round does not rewrite the round before it, whose candidate it is not listing again")
        self.assertEqual((review.search(NAME) / "snowball-2.jsonl").read_text(),
                         f'{{"openalex": "W13", "title": "{title("W13")}", "year": null, "doi": null, '
                         '"authors": [], "venue": null, "type": null, "cited_by": null, "retracted": null, '
                         '"abstract": "", "via": ["back:W0001"], "passes_rule": true, "id": "S2-0001"}\n')

    def test_the_round_is_the_word_written_not_a_number(self):
        """A round of "01" writes snowball-01.jsonl with S01- ids, exactly as the old script did."""
        review = round_one(self)

        printed, code = snowball(review, NAME, "01", str(review.search(NAME) / "seeds-1.txt"),
                                 serve=openalex([{"id": "W10"}]))

        self.assertEqual(code, 0, printed)
        self.assertEqual((review.search(NAME) / "snowball-01.jsonl").read_text(),
                         f'{{"openalex": "W10", "title": "{title("W10")}", "year": null, "doi": null, '
                         '"authors": [], "venue": null, "type": null, "cited_by": null, "retracted": null, '
                         '"abstract": "", "via": ["back:W0001"], "passes_rule": true, "id": "S01-0001"}\n')

    def test_a_later_round_reads_the_works_of_every_round_before_it(self):
        """Round 3 is built on rounds 1 and 2: a seed taken from round 2 resolves, and a candidate round
        1 already holds is not offered again (bautheac/doxo#113 reads the rounds through one reader)."""
        review = round_one(self)
        write(review.search(NAME) / "snowball-1.jsonl",
              [{"id": "S1-0001", "openalex": "W10", "doi": None, "via": ["back:W0001"]}])
        write(review.search(NAME) / "snowball-2.jsonl",
              [{"id": "S2-0001", "openalex": "WSEED", "title": "A work found in round two", "doi": None,
                "via": ["back:W0001"]}])
        (review.search(NAME) / "seeds-3.txt").write_text("S2-0001\n")

        printed, code = snowball(review, NAME, "3", str(review.search(NAME) / "seeds-3.txt"),
                                 serve=openalex([{"id": "W13"}, {"id": "W10"}]))

        self.assertEqual(code, 0, printed)
        self.assertEqual(printed, "seeds 1 (unresolved in OpenAlex: []); candidates 1, new 1; "
                                  "pass topic rule 1\n")
        written = (review.search(NAME) / "snowball-3.jsonl").read_text()
        self.assertIn('"openalex": "W13"', written, "round 2 held the seed this round snowballed from")
        self.assertNotIn('"openalex": "W10"', written, "round 1 already held this candidate")
        self.assertEqual(written.count("\n"), 1, "one new candidate, listed once")

    def test_a_round_does_not_read_the_files_of_the_stages_after_it(self):
        """The read stops at this round's own file: a work only hand.jsonl and expand.jsonl hold is not a
        candidate the round already has, so it is still offered. Reading every works file instead would
        drop those candidates in silence, because their OpenAlex id would look already seen."""
        review = round_one(self)
        write(review.search(NAME) / "snowball-1.jsonl",
              [{"id": "S1-0001", "openalex": "WOLD", "doi": None, "via": ["back:W0001"]}])
        write(review.search(NAME) / "hand.jsonl", [{"id": "H-0001", "openalex": "W10", "doi": None}])
        write(review.search(NAME) / "expand.jsonl", [{"id": "E-0001", "openalex": "W11", "doi": None}])

        printed, code = snowball(review, NAME, "2", str(review.search(NAME) / "seeds-1.txt"),
                                 serve=openalex([{"id": "W10"}, {"id": "W11"}]))

        self.assertEqual(code, 0, printed)
        self.assertIn("candidates 2, new 2", printed)
        written = (review.search(NAME) / "snowball-2.jsonl").read_text()
        self.assertIn('"openalex": "W10"', written)
        self.assertIn('"openalex": "W11"', written)

    def test_a_round_spelled_as_a_word_is_no_round_and_asks_nothing(self):
        """The bound on the earlier rounds is the round's number, so a word has no bound: the run dies on
        it before it opens a works file or asks OpenAlex anything, exactly as it did before one reader
        read the rounds (bautheac/doxo#113). A stage that took words for rounds would have to say so
        here; it does not, and the help names a round number."""
        review = round_one(self)
        asked, serve = asked_of(openalex([{"id": "W10"}]))

        with self.assertRaises(ValueError):
            snowball(review, NAME, "late", str(review.search(NAME) / "seeds-1.txt"), serve=serve)

        self.assertEqual(asked, [], "a round with no number asks nothing")
        self.assertFalse((review.search(NAME) / "snowball-late.jsonl").exists())


class StopsBeforeAskingAnything(unittest.TestCase):
    """A round is built on the works before it, so a Search that does not hold one of them is told so
    rather than snowballed over. Reading the rounds through one reader reads a file that is not there as
    no rows at all, which would quietly send the researcher a shorter round than they asked for: the
    stage names the missing file before anything is asked (bautheac/doxo#113)."""

    def check(self, review, *words):
        """Run the stage on a serve that would answer, and return its line: the run has to stop, ask
        nothing, and leave every file of the Search as it was."""
        before = {p.name: p.read_bytes() for p in review.search(NAME).iterdir() if p.name.endswith(".jsonl")}
        asked, serve = asked_of(openalex([{"id": "W10"}]))

        printed, code = snowball(review, *words, str(review.search(NAME) / "seeds-1.txt"), serve=serve)

        self.assertEqual(code, 1, printed)
        self.assertEqual(asked, [], "a run that cannot read the rounds before it asks nothing")
        self.assertEqual({p.name: p.read_bytes() for p in review.search(NAME).iterdir()
                          if p.name.endswith(".jsonl")}, before, "a stopped run writes no works file")
        return printed

    def test_a_round_missing_the_round_before_it_names_that_file(self):
        review = round_one(self)
        write(review.search(NAME) / "snowball-1.jsonl",
              [{"id": "S1-0001", "openalex": "W10", "doi": None, "via": ["back:W0001"]}])

        printed = self.check(review, NAME, "3")

        self.assertIn("snowball-2.jsonl", printed)
        self.assertNotIn("snowball-3.jsonl", printed, "the file this run would have written is not the missing one")

    def test_a_round_missing_the_works_file_names_that_file(self):
        review = throwaway_review(self, NAME)
        (review.search(NAME) / "seeds-1.txt").write_text("W0001\n")

        printed = self.check(review, NAME, "1")

        self.assertIn("works.jsonl", printed)

    def test_the_first_round_that_is_missing_is_the_one_named(self):
        """The rounds are read in order and the run stops at the first one that is not there, because that
        is the round to run next: with rounds 1, 2 and 3 all absent, it names 1 and not the later ones."""
        review = round_one(self)

        printed = self.check(review, NAME, "4")

        self.assertIn("snowball-1.jsonl", printed)
        self.assertNotIn("snowball-2.jsonl", printed)
        self.assertNotIn("snowball-3.jsonl", printed)


class StopsAndWritesNothing(unittest.TestCase):
    """This stage's own failure behaviour: a request that still fails after retries stops the run."""

    def test_a_request_that_still_fails_leaves_the_round_as_it_was(self):
        review = round_one(self)
        round_file = review.search(NAME) / "snowball-1.jsonl"
        round_file.write_text('{"id": "S1-0001", "openalex": "WOLD"}\n')

        printed, code = snowball(review, NAME, "1", str(round_file.parent / "seeds-1.txt"),
                                 serve=openalex([{"id": "W10"}], status=500))

        self.assertEqual(code, 1, printed)
        self.assertIn("OpenAlex failed: HTTP 500 on works/WSEED", printed)
        self.assertIn("snowball-1.jsonl not written", printed)
        self.assertEqual(round_file.read_text(), '{"id": "S1-0001", "openalex": "WOLD"}\n')
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

    def test_a_definition_with_no_topic_rule_stops_before_any_request(self):
        review = round_one(self)
        asked = []

        def serve(request):
            asked.append(request.url)
            return Response({"results": [], "meta": {}})

        (review.search(NAME) / "search.toml").write_text('tag = "t"\nfrom_year = 2018\nsemantic_scholar_seeds = []\n')

        printed, code = snowball(review, NAME, "1", str(review.search(NAME) / "seeds-1.txt"), serve=serve)

        self.assertEqual(code, 1, printed)
        self.assertIn("lacks topic_rule", printed)
        self.assertEqual(asked, [])


class RefusesBeforeReading(unittest.TestCase):
    """A run that cannot name its Search, or its Review, reads no file and asks no source."""

    def check(self, *words, **fields):
        review = throwaway_review(self, NAME, **fields)
        search = review.search(NAME)
        write(search / "works.jsonl", [SEED])
        (search / "seeds-1.txt").write_text("W0001\n")
        (search / "snowball-1.jsonl").write_text('{"id": "S1-0001", "openalex": "WOLD"}\n')
        before = {str(p.relative_to(review.root)): p.read_bytes()
                  for p in sorted(review.root.rglob("*")) if p.is_file()}
        asked = []

        def serve(request):
            asked.append(request.url)
            return Response({"results": [], "meta": {}})

        printed, code = run_doxo(["snowball", *words, "1", str(search / "seeds-1.txt")], review.root, serve)

        self.assertEqual(code, 1, printed)
        self.assertEqual(asked, [], "a refused run asks no source")
        self.assertEqual({str(p.relative_to(review.root)): p.read_bytes()
                          for p in sorted(review.root.rglob("*")) if p.is_file()}, before,
                         "a refused run writes nothing")
        return review, printed

    def test_a_search_name_the_review_lacks_is_refused(self):
        review, printed = self.check("search-2026-12-1")

        self.assertIn(f"no Search search-2026-12-1 in {review.searches}", printed)
        self.assertIn(NAME, printed, "the Searches that exist are listed")

    def test_a_path_is_refused(self):
        printed = self.check(f"docs/research/{NAME}")[1]

        self.assertIn("expected a Search name, not a path", printed)

    def test_a_review_of_another_format_is_refused(self):
        printed = self.check(NAME, format=2)[1]

        self.assertIn("has format = 2", printed)


class Command(unittest.TestCase):
    """What `doxo snowball` offers a researcher, and where the command lists it."""

    def test_help_lists_the_three_arguments_and_says_what_the_stage_writes(self):
        printed, code = run_doxo(["snowball", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo snowball [-h] [--retry-not-held] <search> <round> <seed file>", printed)
        self.assertIn("snowball-<round>.jsonl", printed)
        self.assertIn("stops the run before that file is written", " ".join(printed.split()))
        self.assertIn("not a path", printed)  # the Search argument is a name
        self.assertIn("work id per line", printed)  # what the seed file holds

    def test_the_command_lists_the_stage_after_dedupe_and_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("run one snowball round of one Search through OpenAlex citations",
                      " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertLess(listed.index("dedupe"), listed.index("snowball"), "the stage rows are in stage order")
        self.assertLess(listed.index("snowball"), listed.index("agreement"),
                        "the stage rows go above agreement")
        self.assertLess(listed.index("agreement"), listed.index("check"), "check stays last")


if __name__ == "__main__":
    unittest.main()
