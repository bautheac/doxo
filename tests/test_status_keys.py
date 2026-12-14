"""`doxo status` names the credentials the next command is missing, and how to set them.

The researcher who has never run a stage does not know which key it stops for, and finds out only when the run ends
before it asks anything. The report already names the one step to run next; this names what that step still waits
on, so the keys are set before the run rather than after it stops (bautheac/doxo#154, story 59).

Two things make the line worth printing, and both are proved on every run here through `test_status.status`, the
helper the report's own tests use: the command still asks no **Source** and writes no file, and it still prints no
value -- a missing key is named, and a key that is set is not named at all.

Which names belong to which command is not restated here. The line is read back against the names that command's
own `--help` gives, and against what the run has and has not set, so the report cannot invent a credential, claim
one for a stage that stops without it, or flatten the difference between the two places a key comes from.
"""
import contextlib, os, unittest

import test_status
from fake_network import ENV, credentials_home, offline, run_doxo, throwaway_review, write
from test_credentials import SECRET, unset

NAME = test_status.NAME
NEXT, KEYS = test_status.NEXT, "  missing keys: "

# One Search of the flow, and the files that put it there. Each rung adds what the stage before it writes, so
# `doxo status` names the rung asked for as its one next step; the rows are the shape each stage's own file holds.
RECORDS = [{"source": "openalex", "query": "Q1", "title": "One", "doi": "10.1/one", "arxiv": None}]
WORKS = [{"id": "W0001", "title": "One work", "doi": "10.1/one"}]
LADDER = (
    ("search", ()),
    ("screen", (("records.jsonl", RECORDS), ("works.jsonl", WORKS))),
    ("seeds", (("screening_decisions.txt", "W0001 inc I1\n"),)),
    ("snowball", (("seeds-1.txt", "W0001\n"),)),
    ("add", (("snowball-1.jsonl", []),)),
)


def search_at(case, stage):
    """A throwaway **Review** whose one **Search** is the point in the flow where `doxo status` names `stage`."""
    review = throwaway_review(case, NAME)
    for rung, files in LADDER:
        for name, content in files:
            path = review.search(NAME) / name
            path.write_text(content, encoding="utf-8") if isinstance(content, str) else write(path, content)
        if rung == stage:
            break
    return review


def lines_of(printed, head):
    """The lines of the report starting with `head`, with it stripped."""
    return [line[len(head):] for line in printed.splitlines() if line.startswith(head)]


def commands_named(printed):
    """Every command this report tells a reader to run, as the words that name it.

    A `next:` line is a command followed by its arguments, so the command is its first two words. A keys line
    holds a command inside parentheses, ending where an argument written as a `<placeholder>` begins: `doxo keys
    set <name>` is the command `doxo keys set`, and the name is what the researcher substitutes.
    """
    steps = {tuple(line.split()[:2]) for line in lines_of(printed, NEXT) if line.startswith("doxo ")}
    advice = {tuple(w for w in line.split("run ", 1)[-1].split() if not w.startswith("<"))
              for line in lines_of(printed, KEYS)}
    return steps | {words for words in advice if words[:1] == ("doxo",)}


@contextlib.contextmanager
def set_empty(*names):
    """Run with these variables set to an empty string, as a shell does for `export NAME=`.

    `faked` lays `ENV` over the environment without clearing it, so an empty value goes into that overlay rather
    than into `ENV` itself: a test that asks for a name it has no value for would then read one from a name every
    other run holds empty, and the report's own "no value is printed" loop cannot hold an empty string either.
    """
    held = {name: ENV.pop(name, None) for name in names}
    for name in names:
        os.environ[name] = ""
    try:
        yield
    finally:
        for name, value in held.items():
            os.environ.pop(name, None)
            if value is not None:
                ENV[name] = value


class KeysTheNextCommandWaitsOn(unittest.TestCase):
    """The missing credentials of the recommended step, named, with the command that sets them."""

    def test_a_missing_key_of_the_next_command_is_named_with_the_command_that_sets_it(self):
        """`doxo add` stops without two keys, so the report names both and says how to set each one."""
        review = search_at(self, "add")
        self.assertIn(NEXT + f"doxo add {NAME}", test_status.status(self, review))

        with unset("unpaywall_email", "core_api_key"):
            printed = test_status.status(self, review)

        self.assertEqual(lines_of(printed, KEYS), ["unpaywall_email, core_api_key (run doxo keys set <name>)"])

    def test_a_key_that_is_set_is_not_named(self):
        """Nothing is missing, so the report says nothing about keys rather than printing an empty line."""
        review = search_at(self, "add")

        printed = test_status.status(self, review)

        self.assertNotIn(KEYS, printed)

    def test_only_the_keys_of_the_recommended_command_are_named(self):
        """The keys a later stage waits on are not this step's business, and are not on its line."""
        review = search_at(self, "add")

        with unset("unpaywall_email", "core_api_key", "serpapi_key"):
            printed = test_status.status(self, review)

        self.assertEqual(lines_of(printed, KEYS), ["unpaywall_email, core_api_key (run doxo keys set <name>)"])

    def test_a_stage_that_stops_for_no_key_names_no_key(self):
        """`doxo search` gives up the one **Source** whose key is missing rather than stopping, so it asks for none.

        A fresh **Search** is where a researcher most wants to hear about keys, and the honest answer is that this
        step runs with any, all, or none of them (bautheac/doxo#162): the report sends them to the stage, which
        prints what it skipped and records it in `hits.tsv`.
        """
        review = search_at(self, "search")

        with unset(*ENV):
            printed = test_status.status(self, review)

        self.assertIn(NEXT + f"doxo search {NAME}", printed)
        self.assertEqual(lines_of(printed, KEYS), [])

    def test_every_key_the_report_names_is_one_that_command_asks_for(self):
        """The names come from the stage, so the command's own help has to name each one the report prints.

        A line of this report is an instruction. A credential named for a stage that stops without none would send
        the researcher to set a key that answers nothing, and `doxo <stage> --help` is where the stage says what it
        asks for itself -- the list `tests/test_credentials.py` already binds to the stage's code.
        """
        review = search_at(self, "add")

        with unset("unpaywall_email", "core_api_key", "serpapi_key"):
            printed = test_status.status(self, review)

        words = " ".join(run_doxo(["add", "--help"], serve=offline).printed.split())
        self.assertIn("unpaywall_email", words, "doxo add --help stopped naming the keys it stops for")
        for name in ENV:
            if name in lines_of(printed, KEYS)[0]:
                self.assertIn(name, words, f"doxo status says doxo add waits on {name}, and its help does not")

    def test_the_next_of_the_flow_names_the_keys_it_next_waits_on(self):
        """One rung further, the same line carries that rung's keys instead -- it follows the step, not the Review."""
        review = search_at(self, "snowball")

        with unset("openalex_api_key"):
            printed = test_status.status(self, review)

        self.assertIn(NEXT + f"doxo snowball {NAME} 1 {review.search(NAME) / 'seeds-1.txt'}", printed)
        self.assertEqual(lines_of(printed, KEYS), ["openalex_api_key (run doxo keys set <name>)"])


class HandStepsWaitOnNoKey(unittest.TestCase):
    """The two steps a person does by hand have no command, so they have no key to set either.

    Nothing about screening a **Work** or writing a seed list asks a **Source** anything, so a line naming keys
    would send the researcher to set one for no reason. The line is left off rather than printed empty: an empty
    list is the answer for a command that was asked and already has every key it stops for, and a reader -- or the
    `--json` of bautheac/doxo#175 -- has to be able to tell the two apart.
    """

    def printed_with_no_key_at_all(self, stage):
        review = search_at(self, stage)

        with unset(*ENV):
            printed = test_status.status(self, review)

        self.assertIn(NEXT, printed, "the report recommended no step at all, so it proved nothing")
        return printed

    def test_the_screening_owes_no_key(self):
        """Judging which **Works** to keep is the researcher's, and needs no credential."""
        printed = self.printed_with_no_key_at_all("screen")

        self.assertIn(NEXT + "screen 1 works into", printed)
        self.assertEqual(lines_of(printed, KEYS), [], "a step a person does by hand was given a key to set")

    def test_the_seed_list_owes_no_key(self):
        """Writing the included IDs into `seeds-1.txt` is the second hand step, right before `doxo snowball`."""
        printed = self.printed_with_no_key_at_all("seeds")

        self.assertIn(NEXT + f"write the included ids of {NAME} into", printed)
        self.assertEqual(lines_of(printed, KEYS), [], "a step a person does by hand was given a key to set")


class TwoPlacesAKeyComesFrom(unittest.TestCase):
    """What counts as missing is the credentials module's answer, read rather than worked out again here.

    The environment and the credentials file are not alike, and a report that asked the environment for itself
    would get both of these wrong in opposite directions: a name the environment holds empty is set to what the
    researcher wrote and goes out that way, while a name the file holds blank is a placeholder that still stops the
    stage (ADR 0007, landed for this run by bautheac/doxo#158).
    """

    def test_a_key_the_environment_holds_empty_is_set(self):
        """`export openalex_api_key=` is a choice the researcher made, not a key the report can call missing."""
        review = search_at(self, "snowball")

        with set_empty("openalex_api_key"):
            printed = test_status.status(self, review)

        self.assertEqual(lines_of(printed, KEYS), [], "the report called an empty variable a missing credential")

    def test_a_key_held_by_the_credentials_file_is_set_and_its_value_is_never_printed(self):
        """A key the file holds is a key the stage has, so nothing is printed about it -- least of all its value."""
        review = search_at(self, "snowball")

        with unset("openalex_api_key"), credentials_home(f'openalex_api_key = "{SECRET}"'):
            printed = test_status.status(self, review)

        self.assertEqual(lines_of(printed, KEYS), [])
        self.assertNotIn(SECRET, printed, "doxo status printed the value of a key out of the credentials file")

    def test_a_key_left_blank_in_the_credentials_file_is_still_missing(self):
        """A line a researcher means to fill in is not a key: the stage stops for it, so the report names it."""
        review = search_at(self, "snowball")

        with unset("openalex_api_key"), credentials_home('openalex_api_key = ""'):
            printed = test_status.status(self, review)

        self.assertEqual(lines_of(printed, KEYS), ["openalex_api_key (run doxo keys set <name>)"])


class CommandsTheReportNamesExist(unittest.TestCase):
    """Every command in the report is one this doxo actually offers -- the keys line included.

    `tests/test_status.py` pins that rule for the `next:` line alone, and the line this ticket added names a
    second command -- the one that sets a key. An agent obeys the report, so a command it cannot run is worse than
    no advice at all: the researcher is sent to a `doxo` that answers "no such command", and the report has cost
    them a step rather than saved them one (bautheac/doxo#162). The whole set is asked for, not just checked
    against a list of names, because `doxo keys set` is a command of two words: a stage's `--help` proves its
    subcommand, and an action's proves the action too.
    """

    def test_every_command_the_report_prints_is_one_doxo_has(self):
        named = set()

        for rung, _ in LADDER:
            review = search_at(self, rung)
            with unset(*ENV):
                printed = test_status.status(self, review)
            named |= commands_named(printed)

        self.assertIn(("doxo", "add"), named, "no rung of the flow recommended a stage command")
        self.assertIn(("doxo", "keys", "set"), named, "the keys line named no command to check")
        for words in sorted(named):
            with self.subTest(command=" ".join(words)):
                said, code = run_doxo([*words[1:], "--help"], serve=offline)

                self.assertEqual(code, 0, f"doxo status names {words}, which doxo does not have")
                self.assertTrue(said.splitlines()[0].startswith(f"usage: {' '.join(words)}"),
                                f"doxo status says to run {' '.join(words)}; the command calls itself something "
                                f"else: {said.splitlines()[0]}")


class AReportNotAPolice(unittest.TestCase):
    """A missing key is a fact the report states, and changes nothing about how the report runs."""

    def test_the_report_still_finishes_and_writes_nothing_with_no_key_set_at_all(self):
        review = search_at(self, "add")
        before = test_status.tree(review.root)

        with unset(*ENV):
            printed, code = run_doxo(["status"], review.root, test_status.refused([]))

        self.assertEqual(code, 0, printed)
        self.assertEqual(test_status.tree(review.root), before, "doxo status wrote into the Review")
        self.assertEqual([line for line in printed.splitlines() if not line.startswith(KEYS)], [
            f"{NAME}:", "  stages run: search, dedupe, snowball",
            "  unscreened: 0 works with no line in screening_decisions.txt",
            NEXT + f"doxo add {NAME}"], "a missing key changed a line of the report that is not about keys")
        for name in ("unpaywall_email", "core_api_key"):
            self.assertIn(name, printed)

    def test_a_credentials_file_doxo_cannot_read_stops_the_report_as_it_stops_every_stage(self):
        """Reading the file is the one thing about this line that can stop the run, and it stops loudly.

        Asking whether a key is set is `credentials.state`'s answer, and that module refuses a file it cannot read
        for every caller -- one line naming the file, nothing taken from it, no value printed. The report does the
        same, rather than answering about keys from a file doxo cannot trust. `doxo status` already stops this way
        on a **Review** whose folders are unusable, and it says so before printing, so a stopped run leaves no
        half report behind.
        """
        review = search_at(self, "add")

        with unset("unpaywall_email", "core_api_key"), credentials_home(
                f'unpaywall_email = "{SECRET}"', "not toml at all =="):
            printed, code = run_doxo(["status"], review.root, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("credentials file", printed)
        self.assertNotIn(SECRET, printed, "the stop line quoted part of the file it could not read")
        self.assertEqual(lines_of(printed, NEXT), [], "the report printed part of itself, then stopped")


if __name__ == "__main__":
    unittest.main()
