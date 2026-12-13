"""Every reader takes a work and the one merged into it as one work.

W0002 is marked merged into W0001 in works.jsonl. Each test runs a whole `doxo` stage on a
throwaway Review, with the network faked.
"""
import json, shutil, unittest

from fake_network import REVIEW_CONFIG, Library, Response, offline, review_toml, run_doxo, throwaway_review, work, write

TITLE = "Analyst reports written by large language models"
OTHER = "What the preprint of that same paper was called"


def first(**extra):
    return work("W0001", title=TITLE, **extra)


def later(**extra):
    return work("W0002", title=OTHER, **extra)


class Merged(unittest.TestCase):
    """The Search the tests here share: `self.dir`, holding W0002 merged into W0001.

    A stage names a Search rather than a folder, so a test that runs one copies this folder into a
    Review of its own. The helpers below fill in its Shortlist, read it back, and add a held PDF.
    """

    def setUp(self):
        # A Search folder is only ever named from inside a Review, so the staging copy sits in one.
        staged = throwaway_review(self, "search-under-test")
        self.dir = staged.search("search-under-test")
        write(self.dir / "works.jsonl", [
            {"id": "W0001", "title": TITLE, "doi": "10.1/w0001", "arxiv": None, "authors": ["Ada Lovelace"]},
            {"id": "W0002", "title": OTHER, "doi": "10.1/w0002", "arxiv": None, "authors": ["Ada Lovelace"],
             "merged_into": "W0001"}])

    def shortlist(self, *works):
        write(self.dir / "included.jsonl", works)

    def shortlisted(self):
        return [json.loads(l) for l in (self.dir / "included.jsonl").read_text().splitlines()]

    def pdf(self, wid, title):
        (self.dir / "fulltext").mkdir(exist_ok=True)
        (self.dir / "fulltext" / f"{wid}.pdf").write_text(f"%PDF\n{title} Ada Lovelace")


class Adding(Merged):
    """`doxo add` on a Review: a decision on either ID of the merged work gives it one row."""

    SEARCH = "search-2026-12-10"

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in, holding Merged's ids."""
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        write(self.dir / "works.jsonl", [
            {"id": "W0001", "title": TITLE, "doi": "10.1/w0001", "arxiv": None, "authors": ["Ada Lovelace"]},
            {"id": "W0002", "title": OTHER, "doi": "10.1/w0002", "arxiv": None, "authors": ["Ada Lovelace"],
             "merged_into": "W0001"}])

    def add(self):
        def serve(request):
            if "unpaywall" in request.url:
                return Response({"best_oa_location": {"host_type": "repository", "url": "https://repo.example/1"}})
            raise AssertionError(f"unexpected request to {request.url}")

        return run_doxo(["add", self.SEARCH], self.review.root, serve)

    def test_a_decision_on_the_later_id_adds_the_first(self):
        (self.dir / "screening_decisions.txt").write_text("2 inc I1\n")

        self.add()

        self.assertEqual([(w["id"], w["title"]) for w in self.shortlisted()], [("W0001", TITLE)])

    def test_a_work_with_a_row_gets_no_second_one(self):
        self.shortlist(later(access_route="arXiv"))
        (self.dir / "screening_decisions.txt").write_text("1 inc I1\n2 inc I1\n")

        printed, code = self.add()

        self.assertEqual(code, 1, printed)
        self.assertIn("nothing to add", printed)

    def test_decisions_that_disagree_across_the_two_ids_are_printed(self):
        (self.dir / "screening_decisions.txt").write_text("1 exc E1\n2 inc I1\n")

        printed = self.add().printed

        self.assertIn("W0001 and W0002 are one work, screened exc and inc", printed)
        self.assertEqual([w["id"] for w in self.shortlisted()], ["W0001"])


    def test_a_later_id_included_is_not_lost_to_an_exc_on_the_first(self):
        (self.dir / "screening_decisions.txt").write_text("2 inc I1\n1 exc DUP of W0002\n")

        self.add()

        self.assertEqual([(w["id"], w["status"]) for w in self.shortlisted()], [("W0001", "inc")])


class Copies(Merged):
    def test_the_bibliography_holds_the_work_once(self):
        self.shortlist(first(doi=None, arxiv="2501.00001"), later(doi=None, arxiv="2501.00001"))
        # The stage takes no name: the folder Merged.setUp and this test filled it goes into a Review.
        review = throwaway_review(self, self.dir.name)
        shutil.copytree(str(self.dir), str(review.search(self.dir.name)), dirs_exist_ok=True)

        run_doxo(["bibliography"], review.root, offline)

        bib = review.bibliography.read_text()
        self.assertIn("% W0001", bib)
        self.assertNotIn("% W0002", bib)

    def test_the_access_lookup_leaves_the_later_row_alone(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "works.jsonl", [
            {"id": "W0001", "title": TITLE, "doi": "10.1/w0001", "arxiv": None, "authors": ["Ada Lovelace"]},
            {"id": "W0002", "title": OTHER, "doi": "10.1/w0002", "arxiv": None, "authors": ["Ada Lovelace"],
             "merged_into": "W0001"}])
        write(search / "included.jsonl", [first(access_route="arXiv"), later(access_route="none found")])

        run_doxo(["access", "search-2026-12-10"], review.root, offline)

        self.assertEqual([json.loads(l) for l in (search / "included.jsonl").read_text().splitlines()][1],
                         later(access_route="none found"))

    def test_version_hunting_does_not_hunt_the_later_row(self):
        self.shortlist(first(access_route="arXiv"), later(access_route="none found"))
        review = throwaway_review(self, self.dir.name)  # the folder as Merged.setUp and this test made it
        shutil.copytree(str(self.dir), str(review.search(self.dir.name)), dirs_exist_ok=True)

        printed = run_doxo(["versions", self.dir.name], review.root, offline).printed

        self.assertIn("found 0 of 0", printed)

    def test_a_pdf_held_under_the_later_id_is_a_copy_of_the_work(self):
        self.shortlist(first(access_route="none found"))
        self.pdf("W0002", OTHER)
        review = throwaway_review(self, self.dir.name)  # the folder, its shortlist and its held PDF
        shutil.copytree(str(self.dir), str(review.search(self.dir.name)), dirs_exist_ok=True)

        printed = run_doxo(["versions", self.dir.name], review.root, offline).printed

        self.assertIn("found 0 of 0", printed)

    def test_the_inbox_files_nothing_under_the_later_id(self):
        self.shortlist(first(access_route="arXiv"), later(access_route="none found"))
        # The stage takes a Search name, so the files this folder holds go into a Review's Search.
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        for name in ("works.jsonl", "included.jsonl"):
            (search / name).write_bytes((self.dir / name).read_bytes())
        inbox = search / "fulltext" / "inbox"
        inbox.mkdir(parents=True)
        (inbox / "download.pdf").write_text(f"%PDF\n{OTHER} Ada Lovelace")

        run_doxo(["inbox", "search-2026-12-10"], review.root, serve=offline)

        self.assertFalse((search / "fulltext" / "W0002.pdf").exists())


class AnyDescription(Merged):
    """A PDF that shows the work as any of its rows describes it is a copy of the work,
    and is filed under the first work's ID."""

    def inbox(self, title):
        """`doxo inbox` on a Review holding this folder's works and shortlist, with a PDF whose page
        reads as `title` in its inbox. Returns the PDFs left under fulltext/."""
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        for name in ("works.jsonl", "included.jsonl"):
            (search / name).write_bytes((self.dir / name).read_bytes())
        inbox = search / "fulltext" / "inbox"
        inbox.mkdir(parents=True)
        (inbox / "download.pdf").write_text(f"%PDF\n{title} Ada Lovelace")

        run_doxo(["inbox", "search-2026-12-10"], review.root, serve=offline)

        return sorted(p.name for p in (search / "fulltext").glob("*.pdf"))

    def versions(self, title):
        # The hunt names a Search rather than a folder, so this one is copied into a Review of its own
        # to run on: the same rows, the same shortlist.
        review = throwaway_review(self, self.dir.name)
        search = review.search(self.dir.name)
        shutil.copytree(str(self.dir), str(search), dirs_exist_ok=True)

        def serve(request):
            if "openalex" in request.url:
                return Response({"locations": [{"pdf_url": "https://repo.example/paper.pdf"}]})
            if request.url.endswith("/paper.pdf"):
                return Response(f"%PDF\n{title} Ada Lovelace")
            return Response({})

        run_doxo(["versions", self.dir.name], review.root, serve)
        return sorted(p.name for p in (search / "fulltext").glob("*.pdf"))

    def test_the_inbox_takes_the_later_row_s_title(self):
        self.shortlist(first(access_route="none found"))

        self.assertEqual(self.inbox(OTHER), ["W0001.pdf"])

    def test_version_hunting_takes_the_later_row_s_title(self):
        self.shortlist(first(access_route="none found"))

        self.assertEqual(self.versions(OTHER), ["W0001.pdf"])

    def test_the_inbox_files_under_the_first_id_when_only_the_later_row_is_listed(self):
        self.shortlist(later(access_route="none found"))

        self.assertEqual(self.inbox(TITLE), ["W0001.pdf"])

    def test_version_hunting_files_under_the_first_id_when_only_the_later_row_is_listed(self):
        self.shortlist(later(access_route="none found", openalex="W2"))

        self.assertEqual(self.versions(TITLE), ["W0001.pdf"])


class SpeakingRow(Merged):
    """Of two shortlisted rows of one work, the row of the First ID speaks for it, whichever end of
    `included.jsonl` it was written at: `WorkIds.one_per_work` keeps that one and no other."""

    def test_the_bibliography_takes_the_row_of_the_first_id_listed_last(self):
        self.shortlist(later(doi=None, arxiv="2501.00002"), first(doi=None, arxiv="2501.00001"))
        # The stage is given a Review and finds the Search itself, so the folder goes in before it runs.
        review = throwaway_review(self, self.dir.name)
        shutil.copytree(str(self.dir), str(review.search(self.dir.name)), dirs_exist_ok=True)

        run_doxo(["bibliography"], review.root, offline)

        bib = review.bibliography.read_text()
        self.assertIn(f"@misc{{W0001,\n  title = {{{TITLE}}},", bib)
        self.assertNotIn(OTHER, bib)


class LibrarySync(Merged):
    def item(self, library, wid):
        key = library.add_collection("Test")
        library.add_item({"itemType": "journalArticle", "title": "As it was", "extra": f"lit-id: {wid}",
                          "collections": [key]})
        return library

    def sync(self, library):
        # The sync takes no name and reads the collection from doxo.toml, so it runs on a copy of this
        # folder inside a throwaway Review of its own: the same rows, shortlist and held PDF.
        review = throwaway_review(self, self.dir.name, collection="Test")
        shutil.copytree(str(self.dir), str(review.search(self.dir.name)), dirs_exist_ok=True)

        return run_doxo(["sync"], review.root, library).printed

    def test_the_later_row_is_not_added(self):
        self.shortlist(first(access_route="none found"), later(access_route="none found"))
        library = Library()

        self.sync(library)

        self.assertEqual([d["extra"].splitlines()[0] for d in library.items.values()], ["lit-id: W0001"])

    def test_a_work_listed_only_under_its_later_id_is_created_and_followed_under_the_first(self):
        self.shortlist(later(access_route="none found"))
        library = Library()

        self.sync(library)
        self.shortlist({**later(access_route="none found"), "title": "Retitled by the second run"})
        printed = self.sync(library)

        self.assertEqual([(d["extra"].splitlines()[0], d["title"]) for d in library.items.values()],
                         [("lit-id: W0001", "Retitled by the second run")])
        self.assertNotIn("unknown lit-id", printed)

    def test_an_item_under_an_id_no_shortlist_holds_gets_no_pdf_when_the_work_is_on_two_searches(self):
        write(self.dir / "works.jsonl", [
            {"id": "W0001", "title": TITLE, "doi": "10.1/w0001", "arxiv": None, "authors": ["Ada Lovelace"]},
            {"id": "W0002", "title": OTHER, "doi": "10.1/w0002", "arxiv": None, "authors": ["Ada Lovelace"],
             "merged_into": "W0001"},
            {"id": "W0003", "title": "An older record", "doi": None, "arxiv": None, "merged_into": "W0001"}])
        self.shortlist(first(access_route="none found"))
        self.pdf("W0001", TITLE)
        library = self.item(Library(), "W0003")
        review = throwaway_review(self, self.dir.name, "search-other", collection="Test")
        shutil.copytree(str(self.dir), str(review.search(self.dir.name)), dirs_exist_ok=True)
        write(review.search("search-other") / "included.jsonl", [later(access_route="none found")])

        printed = run_doxo(["sync"], review.root, library).printed

        self.assertIn("unknown lit-id W0003: item left as is", printed)
        self.assertEqual([d["filename"] for d in library.items.values() if d.get("md5")], [])

    def test_a_work_the_library_holds_under_the_later_id_is_not_added_again(self):
        self.shortlist(first(access_route="none found"), later(access_route="none found"))
        library = self.item(Library(), "W0002")

        printed = self.sync(library)

        self.assertEqual([d["title"] for d in library.items.values()], ["As it was"])
        self.assertIn("merged work W0002: item left as is", printed)
        self.assertIn("W0001 not added: the library holds it as W0002", printed)

    def test_a_pdf_held_under_the_later_id_is_attached_to_the_first(self):
        self.shortlist(first(access_route="none found"))
        self.pdf("W0002", OTHER)
        library = self.item(Library(), "W0001")

        printed = self.sync(library)

        self.assertIn("pdfs attached 1", printed)


class Seeds(Merged):
    """A seed list may name the later ID: the first work's record is what is looked up."""

    def test_snowball(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "works.jsonl", [
            {"id": "W0001", "title": "Seed", "openalex": "WFIRST", "doi": None},
            {"id": "W0002", "title": "Seed as a preprint", "openalex": None, "doi": None, "merged_into": "W0001"}])
        (search / "seeds-1.txt").write_text("W0002\n")
        asked = []

        def serve(request):
            asked.append(request.url.rsplit("/", 1)[-1])
            return Response({"results": [], "meta": {}})

        printed = run_doxo(["snowball", "search-2026-12-10", "1", str(search / "seeds-1.txt")], review.root,
                           serve).printed

        self.assertIn("WFIRST", asked)
        self.assertIn("unresolved in OpenAlex: []", printed)

    def test_expansion(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "works.jsonl", [
            {"id": "W0001", "title": "The first work", "doi": None, "arxiv": None},
            {"id": "W0035", "title": "A seed since merged", "doi": None, "arxiv": None, "merged_into": "W0001"},
            {"id": "W0047", "title": "Seed two", "doi": None, "arxiv": None},
            {"id": "W1141", "title": "Seed three", "doi": None, "arxiv": None}])
        write(search / "included.jsonl", [])
        asked = []

        def serve(request):
            if request.url.endswith("api.crossref.org/works"):
                return Response({"message": {"items": []}})
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": []})
            asked.append(request.params["query"])
            return Response({}, 404)

        run_doxo(["expand", "search-2026-12-10"], review.root, serve)

        self.assertEqual(asked, ["The first work", "Seed two", "Seed three"])


class SeedMergedElsewhere(Merged):
    def test_a_seed_marked_as_one_with_a_work_the_round_does_not_read_is_still_looked_up(self):
        review = throwaway_review(self, "search-2026-12-10")
        search = review.search("search-2026-12-10")
        write(search / "works.jsonl",
              [{"id": "W0001", "title": "Seed", "openalex": "WSEED", "doi": None, "merged_into": "E-0001"}])
        (search / "seeds-1.txt").write_text("W0001\n")

        printed = run_doxo(["snowball", "search-2026-12-10", "1", str(search / "seeds-1.txt")], review.root,
                           lambda request: Response({"results": [], "meta": {}})).printed

        self.assertIn("unresolved in OpenAlex: []", printed)


class Check(Merged):
    """`doxo check` on a Review built under this Search's folder: what it printed, and its exit code."""

    def checked(self, *works, marked=("W0001",)):
        """The lines the gate printed and the code it exited with, for that shortlist and that bibliography.

        One line per problem with exit 1, or one line counting the included works with exit 0: the shape CI
        reads, which is why the clean cases assert the count line rather than an empty list of problems.
        """
        root = self.dir / "repo"
        search = root / "docs/research/search-x"
        search.mkdir(parents=True)
        (root / "doxo.toml").write_text(review_toml(REVIEW_CONFIG))
        (search / "works.jsonl").write_text((self.dir / "works.jsonl").read_text())
        write(search / "included.jsonl", works)
        (root / "docs/research/references.bib").write_text("".join(
            f"% {w} I1\n@misc{{{w},\n  author = {{Ada Lovelace}}\n}}\n" for w in marked))

        printed, code = run_doxo(["check"], root, serve=offline)
        return printed.splitlines(), code

    def test_the_bibliography_needs_no_entry_for_the_later_row(self):
        self.assertEqual(self.checked(first(), later(doi="10.1/w0001")),
                         (["search data consistent: 1 included works"], 0))

    def test_an_entry_for_the_later_row_is_reported(self):
        self.assertEqual(self.checked(first(), later(), marked=("W0001", "W0002")),
                         (["references.bib: W0002 is not an included work"], 1))

    def test_a_later_row_without_a_first_still_counts(self):
        self.assertEqual(self.checked(later(), marked=("W0001",)),
                         (["search data consistent: 1 included works"], 0))

    def test_two_judgements_of_one_work_are_reported(self):
        self.assertEqual(self.checked(first(status="exc", code="E1"), later(), marked=()),
                         (["included.jsonl: W0002 is included but is the same work as W0001, which is not"], 1))


FINBEN = "FinBen: a holistic financial benchmark for large language models"
FINBEN_ARXIV = "FinBen, as the preprint titled it"


class OneIdPerSearch(unittest.TestCase):
    """A stage that creates a row marks it merged_into the row another file of its Search already
    holds for the same work: by DOI, arXiv ID or source ID, or by the key a lookup finds.

    Each test runs the stage on a throwaway Review with the network faked. The Search has no
    Semantic Scholar seeds, so `doxo expand` asks only what the test answers.
    """

    SEARCH = "search-2026-12-10"

    def setUp(self):
        self.review = throwaway_review(self, self.SEARCH)
        self.dir = self.review.search(self.SEARCH)
        definition = (self.dir / "search.toml").read_text()
        (self.dir / "search.toml").write_text(definition.replace(
            'semantic_scholar_seeds = ["W0035", "W0047", "W1141"]', "semantic_scholar_seeds = []"))
        write(self.dir / "included.jsonl", [])
        self.lookups = []  # what the stage asked Semantic Scholar for by DOI or arXiv ID

    def rows(self, name):
        return [json.loads(line) for line in (self.dir / name).read_text().splitlines()]

    def expand_serving(self, recommended, known_to_s2=None, status=200):
        """Run `doxo expand` where Semantic Scholar recommends `recommended` and, for a lookup, answers
        `known_to_s2` ({"DOI:10.1/x": its answer}) or, if the work is not there, 404."""
        def serve(request):
            if request.url.endswith("api.crossref.org/works"):
                return Response({"message": {"items": []}})
            if request.url.endswith("/papers/"):
                return Response({"recommendedPapers": recommended})
            if "/graph/v1/paper/" in request.url:
                key = request.url.split("/graph/v1/paper/")[1]
                self.lookups.append(key)
                if status != 200:
                    return Response("down", status)
                return Response(known_to_s2[key]) if key in (known_to_s2 or {}) else Response({}, 404)
            raise AssertionError(f"unexpected request to {request.url}")

        return run_doxo(["expand", self.SEARCH], self.review.root, serve)

    def paper(self, paper_id, title, **external):
        return {"paperId": paper_id, "title": title, "year": 2024, "authors": [{"name": "Qianqian Xie"}],
                "externalIds": external, "abstract": "", "venue": ""}

    def test_a_source_id_another_file_holds_marks_the_new_row(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "s2": "abc123", "doi": None}])
        hand = (self.dir / "hand.jsonl").read_bytes()

        printed = self.expand_serving([self.paper("abc123", FINBEN_ARXIV)]).printed

        self.assertEqual([(r["id"], r.get("merged_into")) for r in self.rows("expand.jsonl")], [("E-0001", "H-0001")])
        self.assertIn("E-0001 is the same work as H-0001: both kept, E-0001 marked merged_into", printed)
        self.assertEqual((self.dir / "hand.jsonl").read_bytes(), hand)
        self.assertEqual(self.lookups, [])

    def test_the_earlier_file_wins_then_the_lower_number(self):
        write(self.dir / "works.jsonl", [{"id": "W0009", "title": "Another paper entirely", "s2": "abc123"}])
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "s2": "abc123"}])

        self.expand_serving([self.paper("abc123", FINBEN_ARXIV)])

        self.assertEqual(self.rows("expand.jsonl")[0]["merged_into"], "W0009")

    def test_an_arxiv_doi_is_the_arxiv_id(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": FINBEN, "doi": "10.48550/arxiv.2402.12659"}])
        works = (self.dir / "works.jsonl").read_bytes()

        self.expand_serving([self.paper("s2new", FINBEN_ARXIV, ArXiv="2402.12659")])

        self.assertEqual([r.get("merged_into") for r in self.rows("expand.jsonl")], ["W0001"])
        self.assertEqual((self.dir / "works.jsonl").read_bytes(), works)

    def test_an_arxiv_id_is_the_arxiv_doi_of_the_other_row(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": FINBEN, "arxiv": "2402.12659v2"}])

        self.expand_serving([self.paper("s2new", FINBEN_ARXIV, DOI="10.48550/arXiv.2402.12659")])

        self.assertEqual([r.get("merged_into") for r in self.rows("expand.jsonl")], ["W0001"])

    def test_a_row_of_another_work_is_not_marked(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "s2": "abc123", "doi": "10.1/a"}])

        self.expand_serving([self.paper("other", "A paper about something else altogether", DOI="10.1/b")])

        self.assertNotIn("merged_into", self.rows("expand.jsonl")[0])

    def test_a_lookup_finds_the_doi_of_a_row_that_has_only_an_arxiv_id(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": FINBEN, "doi": "10.52202/079017-3033"}])
        works = (self.dir / "works.jsonl").read_bytes()
        found = {"ARXIV:2402.12659": {"paperId": "s2new", "externalIds": {"DOI": "10.52202/079017-3033",
                                                                         "ArXiv": "2402.12659"}}}

        printed = self.expand_serving([self.paper("s2new", FINBEN_ARXIV, ArXiv="2402.12659")], found).printed

        (row,) = self.rows("expand.jsonl")
        self.assertEqual(row["merged_into"], "W0001")
        self.assertIsNone(row["doi"], "the row keeps its own fields: the found DOI is not written onto it")
        self.assertIn("E-0001 is the same work as W0001", printed)
        self.assertEqual(self.lookups, ["ARXIV:2402.12659"])
        self.assertEqual((self.dir / "works.jsonl").read_bytes(), works)

    def test_a_lookup_finds_the_arxiv_id_of_a_row_that_has_only_a_doi(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN_ARXIV, "arxiv": "2402.12659"}])
        found = {"DOI:10.52202/079017-3033": {"paperId": "s2new", "externalIds": {"ArXiv": "2402.12659"}}}

        self.expand_serving([self.paper("s2new", FINBEN, DOI="10.52202/079017-3033")], found)

        (row,) = self.rows("expand.jsonl")
        self.assertEqual(row["merged_into"], "H-0001")
        self.assertIsNone(row["arxiv"])
        self.assertEqual(self.lookups, ["DOI:10.52202/079017-3033"])

    def test_a_work_semantic_scholar_does_not_know_is_not_marked(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": FINBEN, "doi": "10.52202/079017-3033"}])

        self.expand_serving([self.paper("s2new", FINBEN_ARXIV, ArXiv="2402.12659")])

        self.assertEqual(self.lookups, ["ARXIV:2402.12659"])
        self.assertNotIn("merged_into", self.rows("expand.jsonl")[0])

    def test_no_lookup_where_no_other_row_holds_the_missing_kind_of_key(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": FINBEN, "arxiv": "2401.00001"}])

        self.expand_serving([self.paper("s2new", FINBEN_ARXIV, ArXiv="2402.12659")])

        self.assertEqual(self.lookups, [])

    def test_no_lookup_for_a_row_with_both_keys(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": FINBEN, "doi": "10.1/a"}])

        self.expand_serving([self.paper("s2new", FINBEN_ARXIV, ArXiv="2402.12659", DOI="10.1/b")])

        self.assertEqual(self.lookups, [])

    def test_a_lookup_that_still_fails_stops_the_stage_with_nothing_written(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": FINBEN, "doi": "10.52202/079017-3033"}])
        expand = self.dir / "expand.jsonl"
        write(expand, [{"id": "E-0001", "title": "Kept", "doi": "10.1/kept", "via": []}])
        before = expand.read_bytes()

        printed, code = self.expand_serving([self.paper("s2new", FINBEN_ARXIV, ArXiv="2402.12659")], status=503)

        self.assertEqual(code, 1, printed)
        self.assertIn("Semantic Scholar failed: HTTP 503", printed)
        self.assertIn("expand.jsonl not written", printed)
        self.assertEqual(expand.read_bytes(), before)

    def test_a_rerun_changes_nothing(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": FINBEN, "doi": "10.52202/079017-3033"}])
        found = {"ARXIV:2402.12659": {"paperId": "s2new", "externalIds": {"DOI": "10.52202/079017-3033"}}}
        recommended = [self.paper("s2new", FINBEN_ARXIV, ArXiv="2402.12659")]
        self.expand_serving(recommended, found)
        stored = {p.name: p.read_bytes() for p in self.dir.glob("*.jsonl")}
        self.lookups.clear()

        printed = self.expand_serving(recommended, found).printed

        self.assertEqual({p.name: p.read_bytes() for p in self.dir.glob("*.jsonl")}, stored)
        self.assertEqual(self.lookups, [], "a row that exists is never looked up")
        self.assertNotIn("is the same work as", printed)

    def test_a_row_that_exists_never_gets_merged_into_from_this_rule(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "s2": "abc123"}])
        write(self.dir / "expand.jsonl", [{"id": "E-0001", "title": FINBEN_ARXIV, "s2": "abc123", "via": []}])

        self.expand_serving([self.paper("abc123", FINBEN_ARXIV)])

        self.assertEqual([r["id"] for r in self.rows("expand.jsonl")], ["E-0001"])
        self.assertNotIn("merged_into", self.rows("expand.jsonl")[0])

    def test_a_merged_into_set_by_hand_is_kept(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "s2": "abc123"},
                                        {"id": "H-0002", "title": "Another", "s2": "zzz"}])
        write(self.dir / "expand.jsonl", [{"id": "E-0001", "title": FINBEN_ARXIV, "s2": "abc123",
                                           "merged_into": "H-0002", "via": []}])

        self.expand_serving([self.paper("abc123", FINBEN_ARXIV)])

        self.assertEqual(self.rows("expand.jsonl")[0]["merged_into"], "H-0002")

    def test_dedupe_marks_a_new_work_that_a_hand_row_holds(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "doi": "10.1/finben"}])
        write(self.dir / "records.jsonl", [
            {"source": "openalex", "query": "Q1", "title": FINBEN_ARXIV, "doi": "10.1/FinBen", "arxiv": None,
             "year": 2024, "authors": ["Qianqian Xie"], "abstract": "x"}])

        printed, code = run_doxo(["dedupe", self.SEARCH], self.review.root)

        self.assertEqual(code, 0, printed)
        self.assertEqual([(r["id"], r.get("merged_into")) for r in self.rows("works.jsonl")], [("W0001", "H-0001")])
        self.assertIn("W0001 is the same work as H-0001", printed)

    def test_dedupe_matches_the_keys_of_every_row_the_run_joined_into_one_work(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "doi": "10.1/paper"}])
        found = {"source": "openalex", "query": "Q1", "year": 2024, "authors": ["Qianqian Xie"], "abstract": "x",
                 "openalex": "WSAME", "arxiv": None}
        write(self.dir / "records.jsonl", [
            {**found, "title": "Alpha: the first of two long titles for one work", "doi": None},
            {**found, "title": "Beta: the second of two long titles for one work", "doi": "10.1/paper"}])

        printed, code = run_doxo(["dedupe", self.SEARCH], self.review.root)

        self.assertEqual(code, 0, printed)
        self.assertEqual([(r["id"], r.get("merged_into")) for r in self.rows("works.jsonl")],
                         [("W0001", "H-0001"), ("W0002", "W0001")])

    def test_dedupe_looks_up_the_missing_key_of_a_new_work(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "arxiv": "2402.12659"}])
        write(self.dir / "records.jsonl", [
            {"source": "openalex", "query": "Q1", "title": FINBEN_ARXIV, "doi": "10.52202/079017-3033",
             "arxiv": None, "year": 2024, "authors": ["Qianqian Xie"], "abstract": "x"}])

        def serve(request):
            self.lookups.append(request.url.split("/graph/v1/paper/")[1])
            return Response({"paperId": "p", "externalIds": {"ArXiv": "2402.12659"}})

        run_doxo(["dedupe", self.SEARCH], self.review.root, serve)

        self.assertEqual(self.lookups, ["DOI:10.52202/079017-3033"])
        self.assertEqual([r.get("merged_into") for r in self.rows("works.jsonl")], ["H-0001"])

    def test_dedupe_stops_with_nothing_written_when_a_lookup_fails(self):
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "arxiv": "2402.12659"}])
        write(self.dir / "records.jsonl", [
            {"source": "openalex", "query": "Q1", "title": FINBEN_ARXIV, "doi": "10.52202/079017-3033",
             "arxiv": None, "year": 2024, "authors": ["Qianqian Xie"], "abstract": "x"}])

        printed, code = run_doxo(["dedupe", self.SEARCH], self.review.root, lambda request: Response("down", 500))

        self.assertEqual(code, 1, printed)
        self.assertIn("works.jsonl not written", printed)
        self.assertFalse((self.dir / "works.jsonl").exists())

    def test_snowball_marks_a_new_candidate_that_a_hand_row_holds(self):
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Seed", "openalex": "WSEED"}])
        write(self.dir / "hand.jsonl", [{"id": "H-0001", "title": FINBEN, "openalex": "WCAND"}])
        (self.dir / "seeds-1.txt").write_text("W0001\n")

        def serve(request):
            if request.params.get("select") == "referenced_works":
                return Response({"referenced_works": ["https://openalex.org/WCAND"]})
            if "cites" in request.params.get("filter", ""):
                return Response({"results": [], "meta": {}})
            return Response({"results": [{"id": "https://openalex.org/WCAND", "title": FINBEN_ARXIV,
                                          "publication_year": 2024, "doi": None, "authorships": []}]})

        printed, code = run_doxo(["snowball", self.SEARCH, "1", str(self.dir / "seeds-1.txt")],
                                 self.review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual([(r["id"], r.get("merged_into")) for r in self.rows("snowball-1.jsonl")],
                         [("S1-0001", "H-0001")])


if __name__ == "__main__":
    unittest.main()
