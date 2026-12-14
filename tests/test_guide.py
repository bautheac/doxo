"""`doxo guide`: the workflow of the installed version, printed and nothing else.

A **Screener** working beside a researcher, and a researcher starting a **Review**, both begin here, so the
walkthrough ships inside the package (`src/doxo/guide.txt`) rather than as a repository file: an installed
doxo has no docs beside it to read. Every test runs the command the way those readers do and checks what
they see -- the printed text, the exit code, and the two things a guide must never do: ask a **Source**
anything, or write a file.

The guide shows two files, fenced as a reader copies them: `doxo init` writes the first and `doxo
new-search` the second. Those examples are the whole setup step for someone who has never run doxo, so
they are not read as prose here: they are parsed, and then handed back to the command that reads them. A
wording check passes a config `doxo` stops on, and a guide that hands out an unusable `doxo.toml` stops
every stage of a **Review** before its first **Search**.
"""
import ast, pathlib, re, tomllib, unittest

from doxo.cli import STAGES, SETUP
from fake_network import ENV, Response, offline, run_doxo, throwaway_review

FENCE = "```"
PACKAGE = pathlib.Path(__file__).resolve().parent.parent / "src" / "doxo"

# The guarantee about typed input, as `src/doxo/guide.txt` states it and as every other place that promises
# it must repeat it (bautheac/doxo#218). It was once "no doxo command waits for typed input", which
# `doxo keys set` made false: the true claim is narrower, so it is written once, checked against the guide
# and against the package below, and copied verbatim wherever a document needs it, so the sites cannot
# drift apart a second time.
INPUT_GUARANTEE = ("One doxo command reads a line you type, `doxo keys set`: it never asks for it, and it "
                   "fails the same way whether input exists or not.")

# The names in a module's syntax tree that mean it takes a line from the caller. Read off the tree, so a
# module whose prose merely talks about standard input does not count: only `keys.py` reads one today.
READS = ("input", "getpass", "stdin")


def reads_typed_input(path):
    """Whether this module's code, and not its comments, takes a line from the researcher."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Attribute) and node.attr in READS:
            return True
        if isinstance(node, ast.Name) and node.id in READS:
            return True
    return False


# Fenced blocks of the guide that are not a file doxo reads, keyed by the block's first line and mapped to
# the reason each is fenced anyway. Anything fenced is parsed as TOML unless it is named here, so a new
# example is checked by default and getting past the check costs a stated reason. #177 and #181 rewrite this
# text: an example of a screening file would be added as
# `"W0042 inc I1": "a screening file is ID, decision and reason code, not TOML"`.
NOT_A_FILE = {}


def fenced_blocks(text):
    """The guide's fenced blocks, in order, each as (its lines joined, its first line)."""
    blocks, inside, current = [], False, []
    for line in text.splitlines():
        if line.strip() == FENCE:
            if inside:
                blocks.append(("\n".join(current), current[0] if current else ""))
                current = []
            inside = not inside
        elif inside:
            current.append(line)
    assert not inside, "the guide opens a code fence and never closes it"
    return blocks


def tree(root):
    """Every file of the Review, by path, as bytes."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def refused(asked):
    """A `serve` that records what doxo asked and then refuses it, so a green run proves nothing was asked."""
    def serve(request):
        asked.append(request.url)
        return offline(request)
    return serve


def empty(request):
    """An answer with nothing found, from any source, so a stage runs to the end of its queries."""
    if "arxiv" in request.url:
        return Response('<feed xmlns="http://www.w3.org/2005/Atom"></feed>')
    return Response({"results": [], "meta": {"count": 0}, "total": 0})


class Guide(unittest.TestCase):
    def setUp(self):
        self.review = throwaway_review(self, "search-under-test")
        self.printed, self.code = run_doxo(["guide"], self.review.root, offline)
        self.assertEqual(self.code, 0, self.printed)

    def test_guide_prints_the_walkthrough_and_exits_zero(self):
        self.assertTrue(self.printed.strip(), "doxo guide printed nothing")
        steps = " ".join(self.printed.split())
        for expected in ("doxo.toml", "search.toml", "screening_decisions.txt", "seeds-1.txt"):
            self.assertIn(expected, steps, f"the walkthrough says nothing about {expected}")

    def test_guide_tells_the_reader_who_sets_keys_and_who_judges(self):
        """A guide an agent reads has to say which steps are the human's, or the agent oversteps them."""
        steps = " ".join(self.printed.split())
        self.assertIn("environment variable", steps, "the walkthrough never says where a key goes")
        for name in ENV:
            self.assertIn(name, steps, f"the walkthrough omits {name}, a key doxo reads from the environment")
        self.assertIn("HUMAN", self.printed, "the walkthrough never marks the steps that are the researcher's own")
        for secret in ENV.values():
            self.assertNotIn(secret, self.printed, "the guide printed the value of a key")

    def test_guide_asks_no_source_and_writes_no_file(self):
        asked = []
        before = tree(self.review.root)

        printed, code = run_doxo(["guide"], self.review.root, refused(asked))

        self.assertEqual(code, 0, printed)
        self.assertEqual(asked, [], "doxo guide asked a source")
        self.assertEqual(tree(self.review.root), before, "doxo guide wrote into the Review")

    def test_guide_prints_before_the_review_exists(self):
        """Reading the guide is the step before writing doxo.toml, so a missing config cannot stop it."""
        bare = throwaway_review(self, no_config=True)
        self.assertFalse(bare.config.exists())

        printed, code = run_doxo(["guide"], bare.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("doxo.toml", printed)

    def test_guide_help_says_the_command_writes_nothing(self):
        printed, code = run_doxo(["guide", "--help"], self.review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("usage: doxo guide [-h]", printed)
        self.assertIn("asks nothing and writes nothing", " ".join(printed.split()))


class GuideStatesTheInputGuarantee(unittest.TestCase):
    """The guide's promise about typed input, checked against the code rather than trusted.

    An agent that believed the old sentence -- no doxo command waits for typed input -- would run
    `doxo keys set` with nothing attached and sit there. The replacement is only honest while one command
    reads a line, so this reads the number off the package rather than off the prose: a future stage that
    starts asking the researcher something reddens it, and so does a guide that rewords the promise in one
    place only (bautheac/doxo#218).
    """

    def setUp(self):
        printed, code = run_doxo(["guide"], serve=offline)
        self.assertEqual(code, 0, printed)
        self.flat = " ".join(printed.split())

    def commands_that_read_a_line(self):
        """The subcommands `doxo` has whose own module reads standard input, named in help order."""
        readers = {path.stem for path in PACKAGE.glob("*.py") if reads_typed_input(path)}
        return [name for name, module, _ in (*STAGES, *SETUP) if module in readers]

    def test_the_guide_promises_the_guarantee_once(self):
        self.assertEqual(self.flat.count(INPUT_GUARANTEE), 1,
                         f"the guide does not state the input guarantee once: {INPUT_GUARANTEE!r}")
        self.assertNotIn("No doxo command waits", self.flat,
                         "the guide is back to claiming that no command reads typed input")

    def test_the_command_it_names_is_the_only_one_that_reads_a_line(self):
        named = sorted({match.group(1) for match in re.finditer(r"reads a line you type, `doxo (\S+)", self.flat)})
        self.assertEqual(named, sorted(self.commands_that_read_a_line()),
                         "the guide's input guarantee names a command that reads no line, or leaves out one "
                         "that does")

    def test_the_other_place_that_promises_it_uses_the_same_words(self):
        """`tests/test_init.py` proves `doxo init` waits for nothing, in prose, beside the guide."""
        held = (pathlib.Path(__file__).resolve().parent / "test_init.py").read_text(encoding="utf-8")
        self.assertIn(INPUT_GUARANTEE, " ".join(held.split()),
                      "test_init.py and the guide no longer promise the same thing about typed input")


class GuideShowsFilesDoxoAccepts(unittest.TestCase):
    """The config files the guide shows are the files doxo reads, checked by reading them.

    `doxo guide` is the setup step for a researcher who has never run doxo, and its examples are the only
    place the shape of `doxo.toml` and `search.toml` is given in full. A wrong field there costs a
    **Review** whose every stage stops on its own config, which is exactly the failure a wording check about
    "did the guide mention doxo.toml" cannot see (bautheac/doxo#154, found by the reviewer bot on the first
    version of this text, where the annotations were not TOML comments).
    """

    def guide(self):
        printed, code = run_doxo(["guide"], serve=offline)
        self.assertEqual(code, 0, printed)
        return printed

    def example(self, starts_with):
        """The guide's one fenced file whose first line starts this way."""
        found = [block for block, head in fenced_blocks(self.guide()) if head.startswith(starts_with)]
        self.assertEqual(len(found), 1, f"the guide shows {len(found)} files starting with {starts_with!r}")
        return found[0]

    def test_every_file_the_guide_shows_parses_as_toml(self):
        blocks = fenced_blocks(self.guide())
        self.assertTrue(blocks, "the guide shows no file for the researcher to write")
        for block, head in blocks:
            if head in NOT_A_FILE:
                continue
            with self.subTest(file=head):
                try:
                    tomllib.loads(block)
                except tomllib.TOMLDecodeError as bad:
                    self.fail(f"the guide's example ({head}) is not TOML, so copying it writes a file doxo "
                              f"cannot read: {bad}")

    def test_the_review_config_the_guide_shows_is_the_one_doxo_reads(self):
        """`doxo.review` parses the config with `tomllib` and refuses a field it does not know, so a wrong
        name in the guide stops every stage of the Review, not only the one the reader was setting up."""
        config = self.example("format")
        review = throwaway_review(self, **tomllib.loads(config))
        review.config.write_text(config)

        printed, code = run_doxo(["check"], review.root, offline)

        self.assertNotIn("doxo.toml", printed, f"doxo stopped on the config the guide shows: {printed}")
        self.assertEqual(code, 0, printed)

    def test_the_search_definition_the_guide_shows_is_the_one_doxo_reads(self):
        """The guide's search.toml goes to `doxo search`, which is the reader of every key in it: a missing
        or renamed key stops the run, and the query families it holds are the ones the sources are asked."""
        asked = []

        def serve(request):
            asked.append(request.url.split("/")[2])
            return empty(request)

        config = self.example("format")
        review = throwaway_review(self, "search-2026-12-14", **tomllib.loads(config))
        (review.search("search-2026-12-14") / "search.toml").write_text(self.example("tag"))

        printed, code = run_doxo(["search", "search-2026-12-14"], review.root, serve)

        self.assertEqual(code, 0, printed)
        self.assertEqual(sorted(set(asked)),
                         sorted(("api.core.ac.uk", "api.openalex.org", "api.semanticscholar.org",
                                 "export.arxiv.org")),
                         "the guide's definition did not put one query to each of the four sources")


if __name__ == "__main__":
    unittest.main()
