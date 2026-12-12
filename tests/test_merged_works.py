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
        self.assertEqual(self.checked(later(), marked=("W0002",)),
                         (["search data consistent: 1 included works"], 0))

    def test_two_judgements_of_one_work_are_reported(self):
        self.assertEqual(self.checked(first(status="exc", code="E1"), later(), marked=()),
                         (["included.jsonl: W0002 is included but is the same work as W0001, which is not"], 1))


if __name__ == "__main__":
    unittest.main()
