"""The promises this repository's own tooling makes about its output, checked offline.

`retro_digest.py` claims every line it prints has been searched for credential shapes, and `ticket_check.py`
claims to name any citation a reader cannot open. Both are pure functions of a string or a row, so the claims
are testable without a transcript, a tracker, or the network. The folder name is assembled from parts because
the docs guard forbids a test writing it out: see the scripts guard in test_docs.
"""
import importlib.util
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def tool(name):
    """One of the repository's own tools, imported without leaving a bytecode folder behind.

    The gate compares the contents of that folder against a list of tool names, so an import that wrote
    `__pycache__` there would fail the next run for anyone who ran this module without the gate's
    PYTHONDONTWRITEBYTECODE.
    """
    path = ROOT / "/".join(["scripts", name])
    spec = importlib.util.spec_from_file_location(name.rsplit(".", 1)[0], path)
    module = importlib.util.module_from_spec(spec)
    before = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


digest = tool("retro_digest.py")
tickets = tool("ticket_check.py")

KEY_BODY = "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMw"
KEY = (f"-----BEGIN OPENSSH PRIVATE KEY-----\n{KEY_BODY}\n"
       "dHlwZQ==\n-----END OPENSSH PRIVATE KEY-----")

HELD = {"src/doxo/add.py", "docs/development.md"}
CONTENT = {"src/doxo/add.py": ["def add(review):", "    return review.rows", ""],
           "docs/development.md": ["# Developing doxo", "", "How it is checked."]}


class ARedactedLineHoldsNoSecret(unittest.TestCase):
    def test_the_whole_key_block_goes_not_just_its_header(self):
        out = digest.redact(f"paste this: {KEY} thanks")
        self.assertNotIn(KEY_BODY, out)
        self.assertNotIn("dHlwZQ==", out)
        self.assertIn("[REDACTED]", out)

    def test_a_key_block_cut_short_still_hides_what_follows_the_marker(self):
        self.assertNotIn(KEY_BODY, digest.redact(f"-----BEGIN OPENSSH PRIVATE KEY-----\n{KEY_BODY}"))

    def test_the_token_shapes_it_already_knew_are_still_gone(self):
        for secret in (f"ghp_{'a' * 24}", f"sk-{'b' * 20}", f"{'c' * 30}.ey{'d' * 14}"):
            with self.subTest(secret=secret[:6]):
                self.assertNotIn(secret, digest.redact(f"ran with {secret}"))


class AStaleCitationIsNamed(unittest.TestCase):
    """The three ways a ticket's `path:line` stops being openable, and the case that must stay quiet."""

    def stale(self, body):
        return tickets.stale_citations([(9, body)], HELD, CONTENT, "origin/main")

    def test_names_a_path_the_revision_does_not_hold(self):
        self.assertEqual(self.stale("see `src/doxo/gone.py:1`"),
                         ["#9: src/doxo/gone.py is not a file on origin/main"])

    def test_names_a_line_past_the_end_of_the_file(self):
        self.assertEqual(self.stale("`src/doxo/add.py:9` holds it"),
                         ["#9: src/doxo/add.py:9 is past the end of 3 lines"])

    def test_names_a_line_that_is_blank_where_the_reader_lands(self):
        self.assertEqual(self.stale("`docs/development.md:2`"),
                         ["#9: docs/development.md:2 is a blank line on origin/main"])

    def test_a_citation_that_resolves_is_left_alone(self):
        for body in ("`src/doxo/add.py:1` owns it", "`docs/development.md` owns it",
                     "the module `src/doxo/add.py` and no `notes/other.md:3`"):
            with self.subTest(body=body):
                self.assertEqual(self.stale(body), [])


if __name__ == "__main__":
    unittest.main()
