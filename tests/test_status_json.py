"""`doxo status --json`: the same report, in the shape an agent acts on.

An agent that reads the text report has to parse sentences: it splits a `next:` line on spaces to get the command,
and a **Review** under a folder with a space in it turns that into the wrong words. `--json` hands it the words
already split, so the quoting bug class cannot come back on the machine-readable path (bautheac/doxo#154, story 58,
CARRY.md C51). The document is versioned by a `format` field, so a reader can tell which shape it holds.

Two facts about the report only survive here, and both are proved below. A step a person does by hand waits on no
credential at all, while a command that needs no key was still asked the question and came up clean: the text
report prints nothing for both, so `null` against `[]` is the only place a reader can tell them apart. And
`next_argv` is carried by the command, never worked out from `todo` -- `todo` can read `clash`, whose command is
`doxo check`.

The shape is `status.Standing`, so the run is tested the way the text one is: through the command, on a throwaway
**Review**, with the network refusing every request. The run must still ask no **Source**, write no file, print no
credential value, and -- because a script is what reads this -- leave no half document behind when it stops.

bautheac/doxo#180 added the eighth field, `unaccepted`: how many lines of the agent **Screener**'s draft no screen
has a decision for. It is the count's only home when the count is zero, because the text report leaves its line out
then. The step that draft waits on is `accept`, and it is written as the third hand step -- a sentence naming
`doxo screen --accept`, `next_argv` empty, `missing_keys` null -- because this document is what an agent acts on,
and an agent that judged the **Works** is not the one that accepts them.
"""
import contextlib, json, pathlib, shlex, shutil, tempfile, unittest
from unittest import mock

import test_status
import test_status_keys
from fake_network import ENV, credentials_home, offline, run_doxo, throwaway_review, write
from test_credentials import SECRET, unset

NAME = test_status.NAME
ROOT = pathlib.Path(__file__).resolve().parent.parent

# The keys of one Search's object, in the order the report holds them. `next_argv` is `Standing.argv`, named for
# what it is the reader wants; every other key is the field's own name.
FIELDS = ("name", "done", "unscreened", "todo", "next", "next_argv", "missing_keys", "unaccepted")

# The two rungs of `test_status_keys.LADDER` a person does by hand, and the three a command answers.
HAND, COMMAND = ("screen", "seeds"), ("search", "snowball", "add")


def document(case, review, *secrets):
    """What `doxo status --json` prints for this **Review**, parsed, and proved safe on the way.

    The contract the text report is held to, checked the way `tests/test_status.py` checks it: a `serve` that
    records and then refuses, the **Review**'s bytes before and after, no credential value printed, and no
    traceback. `secrets` are values planted for this run beside the environment's own, since a JSON dump is
    exactly where an unforeseen field could leak one. Parsing is part of the proof: text beside the document, or
    a document that stops halfway, is not JSON.
    """
    asked = []
    before = test_status.tree(review.root)

    printed, code = run_doxo(["status", "--json"], review.root, test_status.refused(asked))

    case.assertEqual(code, 0, printed)
    case.assertEqual(asked, [], "doxo status --json asked a source")
    case.assertEqual(test_status.tree(review.root), before, "doxo status --json wrote into the Review")
    case.assertNotIn("Traceback", printed)
    for secret in (*ENV.values(), *secrets):
        case.assertNotIn(secret, printed, "doxo status --json printed the value of a key")
    return json.loads(printed)


def entry(case, review, *secrets, name=NAME):
    """One **Search**'s object out of `doxo status --json` for this **Review**."""
    ones = document(case, review, *secrets)["searches"]
    case.assertIn(name, [one["name"] for one in ones], "the report did not list this Search at all")
    return next(one for one in ones if one["name"] == name)


def clashing(case):
    """A **Review** whose **Search** stands in the one state where `todo` names no command: the ID clash.

    `shortlist.needing_copy` stops when one ID names two different **Works** across the **Searches**, and the
    report sends that **Search** to `doxo check` rather than dying on it (docs/reference.md, "Data traps"). So
    `todo` reads `clash` while the step runs `doxo check`: the state that proves the document carries the command
    it was built from instead of words assembled from the step's name (CARRY.md C51).
    """
    review = throwaway_review(case, NAME, "search-b")
    search, other = review.search(NAME), review.search("search-b")
    write(search / "records.jsonl", [{"source": "openalex", "query": "Q1", "title": "One work", "doi": "10.1/one"}])
    write(search / "works.jsonl", [{"id": "W0001", "title": "One work", "doi": "10.1/one"},
                                   {"id": "W0002", "title": "Two work", "doi": "10.1/two"}])
    # Everything before the clash in the flow is settled, so the clash is the step the report lands on.
    (search / test_status.DECISIONS).write_text("W0001 inc I1\nW0002 inc I1\n", encoding="utf-8")
    (search / test_status.SEEDS).write_text("W0001\nW0002\n", encoding="utf-8")
    write(search / "snowball-1.jsonl", [])
    write(search / "expand.jsonl", [])
    write(search / "included.jsonl", [
        {"id": wid, "status": "inc", "code": "I1", "title": title, "doi": doi, "access_route": "arXiv"}
        for wid, title, doi in (("W0001", "One work", "10.1/aaa"), ("W0002", "Two work", "10.1/two"))])
    # The same ID on the two Shortlists, for two works sharing no identifier and no title: one ID, two Works.
    write(other / "included.jsonl", [{"id": "W0001", "status": "inc", "code": "I1", "title": "A different work",
                                     "doi": "10.1/bbb", "access_route": "arXiv"}])
    return review


class TheDocument(unittest.TestCase):
    """One JSON object, versioned, holding one entry per **Search**."""

    def test_the_document_holds_a_format_and_the_searches(self):
        review = test_status_keys.search_at(self, "search")

        said = document(self, review)

        self.assertEqual(sorted(said), ["format", "searches"])
        self.assertEqual(said["format"], 2, "a field was added to the document without raising its version")
        self.assertIs(type(said["format"]), int, "format is the shape's version, not a word about it")
        self.assertIs(type(said["searches"]), list)

    def test_the_format_number_went_up_with_the_field_this_ticket_added(self):
        """Nothing gates the number itself, only that every field is documented, so this test is the gate.

        A reader that acts on `unaccepted` has to be able to tell a doxo that has it from one that does not, and
        the number is how: an added field beside an unchanged version passes every other assertion in this file.
        """
        review = test_status_keys.search_at(self, "search")

        said = document(self, review)

        self.assertEqual(said["format"], 2, "the document still claims the shape of bautheac/doxo#175")
        self.assertIn("unaccepted", said["searches"][0], "the count of accepted-later lines never reached it")

    def test_every_field_of_a_search_is_there_by_name(self):
        review = test_status_keys.search_at(self, "search")

        said = document(self, review)

        self.assertEqual([list(one) for one in said["searches"]], [list(FIELDS)])

    def test_the_search_is_named_as_a_stage_takes_it(self):
        """The folder name, which is what every command in the document then asks for."""
        review = test_status_keys.search_at(self, "search")

        said = document(self, review)

        self.assertEqual([one["name"] for one in said["searches"]], [NAME])

    def test_every_search_of_the_review_is_listed_earliest_first(self):
        review = throwaway_review(self, "search-b", NAME)

        said = document(self, review)

        self.assertEqual([one["name"] for one in said["searches"]], ["search-b", NAME],
                         "the JSON order is not the order the text report prints its Searches in")

    def test_a_review_with_no_search_is_an_empty_list(self):
        """Nothing to report is an empty list, not a sentence: the text says `doxo new-search`, the JSON shape is stable."""
        review = throwaway_review(self)

        said = document(self, review)

        self.assertEqual(said, {"format": 2, "searches": []})


class AFreshSearch(unittest.TestCase):
    """The first point an agent meets the report at: a **Search** with nothing run yet."""

    def test_it_names_the_search_and_the_command_that_starts_it(self):
        review = test_status_keys.search_at(self, "search")

        one = entry(self, review)

        self.assertEqual(one["name"], NAME)
        self.assertEqual(one["done"], [])
        self.assertEqual(one["unscreened"], [])
        self.assertEqual(one["todo"], "search")
        self.assertEqual(one["next"], f"doxo search {NAME}")
        self.assertEqual(one["next_argv"], ["doxo", "search", NAME])

    def test_no_key_is_missing_for_a_stage_that_stops_for_none(self):
        """`doxo search` gives up the **Source** whose key is missing rather than stopping, so it waits on nothing.

        Every key unset is the state a new researcher is really in, and the honest answer is an empty list: the
        step runs with any, all, or none of them (bautheac/doxo#162), which is not the same statement as the one a
        hand step makes.
        """
        review = test_status_keys.search_at(self, "search")

        with unset(*ENV):
            one = entry(self, review)

        self.assertEqual(one["todo"], "search")
        self.assertEqual(one["missing_keys"], [], "a command that stops for no key was not answered with an empty list")


class ASearchAwaitingScreening(unittest.TestCase):
    """The point where the next step belongs to a person, which is the one an agent most needs told."""

    def test_the_works_awaiting_a_decision_are_listed_and_counted_as_the_text_counts_them(self):
        review = test_status_keys.search_at(self, "screen")

        one = entry(self, review)
        said = test_status.status(self, review)

        self.assertEqual(one["unscreened"], ["W0001"])
        self.assertEqual(test_status_keys.lines_of(said, test_status.UNSCREENED),
                         [f"{len(one['unscreened'])} works with no line in {test_status.DECISIONS}"],
                         "the list the document carries is not the works the text report counts")
        self.assertEqual(one["todo"], "screen")
        self.assertEqual(one["done"], ["search", "dedupe"])
        self.assertEqual(test_status_keys.lines_of(said, test_status.RUN), [", ".join(one["done"])])


class KeysTheNextCommandWaitsOn(unittest.TestCase):
    """The second of the ticket's three points: a **Search** whose next stage is short of a key."""

    def test_the_missing_keys_of_the_next_command_are_listed_by_name(self):
        review = test_status_keys.search_at(self, "add")

        with unset("unpaywall_email", "core_api_key"):
            one, said = entry(self, review), test_status.status(self, review)

        self.assertEqual(one["todo"], "add")
        self.assertEqual(one["missing_keys"], ["unpaywall_email", "core_api_key"])
        self.assertEqual([line.split(" (run ")[0] for line in test_status_keys.lines_of(said, "  missing keys: ")],
                         [", ".join(one["missing_keys"])],
                         "the document and the text report name different keys for the same step")

    def test_serpapi_is_listed_for_snowball_only_where_the_review_asks_scholar_who_cites(self):
        """`doxo snowball` stops for serpapi_key only with scholar_cited_by = true, so status says so then alone."""
        for asked, expected in ((True, ["serpapi_key"]), (False, [])):
            review = test_status_keys.search_at(self, "snowball")
            review.config.write_text(review.config.read_text() + f"scholar_cited_by = {str(asked).lower()}\n")

            with unset("serpapi_key"):
                one = entry(self, review)

            self.assertEqual((one["todo"], one["missing_keys"]), ("snowball", expected), asked)

    def test_no_key_is_listed_when_every_key_the_command_stops_for_is_set(self):
        """The other answer a command can give to the question, and the one a researcher works to reach."""
        review = test_status_keys.search_at(self, "add")

        one = entry(self, review)

        self.assertEqual(one["missing_keys"], [])

    def test_a_value_read_from_the_credentials_file_is_never_printed_in_the_document(self):
        """A JSON dump is where a value could come out through a field nobody thought about, so it is checked here.

        The key the file holds is set, so its name drops out of `missing_keys`, and its value appears nowhere in
        what the run printed -- the same claim `tests/test_keys_set.py` makes of the command that writes the file.
        """
        review = test_status_keys.search_at(self, "add")

        with unset("unpaywall_email"), credentials_home(f'core_api_key = "{SECRET}"'):
            one = entry(self, review, SECRET)

        self.assertEqual(one["missing_keys"], ["unpaywall_email"],
                         "a key the credentials file holds was still reported as one to set")


class HandStepsAgainstKeylessCommands(unittest.TestCase):
    """`null` against `[]`: the distinction the text report cannot show, and the document must not collapse.

    A step a person does by hand has no command, so it is never asked what keys it waits on -- `missing_keys` is
    `None` there. A command that stops for no key *was* asked, and answers with nothing missing -- `()`. `main`
    prints its keys line only `if one.missing_keys:`, so both print nothing, and a reader of the text has no way
    to tell them apart. The document is where the difference has to live (bautheac/doxo#176).
    """

    def test_a_step_a_person_does_by_hand_is_null(self):
        for rung in HAND:
            with self.subTest(step=rung):
                review = test_status_keys.search_at(self, rung)

                with unset(*ENV):
                    one = entry(self, review)

                self.assertIs(one["missing_keys"], None,
                              f"the {rung} step has no command, so it was given a list of keys to set")
                self.assertEqual(one["next_argv"], [])

    def test_a_command_that_stops_for_no_key_is_an_empty_list(self):
        """`doxo search` was asked, and came back clean: that is a list, and it is not the hand step's answer."""
        review = test_status_keys.search_at(self, "search")

        with unset(*ENV):
            one = entry(self, review)

        self.assertEqual(one["missing_keys"], [], "a command that was asked came back as though it had not been")

    def test_the_two_are_different_documents_though_the_text_report_prints_both_alike(self):
        """The reason the pair is worth two spellings: nothing on the text side distinguishes them.

        One run of each, read side by side: the keys line is absent from both texts, and the two documents do not
        hold the same thing. Were the report to fold them together -- `list(one.missing_keys or ())` -- the last
        assertion here is what reddens, and it is the assertion a reader of the JSON depends on.
        """
        by_step = {}
        for rung in (*HAND, "search"):
            with self.subTest(step=rung):
                review = test_status_keys.search_at(self, rung)

                with unset(*ENV):
                    one, said = entry(self, review), test_status.status(self, review)

                self.assertEqual(test_status_keys.lines_of(said, "  missing keys: "), [],
                                 "the text report started naming keys for a step with none to name")
                by_step[one["todo"]] = one["missing_keys"]

        self.assertEqual([by_step["screen"], by_step["seeds"]], [None, None])
        self.assertEqual(by_step["search"], [])
        self.assertNotEqual(by_step["screen"], by_step["search"],
                            "the document collapses the hand step and the keyless command into one answer")


class TheCommandIsTheOneToRun(unittest.TestCase):
    """`next_argv` is carried by the command, never worked out from `todo` (CARRY.md C51)."""

    def test_a_command_step_carries_the_words_the_line_splits_into(self):
        for rung in COMMAND:
            with self.subTest(step=rung):
                review = test_status_keys.search_at(self, rung)

                one = entry(self, review)

                self.assertEqual(one["next_argv"], shlex.split(one["next"]),
                                 "the list and the shell line are two different commands")
                self.assertEqual(one["next_argv"][:2], ["doxo", one["todo"]])

    def test_the_clash_step_carries_doxo_check_though_its_todo_names_no_command(self):
        """The one step whose `todo` is not a command: `doxo clash` is not a thing doxo has.

        A renderer that built the words from the step name would print a command the researcher cannot run, which
        is the failure this field exists to keep out of the machine-readable path.
        """
        review = clashing(self)

        one = entry(self, review)

        self.assertEqual(one["todo"], "clash")
        self.assertEqual(one["next"], "doxo check")
        self.assertEqual(one["next_argv"], ["doxo", "check"])
        self.assertEqual(one["missing_keys"], [])

    def test_every_next_argv_names_a_command_this_doxo_has(self):
        """An agent runs this list, so the command at its head has to exist -- across the whole flow.

        Checked by running the help, not against a list of names, the way `tests/test_status_keys.py` checks the
        text report: a step whose words were assembled from `todo` fails here rather than in the researcher's shell.
        """
        named = []
        for rung in (*HAND, *COMMAND):
            named.append(entry(self, test_status_keys.search_at(self, rung))["next_argv"])
        named.append(entry(self, clashing(self))["next_argv"])
        self.assertIn([], named, "no rung of the flow was a hand step, so the run proved nothing")
        for words in [step for step in named if step]:
            with self.subTest(next_argv=" ".join(words)):
                said, code = run_doxo([words[1], "--help"], serve=offline)

                self.assertEqual(code, 0, f"doxo status --json names {words}, which doxo does not have: {said}")

    def test_a_review_folder_with_a_space_in_it_still_holds_the_path_as_one_word(self):
        """The exact shape C51 is about: a path a researcher pastes must not reach the stage cut in two.

        `tests/test_status.py` proves the line round-trips through `shlex.split`; this proves the document never
        needed that split, because the path arrives as one element of a list.
        """
        parent = tempfile.mkdtemp(prefix="My Review ")
        self.addCleanup(shutil.rmtree, parent, True)
        with mock.patch.object(tempfile, "tempdir", parent):
            review = test_status_keys.search_at(self, "snowball")
        self.assertIn(" ", str(review.root), "the Review did not land under a folder with a space")

        one = entry(self, review)

        seeds = str(review.search(NAME) / test_status.SEEDS)
        self.assertEqual(one["next_argv"], ["doxo", "snowball", NAME, "1", seeds])
        self.assertIn(shlex.quote(seeds), one["next"], "the text line lost the quoting the list makes unnecessary")


class AStoppedRunWritesNoDocument(unittest.TestCase):
    """A report that stops leaves nothing half-written, because a script is what reads this.

    `doxo status` reads the credentials file, and #176 pinned that a file doxo cannot use stops the whole report.
    On `--json` that could mean a truncated document a parser dies on -- worse than a clean failure, since the
    premise of the command is that an agent acts on what it prints. So every answer, and every credentials read,
    is taken before the run prints a character, and the document is one write.
    """

    def test_an_unusable_credentials_file_leaves_nothing_to_parse(self):
        """Both ways the file can be unusable, each with a real key standing in it.

        A parse error is the one line in this command's output that names the file, and a message about a broken
        line can carry part of what sits on it, so the planted value is checked for as well: the run must stop
        without quoting what it refused to read.
        """
        for broken in ("not toml at all ==", "serpapi_key = 4711"):
            with self.subTest(credentials_file=broken):
                review = test_status_keys.search_at(self, "add")

                with unset("unpaywall_email", "core_api_key"), credentials_home(f'openalex_api_key = "{SECRET}"',
                                                                                broken):
                    printed, code = run_doxo(["status", "--json"], review.root, test_status.refused([]))

                self.assertEqual(code, 1, printed)
                self.assertIn("credentials file", printed)
                self.assertNotIn(SECRET, printed, "the stop line quoted part of the file it could not read")
                self.assertNotIn("{", printed, "the run began the document and then stopped, leaving it unparseable")
                self.assertNotIn('"format"', printed, "part of the report reached the output")
                with self.assertRaises(json.JSONDecodeError):
                    json.loads(printed)


class TheDocumentIsDocumented(unittest.TestCase):
    """docs/reference.md documents every field, which is the ticket's second acceptance criterion.

    A field nothing names is a field a later ticket renames in peace, and an agent acts on the name. The guard
    reads the emitted keys against the section's own table, so the docs cannot fall behind the report.
    """

    def status_section(self):
        """The `## Status` section of the reference, which is where the shape is written down."""
        text = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
        return text.split("\n## Status\n", 1)[1].split("\n## ", 1)[0]

    def test_every_field_of_the_document_is_named_by_the_reference(self):
        section = self.status_section()

        for field in ("format", "searches", *FIELDS):
            with self.subTest(field=field):
                self.assertIn(f"`{field}`", section,
                              "docs/reference.md's Status section does not document this field")

    def test_the_reference_states_the_null_and_the_empty_list_apart(self):
        """The rule is invisible in the text report, so a reader cannot infer it: it has to be written."""
        section = self.status_section()

        self.assertIn("`null`", section)
        self.assertIn("`[]`", section)

    def test_the_reference_keeps_acceptance_the_researchers_own_act(self):
        """The step goes out as words an agent could run, so only the reference says who may run them.

        `doxo screen --accept` on a draft the same agent wrote would put its own judgment into the file the run
        trusts -- the boundary the draft being a separate file exists to hold (bautheac/doxo#178, story 65). The
        report hands over argv because an agent should never have to quote a path, not because it has agreed to
        the acceptance, so the section has to say which of the two it is.
        """
        section = self.status_section()

        self.assertIn("the researcher's own act", section,
                      "the reference offers the command without saying whose decision running it is")
        self.assertIn("must not run `doxo screen --accept`", section,
                      "nothing stops a reader taking the draft's own author as the one who accepts it")


class TheAgentDraft(unittest.TestCase):
    """The count of agent lines still awaiting acceptance, and the command that takes them up (story 71).

    An agent reading this document acts on it: it runs `next_argv` and reads `unaccepted` as the number of lines
    the **Search** has waiting in `screening-agent.txt`. Both come from one reading of the same files, so they are
    checked against each other and against the text report, which prints the number the other way round -- and
    prints nothing at all when the count is zero, which is the one case only this document states.
    """

    def drafty(self, *lines, stage="screen", parent=None):
        """A **Review** whose one **Search** stands at `stage` and holds an agent screen of these lines."""
        with mock.patch.object(tempfile, "tempdir", parent) if parent else contextlib.nullcontext():
            review = test_status_keys.search_at(self, stage)
        (review.search(NAME) / test_status.AGENT).write_text(
            "".join(f"{line}\n" for line in lines), encoding="utf-8")
        return review

    def test_the_count_of_lines_awaiting_acceptance_is_carried(self):
        review = self.drafty("W0001 inc I1 first pass")

        one, said = entry(self, review), test_status.status(self, review)

        self.assertEqual(one["unaccepted"], 1)
        self.assertEqual(test_status_keys.lines_of(said, test_status.UNACCEPTED),
                         [f"{one['unaccepted']} lines of {test_status.AGENT} no screen has a decision for"],
                         "the document and the text report count different lines")
        self.assertEqual(one["todo"], "accept", "a waiting draft is not the step the document hands over")

    def test_a_search_with_no_draft_carries_zero_instead_of_leaving_the_field_out(self):
        """The text says nothing when nothing waits; the document has to say so, or a reader cannot tell.

        A field present only when it is interesting is a field an agent has to guess about, and guessing wrong
        here means running a command over a file that is not there.
        """
        review = test_status_keys.search_at(self, "screen")

        one, said = entry(self, review), test_status.status(self, review)

        self.assertEqual(one["unaccepted"], 0)
        self.assertEqual(test_status_keys.lines_of(said, test_status.UNACCEPTED), [],
                         "the text report printed a count of nothing")

    def test_the_accept_step_is_a_persons_step_with_nothing_for_a_reader_to_run(self):
        """`next_argv` empty and `missing_keys` null: the document's own signal that a step is not the reader's.

        `doxo screen --accept` is a real command, and this step names it in `next` -- so the pair is the only
        thing an agent has to act on. A regression that moved the words into `next_argv` would hand every agent
        reading the report a step to accept its **own** draft into the file the run trusts, which is the boundary
        the draft being a separate file exists to hold (bautheac/doxo#178, story 65). `[]` instead of `null` would
        say the same thing louder, because `[]` is the answer a command gives (bautheac/doxo#175).
        """
        review = self.drafty("W0001 inc I1 first pass")

        with unset(*ENV):
            one = entry(self, review)

        self.assertEqual(one["todo"], "accept")
        self.assertEqual(one["unaccepted"], 1)
        self.assertEqual(one["next"], f"a person accepts 1 agent lines: doxo screen --accept {NAME}")
        self.assertEqual(one["next_argv"], [], "the report put a runnable command on a person's step")
        self.assertIs(one["missing_keys"], None, "a step nobody runs was answered as a command that was asked")

    def test_the_command_a_person_runs_is_named_with_the_search_as_one_word(self):
        """The sentence is pasted back by a human, so the **Search** name has to survive the copy.

        C51's rule for the text a person reads rather than a list a program runs: `shlex.quote` is what a prose
        step's argument gets, exactly as the seed list's path gets it, so a folder name with a space in it stays
        one word.
        """
        review = self.drafty("W0001 inc I1 first pass")

        one = entry(self, review)

        self.assertEqual(shlex.split(one["next"])[-1], NAME)
        self.assertEqual(one["next_argv"], [])

    def test_the_search_name_reaches_the_command_as_one_word_under_a_folder_with_a_space(self):
        """C51 on the step this ticket adds, and the reason the words still have to be quoted.

        The **Review** lands under a folder name with a space in it, which is the shape that turned a raw path
        into the wrong words before the argv list existed. The person's sentence is pasted back too, so the same
        quoting applies there -- while the list stays empty, because nothing is the reader's to run.
        """
        parent = tempfile.mkdtemp(prefix="My Review ")
        self.addCleanup(shutil.rmtree, parent, True)
        review = self.drafty("W0001 inc I1 first pass", parent=parent)
        self.assertIn(" ", str(review.root), "the Review did not land under a folder with a space")

        one = entry(self, review)

        self.assertEqual(shlex.split(one["next"]),
                         ["a", "person", "accepts", "1", "agent", "lines:", "doxo", "screen", "--accept", NAME])
        self.assertEqual(one["next_argv"], [])

    def test_a_draft_alone_does_not_change_what_the_hand_steps_answer(self):
        """The `null` against `[]` pair survives the new field: a rung with no draft is the same document.

        The screen and seed rungs hold no agent file, so their `unaccepted` is zero and their `missing_keys` is
        still `null`; the command rungs are still lists. Folding the two together is the mistake #175 named.
        """
        for rung in (*HAND, *COMMAND):
            with self.subTest(step=rung):
                one = entry(self, test_status_keys.search_at(self, rung))

                self.assertEqual(one["unaccepted"], 0, "a Search with no draft was given lines to accept")
                if rung in HAND:
                    self.assertIs(one["missing_keys"], None, f"the {rung} rung is a person's, not a command's")
                else:
                    self.assertEqual(one["missing_keys"], [], f"the {rung} command lost the answer it was given")


if __name__ == "__main__":
    unittest.main()
