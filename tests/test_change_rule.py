"""`change()` called directly, so the rule about a field a person corrected is a value, not a transcript.

The rule (docs/adr/0005-sync-keeps-what-a-person-corrected.md): of the fields sync manages on an item, one
follows the **Shortlist** row while the library still holds what sync last wrote, or holds nothing and was
never recorded. Any other value is a person's: it stays, and comes back as a `KeptField`, unless overwrite.

The same decisions are reached by running `doxo sync` against the faked library in tests/test_library_sync.py.
Called as a function, each test names the one field that decided its outcome, and no request is made.
"""
import unittest

from doxo.sync import KeptField, change, fingerprint, recorded, to_item
from fake_network import work

COLLECTION = "AB2C3DEF"
KEY = "MN7Q2KD4"
TAG = "search-under-test"
REASON = "needs-abstract"
LID = "W0001"


def row(**over):
    """An included work as a row of included.jsonl: published, in a journal, with no abstract."""
    return {**work(LID, venue="Journal of Test", abstract=""), **over}


def held(w, **person):
    """The library item a sync of this row last left, with any field a person has since changed in it.

    The `lit-wrote:` line is the one that sync wrote, so a field left alone here is a field the record
    still covers, and a field given in `person` is one it no longer does.
    """
    data = to_item(w, COLLECTION, [TAG], REASON)
    data.update(person)
    return {"key": KEY, "data": data}


def never_recorded(**fields):
    """A library item the stage holds no record of: a hand-made journal article, in line with the row.

    With no `lit-wrote:` line there is no baseline, so a blank here is a field nobody chose, and any value
    beside the row's is a person's. `fields` replaces the fields of such an item.
    """
    data = {"itemType": "journalArticle", "title": "Title of W0001",
            "creators": [{"creatorType": "author", "name": "Ada Lovelace"}], "date": "2025",
            "DOI": "10.1/w0001", "url": "https://doi.org/10.1/w0001", "abstractNote": "",
            "publicationTitle": "Journal of Test", "extra": f"lit-id: {LID}\nlit-status: inc I1",
            "tags": [{"tag": TAG}]}
    data.update(fields)
    return {"key": KEY, "data": data}


class ChangeRule(unittest.TestCase):
    """A field of a library item, decided against its row and the record of what the stage wrote."""

    def test_a_field_the_stage_last_wrote_follows_the_row(self):
        record = held(row(title="First title"))

        data, fields, kept = change(record, row(title="Newer title"), [TAG])

        self.assertEqual(data["title"], "Newer title")
        self.assertEqual(fields, ["extra", "title"])
        self.assertEqual(kept, [])
        # The record follows the value, which is what stops the next run reporting the field at all.
        self.assertEqual(recorded(data["extra"])["title"], fingerprint("Newer title"))

    def test_a_field_a_person_corrected_is_kept_and_reported_as_a_kept_field(self):
        corrected = held(row(title="First title"), title="Tidied title")

        data, fields, kept = change(corrected, row(title="Newer title"), [TAG])

        self.assertEqual(data["title"], "Tidied title")
        self.assertEqual(kept, [KeptField(LID, "title", "Tidied title", "Newer title")])
        # Nothing is written for it, yet it is reported: the kept field keeps the digest of the value the
        # stage wrote, so the report survives every run until library and row agree again.
        self.assertEqual(fields, [])
        self.assertEqual(recorded(data["extra"])["title"], fingerprint("First title"))

    def test_overwrite_takes_the_row_s_value_back_for_a_field_a_person_corrected(self):
        corrected = held(row(title="First title"), title="Tidied title")

        data, fields, kept = change(corrected, row(title="Newer title"), [TAG], overwrite=True)

        self.assertEqual(data["title"], "Newer title")
        self.assertEqual(fields, ["extra", "title"])
        self.assertEqual(kept, [])

    def test_a_field_that_is_blank_and_never_recorded_is_filled(self):
        item = never_recorded()

        data, fields, kept = change(item, row(abstract="About the paper."), [TAG])

        self.assertEqual(data["abstractNote"], "About the paper.")
        self.assertEqual(fields, ["abstractNote", "extra"])
        self.assertEqual(kept, [])

    def test_an_item_type_the_stage_never_writes_keeps_every_field_of_the_item(self):
        """A patent has fields of its own, so the row's values go into none of them, not even `date`."""
        patent = never_recorded(itemType="patent", title="Mine", date="", DOI="", url="",
                                publicationTitle="", issueDate="2023")

        data, fields, kept = change(patent, row(title="Theirs", year=2024, status="unres", code=""), [TAG])

        self.assertEqual({k: data.get(k) for k in ("itemType", "title", "date", "DOI", "url", "issueDate")},
                         {"itemType": "patent", "title": "Mine", "date": "", "DOI": "", "url": "",
                          "issueDate": "2023"})
        self.assertEqual(kept, [KeptField(LID, "itemType", "patent", "journalArticle")])
        self.assertEqual(fields, ["extra"])  # only the stage's own lines follow: lit-status, and its record

    def test_an_item_in_line_with_the_row_and_nobody_s_correction_is_no_change(self):
        self.assertIsNone(change(held(row()), row(), [TAG, REASON]))

    def test_a_field_already_equal_to_the_row_is_recorded_so_a_later_correction_is_kept(self):
        data, fields, kept = change(never_recorded(), row(abstract="About the paper."), [TAG])

        self.assertEqual(kept, [])
        self.assertEqual(recorded(data["extra"])["title"], fingerprint("Title of W0001"))

    def test_the_authors_follow_the_row_and_the_editors_the_item_holds_stay(self):
        item = held(row())
        item["data"]["creators"].append({"creatorType": "editor", "name": "Grace Hopper"})

        data, fields, kept = change(item, row(authors=["Ada Lovelace", "Alan Turing"]), [TAG])

        self.assertEqual([(c["creatorType"], c["name"]) for c in data["creators"]],
                         [("author", "Ada Lovelace"), ("author", "Alan Turing"), ("editor", "Grace Hopper")])
        self.assertEqual(fields, ["creators", "extra"])

    def test_the_venue_follows_the_row_in_the_field_its_item_type_names(self):
        data, fields, kept = change(held(row()), row(venue="Another Journal"), [TAG])

        self.assertEqual(data["publicationTitle"], "Another Journal")
        self.assertEqual(fields, ["extra", "publicationTitle"])

    def test_a_row_with_no_venue_empties_the_venue_field_of_the_item(self):
        data, fields, kept = change(held(row()), row(venue=""), [TAG])

        self.assertNotIn("publicationTitle", data)
        self.assertEqual(fields, ["extra", "publicationTitle"])

    def test_a_new_item_type_moves_the_venue_to_the_field_of_the_type_it_becomes(self):
        data, fields, kept = change(held(row()), row(venue="Proceedings of Test"), [TAG])

        self.assertEqual(data["itemType"], "conferencePaper")
        self.assertEqual(data["proceedingsTitle"], "Proceedings of Test")
        self.assertNotIn("publicationTitle", data)

    def test_a_line_of_extra_the_stage_does_not_own_stays(self):
        item = held(row(title="First title"))
        item["data"]["extra"] += "\nmy own note"

        data, fields, kept = change(item, row(title="Newer title"), [TAG])

        self.assertIn("my own note", data["extra"].splitlines())

    def test_tags_the_item_lacks_are_added_and_none_it_holds_is_removed(self):
        item = held(row())
        item["data"]["tags"].append({"tag": "hand-made"})

        data, fields, kept = change(item, row(), [TAG, "new-tag"])

        self.assertEqual(data["tags"], [{"tag": TAG}, {"tag": REASON}, {"tag": "hand-made"}, {"tag": "new-tag"}])
        self.assertEqual(fields, ["tags"])
        self.assertEqual(kept, [])


if __name__ == "__main__":
    unittest.main()
