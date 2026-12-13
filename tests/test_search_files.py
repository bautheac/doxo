"""Which folders `doxo search_files` counts as the **Searches** of a Review (bautheac/doxo#113).

`search_files` is a module the stages share, not a stage: no `doxo` command runs it, so there is no
command to drive here, and the rule it owns -- which Searches one is read with -- is what these tests
call directly. `doxo.review` is reached the same way for the half of the rule that lives there,
`Review.all_searches()`, which is what the answer is asked to agree with. The stages that call
`searches()` are proved running whole by `tests/test_several_searches.py` and `tests/test_merged_works.py`.
"""
import importlib, inspect, os, unittest

from fake_network import throwaway_review

search_files = importlib.import_module("doxo.search_files")
review_module = importlib.import_module("doxo.review")


def folders(listed):
    """These Search folders as the strings a caller meets, so a folder named by a Path and the same
    folder named by text are taken for the one folder they are."""
    return [os.path.abspath(os.fspath(folder)) for folder in listed]


class OneRuleForWhatASearchFolderIs(unittest.TestCase):
    """`search_name.names` is the one rule for what a **Search** folder is, and `searches()` asks it.

    `searches()` used to glob the `search-*` folders beside the given Search instead, so the package held
    a second copy of the rule: a folder one of the two counts and the other does not leaves `doxo add`
    reading a Search no other command will agree to name. The two rules answer the same folders today, so
    no call can tell them apart -- which is why this reads the function's own source, and why the tests
    below pin the answering rather than the asking.
    """

    def test_searches_holds_no_glob_of_its_own(self):
        self.assertNotIn("glob", inspect.getsource(search_files.searches))


class TheSearchesBesideAGivenSearch(unittest.TestCase):
    """`searches()` answers with the Review's own Searches, and with nothing else in the folder."""

    def setUp(self):
        self.review = throwaway_review(self, "search-2026-12-09", "search-2026-12-10", "search-2026-12-11")
        self.searches = self.review.searches
        self.all = review_module.read(self.review.config).all_searches()
        self.held = folders(self.all)
        # Neither of these is a Search, and neither is a works file either: one is a folder with another
        # name, the other a file whose name does start with `search-`.
        (self.searches / "notes").mkdir()
        (self.searches / "search-x.txt").write_text("a file, not a Search\n")

    def test_asked_with_any_one_search_it_gives_the_review_s_own_searches_in_the_same_order(self):
        """One rule decides what a Search folder is, so `searches()` cannot count a folder that
        `doxo agreement` refuses to name, nor miss one it names."""
        self.assertEqual(len(self.all), 3, "the Review holds no Searches to compare an answer against")
        for search in self.all:
            with self.subTest(search=os.fspath(search)):
                self.assertEqual(folders(search_files.searches(search)), self.held)

    def test_it_leaves_out_a_folder_that_is_not_a_search_and_a_file_whose_name_is_shaped_like_one(self):
        """`notes` is a folder the searches folder holds that no Review hands a stage, and `search-x.txt`
        is a file whose name does start the way a Search's does: neither is read beside a Search."""
        found = folders(search_files.searches(self.review.search("search-2026-12-10")))

        self.assertNotIn(os.path.abspath(self.searches / "notes"), found)
        self.assertNotIn(os.path.abspath(self.searches / "search-x.txt"), found)

    def test_the_search_it_was_given_comes_back_as_the_value_it_was_given_as(self):
        """`doxo kept_rows` and `doxo shortlist` take the given Search out of the answer by comparing it
        with `==` to their own argument. An answer normalised into a folder of its own making matches
        nothing, so a Search's own rows start counting as another's, and a rerun hands out wrong IDs.
        """
        given = self.review.search("search-2026-12-10")

        found = search_files.searches(given)

        self.assertTrue(any(folder is given for folder in found),
                        "the given Search came back normalised, so `==` against it answers false")
        self.assertEqual(found.count(given), 1, "the given Search is in the answer twice over")

    def test_a_search_handed_over_as_text_is_the_one_the_caller_gave_and_is_listed_once(self):
        """`doxo kept_rows` asks with a folder named as text rather than as a Path, and takes the given
        Search out of the answer the same way."""
        given = os.path.abspath(self.review.search("search-2026-12-10"))

        found = search_files.searches(given)

        self.assertTrue(any(folder is given for folder in found))
        self.assertEqual(folders(found), self.held)

    def test_a_search_named_with_a_trailing_separator_is_still_the_folder_it_names(self):
        """A separator on the end of a path names the folder it names without one: the given Search is
        excluded by the folder it is, not by the exact spelling it arrived in."""
        given = os.path.abspath(self.review.search("search-2026-12-10")) + os.sep

        self.assertEqual(folders(search_files.searches(given)), self.held)

    def test_a_searches_folder_that_is_not_there_yet_holds_no_other_search(self):
        """A fresh Review has no searches folder until `doxo search` makes one. The rule answers nothing
        for a folder it cannot read rather than raising, so a stage asking first meets the one Search it
        was given rather than a traceback."""
        given = self.review.root / "papers" / "search-2027-01-01"

        self.assertEqual(list(search_files.searches(given)), [given])


class FolderNamesThatAreGlobCharacters(unittest.TestCase):
    """A `[` or a `*` in a folder's name is part of the name, and never syntax to read it by.

    The searches folder is a path `doxo.toml` names, and a researcher clones a Review into a folder
    called `review [2026]` as readily as they call one `papers*`. Listing a folder's entries has no
    pattern to misread, which is what the stages lost before #14: see `tests/test_add.py` and
    `tests/test_agreement.py` for the same trap read through a whole stage.
    """

    def searches_of(self, review):
        """The Searches this Review holds, as the Review itself lists them."""
        return folders(review_module.read(review.config).all_searches())

    def test_a_searches_folder_named_with_brackets_holds_the_searches_it_holds(self):
        review = throwaway_review(self, "search-a", "search-b", searches="papers[2026]")
        held = self.searches_of(review)

        for search in review.search("search-a"), review.search("search-b"):
            with self.subTest(search=os.fspath(search)):
                self.assertEqual(folders(search_files.searches(search)), held)

    def test_a_star_in_a_searches_folder_name_does_not_reach_the_folder_beside_it(self):
        """`papers*` and `papers2` sit side by side, each with a Search of its own: asked inside one,
        the answer holds none of the other, which an unescaped pattern would have read as its own."""
        review = throwaway_review(self, "search-a", searches="papers*")
        beside = review.searches.parent / "papers2" / "search-b"
        beside.mkdir(parents=True)
        held = self.searches_of(review)

        found = folders(search_files.searches(review.search("search-a")))

        self.assertEqual(found, held)
        self.assertNotIn(os.path.abspath(beside), found)

    def test_a_search_folder_whose_own_name_holds_glob_characters_is_listed_by_that_name(self):
        review = throwaway_review(self, "search-a*b", "search-c")

        held = self.searches_of(review)

        self.assertEqual([os.path.basename(folder) for folder in held], ["search-a*b", "search-c"])
        self.assertEqual(folders(search_files.searches(review.search("search-c"))), held)


if __name__ == "__main__":
    unittest.main()
