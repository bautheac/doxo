"""`upload_for()` called directly, so the choice about a PDF is a value and not a transcript.

An item the **Library** already holds, and that some **Search** has a PDF for, gets one of four decisions:
the file is registered, so nothing is added and nothing is said; the PDF is one this stage did not make, so
nothing is added and the run says so; the attachment is this stage's own upload that stopped halfway, so it
is resumed by its key; or there is no PDF attachment at all, so one is made.

tests/test_library_sync.py reaches the same decisions by running `doxo sync` against the faked library. Here
each one is called as a function on the attachment data `Library.pdf_attachments` returns, so no request is
made and a test names the one field that decided its outcome.
"""
import unittest

from doxo.library import MARKER
from doxo.sync import PDF_FOREIGN, PDF_NEW, PDF_REGISTERED, PDF_RESUME, upload_for

PDF = "fulltext/W0001.pdf"


def attachment(**over):
    """The data of a PDF attachment this stage made and left unfinished, as the library gives it.

    No `md5`: the server sets that only once the file is registered. `over` is the field that decides the
    outcome, so a test reads as the one difference from our own stopped upload.
    """
    data = {"key": "ATT1", "linkMode": "imported_file", "title": "Full Text PDF",
            "filename": "W0001.pdf", "note": MARKER}
    data.update(over)
    return data


class UploadDecision(unittest.TestCase):
    """One item, the PDF attachments it holds, the PDF a Search holds: what sync does about them."""

    def test_a_registered_pdf_is_left_alone_and_said_nothing_about(self):
        case, resume = upload_for([attachment(md5="5eb63bbbe01eeed093cb22bb8f5acdc3")], PDF)

        self.assertEqual((case, resume), (PDF_REGISTERED, None))

    def test_a_pdf_the_owner_added_under_another_note_is_reported(self):
        case, resume = upload_for([attachment(note="Pulled by hand from the publisher")], PDF)

        self.assertEqual((case, resume), (PDF_FOREIGN, None))

    def test_our_note_carried_by_an_attachment_of_another_file_is_reported(self):
        case, resume = upload_for([attachment(filename="Lovelace - 2025.pdf")], PDF)

        self.assertEqual((case, resume), (PDF_FOREIGN, None))

    def test_our_own_upload_that_stopped_halfway_is_resumed_at_its_attachment_key(self):
        case, resume = upload_for([attachment(key="ATT7")], PDF)

        self.assertEqual((case, resume), (PDF_RESUME, "ATT7"))

    def test_an_item_with_no_pdf_attachment_of_its_own_is_given_one(self):
        case, resume = upload_for([], PDF)

        self.assertEqual((case, resume), (PDF_NEW, None))

    def test_a_registered_pdf_decides_the_item_before_a_foreign_one_is_looked_at(self):
        """An item holding both stays silent: the registered file is checked first."""
        theirs = attachment(note="Pulled by hand")
        registered = attachment(key="ATT2", md5="d41d8cd98f00b204e9800998ecf8427e")

        case, resume = upload_for([theirs, registered], PDF)

        self.assertEqual((case, resume), (PDF_REGISTERED, None))


if __name__ == "__main__":
    unittest.main()
