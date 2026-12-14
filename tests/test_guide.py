"""`doxo guide`: the workflow of the installed version, printed and nothing else.

A **Screener** working beside a researcher, and a researcher starting a **Review**, both begin here, so the
walkthrough ships inside the package (`src/doxo/guide.txt`) rather than as a repository file: an installed
doxo has no docs beside it to read. Every test runs the command the way those readers do and checks what
they see -- the printed text, the exit code, and the two things a guide must never do: ask a **Source**
anything, or write a file.

The guide shows three files, fenced as a reader copies them: `doxo init` writes the first, `doxo new-search`
the second, and an agent **Screener** the third. Those examples are the whole setup step for someone who has
never run doxo, so they are not read as prose here: each is handed back to the command that reads it -- parsed
as TOML, unless `NOT_A_FILE` gives the reason it is a different shape, and run through `doxo screen --accept`
in the case of the agent's draft. A wording check passes a config `doxo` stops on, and a guide that hands out an
unusable `doxo.toml` stops every stage of a **Review** before its first **Search**.
"""
import ast, pathlib, re, tomllib, unittest

from doxo.cli import STAGES, SETUP
from fake_network import ENV, Response, offline, run_doxo, throwaway_review, write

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


# The guide's rule about the two screens, stated once and pinned here the way the input guarantee above is. An
# agent that believed the wrong half of it writes into the person's file and replaces a human judgment with its
# own, which is the one thing this workflow must not let a draft do (bautheac/doxo#181).
AGENT_SCREEN = ("An agent Screener writes its decisions into <search>/screening-agent.txt, never into "
                "screening_decisions.txt.")

# The first line of the guide's example of an agent's draft, and so the reason that example is fenced: a
# screening file is ID, decision and reason code, never TOML (bautheac/doxo#181). The same words in the guide and
# here is the point -- the test below hands that very block back to the command that reads it.
AGENT_LINE = "W0042 inc I1"

# The guide's sentence on the person's own step, pinned the way the rule above is: an agent may screen, but
# reading what it screened and taking those lines into the file the run trusts stays a person's act.
ACCEPT = "The researcher reads the draft and runs `doxo screen --accept <search>`"

# The same boundary from the other side, and the reason #180 reports a waiting acceptance with no words to run:
# whoever reads the guide may be the agent that wrote the draft, and it is the one reader that must not take its
# own judgments into the file `doxo add` trusts (bautheac/doxo#178, story 65).
AGENT_STOPS = "The agent that wrote a draft must not run `doxo screen --accept` on it"

# The Search every run below works on, named the way `Guide.setUp` names its own.
SEARCH = "search-under-test"

# Words the guide puts after `doxo` that name no subcommand: two of its own flags, and the placeholder in
# "`doxo <stage> --help`".
NOT_A_COMMAND = ("--help", "--version", "<stage>")

# Fenced blocks of the guide that are not a file doxo reads, keyed by the block's first line and mapped to
# the reason each is fenced anyway. Anything fenced is parsed as TOML unless it is named here, so a new
# example is checked by default and getting past the check costs a stated reason (#157 built it that way).
NOT_A_FILE = {AGENT_LINE: "a screening file is ID, decision and reason code, not TOML"}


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


class GuideShowsAgentScreening(unittest.TestCase):
    """The guide's section on an agent **Screener**, checked against the commands it tells a reader about.

    An agent runs `doxo guide` before it runs a stage, and screening is the one thing it is asked to do that
    writes a file (bautheac/doxo#154, stories 64-70). So the section is tested the way the two config examples
    above are: not by reading the prose for comfort, but by handing the guide's own fenced block back to
    `doxo screen --accept` and `doxo agreement --agent` and asserting both answer. Two claims need the running:
    an example with the agent's mark in the wrong place is a format doxo refuses rather than records, and a
    command the section names that this doxo has not is advice a reader cannot follow (#179's `--agent` was
    found missing from the base by exactly that check).
    """

    def setUp(self):
        printed, code = run_doxo(["guide"], serve=offline)
        self.assertEqual(code, 0, printed)
        self.printed, self.flat = printed, " ".join(printed.split())

    def draft(self):
        """The guide's fenced example of an agent's screen, exactly as a reader would copy it."""
        shown = [block for block, head in fenced_blocks(self.printed) if head == AGENT_LINE]
        self.assertEqual(len(shown), 1, f"the guide fences {len(shown)} blocks opening with {AGENT_LINE!r}")
        return shown[0] + "\n"

    def screened(self):
        """A **Review** whose one **Search** holds the **Works** the guide names, screened by an agent.

        The draft is the guide's own fenced block, and the **Works** are the IDs it writes, so what the runs
        below exercise is the example rather than a fixture that happens to look like it.
        """
        review = throwaway_review(self, SEARCH)
        folder = review.search(SEARCH)
        draft = self.draft()
        lines = [line for line in draft.splitlines() if line.split()]
        ids = [line.split()[0] for line in lines]
        write(folder / "works.jsonl", [{"id": wid, "title": f"Title of {wid}", "year": 2025} for wid in ids])
        (folder / "screening-agent.txt").write_text(draft)
        return review, folder, lines

    def test_it_says_which_screen_an_agent_writes_and_which_it_never_writes(self):
        self.assertEqual(self.flat.count(AGENT_SCREEN), 1,
                         f"the guide does not state the rule once: {AGENT_SCREEN!r}")

    def test_it_stops_the_agent_that_screened_from_accepting_its_own_draft(self):
        self.assertTrue(AGENT_STOPS in self.flat,
                        f"the guide lets the Screener take its own judgment into the file the run trusts: "
                        f"{AGENT_STOPS!r}")

    def test_the_draft_the_guide_fences_is_one_doxo_accepts(self):
        """A reader who copies the example out and runs the command gets a decision, not a refusal.

        `doxo screen --accept` puts its mark on the last word of a line and refuses one whose third word is
        already that mark, because `doxo add` would read it as the Work's reason code. So an example with the
        words in the wrong order is a guide that hands out a file doxo will not take, and only running the
        command says so.
        """
        review, folder, lines = self.screened()

        printed, code = run_doxo(["screen", "--accept", SEARCH], review.root, serve=offline)

        self.assertEqual(code, 0, f"doxo refused the screening line the guide teaches: {printed}")
        self.assertIn(f"accepted {len(lines)}", printed)
        self.assertEqual((folder / "screening_decisions.txt").read_text().splitlines(),
                         [f"{line} agent" for line in lines],
                         "an accepted line is not the guide's line with the agent's mark after its code")

    def test_the_agreement_report_it_names_answers_over_that_draft(self):
        """`doxo agreement --agent` is not a name in the guide, it is a report a reader gets.

        The guide says it compares the two screens on the **Works** both decided, so a **Search** whose agent
        draft and whose unmarked human lines name the same **Works** has to answer with those counts and a
        figure, and with no `[agreement]` table written -- the sample is the other option's business.
        """
        review, folder, lines = self.screened()
        (folder / "screening_decisions.txt").write_text(
            "".join(" ".join(line.split()[:3]) + "\n" for line in lines))

        printed, code = run_doxo(["agreement", "--agent", SEARCH], review.root, serve=offline)

        self.assertEqual(code, 0, f"doxo agreement --agent did not answer the guide's reader: {printed}")
        self.assertIn(f"both={len(lines)}", printed, f"the report counted the Works of neither screen: {printed}")
        self.assertIn("agreement=", printed)

    def test_the_person_reads_the_draft_and_is_the_one_who_accepts_it(self):
        self.assertTrue(ACCEPT in self.flat,
                        f"the guide never says the researcher reads the draft and accepts it: {ACCEPT!r}")
        self.assertTrue("`doxo agreement --agent <search>`" in self.flat,
                        "the guide never says `doxo agreement --agent` reports how far the two screens agree")

    def invocations(self):
        """Every `doxo ...` the guide prints in code, as the words a reader would type."""
        return [tuple(match.group(1).split()) for match in re.finditer(r"`doxo ([^`]+)`", self.flat)]

    def test_every_invocation_it_prints_in_code_is_one_doxo_offers(self):
        """A reader runs what the guide prints, so every command it puts in code must answer on this doxo.

        The command *word* is not the risk -- a flag is, as #176 found for `doxo status`, whose advice named
        `doxo keys set` and had to be proved as an action of `keys` rather than as the bare name. So each span
        goes to the CLI with its flags in the guide's order, and the help that comes back must be that
        command's own and must offer every flag the guide tells a reader to pass. `doxo agreement --agent
        --help` exits 0 today whether or not the flag is registered, because `--help` answers first: it is the
        printed options, not the exit code, that says whether `--agent` exists.
        """
        for words in self.invocations():
            if words[0] in NOT_A_COMMAND:  # a flag of doxo itself, or the `<stage>` placeholder
                continue
            flags = [word for word in words[1:] if word.startswith("--")]

            said, code = run_doxo([words[0], *flags, "--help"], serve=offline)

            with self.subTest(doxo=" ".join(words)):
                self.assertEqual(code, 0, said)
                self.assertTrue(said.splitlines()[0].startswith(f"usage: doxo {words[0]}"),
                                f"the guide says `doxo {' '.join(words)}` but the command calls itself "
                                f"{said.splitlines()[0]!r}")
                for flag in flags:
                    self.assertIn(flag, said, f"the guide tells a reader to pass {flag} to `doxo {words[0]}`, "
                                              f"which does not offer it")


if __name__ == "__main__":
    unittest.main()
