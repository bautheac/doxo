"""`doxo init`: the **Review** a researcher never writes by hand.

After `uv tool install doxo`, a researcher runs `doxo init` in the folder their research lives in, and that
folder becomes a **Review**: `doxo.toml` is written with the defaults the guide shows and the searches folder
is made, so the first **Search** costs no decisions and no field name looked up (bautheac/doxo#154). Each
test runs the command the way the researcher or their agent does and reads what comes back: the exit code,
the printed lines, and the files on disk.

Two of its promises matter more than the rest, so they are proved rather than described. It never overwrites
a `doxo.toml`, because losing a configured **Review** is the one thing a setup command must not do, and
running it twice is harmless, because a researcher and an agent run it without checking first. And being a
setup command rather than a stage, it asks no **Source** anything, needs no key, and waits for no typed
input, so a first run can never hang.
"""
import tomllib, unittest

from fake_network import ENV, offline, run_doxo, throwaway_review

# The fields a new Review starts with, and the folder name the tests run `doxo init` in. The collection is
# not here: it is the folder's own name, which the test that reads it has to prove rather than assume.
FIELDS = {"format": 1, "searches": "research", "bibliography": "research/references.bib"}
NAME = "Deep Learning Review"


def tree(root):
    """Every file under `root`, by path, as bytes: what a run that writes nothing must leave alone."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def refused(asked):
    """A `serve` that records what doxo asked and then refuses it, as `offline` does.

    A run that reached the network fails twice over: on the list recorded here, and on the assertion
    `offline` raises, so a green run proves nothing was asked even if the list check is removed.
    """
    def serve(request):
        asked.append(request.url)
        return offline(request)
    return serve


def project(case, name=NAME):
    """A bare folder to run `doxo init` in, with no `doxo.toml` in it or above it."""
    review = throwaway_review(case, no_config=True)
    here = review.root / name
    here.mkdir()
    return here


def toml_example(text):
    """The guide's one fenced file starting with a `format` line, as the fields doxo reads from it."""
    blocks, inside, current = [], False, []
    for line in text.splitlines():
        if line.strip() == "```":
            if inside:
                blocks.append(current)
                current = []
            inside = not inside
        elif inside:
            current.append(line)
    shown = [block for block in blocks if block and block[0].startswith("format")]
    assert len(shown) == 1, f"the guide fences {len(shown)} files starting with `format`, expected one"
    return tomllib.loads("\n".join(shown[0]))


class WritesTheReview(unittest.TestCase):
    def test_it_writes_the_four_fields_with_the_defaults_and_the_folder_name(self):
        here = project(self)

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 0, printed)
        written = tomllib.loads((here / "doxo.toml").read_text())
        self.assertEqual({name: value for name, value in written.items() if name != "collection"}, FIELDS)
        self.assertEqual(written["collection"], NAME, "`doxo init` did not name the collection after the folder")

    def test_the_collection_names_whichever_folder_it_ran_in(self):
        here = project(self, "Tidal Marsh Restoration")

        run_doxo(["init"], here, offline)

        self.assertEqual(tomllib.loads((here / "doxo.toml").read_text())["collection"], "Tidal Marsh Restoration")

    def test_it_creates_the_searches_folder_the_config_names(self):
        """Every stage reaches a **Search** through the folder `doxo.toml` names, and `doxo check` stops when
        that folder is not there, so a config pointing at a place that does not exist is no Review at all."""
        here = project(self)

        run_doxo(["init"], here, offline)

        self.assertTrue((here / "research").is_dir())

    def test_a_file_where_the_searches_folder_goes_stops_and_writes_nothing(self):
        """A folder named `research` would make the config point both its searches and its bibliography at a
        file, so the new **Review** would stop on its own paths in `doxo check`. Better one line now."""
        here = project(self)
        (here / "research").write_text("a note, not a folder\n")

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("research", printed)
        self.assertFalse((here / "doxo.toml").exists(), "doxo init wrote a config pointing at a file")
        self.assertEqual((here / "research").read_text(), "a note, not a folder\n", "doxo init overwrote the file")

    def test_it_prints_what_it_created_and_the_next_step(self):
        here = project(self)

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 0, printed)
        words = " ".join(printed.split())
        for expected in ("doxo.toml", "research/", "Deep Learning Review", "doxo guide"):
            self.assertIn(expected, words, f"`doxo init` printed nothing about {expected}")
        self.assertTrue(printed.startswith("created "), f"the run never opens by saying what it made: {printed}")


class LeavesAnExistingReviewAlone(unittest.TestCase):
    """The idempotence contract: `doxo init` is safe to run where a Review already is configured."""

    def test_a_config_that_is_already_here_is_left_as_it_is(self):
        """Not merely left unharmed: its own values, which are not this command's defaults, stay in the file,
        so a researcher's searches folder and collection name survive a run they did not need to make. And the
        run sends them to the guide rather than to `research/`, which this Review does not use: a first Search
        made outside the folder `doxo.toml` names is one no stage can find by name."""
        review = throwaway_review(self, "search-under-test")
        before = review.config.read_text()

        printed, code = run_doxo(["init"], review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual(review.config.read_text(), before, "doxo init rewrote a Review's config")
        words = " ".join(printed.split())
        self.assertIn("already here", words, f"the run never said it changed nothing: {printed}")
        self.assertIn("doxo guide", words, f"the run named no next step: {printed}")
        self.assertNotIn("first Search in research/", words,
                         f"the run pointed a Review of {review.searches} at research/: {printed}")

    def test_running_it_twice_writes_no_second_file(self):
        here = project(self)
        run_doxo(["init"], here, offline)
        before = tree(here)

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual(tree(here), before, "a second `doxo init` changed the Review")


class StopsInsideAnExistingReview(unittest.TestCase):
    """A folder below a **Review**'s config belongs to it, and `doxo init` must not found a second Review."""

    def test_a_subfolder_stops_and_names_the_config_above_it(self):
        """The Review here keeps its Searches in `docs/research`, not the `research` this command would write,
        so the folders the line names can only have come from the config that was found above."""
        review = throwaway_review(self, "search-under-test")
        sub = review.root / "notes"
        sub.mkdir()
        before = tree(review.root)

        printed, code = run_doxo(["init"], sub, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn(str((review.root / "doxo.toml").resolve()), printed,
                      f"the stop line does not name the config above: {printed}")
        self.assertTrue(printed.rstrip().endswith(str(review.root.resolve())),
                        f"the stop line does not send the researcher to the Review's own root: {printed}")
        self.assertIn("wrote nothing", printed, f"the stop line never says it wrote nothing: {printed}")
        self.assertEqual(tree(review.root), before, "doxo init wrote into the Review")
        self.assertFalse((sub / "doxo.toml").exists() or (sub / "research").exists(),
                         "doxo init made files of a second Review below the first")
        for secret in ENV.values():
            self.assertNotIn(secret, printed, "the stop line printed the value of a key")


class TheWrittenConfigIsTheOneDoxoReads(unittest.TestCase):
    """The proof a researcher cannot make by reading the file: `doxo check` opens the Review and finds it well."""

    def test_doxo_check_accepts_the_review_it_created(self):
        here = project(self)
        created, code = run_doxo(["init"], here, offline)
        self.assertEqual(code, 0, created)

        printed, code = run_doxo(["check"], here, offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("search data consistent", printed,
                      f"doxo check did not read the Review as a whole one: {printed}")
        self.assertNotIn("doxo.toml", printed, f"doxo check stopped on the config `doxo init` wrote: {printed}")

    def test_a_folder_name_outside_the_basic_plane_still_gives_a_review_doxo_reads(self):
        """A researcher names their own folder, and an emoji or a rare character in that name is a collection
        name all the same. Quoting it as a JSON surrogate pair writes a `doxo.toml` that TOML refuses, so the
        run would report a Review that every stage then stops on, and rerunning init would leave the broken
        file as it is."""
        here = project(self, "Review \U0001f52c")

        created, code = run_doxo(["init"], here, offline)
        self.assertEqual(code, 0, created)
        self.assertEqual(tomllib.loads((here / "doxo.toml").read_text())["collection"], "Review \U0001f52c")

        printed, code = run_doxo(["check"], here, offline)

        self.assertEqual(code, 0, printed)

    def test_a_folder_name_holding_del_still_gives_a_review_doxo_reads(self):
        """DEL is the one control character `json.dumps` leaves raw and `tomllib` refuses, and a folder name is
        a value this command has no say in: a project called `a<DEL>b` ended with a run saying the Review was
        created and a `doxo.toml` that stops every stage on it. The standing rule of CARRY.md C48 is that every
        writer of a config in this package escapes DEL as well as the controls below it, and `doxo new-search`
        already learned it the hard way."""
        here = project(self, "Marsh\x7fRestoration")

        created, code = run_doxo(["init"], here, offline)
        self.assertEqual(code, 0, created)
        self.assertEqual(tomllib.loads((here / "doxo.toml").read_text())["collection"], "Marsh\x7fRestoration")
        self.assertNotIn("\x7f", (here / "doxo.toml").read_text(), "the config holds a raw DEL")

        printed, code = run_doxo(["check"], here, offline)

        self.assertEqual(code, 0, printed)


class AsksNothingSendsNothing(unittest.TestCase):
    def test_it_reaches_no_source_and_holds_no_key_value(self):
        here = project(self)
        asked = []

        printed, code = run_doxo(["init"], here, refused(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, [], "doxo init asked a source")
        written = (here / "doxo.toml").read_text()
        for secret in ENV.values():
            self.assertNotIn(secret, printed, "doxo init printed the value of a key")
            self.assertNotIn(secret, written, "doxo init wrote the value of a key into the Review")

    def test_it_waits_for_no_input(self):
        """One doxo command reads a line you type, `doxo keys set`: it never asks for it, and it fails the
        same way whether input exists or not. `doxo init` is not that command, and one that waited here would
        hang the researcher's first run and any agent's: `run_doxo` hands every run an empty standard input, so
        an `input()` in this command would raise rather than go unanswered."""
        here = project(self)

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 0, printed)
        self.assertTrue((here / "doxo.toml").is_file())


class ItsPlaceInTheCommand(unittest.TestCase):
    def test_its_help_says_a_second_run_changes_nothing(self):
        printed, code = run_doxo(["init", "--help"], serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("usage: doxo init [-h]", printed)
        self.assertIn("already has a doxo.toml is left as it is", " ".join(printed.split()))

    def test_it_writes_the_fields_and_defaults_the_guide_shows(self):
        """`doxo guide` and `doxo init` are the two places a first **Review**'s config is stated, one in prose
        the researcher reads and one in the file the command writes. Two shapes there is one bug: copying the
        guide, or running init, would leave a **Review** the other does not describe (bautheac/doxo#154)."""
        here = project(self)
        run_doxo(["init"], here, offline)

        written = tomllib.loads((here / "doxo.toml").read_text())
        guide, code = run_doxo(["guide"], serve=offline)
        self.assertEqual(code, 0, guide)
        shown = toml_example(guide)

        self.assertEqual(sorted(written), sorted(shown),
                         f"`doxo init` writes {sorted(written)}, the guide shows {sorted(shown)}")
        for name in ("format", "searches", "bibliography"):
            self.assertEqual(written[name], shown[name],
                             f"`doxo init` and doxo guide disagree on {name}: {written[name]!r} "
                             f"against {shown[name]!r}")


if __name__ == "__main__":
    unittest.main()
