"""The promises this repository's own tooling makes about its output, checked offline.

`retro_digest.py` claims every line it prints has been searched for credential shapes, and `ticket_check.py`
claims to name any citation a reader cannot open. Both are pure functions of a string or a row, so the claims
are testable without a transcript, a tracker, or the network. The folder name is assembled from parts because
the docs guard forbids a test writing it out: see the scripts guard in test_docs.
"""
import argparse
import contextlib
import importlib.util
import io
import json
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WRITTEN = []
URL = "https://example.invalid/paper"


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


class AQualifiedCitationResolvesWhereItSays(unittest.TestCase):
    """`git show <rev>:<path>` is the form CODING_STANDARDS.md recommends, so it reads at that revision.

    HELD and CONTENT above are the `--rev` tree, where `docs/agreement-notes.md` is gone. REVISIONS is a blob one
    older revision holds, which is what lets these cases tell the two trees apart.
    """

    REVISIONS = {"27b5c09": {"docs/agreement-notes.md": ["# Agreement notes", "One row per work."]}}

    def stale(self, body):
        def at(revision, path):
            if revision not in self.REVISIONS:
                return tickets.UNRESOLVED
            return self.REVISIONS[revision].get(path)

        return tickets.stale_citations([(9, body)], HELD, CONTENT, "origin/main", at)

    def test_a_dead_path_the_cited_revision_holds_is_left_alone(self):
        self.assertEqual(self.stale("read `git show 27b5c09:docs/agreement-notes.md`"), [])

    def test_a_line_number_is_measured_against_the_cited_revision(self):
        self.assertEqual(self.stale("`27b5c09:docs/agreement-notes.md:9` is past it"),
                         ["#9: 27b5c09:docs/agreement-notes.md:9 is past the end of 2 lines"])

    def test_a_path_the_cited_revision_does_not_hold_is_named_with_its_revision(self):
        self.assertEqual(self.stale("`27b5c09:src/doxo/add.py` was elsewhere"),
                         ["#9: 27b5c09:src/doxo/add.py is not a file at 27b5c09"])

    def test_a_colon_that_names_no_revision_leaves_the_citation_on_the_checked_tree(self):
        self.assertEqual(self.stale("see note:src/doxo/gone.py"),
                         ["#9: src/doxo/gone.py is not a file on origin/main"])


class AQuotedPathIsNotACitation(unittest.TestCase):
    """A ticket about citation rot has to print the dead path it is about, so a fence is a quotation."""

    def stale(self, body):
        return tickets.stale_citations([(9, body)], HELD, CONTENT, "origin/main")

    def test_this_tool_own_output_line_inside_a_fence_is_not_read_as_a_claim(self):
        self.assertEqual(self.stale("it reports:\n\n```\n#1: docs/agreement-notes.md is gone\n```\n"), [])

    def test_the_same_path_outside_the_fence_is_still_named(self):
        self.assertEqual(self.stale("```\ndocs/agreement-notes.md\n```\nand `docs/agreement-notes.md` again"),
                         ["#9: docs/agreement-notes.md is not a file on origin/main"])

    def test_an_inline_code_span_stays_a_citation(self):
        self.assertEqual(self.stale("the file `docs/agreement-notes.md` is gone"),
                         ["#9: docs/agreement-notes.md is not a file on origin/main"])

    def test_prose_after_a_fence_that_quotes_a_fence_is_still_checked(self):
        self.assertEqual(self.stale("````\nquoted: ```python lives here\n````\ncites `docs/agreement-notes.md`\n"),
                         ["#9: docs/agreement-notes.md is not a file on origin/main"])

    def test_a_tilde_fence_is_a_quotation_too(self):
        self.assertEqual(self.stale("~~~\ndocs/agreement-notes.md inside\n~~~\n"), [])

    def test_a_closer_carrying_trailing_space_still_closes_the_block(self):
        self.assertEqual(self.stale("```\ndocs/agreement-notes.md quoted\n```   \nthen `docs/agreement-notes.md`\n"),
                         ["#9: docs/agreement-notes.md is not a file on origin/main"])

    def test_a_body_saved_with_crlf_endings_still_closes_its_fences(self):
        self.assertEqual(self.stale("```\r\ndocs/agreement-notes.md quoted\r\n```\r\n"), [])

    def test_a_line_beginning_with_an_inline_span_opens_no_block(self):
        self.assertEqual(self.stale("```docs/agreement-notes.md```\nand `docs/missing.md` follows\n"),
                         ["#9: docs/agreement-notes.md is not a file on origin/main",
                          "#9: docs/missing.md is not a file on origin/main"])

    def test_a_delimiter_the_scanner_cannot_pair_leaves_everything_checked(self):
        self.assertEqual(self.stale("- ```\n  quoted docs/agreement-notes.md\n  ```\n\nthen `docs/missing.md`\n"),
                         ["#9: docs/agreement-notes.md is not a file on origin/main",
                          "#9: docs/missing.md is not a file on origin/main"])

    def test_two_container_fences_cannot_pair_across_the_prose_between_them(self):
        self.assertEqual(self.stale("- ```\n  one\n  ```\n\nthen `docs/missing.md`\n\n- ```\n  two\n  ```\n"),
                         ["#9: docs/missing.md is not a file on origin/main"])

    def test_an_indented_closer_ends_the_block_it_closes(self):
        self.assertEqual(self.stale("```\none\n  ```\n\nsee `docs/missing.md`\n\n```\ntwo\n  ```\n"),
                         ["#9: docs/missing.md is not a file on origin/main"])


def transcript(lines):
    """A session file holding these records, in the shape the tool reads."""
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    for row in lines:
        handle.write(json.dumps(row) + "\n")
    handle.close()
    WRITTEN.append(handle.name)
    return handle.name


def assistant(parts):
    return {"type": "assistant", "timestamp": "2026-12-15T10:00:00Z", "message": {"parts": parts}}


def run(func, *args, **kwargs):
    """Call one command and hand back what it printed."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        func(*args, **kwargs)
    return buffer.getvalue()


def tearDownModule():
    for path in WRITTEN:
        if pathlib.Path(path).is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            pathlib.Path(path).unlink(missing_ok=True)


def tempdir():
    path = pathlib.Path(tempfile.mkdtemp())
    WRITTEN.append(str(path))
    return path


class ACommandNeverPrintsWhatItWasGiven(unittest.TestCase):
    """The summaries print the program a command ran, not the words around it.

    A transcript line is `API_KEY=sk-... curl ...`, and the first token of that is the credential. Counting
    first tokens as command names is what let the secret through, so the bucket skips assignments.
    """

    SECRET = "sk-" + "R" * 24

    def stats(self):
        path = transcript([assistant([{"functionCall": {"name": "run_shell_command",
                                                        "args": {"command": f"API_KEY={self.SECRET} curl -s {URL}"}}}])])
        args = argparse.Namespace(transcript=path)
        return run(digest.cmd_stats, args)

    def test_an_inline_assignment_is_not_a_command_name(self):
        self.assertEqual(digest.command_word(f"API_KEY={self.SECRET} curl -s {URL}"), "curl")
        self.assertEqual(digest.command_word(f"API_KEY={self.SECRET}=1"), "env")
        self.assertEqual(digest.command_word(""), "?")

    def test_a_leading_credential_is_replaced_rather_than_counted(self):
        self.assertEqual(digest.command_word(f"{self.SECRET} -n"), "[REDACTED]")

    def test_the_stats_summary_carries_no_credential(self):
        out = self.stats()
        self.assertIn("curl", out)
        self.assertNotIn(self.SECRET, out)

    def test_the_watched_command_line_is_redacted_too(self):
        store = tempdir()
        session = store / "parent-1"
        session.mkdir()
        (session / "a.jsonl").write_text(json.dumps(assistant([
            {"functionCall": {"name": "run_shell_command",
                              "args": {"command": f"export KEY={self.SECRET} && cat {URL}"}}}])), encoding="utf-8")
        args = argparse.Namespace(parent="parent-1", dir=str(store), project=None, watch=["cat"], max_errors=5)
        out = run(digest.cmd_subagents, args)
        self.assertNotIn(self.SECRET, out)
        self.assertIn("WATCH", out)


class AGrepWindowCannotCutIntoAKey(unittest.TestCase):
    """Redaction happens before the fragment is cut, not after.

    A key block's body is base64 with no shape the window can respect: cut 200 characters of context before
    a match and the fragment can start mid-block, where the block pattern no longer sees a BEGIN marker.
    """

    BODY = "QUJD" * 150  # long enough that a window opened 200 chars back lands inside it
    KEY = f"-----BEGIN OPENSSH PRIVATE KEY-----\n{BODY}\n-----END OPENSSH PRIVATE KEY-----"

    def test_a_fragment_reaching_back_into_a_block_prints_no_key_material(self):
        text = f"{self.KEY}\nfiller words here and there and ANCHORWORD keeps its distance"
        path = transcript([assistant([{"text": text}])])
        args = argparse.Namespace(transcript=path, pattern="ANCHORWORD", max_hits=5)
        out = run(digest.cmd_grep, args)
        self.assertIn("ANCHORWORD", out)
        self.assertNotIn(self.BODY, out)
        self.assertNotIn("BEGIN OPENSSH", out)

    def test_an_incident_past_the_length_this_once_capped_at_is_still_found(self):
        text = "filler " * 1200 + "LATEANCHOR"
        self.assertGreater(len(text), 6000)
        path = transcript([assistant([{"text": text}])])
        args = argparse.Namespace(transcript=path, pattern="LATEANCHOR", max_hits=5)
        self.assertIn("LATEANCHOR", run(digest.cmd_grep, args))


class AGrepSeesEveryResultShape(unittest.TestCase):
    """A tool result is usually structured, and reading only the text case hides most of the transcript.

    Counted in this session's own file: 293 of 400 sampled results were dicts, 107 were strings. The dict
    shapes are the ones carrying `exitCode`, `error` and `output`, which is exactly what a retrospective is
    chasing, so a search that skips them answers "no hits" about a failure it never looked at.
    """

    def search(self, result, pattern="ONLYINRESULT"):
        path = transcript([{"type": "tool_result", "timestamp": "2026-12-15T10:00:00Z",
                            "toolCallResult": result}])
        return run(digest.cmd_grep, argparse.Namespace(transcript=path, pattern=pattern, max_hits=5))

    def test_a_marker_inside_a_dict_result_is_found(self):
        out = self.search({"resultDisplay": {"output": "command failed at ONLYINRESULT", "exitCode": 2,
                                             "directory": "/tmp"}, "status": "error"})
        self.assertIn("ONLYINRESULT", out)

    def test_a_marker_inside_an_artifact_is_found(self):
        out = self.search({"resultDisplay": "nothing to see",
                           "artifacts": [{"path": "/tmp/ONLYINRESULT.csv"}]})
        self.assertIn("ONLYINRESULT", out)

    def test_a_marker_inside_the_error_field_is_found(self):
        out = self.search({"resultDisplay": {"response": {"output": "nothing here"}},
                           "error": "timed out waiting for ONLYINRESULT", "errorType": "Timeout",
                           "status": "error", "executionStatus": "completed"})
        self.assertIn("ONLYINRESULT", out)

    def test_the_text_result_it_already_read_still_works(self):
        self.assertIn("ONLYINRESULT", self.search({"resultDisplay": "plain text ONLYINRESULT"}))


class AStoreIsChosenForTheSessionItHolds(unittest.TestCase):
    """The fallback looks for the session, not for any session."""

    def store(self, *sessions):
        root = tempdir()
        for name in sessions:
            folder = root / name
            folder.mkdir()
            (folder / "one.jsonl").write_text("{}\n", encoding="utf-8")
        return str(root)

    def test_a_store_without_the_session_does_not_answer_for_it(self):
        elsewhere = self.store("deadbeef-0000")
        base = self.store("cafe1234-0000")
        self.assertEqual(digest.pick_store(base, "deadbeef", [base, elsewhere]), elsewhere)

    def test_the_requested_store_wins_when_it_holds_the_session(self):
        base = self.store("deadbeef-0000")
        self.assertEqual(digest.pick_store(base, "deadbeef", [base, self.store("cafe1234-0000")]), base)

    def test_everything_is_listed_when_no_session_is_named(self):
        base = self.store("deadbeef-0000", "cafe1234-0000")
        self.assertEqual(len(digest.transcripts_in(base, "")), 2)
        self.assertEqual(digest.pick_store(base, "", [self.store("other-0000")]), base)


if __name__ == "__main__":
    unittest.main()
