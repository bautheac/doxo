"""`doxo keys set`, run the way a researcher runs it, with the network faked.

A researcher keeps a key by giving doxo one line, not by typing it onto a command line that goes to their
shell history and into their agent's view (bautheac/doxo#154, stories 15-17). `doxo keys set <name>` reads
that one line and writes `name = "value"` into the credentials file doxo already reads, making the file
0600 in a 0700 folder when there is none, replacing an older value for that name and keeping every other
name. A name doxo does not read stops the run and costs nothing, as does a blank: the value that was
refused is not the value that was there before. What a run that stored one prints is a single line naming
the name -- never a value, so its output is safe to paste into a log the way a stage's is.

Each run is isolated by `credentials_home`, which points the config folder at a throwaway one: no test
here reads or writes this machine's own keys. The command stores a credential of the researcher's own, so
none of them needs a **Review** to stand in, and none asks a **Source** anything.
"""
import os
import shutil
import stat
import sys
import tomllib
import unittest
from unittest import mock

from fake_network import ENV, assert_stopped, credentials_home, offline, run_doxo

# A value to store, distinct from every ENV value, so a leak out of the run is as visible as a leak out of
# the environment already is (tests/fake_network.py).
KEY = "Kk-12345678"
OLD = "Kk-11111111"
KEPT = "Ss-87654321"
NEWER = "Kk-55555555"


class Terminal:
    """A standard input that says it is a terminal, so `read_line` takes its no-echo arm.

    `run_doxo` installs whatever it is handed, because a stand-in stream is the only terminal a test suite
    running with its output redirected can have; `getpass` is patched over beside it, since the real one opens
    `/dev/tty`, which this process has no claim on.
    """

    def isatty(self):
        return True


def assert_no_value(case, printed):
    """No credential value stands in what a run printed: neither the one just given nor one already filed.

    `assert_stopped` says this about the environment's values on a run that stops. A run that stores a key has
    to answer to it too, since the line it prints is the one place a stored value could come out.
    """
    for secret in (*ENV.values(), KEY, OLD, KEPT, NEWER):
        case.assertNotIn(secret, printed, "the run printed a credential value")


def mode(path):
    """The bits on `path` itself, never on whatever it points at: a folder, and a key file."""
    return oct(stat.S_IMODE(os.stat(path, follow_symlinks=False).st_mode))


class StoringAKey(unittest.TestCase):
    def test_it_writes_the_line_from_stdin_into_the_credentials_file(self):
        """The file doxo reads holds the name the researcher gave, with the value they pasted."""
        with credentials_home() as file:
            printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=f"{KEY}\n")

            self.assertEqual(code, 0, printed)
            self.assertEqual(tomllib.loads(file.read_text()), {"core_api_key": KEY})
            self.assertIn("core_api_key", printed)

    def test_it_strips_the_line_ending_and_nothing_else(self):
        """One line is the key, its ending taken off: typed, or piped, from either platform's ending.

        A paste that ran onto a second line is not one line, and the credentials module refuses it; the
        ending the line does have is not part of the key.
        """
        for label, given in (("unix", f"{KEY}\n"), ("windows", f"{KEY}\r\n"), ("no ending", KEY)):
            with self.subTest(line=label):
                with credentials_home() as file:
                    printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=given)

                    self.assertEqual(code, 0, printed)
                    self.assertEqual(tomllib.loads(file.read_text()), {"core_api_key": KEY})

    def test_it_makes_the_file_and_its_folder_readable_by_the_researcher_alone(self):
        """0600 for a file that holds keys, in a 0700 folder: no other user of the machine reads either.

        Neither exists when the run starts, so this is the modes of what the command makes, not of what it
        found and tidied.
        """
        with credentials_home() as file:
            shutil.rmtree(file.parent)

            printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=f"{KEY}\n")

            self.assertEqual(code, 0, printed)
            self.assertEqual(mode(file), "0o600")
            self.assertEqual(mode(file.parent), "0o700")

    def test_it_tightens_a_file_and_a_folder_that_were_left_loose(self):
        """The researcher made the file by hand, world-readable: storing one name closes both again.

        This is the mode claim where it actually bites. The folder was created by an editor rather than by
        doxo, and a key file the umask let through at 0644 is one any user on the machine can read, so a run
        that only wrote a new part over it would leave the folder open and say nothing.
        """
        with credentials_home(f'serpapi_key = "{KEPT}"') as file:
            os.chmod(file, 0o644)
            os.chmod(file.parent, 0o755)

            printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=f"{KEY}\n")

            self.assertEqual(code, 0, printed)
            self.assertEqual(mode(file), "0o600")
            self.assertEqual(mode(file.parent), "0o700")
            self.assertEqual(tomllib.loads(file.read_text()), {"serpapi_key": KEPT, "core_api_key": KEY})

    def test_a_umask_that_takes_a_bit_does_not_leave_the_key_file_unwritable(self):
        """The mode is said twice -- asked for at the open, then set on the finished part.

        A umask is allowed to take bits away from the ones doxo asks for, and a key file its owner cannot
        rewrite is worse than the loose one: the next `keys set` would fail on it. So under a mask that
        removes the owner's own write bit, the file that lands still carries 0600.
        """
        with credentials_home() as file:
            held = os.umask(0o200)
            try:
                printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=f"{KEY}\n")
            finally:
                os.umask(held)

            self.assertEqual(code, 0, printed)
            self.assertEqual(mode(file), "0o600")

    def test_two_runs_of_one_name_in_one_process_both_land(self):
        """Rotating twice in a row is two stores, not one that waits forever on the lock of the other.

        The first run takes the sidecar lock and moves the file; the second reads that file back. A lock, a
        descriptor or a part file the first run left behind would turn the second into a refusal, and a
        refusal is the wrong answer for a command nobody ran concurrently.
        """
        with credentials_home() as file:
            first, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=f"{KEY}\n")
            self.assertEqual(code, 0, first)
            second, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=f"{NEWER}\n")

            self.assertEqual(code, 0, f"{first}{second}")
            self.assertEqual(tomllib.loads(file.read_text()), {"core_api_key": NEWER})
            self.assertIn("stored core_api_key", second)

    def test_it_replaces_the_value_and_keeps_every_other_name(self):
        """Rotating a key is the same command: one line changes, the rest of the file stays as written.

        The names the researcher put there by hand and the comment beside one of them are not this command's
        to tidy, and a second line for the name it was given would make the file one doxo stops on.
        """
        with credentials_home(f'core_api_key = "{OLD}"', "# the free one", f'serpapi_key = "{KEPT}"') as file:
            printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=f"{KEY}\n")

            self.assertEqual(code, 0, printed)
            held = file.read_text()
            self.assertEqual(tomllib.loads(held), {"serpapi_key": KEPT, "core_api_key": KEY})
            self.assertIn("# the free one", held, "the run rewrote a line that is not its own")
            self.assertEqual(held.count("serpapi_key"), 1, "the run duplicated a name it was not asked about")
            self.assertEqual(held.count("core_api_key"), 1, "the old value is still in the file too")

    def test_a_value_on_the_command_line_is_refused_without_being_repeated(self):
        """The story is the point, and so is the way the refusal says it: no word of what was typed back.

        A key given as an argument is the mistake an older command tempts, or a line copied out of a log. The
        run turns it away and writes nothing -- and the line that turns it away is written here rather than by
        argparse, because argparse answers an unexpected word by printing it, which would put the key in the
        terminal, the shell log and the transcript: the exact exposure the command exists to close.
        """
        for label, words in (("after the name", ["keys", "set", "core_api_key", KEY]),
                             ("as an option", ["keys", "set", "core_api_key", f"--value={KEY}"]),
                             ("after an equals on a known option", ["keys", "set", f"--help={KEY}",
                                                                   "core_api_key"]),
                             ("after a bare equals", ["keys", "set", "core_api_key", f"--={KEY}"])):
            with self.subTest(given=label):
                with credentials_home() as file:
                    printed, code = run_doxo(words, serve=offline, stdin=f"{OLD}\n")

                    self.assertEqual(code, 2, printed)
                    self.assertNotIn("unrecognized", printed, "argparse echoed the word it refused")
                    self.assertNotIn("ignored explicit argument", printed,
                                     "argparse echoed the value written onto an option it does not take")
                    assert_no_value(self, printed)
                    self.assertFalse(file.exists(), "the command took a value off the command line")

    def test_a_terminal_that_hands_over_no_line_refuses_rather_than_crashing(self):
        """`getpass` raises where a pipe returns nothing, and the answer is the same one line.

        The suite's stdin is a stand-in that is never a terminal, so this is the only thing standing between a
        researcher's Ctrl-D and a traceback: a stream that says `isatty`, and the terminal read failing the way
        the real one does. Delete the guard and this is the test that says so.
        """
        with credentials_home(f'serpapi_key = "{KEPT}"') as file:
            with mock.patch("getpass.getpass", side_effect=EOFError):
                printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=Terminal())

            self.assertEqual(code, 1, printed)
            self.assertNotIn("Traceback", printed)
            self.assertEqual(printed.count("\n"), 1, f"a stop is one line: {printed!r}")
            self.assertIn("empty value", printed, printed)
            assert_no_value(self, printed)
            self.assertEqual(file.read_text(), f'serpapi_key = "{KEPT}"\n', "the refusal wrote")

    def test_the_line_typed_at_a_terminal_is_the_value_that_lands(self):
        """The no-echo read is the arm a researcher at a keyboard uses, so it stores what it returns.

        It is also the only way the suite can reach `read_line`'s terminal branch at all: without this, the
        branch could be deleted and every test here would stay green.
        """
        with credentials_home() as file:
            with mock.patch("getpass.getpass", return_value=KEY):
                printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=Terminal())

            self.assertEqual(code, 0, printed)
            self.assertEqual(tomllib.loads(file.read_text()), {"core_api_key": KEY})
            assert_no_value(self, printed)

    def test_the_terminal_arm_prints_no_question_before_it_takes_the_key(self):
        """The promise is that no branch prints one, and the terminal branch is the only one that could.

        The two tests above hand `getpass` a return value and drop its argument, so a question written into the
        command would print itself onto a researcher's screen and keep this suite green. Here the prompt is kept:
        the stand-in writes whatever it was handed before it returns the key, the way the real read puts a prompt
        out before it waits, so a prompt added to `keys.read_line` reaches the transcript these lines read
        (bautheac/doxo#154, story 15). The real `getpass` cannot simply be called: it opens `/dev/tty`, which
        this machine has, and blocks on a keystroke no test can send -- measured, killed at a two-minute timeout.
        """
        asked = []

        def read(prompt=""):
            asked.append(prompt)
            print(prompt, end="", file=sys.stderr)
            return KEY

        with credentials_home() as file:
            with mock.patch("getpass.getpass", side_effect=read):
                printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=Terminal())

            self.assertEqual(code, 0, printed)
            self.assertEqual(asked, [""], "the command handed the terminal read a question to print")
            self.assertEqual(printed, f"stored core_api_key in {file}\n", f"one line, and no prompt in it: {printed!r}")
            assert_no_value(self, printed)

    def test_a_shut_standard_input_refuses_in_one_line_too(self):
        """The command run with `<&-`: there is no stream, and that is not a crash.

        Nothing to read is the third way to give doxo no key, and it ends where an empty pipe ends -- one line
        naming the file it spared, and nothing written.
        """
        with credentials_home() as file:
            printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=None)

            self.assertEqual(code, 1, printed)
            self.assertNotIn("Traceback", printed, printed)
            self.assertEqual(printed.count("\n"), 1, printed)
            assert_no_value(self, printed)
            self.assertFalse(file.exists(), "a shut descriptor wrote a file")


    def test_the_run_prints_one_line_naming_the_name_and_never_the_value(self):
        """What a researcher keeps of a stored key is one line, and it says which name went in.

        No question stands before it, so the line count is the proof that the command never prompts: what an
        agent reads in a transcript is the confirmation and nothing that looks like an answer.
        """
        with credentials_home(f'serpapi_key = "{KEPT}"') as file:
            printed, code = run_doxo(["keys", "set", "core_api_key"], serve=offline, stdin=f"{KEY}\n")

            self.assertEqual(code, 0, printed)
            self.assertEqual(printed.count("\n"), 1, f"one line, not a prompt and not a report: {printed!r}")
            self.assertIn(file.name, printed, "the line does not say which file the name went into")
            assert_no_value(self, printed)


class RefusingAKey(unittest.TestCase):
    def test_an_unknown_name_stops_and_lists_the_names_doxo_reads(self):
        """A typo is refused with the list, rather than storing a line nothing will ever ask for.

        Every name in the line is one of the credentials the stages ask with, so the answer needs no document
        open beside it. The refused word is not in the line: a name doxo does not read is said to be one, and
        nothing else, because whoever runs the command may have typed a key where the name goes, and the
        refusal is read by a terminal, a shell log and an agent's transcript (bautheac/doxo#222).
        """
        with credentials_home(f'serpapi_key = "{ENV["serpapi_key"]}"') as file:
            assert_stopped(self, ["keys", "set", "openalex_key"], None, file, offline,
                           "doxo has no credential of that name", *ENV, stdin=ENV["core_api_key"])

            printed, _ = run_doxo(["keys", "set", "openalex_key"], serve=offline, stdin=KEY)
            assert_no_value(self, printed)

    def test_a_key_given_in_the_name_position_is_not_printed_back(self):
        """The natural mistake for the older one-argument shape, and the leak the refusal must not be.

        A key passed where the name goes is still an unknown name, so it is still refused and still writes
        nothing. What is asserted here is only that the transcript -- stdout and stderr together, as `run_doxo`
        captures them, since `sys.exit` with a message prints at interpreter exit and a narrower capture sees
        nothing -- carries neither the key nor any other credential.
        """
        for label, given in (("a live-looking key", "SK-LIVE-9988776655"),
                             ("a credential value", ENV["core_api_key"]), ("the value this suite stores", KEY)):
            with self.subTest(given=label):
                with credentials_home(f'serpapi_key = "{KEPT}"') as file:
                    printed, code = run_doxo(["keys", "set", given], serve=offline, stdin=f"{NEWER}\n")

                    self.assertEqual(code, 1, printed)
                    self.assertIn("doxo has no credential of that name", printed)
                    assert_no_value(self, printed)
                    self.assertNotIn(given, printed, "the refusal repeated what it was given")
                    self.assertEqual(file.read_text(), f'serpapi_key = "{KEPT}"\n', "the refusal wrote")

    def test_an_empty_value_stops_and_writes_nothing(self):
        """A blank is a placeholder, not a key, since doxo would read the name as unset: nothing is written."""
        for label, given in (("a blank line", "\n"), ("spaces only", "   \n"), ("no input at all", "")):
            with self.subTest(stdin=label):
                with credentials_home() as file:
                    assert_stopped(self, ["keys", "set", "core_api_key"], None, file, offline, "empty value",
                                   stdin=given)

                    self.assertFalse(file.exists(), "a blank value made the file appear")

    def test_a_value_that_is_not_a_credential_stops_without_writing(self):
        """The command does not re-derive what a credential looks like, so the file layer answers for it.

        What was given is a link, and a link for `openalex_api_key` is a colon and a slash away from a key:
        the refusal names that shape, spares the file, and gives nothing of the value back.
        """
        with credentials_home(f'serpapi_key = "{ENV["serpapi_key"]}"') as file:
            assert_stopped(self, ["keys", "set", "openalex_api_key"], None, file, offline, "colon",
                           stdin=ENV["zotero_api_url"])


if __name__ == "__main__":
    unittest.main()
