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
"""
import json, unittest

import test_status
import test_status_keys
from fake_network import ENV, run_doxo, throwaway_review

NAME = test_status.NAME

# The keys of one Search's object, in the order the report holds them. `next_argv` is `Standing.argv`, named for
# what it is the reader wants; every other key is the field's own name.
FIELDS = ("name", "done", "unscreened", "todo", "next", "next_argv", "missing_keys")


def document(case, review, *secrets):
    """What `doxo status --json` prints for this **Review**, parsed, and proved safe on the way.

    The three things the report is contracted to do, checked the way `tests/test_status.py` checks them for the
    text: a `serve` that records and then refuses, the **Review**'s bytes before and after, and no credential
    value printed -- `secrets` are the values planted for this run beside the environment's own, since a JSON
    dump is exactly where an unforeseen field could leak one. Parsing is part of the proof: text beside the
    document makes it not JSON.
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


class TheDocument(unittest.TestCase):
    """One JSON object, versioned, holding one entry per **Search**."""

    def test_the_document_holds_a_format_and_the_searches(self):
        review = test_status_keys.search_at(self, "search")

        said = document(self, review)

        self.assertEqual(sorted(said), ["format", "searches"])
        self.assertEqual(said["format"], 1)
        self.assertIs(type(said["format"]), int, "format is the shape's version, not a word about it")
        self.assertIs(type(said["searches"]), list)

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

        self.assertEqual(said, {"format": 1, "searches": []})


if __name__ == "__main__":
    unittest.main()
