"""`doxo keys` reports which credentials are set, run the way a researcher runs it.

A researcher or an agent that wants to know what doxo can read runs `doxo keys` and gets one line per
credential doxo reads: the name, where doxo would read it from -- the environment, the credentials file, or
neither -- and the stages that stop without it (bautheac/doxo#154, stories 18 and 19). The words for the
places are the credentials module's, because the two places do not mean the same thing: a name the environment
holds empty is set, while a name the file holds empty is not (ADR 0007). Every name is listed whether or not a
stage stops for it, so a renamed one cannot leave the report by that door.

No line of the report is a value, which is what makes the command safe to run in front of an agent; no
**Source** is asked; nothing is read from the terminal, so it answers the same with standard input shut as with
a keyboard in front of it. `doxo keys --check` is the same answer for a setup script: it names only the
credentials nothing sets and exits 1, and says the whole thing in one line and exits 0 when there are none. It
reports a state rather than a need -- which names a run actually stops for is the stages column, and `doxo
search` is the stage that gives a **Source** up instead (bautheac/doxo#162).

Each run sits inside `credentials_home`, so the config folder this machine really uses is read by nothing here.
"""
import re
import unittest
from unittest import mock

from fake_network import ENV, assert_stopped, credentials_home, offline, run_doxo, throwaway_review
from test_credentials import assigned, text, unset
from test_keys_set import Terminal, assert_no_value

# A report row is three columns, and a column holds no two spaces together: the places and the stage lists use
# a comma and one space. So a line splits where the padding is.
COLUMNS = re.compile(r"\s{2,}")

# The words the report prints for where a credential comes from, which are the credentials module's.
ENVIRONMENT = "the environment"
FILE = "the credentials file"
NOT_SET = "not set"

# What the report says in the third column for a name no command stops for. Pinned as words rather than read
# from `keys.NO_STAGE`, because a test runs the command instead of importing it.
NO_STAGES = "no stage stops for it"

# Every command `doxo --help` lists -- the stages and the setup commands -- as (subcommand, module), read out of
# `cli.py` the way `doxo keys` reads it, so a command added to either list is covered here too.
COMMANDS = [(command, module) for command, module, _ in
            (*assigned("STAGES", text("cli")), *assigned("SETUP", text("cli")))]


def declared(module):
    """The names one command's own file says it stops without, or none where it declares none."""
    try:
        return assigned("ASKS_WITH", text(module))
    except LookupError:
        return ()


# A value to file under a name, distinct from every ENV value, so a leak out of the file is as visible as a
# leak out of the environment already is (tests/fake_network.py).
STORED = "Rk-47114711"


def listed(printed):
    """The report as one entry per credential: the name, the place, and the stages that stop without it."""
    found = {}
    for line in printed.splitlines():
        columns = COLUMNS.split(line.strip())
        assert len(columns) == 3, f"a report row is three columns: {line!r}"
        found[columns[0]] = columns[1:]
    return found


class TheReport(unittest.TestCase):
    """`doxo keys` with no action: the rows, the words in them, and what they never hold.

    The command is run the way a researcher runs it, in a throwaway config folder, with every request answered
    by a fake that fails the test on sight, and with its standard input shut -- so a run that asked a **Source**
    or waited for a keystroke is caught here rather than on a terminal.
    """

    def test_it_prints_one_row_for_every_credential_doxo_reads(self):
        """One row each for the names doxo reads, whatever the stages happen to declare today.

        The names are the ones a run can look up, not the ones the stage list mentions: a name no stage stops
        for is still a name doxo reads, and a report built from the declarations would drop one in a rename
        with nobody deciding to drop it.
        """
        with credentials_home():
            printed, code = run_doxo(["keys"], serve=offline, stdin=None)

        self.assertEqual(code, 0, printed)
        self.assertEqual(set(listed(printed)), set(ENV), "the report is not every credential doxo reads")
        self.assertEqual(len(printed.splitlines()), len(ENV), "a credential is listed twice or not at all")

    def test_it_says_where_each_credential_is_read_from(self):
        """The four answers, told apart, in the same words the credentials module uses for them.

        Set in the environment, set in the file, set nowhere, and the two blanks that are not the same thing:
        an empty environment variable is a value a **Source** is sent, an empty line in the file is a
        placeholder that leaves the name unset (ADR 0007). A report that said only that a name is set would
        hide both of them.
        """
        cases = (
            ("set in the environment", (), (), {}, "unpaywall_email", ENVIRONMENT),
            ("set in the file", (f'core_api_key = "{STORED}"',), ("core_api_key",), {}, "core_api_key", FILE),
            ("set nowhere", (), ("serpapi_key",), {}, "serpapi_key", NOT_SET),
            ("blank in the file", ('openalex_api_key = ""',), ("openalex_api_key",), {}, "openalex_api_key",
             f"{NOT_SET}, blank in {FILE}"),
            ("set empty in the environment", (), (), {"crossref_mailto": ""}, "crossref_mailto",
             f"{ENVIRONMENT}, set empty"),
        )
        for label, lines, without, holds, name, where in cases:
            with self.subTest(state=label):
                with credentials_home(*lines):
                    with unset(*without):
                        with mock.patch.dict(ENV, holds):
                            printed, code = run_doxo(["keys"], serve=offline, stdin=None)

                self.assertEqual(code, 0, printed)
                self.assertEqual(listed(printed)[name][0], where)

    def test_it_names_the_stages_that_stop_without_it(self):
        """Which runs a missing key costs, read off each stage's own declaration of what it asks with.

        The stages named are the ones that stop for the name, which is not every stage that sends it:
        `doxo search` asks OpenAlex with its key and skips that **Source** when nothing sets it, so it declares
        none and is not named here (bautheac/doxo#162). The column follows the stage order of `doxo --help`, so
        it reads the way the rest of the documents do.
        """
        with credentials_home():
            printed, code = run_doxo(["keys"], serve=offline, stdin=None)

        self.assertEqual(code, 0, printed)
        rows = listed(printed)
        self.assertEqual(rows["openalex_api_key"], [ENVIRONMENT, "snowball, versions"])
        self.assertEqual(rows["unpaywall_email"], [ENVIRONMENT, "add, access"])
        self.assertEqual(rows["crossref_mailto"], [ENVIRONMENT, "expand, bibliography"])

    def test_the_third_column_names_every_command_whose_file_declares_the_name(self):
        """The row is read off the declarations, from both of `doxo --help`'s lists, and says so or says none.

        `ASKS_WITH` is a declaration a command makes about itself, and a setup module makes one too
        (`screen.py`), so a report that walked the stages alone would print "no stage stops for it" beside a name
        a setup command stops for -- the silent wrong answer this command exists to prevent. Built from the files
        rather than from a table here, so a new declaration moves the expectation with it (bautheac/doxo#160).
        """
        with credentials_home():
            printed, code = run_doxo(["keys"], serve=offline, stdin=None)

        self.assertEqual(code, 0, printed)
        rows = listed(printed)
        for name in ENV:
            with self.subTest(credential=name):
                wanted = [command for command, module in COMMANDS if name in declared(module)]
                self.assertEqual(rows[name][1], ", ".join(wanted) if wanted else NO_STAGES,
                                 f"the row for {name} is not the commands that declare it")

    def test_a_name_no_command_stops_for_is_said_so_instead_of_left_out(self):
        """The line a researcher meets on every run, and not in a hypothetical: `zotero_api_url` has no stage.

        `doxo sync` asks the address only where the researcher set one, so it is a name doxo reads that nothing
        stops for, and the report keeps the row and says what the absence means rather than dropping the name.
        Pinning the live row is what keeps a rename from moving it by accident (bautheac/doxo#160).
        """
        with credentials_home():
            printed, code = run_doxo(["keys"], serve=offline, stdin=None)

        self.assertEqual(code, 0, printed)
        self.assertEqual(listed(printed)["zotero_api_url"], [ENVIRONMENT, NO_STAGES])
        self.assertIn(NO_STAGES, printed)

    def test_it_prints_no_value_and_asks_no_source(self):
        """The report is safe to paste, including beside a file that holds a key.

        The row for a name the file holds says the file and never what the file holds, and no value already in
        the environment leaks out through a row either. `offline` answers every request by failing the test, so
        the same run proves the command asks no **Source** and writes nothing.
        """
        with credentials_home(f'serpapi_key = "{STORED}"') as file:
            with unset("serpapi_key"):
                printed, code = run_doxo(["keys"], serve=offline, stdin=None)

            self.assertEqual(code, 0, printed)
            self.assertEqual(listed(printed)["serpapi_key"], [FILE, "versions"], "the row does not name the file")
            assert_no_value(self, printed)
            self.assertNotIn(STORED, printed, "the row quoted what the file holds")
            self.assertEqual(file.read_text(), f'serpapi_key = "{STORED}"\n', "the report rewrote the file")

    def test_it_runs_in_any_folder_and_needs_no_Review(self):
        """Nothing here reads a **Review**, so the report answers outside one and inside one the same.

        A researcher sets keys before `doxo init` has made a **Review**, and an agent runs the report to decide
        what to ask for; a command that stopped for a missing `doxo.toml` would be useless at that moment.
        """
        with credentials_home():
            outside, before = run_doxo(["keys"], serve=offline, stdin=None)
            review = throwaway_review(self, "search-2026-12-14")
            inside, after = run_doxo(["keys"], review.root, serve=offline, stdin=None)

        self.assertEqual((before, after), (0, 0))
        self.assertEqual(outside, inside, "the report changed with the folder it ran in")

    def test_keys_help_names_the_report_and_the_check(self):
        """A researcher who only reads `doxo keys --help` learns that the command reports before it stores.

        The help is the discovery path for a setup command, and `--check` is the part an agent or a script needs
        to find without reading the reference.
        """
        printed, code = run_doxo(["keys", "--help"], serve=offline)

        self.assertEqual(code, 0, printed)
        self.assertIn("--check", printed)
        self.assertIn("nothing sets", " ".join(printed.split()))

        summary, code = run_doxo(["--help"], serve=offline)
        self.assertEqual(code, 0, summary)
        self.assertIn("report which credentials are set", " ".join(summary.split()),
                      "the one line doxo --help prints for keys still says it only stores")


class CheckingForSetup(unittest.TestCase):
    """`doxo keys --check`, the answer a setup script can branch on.

    The exit code reads the states, not a rule of this command's own about which names a run needs: `--check`
    says which credentials nothing sets, and a script that cares which stages that costs reads the same rows.
    """

    def test_it_names_only_the_credentials_nothing_sets_and_exits_1(self):
        """The two names a run cannot read, and none of the seven it can."""
        with credentials_home() as file:
            with unset("serpapi_key", "unpaywall_email"):
                printed, code = run_doxo(["keys", "--check"], serve=offline, stdin=None)

        self.assertEqual(code, 1, printed)
        self.assertEqual(set(listed(printed)), {"serpapi_key", "unpaywall_email"}, printed)
        assert_no_value(self, printed)
        self.assertFalse(file.exists(), "the report wrote the credentials file")

    def test_a_name_the_file_holds_blank_counts_as_unset_while_an_empty_variable_does_not(self):
        """The two blanks, told apart, because a script branches on this one line.

        A line left empty in the file is a placeholder, and a stage stops for it; a variable your shell exports
        empty is the value the launcher said, and a source is sent it (ADR 0007). So only the first is a name
        nothing sets, and `--check` does not send a researcher off to fill in a blank the run does not need.
        """
        with credentials_home('core_api_key = ""'):
            with unset("core_api_key"):
                with mock.patch.dict(ENV, {"unpaywall_email": ""}):
                    printed, code = run_doxo(["keys", "--check"], serve=offline, stdin=None)

        self.assertEqual(code, 1, printed)
        self.assertEqual(set(listed(printed)), {"core_api_key"}, printed)

    def test_it_exits_0_and_says_the_whole_answer_in_one_line_when_every_name_is_set(self):
        """Nothing to report, in the fewest words a script can check: the names are not repeated when none is
        missing, so a reader branches on the code and not on a line count.
        """
        with credentials_home():
            printed, code = run_doxo(["keys", "--check"], serve=offline, stdin=None)

        self.assertEqual(code, 0, printed)
        self.assertEqual(len(printed.splitlines()), 1, printed)
        self.assertIn("set", printed)
        for name in ENV:
            self.assertNotIn(name, printed, "the line for a full set still names the credentials")

    def test_no_form_of_the_report_waits_for_typed_input(self):
        """A terminal in front of neither form, and a read that would fail the test if anything asked.

        `doxo keys set` reads the researcher's key; the report and the check are the same command without that
        half, and a researcher who runs one at a keyboard, or an agent that runs it with a pty attached, gets an
        answer instead of a question nobody told it to expect.
        """
        for argv in (["keys"], ["keys", "--check"]):
            with self.subTest(argv=" ".join(argv)):
                with credentials_home():
                    with mock.patch("getpass.getpass", side_effect=AssertionError("the report asked")):
                        printed, code = run_doxo(argv, serve=offline, stdin=Terminal())

                self.assertIn(code, (0, 1), printed)
                self.assertNotIn("Traceback", printed)
                assert_no_value(self, printed)


class RefusingWithoutRepeating(unittest.TestCase):
    """The words a researcher can put where an action goes, and what the command says back.

    argparse answers a word it has no action for by printing that word, which is right for a typo and wrong for
    the other thing that lands there: a key copied out of a log, or a name typed by someone who expects
    `doxo keys <name>` to work the way a longer command would (bautheac/doxo#159 learned the same lesson one slot
    later). So the word is turned away in a line written here, which quotes nothing, and tells the reader what the
    command does take. The same holds for a credentials file the command cannot read: it names the file, and
    quotes nothing out of it.
    """

    def test_a_word_that_is_no_action_is_refused_without_being_repeated(self):
        for label, word in (("a key", ENV["core_api_key"]), ("a credential name", "core_api_key"),
                            ("a guessed verb", "list")):
            with self.subTest(word=label):
                with credentials_home() as file:
                    printed, code = run_doxo(["keys", word], serve=offline, stdin=None)

                self.assertEqual(code, 2, printed)
                self.assertNotIn(ENV["core_api_key"], printed, "the refusal repeated what was given")
                self.assertNotIn("invalid choice", printed, "argparse echoed the word it refused")
                self.assertIn("no action of that name", printed)
                self.assertIn("--check", printed, "the refusal does not say what the command takes")
                self.assertFalse(file.exists(), "the refusal wrote the credentials file")

    def test_an_option_written_with_a_key_after_the_equals_is_refused_without_being_repeated(self):
        """The one misuse that reaches the parser, and the one line argparse answers it with: the key, printed.

        `--check` takes no value, so `--check=<key>` is not read as one, and argparse says so by naming the word
        it threw away -- `argument --check: ignored explicit argument '<key>'` on stderr, in the transcript, in
        the shell's scrollback and in an agent's context. A researcher with an older habit writes exactly that,
        because a longer command would have taken the value there. The abbreviation `--c=`, the help flag `-h=`,
        and the same attached to the `set` action's own `--help` all reach the same line, so every word of that
        shape goes before the parse, answered by words written here (bautheac/doxo#222, doxo#226).
        """
        for label, words in (("the check option", ["keys", f"--check={STORED}"]),
                             ("its abbreviation", ["keys", f"--c={STORED}"]),
                             ("the help flag", ["keys", f"-h={STORED}"]),
                             ("the set action's help", ["keys", "set", f"--help={STORED}", "core_api_key"]),
                             ("a bare assignment", ["keys", "set", "core_api_key", f"--={STORED}"])):
            with self.subTest(given=label):
                with credentials_home(f'serpapi_key = "{ENV["serpapi_key"]}"') as file:
                    printed, code = run_doxo(words, serve=offline, stdin=None)

                    self.assertEqual(code, 2, printed)
                    self.assertNotIn("ignored explicit argument", printed, "argparse echoed what stood after `=`")
                    self.assertNotIn(STORED, printed, "the refusal repeated the key it was given")
                    assert_no_value(self, printed)
                    self.assertIn("--check", printed, "the refusal does not say what the command takes")
                    self.assertEqual(file.read_text(), f'serpapi_key = "{ENV["serpapi_key"]}"\n',
                                     "the refusal wrote the credentials file")

    def test_a_flag_doxo_keys_does_not_have_is_refused_without_being_repeated(self):
        with credentials_home() as file:
            printed, code = run_doxo(["keys", f"--value={ENV['core_api_key']}"], serve=offline, stdin=None)

        self.assertEqual(code, 2, printed)
        self.assertNotIn(ENV["core_api_key"], printed, "the refusal repeated what was given")
        self.assertFalse(file.exists(), "the refusal wrote the credentials file")

    def test_check_reports_and_takes_no_action_of_its_own(self):
        """`--check` beside `set` is a contradiction, and the run answers it without storing anything.

        Either order, because a script grows words onto a command from whichever end reads shorter: the key on
        the standard input is not taken, and the file that would hold it is not made.
        """
        for argv in (["keys", "--check", "set", "core_api_key"], ["keys", "set", "core_api_key", "--check"]):
            with self.subTest(argv=" ".join(argv)):
                with credentials_home() as file:
                    printed, code = run_doxo(argv, serve=offline, stdin=STORED)

                self.assertEqual(code, 2, printed)
                self.assertNotIn(STORED, printed)
                self.assertFalse(file.exists(), "the command stored a key while refusing the combination")

    def test_the_broken_file_stops_the_report_in_one_line_that_names_it_and_no_value(self):
        """A file doxo cannot read is worth stopping for, and the stop line is the credentials module's.

        The report reads that file for every name the environment does not hold, so it is the command that a
        researcher meets the mistake with: it names the file and the line, says nothing was written, and quotes
        neither the value on the broken line nor any other. Every name here is still set in the environment, so
        the only thing that makes the run answer at all is that the file is read once for its own sake -- which
        is what `preflight` is for, and what a stage that stops for no key reaches for too.
        """
        for label, lines, word in (("not TOML", ('core_api_key = "unclosed',), "is not TOML"),
                                   ("a name held as a number", ("core_api_key = 4711",), "other than text")):
            with self.subTest(file=label):
                with credentials_home(*lines) as file:
                    assert_stopped(self, ["keys"], None, file, offline, word, stdin=None)
                    assert_stopped(self, ["keys", "--check"], None, file, offline, word, stdin=None)

    def test_the_report_makes_no_file_where_there_is_none(self):
        """Looking is not writing: a run that only reports leaves the config folder as it found it.

        The researcher may run this before ever storing a key, in a home folder doxo has never touched, and on
        a machine where the file does not exist yet the report still answers for all nine names.
        """
        with credentials_home() as file:
            printed, code = run_doxo(["keys"], serve=offline, stdin=None)

            self.assertEqual(code, 0, printed)
            self.assertEqual(len(listed(printed)), len(ENV))
            self.assertFalse(file.exists(), "the report made the credentials file")
            self.assertEqual([other.name for other in file.parent.iterdir()], [],
                             "the report left something in the config folder")


if __name__ == "__main__":
    unittest.main()





