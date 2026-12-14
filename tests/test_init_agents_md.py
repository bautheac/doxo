"""`doxo init` points the agents of a **Review** at `doxo guide` before they run anything.

An agent that runs a stage before it has read the workflow does the wrong thing quietly: it screens with no
rule, overwrites committed **Records**, or exports a bibliography the **Review** was not keeping (bautheac/doxo#154).
`doxo init` is the step an agent is already told to run, so it is where the pointer goes: one line in `AGENTS.md`
and in `CLAUDE.md`, the two files agents read when they start work in a folder.

The line is added, never substituted: a researcher's own instructions are theirs, and a setup command that
rewrote them would cost more than the pointer is worth. So these tests read bytes rather than parsed markdown,
and each promise is proved on the file as it lies on disk: a missing file is created, an existing one keeps every
other byte, and a second run adds nothing.
"""
import unittest

from fake_network import offline, run_doxo, throwaway_review

# The line, verbatim from the spec. Held here rather than read from the package so that a run writing any other
# sentence fails: the wording is what an agent acts on.
POINTER = b"Before running doxo, run `doxo guide` and follow it."
AGENT_FILES = ("AGENTS.md", "CLAUDE.md")
NAME = "Deep Learning Review"


def project(case, name=NAME):
    """A bare folder to run `doxo init` in, with no `doxo.toml` in it or above it."""
    review = throwaway_review(case, no_config=True)
    here = review.root / name
    here.mkdir()
    return here


class WritesThePointer(unittest.TestCase):
    def test_it_creates_both_agent_files_with_nothing_but_the_pointer_line(self):
        here = project(self)

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 0, printed)
        for name in AGENT_FILES:
            with self.subTest(file=name):
                self.assertEqual((here / name).read_bytes(), POINTER + b"\n",
                                 f"doxo init did not write the pointer to {name}")


class KeepsWhatTheFilesHeld(unittest.TestCase):
    """A researcher's own agent instructions survive the pointer: added to, never rewritten."""

    def test_an_existing_file_keeps_every_byte_it_had(self):
        """Bytes, because the promise is about bytes. One file is saved without a final newline, as some
        editors write it, and one ends in a blank line: neither is reformatted, indented or normalised, and
        the pointer is the only new thing at the end of it."""
        here = project(self)
        before = {"AGENTS.md": b"# Notes for the agent\n\nScreen with care.  \nUse the glossary's words",
                  "CLAUDE.md": b"Read docs/reference.md first.\n\n"}
        for name, held in before.items():
            (here / name).write_bytes(held)

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 0, printed)
        for name, held in before.items():
            with self.subTest(file=name):
                gap = b"" if held.endswith(b"\n") else b"\n"
                self.assertEqual((here / name).read_bytes(), held + gap + POINTER + b"\n",
                                 f"doxo init changed bytes of the researcher's own {name}")


class AddsItOnce(unittest.TestCase):
    """Repeated runs keep the file clean, because a researcher and an agent run `doxo init` without checking."""

    def test_a_second_run_adds_nothing_to_the_agent_files(self):
        here = project(self)
        run_doxo(["init"], here, offline)
        (here / "notes.md").write_bytes(b"a note the pointer work must not reach\n")
        before = {name: (here / name).read_bytes() for name in (*AGENT_FILES, "notes.md")}

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 0, printed)
        for name, held in before.items():
            with self.subTest(file=name):
                self.assertEqual((here / name).read_bytes(), held, f"a second `doxo init` rewrote {name}")

    def test_a_file_the_researcher_already_pointed_at_the_guide_is_left_as_it_is(self):
        """The line counts as present wherever it stands, not only at the end, and only as a line of its own:
        a folder copied from another project can hold it under a heading, and appending it again would say the
        same thing twice to the next agent."""
        here = project(self)
        held = b"# Instructions\n\n" + POINTER + b"\n\nDo not push to main.\n"
        for name in AGENT_FILES:
            (here / name).write_bytes(held)

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 0, printed)
        for name in AGENT_FILES:
            with self.subTest(file=name):
                self.assertEqual((here / name).read_bytes(), held, f"doxo init added the pointer to {name} twice")


class PointsAnAlreadyConfiguredReview(unittest.TestCase):
    """An older **Review** gets the pointer too, which is why the work sits after the config branch, not inside it.

    `doxo init` refuses to touch a `doxo.toml` that is already there, and a **Review** founded before this command
    pointed agents anywhere: without the pointer on that branch, the researcher who upgrades doxo and reruns
    `doxo init` keeps an agent that never reads the guide.
    """

    def test_the_pointer_lands_where_a_doxo_toml_already_exists(self):
        review = throwaway_review(self, "search-under-test")
        held = b"# Notes for the agent\n"
        (review.root / "AGENTS.md").write_bytes(held)
        config = review.config.read_bytes()

        printed, code = run_doxo(["init"], review.root, offline)

        self.assertEqual(code, 0, printed)
        self.assertEqual(review.config.read_bytes(), config, "the run rewrote the Review's own config")
        self.assertEqual((review.root / "AGENTS.md").read_bytes(), held + POINTER + b"\n",
                         "doxo init did not point the Review's existing AGENTS.md at the guide")
        self.assertEqual((review.root / "CLAUDE.md").read_bytes(), POINTER + b"\n",
                         "doxo init never created CLAUDE.md next to an existing doxo.toml")


class StopsAtAFolderInTheWay(unittest.TestCase):
    """One line, not a traceback, when a folder has the name of an agent instruction file."""

    def test_a_folder_called_claude_md_stops_the_run_naming_it(self):
        here = project(self)
        (here / "CLAUDE.md").mkdir()

        printed, code = run_doxo(["init"], here, offline)

        self.assertEqual(code, 1, printed)
        self.assertIn("CLAUDE.md", printed, f"the stop line names no file: {printed}")
        self.assertTrue((here / "CLAUDE.md").is_dir(), "doxo init wrote inside the folder")


if __name__ == "__main__":
    unittest.main()
