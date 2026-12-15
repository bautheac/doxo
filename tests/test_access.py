"""The open-copy lookup, run whole through its two stages, with the network faked."""
import json, unittest

from fake_network import ENV, Response, assert_stopped, offline, run_doxo, throwaway_review, work, write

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


class Lookup(unittest.TestCase):
    """For a class that builds its own Review: the Shortlist it wrote, read back by Work ID."""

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
        assert_stopped(self, ["access", self.SEARCH], self.review.root, self.shortlist, serve, *named)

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

    def test_a_title_with_a_colon_or_quote_is_asked_without_them_and_still_matched_in_full(self):
        titled = 'Analysts: What "They" Miss'
        write(self.shortlist, [row("W0001", doi=None, title=titled)])

        def serve(request):  # CORE answers 500 to a colon anywhere in q after the field name
            asked = request.params["q"]
            if ":" in asked.removeprefix("title:") or asked.count('"') != 2:
                return Response(status=500)
            return core({"title": titled, "downloadUrl": "https://core.example/a.pdf"})

        self.look_up(serve)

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
        assert_stopped(self, ["add", self.SEARCH], self.review.root, self.shortlist, serve, *named)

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


class WrittenBytes(unittest.TestCase):
    """What the stage leaves behind, byte for byte, for one Search and these answers.

    Every line printed and every byte written that `git show 403136d:scripts/lit_access.py` left for this
    Search and these answers, which is how it was checked: that script, run with the package as it stood at
    that revision, rewrote `included.jsonl` and printed this transcript, byte for byte, and so does
    `doxo access`. The script is gone; what it wrote is the contract.

    Every row shape of the Shortlist in one run: a route and URL appended after the row's own fields, from
    Unpaywall's PDF link, from an Unpaywall link that is an arXiv page ("arXiv (via Unpaywall)"), from the
    arXiv ID the row has, from an arXiv ID found inside the DOI (which also fills `arxiv`), and from CORE by
    an exact title; a work nobody has, with `oa_url` null, and an SSRN one that also gets `try_first`; a
    row whose route was set by hand and one that was excluded, which come back as they were; and a row
    marked "none found" that is asked again and found no better.
    """

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "included.jsonl", [
            work("W0001"), work("W0002"), work("W0003", arxiv="2501.00003"),
            work("W0004", doi="10.48550/arXiv.2501.00004"), work("W0005"), work("W0006"),
            work("W0007", doi="10.2139/ssrn.7777777"),
            work("W0008", access_route="Unpaywall (publisher)", oa_url="https://publisher.example/w8.pdf"),
            work("W0009", status="exc", code="E1"), work("W0010", doi=None, title="Only in CORE"),
            work("W0011", access_route="none found", oa_url=None)])

    def serve(self, request):
        """Unpaywall knows two works, CORE knows two more, and nobody has the rest."""
        url = request.url
        if url.startswith("https://api.unpaywall.org/v2/"):
            self.assertEqual(request.params, {"email": "SECRET-unpaywall_email"})
            found = {"10.1/w0001": {"host_type": "repository", "url_for_pdf": "https://repo.example/w1.pdf",
                                    "url": "https://repo.example/w1"},
                     "10.1/w0002": {"host_type": "repository", "url": "https://arxiv.org/pdf/2501.00002"}}
            return Response({"best_oa_location": found.get(url.rsplit("/v2/", 1)[1])})
        if url.startswith("https://api.core.ac.uk/"):
            self.assertEqual(request.headers.get("Authorization"), "Bearer SECRET-core_api_key")
            if "Title of W0005" in request.params["q"]:  # the title matches without regard to case
                return Response({"results": [{"title": "TITLE of w0005", "downloadUrl": "https://core.example/w5.pdf"}]})
            if "Only in CORE" in request.params["q"]:
                return Response({"results": [{"title": "Only in CORE", "downloadUrl": "https://core.example/only.pdf"}]})
            return Response({"results": []})
        raise AssertionError(f"unexpected request to {url}")

    def test_the_rows_and_the_transcript_are_the_old_script_s(self):
        printed, code = run_doxo(["access", self.SEARCH], self.review.root, self.serve)

        self.assertEqual((code, printed), (0, "Counter({'arXiv': 3, 'none found': 3, 'Unpaywall': 2, 'CORE': 2})\n"))
        self.assertEqual((self.dir / "included.jsonl").read_text(), """\
{"id": "W0001", "status": "inc", "code": "I1", "title": "Title of W0001", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.1/w0001", "arxiv": null, "access_route": "Unpaywall (repository)", \
"oa_url": "https://repo.example/w1.pdf"}
{"id": "W0002", "status": "inc", "code": "I1", "title": "Title of W0002", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.1/w0002", "arxiv": null, "access_route": "arXiv (via Unpaywall)", \
"oa_url": "https://arxiv.org/pdf/2501.00002"}
{"id": "W0003", "status": "inc", "code": "I1", "title": "Title of W0003", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.1/w0003", "arxiv": "2501.00003", "access_route": "arXiv", "oa_url": \
"https://arxiv.org/abs/2501.00003"}
{"id": "W0004", "status": "inc", "code": "I1", "title": "Title of W0004", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.48550/arXiv.2501.00004", "arxiv": "2501.00004", "access_route": "arXiv", \
"oa_url": "https://arxiv.org/abs/2501.00004"}
{"id": "W0005", "status": "inc", "code": "I1", "title": "Title of W0005", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.1/w0005", "arxiv": null, "access_route": "CORE", "oa_url": \
"https://core.example/w5.pdf"}
{"id": "W0006", "status": "inc", "code": "I1", "title": "Title of W0006", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.1/w0006", "arxiv": null, "access_route": "none found", "oa_url": null}
{"id": "W0007", "status": "inc", "code": "I1", "title": "Title of W0007", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.2139/ssrn.7777777", "arxiv": null, "try_first": "SSRN (free account): \
https://doi.org/10.2139/ssrn.7777777", "access_route": "none found", "oa_url": null}
{"id": "W0008", "status": "inc", "code": "I1", "title": "Title of W0008", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.1/w0008", "arxiv": null, "access_route": "Unpaywall (publisher)", \
"oa_url": "https://publisher.example/w8.pdf"}
{"id": "W0009", "status": "exc", "code": "E1", "title": "Title of W0009", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.1/w0009", "arxiv": null}
{"id": "W0010", "status": "inc", "code": "I1", "title": "Only in CORE", "year": 2025, "authors": ["Ada \
Lovelace"], "doi": null, "arxiv": null, "access_route": "CORE", "oa_url": \
"https://core.example/only.pdf"}
{"id": "W0011", "status": "inc", "code": "I1", "title": "Title of W0011", "year": 2025, "authors": \
["Ada Lovelace"], "doi": "10.1/w0011", "arxiv": null, "access_route": "none found", "oa_url": null}
""")


if __name__ == "__main__":
    unittest.main()
