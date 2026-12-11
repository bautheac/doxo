"""The open-copy lookup, run whole through its two stages, with the network faked."""
import json, unittest

from fake_network import ENV, Response, SearchDir, offline, run_doxo, throwaway_review, work, write

TITLE = "Large Language Models as Financial Analysts"


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def row(wid, **extra):
    return work(wid, **{"title": TITLE, **extra})


def unpaywall(url=None):
    return Response({"best_oa_location": {"host_type": "repository", "url": url} if url else None})


def core(*hits):
    return Response({"results": list(hits)})


class Command(unittest.TestCase):
    """What `doxo access` offers, and what it refuses."""

    def test_help_lists_the_search_and_says_the_stage_writes_routes_into_the_shortlist(self):
        printed, code = run_doxo(["access", "--help"], serve=offline)

        self.assertEqual(code, 0)
        self.assertIn("usage: doxo access [-h] <search>", printed)
        # argparse wraps the description at its own width, so the sentence is read back unwrapped.
        self.assertIn("add access_route and oa_url to <search>/included.jsonl", " ".join(printed.split()))
        self.assertIn("stops the run before included.jsonl is written", " ".join(printed.split()))
        self.assertIn("unpaywall_email and core_api_key variables", " ".join(printed.split()))
        self.assertIn("not a path", printed)  # the argument's own help says what it must not be

    def test_help_says_a_route_set_by_hand_survives_and_another_search_s_one_is_reused(self):
        printed, code = run_doxo(["access", "--help"], serve=offline)

        self.assertEqual(code, 0)
        unwrapped = " ".join(printed.split())
        self.assertIn("so a route you set by hand survives a rerun", unwrapped)
        self.assertIn("A work another Search of the Review already records a route for takes that one",
                      unwrapped)

    def test_the_command_lists_the_stage_above_agreement(self):
        printed, code = run_doxo(["--help"], serve=offline)

        self.assertEqual(code, 0)
        # argparse wraps the list at its own width, so the line is read back unwrapped.
        self.assertIn("open-access route", " ".join(printed.split()))
        listed = [line.split()[0] for line in printed.splitlines() if line.startswith("    ")]
        self.assertIn("access", listed)
        self.assertLess(listed.index("access"), listed.index("agreement"),
                        "the stage rows go above agreement, in stage order")

    def test_a_search_name_the_review_lacks_stops_before_reading_or_asking(self):
        review = throwaway_review(self, "search-2026-12-10")
        write(review.search("search-2026-12-10") / "included.jsonl", [row("W0001")])
        before = tree(review.root)

        printed, code = run_doxo(["access", "search-2026-12-1"], review.root, serve=offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("no Search search-2026-12-1", printed)
        self.assertIn("search-2026-12-10", printed)  # lists the Search the typo meant
        self.assertEqual(tree(review.root), before, "a refused Search name writes nothing")


class Lookup(SearchDir):
    def setUp(self):
        super().setUp()
        self.shortlist = self.dir / "included.jsonl"

    def rows(self):
        return {r["id"]: r for r in map(json.loads, self.shortlist.read_text().splitlines())}


class Access(Lookup):
    """`doxo access` on a throwaway Review."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        self.shortlist = self.dir / "included.jsonl"

    def look_up(self, serve):
        return run_doxo(["access", self.SEARCH], self.review.root, serve)

    def lookup_stops(self, serve, *named):
        """The stage exits, leaves the Shortlist as it was and names what failed, without keys."""
        path = self.shortlist
        before = path.read_text()

        printed, code = self.look_up(serve)

        self.assertEqual(code, 1, printed)
        self.assertEqual(path.read_text(), before)
        for expected in (*named, path.name, "not written"):
            self.assertIn(expected, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

    def test_failed_lookup_leaves_the_shortlist_unchanged_and_names_source_and_status(self):
        write(self.shortlist, [row("W0001"), row("W0002")])
        for source, host in (("Unpaywall", "api.unpaywall.org"), ("CORE", "api.core.ac.uk")):
            with self.subTest(source):
                def serve(request):
                    if host in request.url and (source == "CORE" or request.url.endswith("w0002")):
                        return Response(status=429)
                    if "unpaywall" in request.url:
                        return unpaywall("https://repo.example/1.pdf" if request.url.endswith("w0001") else None)
                    return core()

                self.lookup_stops(serve, source, "429", "W0002")

    def redirected_search(self, target):
        """Headers CORE's search sends, and those sent on after it redirects to target."""
        write(self.shortlist, [row("W0001", doi=None)])
        sent = []

        def serve(request):
            sent.append(request.headers)
            return core() if len(sent) > 1 else Response(status=302, headers={"Location": target})

        self.look_up(serve)
        return sent

    def test_key_is_not_forwarded_when_a_source_redirects_to_another_host(self):
        for target in ("https://elsewhere.example/search", "http://api.core.ac.uk/v3/search/works"):
            with self.subTest(target):
                first, second = self.redirected_search(target)

                self.assertIn(ENV["core_api_key"], str(first))
                self.assertNotIn(ENV["core_api_key"], str(second))

    def test_key_is_kept_when_a_source_redirects_within_its_host(self):
        first, second = self.redirected_search("https://api.core.ac.uk/v3/search/works")

        self.assertIn(ENV["core_api_key"], str(second))

    def test_title_search_record_with_a_different_title_is_rejected(self):
        write(self.shortlist, [row("W0001", doi=None)])

        self.look_up(lambda request: core({"title": f"A Survey of {TITLE}", "downloadUrl": "https://core.example/a.pdf"}))

        self.assertEqual((self.rows()["W0001"]["access_route"], self.rows()["W0001"]["oa_url"]), ("none found", None))

    def test_title_search_record_matches_despite_case_and_punctuation(self):
        write(self.shortlist, [row("W0001", doi=None)])

        self.look_up(lambda request: core({"title": "LARGE LANGUAGE MODELS AS FINANCIAL ANALYSTS.",
                                           "downloadUrl": "https://core.example/a.pdf"}))

        self.assertEqual((self.rows()["W0001"]["access_route"], self.rows()["W0001"]["oa_url"]),
                         ("CORE", "https://core.example/a.pdf"))

    def test_only_works_with_no_route_or_none_found_are_looked_up_again(self):
        by_hand = row("W0001", access_route="ACL Anthology", oa_url="https://aclanthology.org/x/")
        settled = row("W0002", access_route="CORE", oa_url="https://core.example/b.pdf", arxiv="2501.00001")
        write(self.shortlist, [by_hand, settled, row("W0003", access_route="none found", oa_url=None), row("W0004")])
        asked = []

        def serve(request):
            asked.append(request.url.rsplit("/", 1)[1])
            return unpaywall("https://repo.example/new.pdf")

        self.look_up(serve)

        self.assertEqual(asked, ["w0003", "w0004"])
        rows = self.rows()
        self.assertEqual([rows["W0001"], rows["W0002"]], [by_hand, settled])
        for wid in ("W0003", "W0004"):
            self.assertEqual(rows[wid]["oa_url"], "https://repo.example/new.pdf")

class Add(Lookup):
    """`doxo add` on a Review: it looks up a route only for the rows it appends, and stops on a failure."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        self.shortlist = self.dir / "included.jsonl"
        # An old row with no route: adding new works must not look it up.
        write(self.shortlist, [row("W0001")])
        write(self.dir / "works.jsonl", [row("W0002"), row("W0003")])
        write(self.dir / "hand.jsonl", [])
        write(self.dir / "expand.jsonl", [])
        (self.dir / "screening-rescreen.txt").write_text("2 inc I1\n3 inc I2\n")
        (self.dir / "screening-extra.txt").write_text("")

    def add(self, serve):
        return run_doxo(["add", self.SEARCH], self.review.root, serve)

    def addition_stops(self, serve, *named):
        """The stage exits, leaves included.jsonl as it was and names what failed, without keys."""
        path = self.shortlist
        before = path.read_text()

        printed, code = self.add(serve)

        self.assertEqual(code, 1, printed)
        self.assertEqual(path.read_text(), before)
        for expected in (*named, path.name, "not written"):
            self.assertIn(expected, printed)
        for secret in ENV.values():
            self.assertNotIn(secret, printed)

    def test_failed_lookup_adds_nothing(self):
        def serve(request):
            if request.url.endswith("w0002"):
                return unpaywall("https://repo.example/2.pdf")
            return Response(status=503)

        self.addition_stops(serve, "Unpaywall", "503", "W0003")

    def test_new_works_are_appended_with_their_routes_and_old_rows_are_left_alone(self):
        before = self.shortlist.read_text()

        self.add(lambda request: core() if "core.ac.uk" in request.url
                 else unpaywall("https://repo.example/2.pdf" if request.url.endswith("w0002") else None))

        self.assertTrue(self.shortlist.read_text().startswith(before))
        rows = self.rows()
        self.assertEqual(list(rows), ["W0001", "W0002", "W0003"])
        self.assertEqual((rows["W0002"]["access_route"], rows["W0002"]["oa_url"]),
                         ("Unpaywall (repository)", "https://repo.example/2.pdf"))
        self.assertEqual((rows["W0003"]["access_route"], rows["W0003"]["code"]), ("none found", "I2"))


if __name__ == "__main__":
    unittest.main()
