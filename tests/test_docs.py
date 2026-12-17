"""The repository docs, checked against what the command actually does.

`README.md` and `docs/protocol.md` make claims the code can disagree with: the twelve stages and their
order, the arguments each takes, the variables each asks with, the way a project installs and pins doxo,
and nothing about the owner's machine. A claim nothing checks does rot: the scripts README this ticket
deleted named a library host, a secret file, and two stage names that were never in this repository.
`CODING_STANDARDS.md` is in the list for the same reason: it names the stages, the module that decides
whether a PDF is a copy, and the rerun tests a reviewer asks for.

The stage order, the arguments and the variables come from the `doxo` command itself, run in-process with
the network faked, so a stage ticket that adds a row to `doxo --help` cannot leave the README behind. The
README states the stages as a numbered list, one line each, with the command in bold backticks:

    1. **`doxo search <search> [source:query]`** ... Asks with `openalex_api_key`.

Every text file of the tree is scanned for the owner's library host and for the two stage names that
never existed here: nothing may repeat them, so they stay where they belong, in git history. The secret
stores and the install route are checked over the docs and the package, because `scripts/secret_scan.py`
and `.githooks/pre-commit` are this repository's own tooling, which names a store only through an
environment variable, never a path (ADR 0004).

`src/doxo/` is in the pointer check whole: a stop line is output, but it is still a pointer, and the
last one that named the deleted file was corrected when the old layout went away. The tests are checked
too, for a pointer of their own and for any path into the scripts folder: a test runs `doxo` in this
process, and nothing runs a stage as a file again. `tests/fixtures/search.toml` is exempt because it is
fixture data, not documentation, and its comments keep the old script names as part of that data.

A promise a stage makes about data it spares is checked where the stage and the README make it. `doxo sync`
overwrites the library fields it manages only where a person has not changed them, so the sentence that says
an item is left untouched has to name the exclusion that makes it true: see SyncSparesOnlyWhatItSays.
"""
import ast
import os, pathlib, re, tempfile, unittest

from doxo.cli import STAGES, SETUP
from fake_network import ENV, offline, run_doxo

ROOT = pathlib.Path(__file__).resolve().parent.parent
OWN = pathlib.Path(__file__).resolve()
README = ROOT / "README.md"
REFERENCE = ROOT / "docs" / "reference.md"
PACKAGE = ROOT / "src" / "doxo"
# The documents a reviewer and a researcher read, in the order they meet them. Every markdown file at the
# root belongs here: a document no guard reads goes stale behind its own heading, which is how
# CODING_STANDARDS.md came to describe the script layout this branch deleted.
DOCS = [README, ROOT / "CODING_STANDARDS.md", ROOT / "GLOSSARY.md", ROOT / "AGENTS.md",
        *sorted((ROOT / "docs").rglob("*.md"))]

# What the docs and the package must never name: a place keys live, or a path to one.
STORES = ("/srv", "sops", "homelab", "exec-env", "keyring", "vault", "1password")

# What no file in the repository may name at all, now or later: the owner's library host, and the two
# names the scripts README carried for things that never lived in this repository. Both belong to
# git history.
GONE = ("papers.bautheac.net", "lit_authors", "test-research-keys")

# Folders a checkout grows for itself, never a documentation source, and the text extensions it scans.
# `.claude` and `.qwen` hold the agent worktrees, each a full copy of this tree (see AGENTS.md).
PRUNED = {".git", ".claude", ".qwen", ".venv", "__pycache__"}
SUFFIXES = {".md", ".py", ".sh", ".toml", ".json", ".yml", ".yaml"}

# A row of the README's stage list: (subcommand, the arguments the README shows, the whole line).
STAGE_ROW = re.compile(r"^\d+\.\s+\*\*`doxo (\S+)([^`]*)`\*\*")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
# This repository's own pages on GitHub, which a link test resolves to the file in this checkout.
OWN_PAGES = ("https://github.com/bautheac/doxo/blob/main/", "https://github.com/bautheac/doxo/tree/main/")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$", re.M)

# A stage script the package no longer has. The one that stays in the docs is the note `doxo sync` writes
# into the library, which a document quotes as data; see the two tests that look for it.
STAGE_SCRIPT = re.compile(r"lit_\w+\.py")

# The one way a test may name the scripts folder: a citation of the revision a golden record came from,
# `git show <rev>:scripts/lit_X.py`, which reads a deleted file out of history and runs nothing.
CITATION = re.compile(r"git show [0-9a-f]{7,40}:scripts/lit_\w+\.py")

# A claim that a library item is left untouched, and the condition that makes such a claim true. Both must
# sit in the one clause: see SyncSparesOnlyWhatItSays.
KEPT_ITEM = re.compile(r"\bitems?\b.*\buntouched\b|\buntouched\b.*\bitems?\b", re.I)
EXCLUSION = re.compile(r"every search|no search|exclud", re.I)


# What a test may import from the modules beside the `doxo` command: None is every name, a set is the
# names refused. A bare `import <module>` is refused for every module but `doxo.cli`, since it hides
# which names the test reaches.
ADAPTER_SEAM = {"doxo.cli": None,
                "doxo.library": {"raw", "every", "OPENER"},
                "doxo.sync": {"main", "send", "preview"}}


def refused_imports(source):
    """Why each import in this test source reaches past the `doxo` command into a stage module.

    Read from the syntax tree, so a parenthesised list, a star, and `import os, doxo.sync` are seen as
    plainly as a one-line import."""
    why = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("doxo") and alias.name != "doxo.cli":
                    why.append(f"imports {alias.name} whole")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").startswith("doxo"):
            allowed = ADAPTER_SEAM.get(node.module, ())
            names = {a.name for a in node.names}
            if allowed == ():
                why.append(f"imports {', '.join(sorted(names))} from {node.module}")
            elif allowed and ("*" in names or names & allowed):
                why.append(f"imports {', '.join(sorted(names & allowed or names))} from {node.module}")
    return why


HANDLES_LEFT_OPEN = ("os",)  # os.open answers a descriptor that os.close releases; nothing else is exempt


def unclosed_opens(source):
    """The lines of this source that call `open` outside a `with`, read from the syntax tree.

    `bautheac/doxo#186` closed five reads written `open(p).read()`, where the handle lived only until the
    garbage collector noticed. The fixes are invisible to `check.sh`, because a warning raised inside
    `__del__` is printed and dropped rather than failing a test, and because the gate runs with
    `-W ignore::ResourceWarning` besides. So the shape is what is refused here: a file opened outside a `with`
    is refused whether or not anything ever complains about it at runtime.

    What it looks at is a call spelled `open` -- the builtin, or `.open(` on anything but `os`. It does not
    watch `urllib.request.urlopen`, `os.fdopen`, `tempfile.NamedTemporaryFile` or a socket, so those stay the
    reader's judgement. Only the call a `with` actually manages is excused -- the context expression itself,
    or either branch of an `if/else` written there -- so an `open()` buried in an argument
    (`with lock(open(p).read()):`) is still a leak. A receiver's name earns no exemption: `OPENER.open(req)` is
    a response like any other and has to be managed, which is what `library.py` and `source_fetch.py` do with
    it. An unrelated object with an `open` method -- a `webbrowser.open(url)`, say -- is refused too, and the
    honest answer then is to name it in `HANDLES_LEFT_OPEN` and say why, which only works for a receiver name.
    A handle handed over another way has no exemption and is refused on purpose:
    `with contextlib.closing(opener.open(url)):` and `stack.enter_context(open(p))` both close correctly and
    both fail this scan, since only the context expression itself is excused. Neither shape is in `src/doxo`,
    which manages every handle with a plain `with`; needing one is a change to make here, knowingly.
    """
    tree = ast.parse(source)
    guarded = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        for item in node.items:
            expr = item.context_expr
            roots = [expr.body, expr.orelse] if isinstance(expr, ast.IfExp) else [expr]
            guarded.update(id(root) for root in roots if isinstance(root, ast.Call))
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or id(node) in guarded:
            continue
        fn = node.func
        if isinstance(fn, ast.Name) and fn.id == "open":
            lines.append(node.lineno)
        elif isinstance(fn, ast.Attribute) and fn.attr == "open":
            base = fn.value
            while isinstance(base, ast.Attribute):
                base = base.value
            if not (isinstance(base, ast.Name) and base.id in HANDLES_LEFT_OPEN):
                lines.append(node.lineno)
    return sorted(lines)


def sentences(text):
    """The text, cut into its sentences. Docs and docstrings wrap, so a sentence is read back flat.

    A full stop ends a sentence only when space follows it: `lit-status`, `W0001.pdf` and a version
    number stay inside their sentence.
    """
    return re.split(r"(?<=[.!?])\s+", " ".join(text.split()))


def clauses(text):
    """The clauses of those sentences, cut where a comma, a semicolon or a colon parts them."""
    return [part for sentence in sentences(text) for part in re.split(r"[,;:]", sentence) if part.strip()]


def reaches_scripts(text):
    """The lines of a test that name the scripts folder, a citation of a revision aside.

    A citation is cut out line by line, so what it leaves behind is checked as before: a bare
    `scripts/check.sh`, an import of a stage module, or a path with no revision in front of it.
    """
    return [n for n, line in enumerate(text.splitlines(), 1)
            if any(gone in CITATION.sub("", line) for gone in ("scripts/", "SCRIPTS"))]


def names_stage_script(text):
    """The stage scripts a test names as a stage, a citation of a revision aside."""
    text = CITATION.sub(lambda match: " " * len(match.group()), text)
    return [match.group() for match in STAGE_SCRIPT.finditer(text)
            if not text[:match.start()].endswith("Uploaded by ")]


def help_text(argv):
    """What the command prints for these words, with argparse's wrapping undone."""
    printed, code = run_doxo(argv, serve=offline)
    assert code == 0, f"doxo {' '.join(argv)} failed: {printed}"
    # argparse wraps the usage and the description to the terminal width, so they are read back flat.
    return " ".join(printed.split())


def help_stages():
    """The subcommands `doxo --help` lists as stages, in the order it prints them.

    A stage line starts at a four-space indent; its wrapped help continues deeper in, so the indent
    picks out one line per subcommand however narrow the terminal is. The stages end where the next
    heading begins: the setup commands are listed after them and are not stages, so the numbered lists of
    the README and the reference are checked against the section above and nothing in the one below.
    """
    printed, code = run_doxo(["--help"], serve=offline)
    assert code == 0, printed
    section = printed.split("stages:\n", 1)[1].split("\n\n", 1)[0]
    entries = re.compile(r"^ {4}(\S+)(?:\s|$)", re.M)
    return [m.group(1) for m in entries.finditer(section)]


def help_usage(stage):
    """The arguments `doxo <stage> --help` shows in its usage line, minus the help flag."""
    printed, code = run_doxo([stage, "--help"], serve=offline)
    assert code == 0, printed
    usage = " ".join(printed.split("\n\n", 1)[0].split()).split()
    assert usage[:3] == ["usage:", "doxo", stage], f"unexpected usage line: {usage}"
    return " ".join(word for word in usage[3:] if word != "[-h]")


def readme_stage_rows(path=README):
    """A document's stage list, in the order it lists them."""
    rows = []
    for line in path.read_text().splitlines():
        match = STAGE_ROW.match(line)
        if match:
            rows.append((match.group(1), " ".join(match.group(2).split()), line))
    return rows


def credential_names(text):
    """The credential variable names this text uses."""
    return sorted(name for name in ENV if name in text)


def repository_text(root=ROOT):
    """Every text file of the repository as a reviewer clones it.

    This checkout's own folders are left out: they hold no documentation. `tests/` stays in, because the
    tests cite these docs, and the one file that must name a forbidden string skips itself.
    """
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in PRUNED)
        found += [pathlib.Path(folder, name) for name in sorted(files)
                  if pathlib.Path(name).suffix.lower() in SUFFIXES]
    return found


def instructions():
    """The files that tell a reader what to run: every markdown file, and the tests that cite the docs."""
    return [path for path in repository_text()
            if path.suffix.lower() == ".md" or path.suffix == ".py" and (ROOT / "tests") in path.parents]


def heading_slugs(text):
    """The anchors a document's own headings give a link."""
    return {re.sub(r"[^a-z0-9 -]", "", title.lower().replace("`", "")).strip().replace(" ", "-")
            for _, title in HEADING.findall(text)}


class ReadmeListsTheStages(unittest.TestCase):
    """The stage lists of the README and the reference are the command's stage list, in order, one line each."""

    def test_the_readme_lists_every_subcommand_in_stage_order(self):
        for path in (README, REFERENCE):
            with self.subTest(document=path.name):
                listed = [stage for stage, _, _ in readme_stage_rows(path)]
                self.assertEqual(listed, help_stages(), f"{path.name}'s stages are not the ones doxo --help lists")

    def test_the_readme_shows_each_stage_the_arguments_it_takes(self):
        for path in (README, REFERENCE):
            for stage, arguments, _ in readme_stage_rows(path):
                with self.subTest(document=path.name, stage=stage):
                    self.assertEqual(arguments, help_usage(stage), f"{path.name}'s arguments for {stage} are wrong")

    def test_the_readme_gives_each_stage_one_line(self):
        for path in (README, REFERENCE):
            rows = readme_stage_rows(path)
            self.assertEqual(len(rows), len(help_stages()), path.name)
            for stage, _, line in rows:
                with self.subTest(document=path.name, stage=stage):
                    self.assertTrue(line.split("`**", 1)[-1].strip(), f"{path.name} says nothing about {stage}")


class ReadmeNamesTheVariablesEachStageNeeds(unittest.TestCase):
    """The per-stage variables of the README and the reference are exactly the ones that stage's own --help names."""

    def test_each_stage_line_names_the_variables_its_help_names(self):
        for path in (README, REFERENCE):
            for stage, _, line in readme_stage_rows(path):
                with self.subTest(document=path.name, stage=stage):
                    self.assertEqual(credential_names(line), credential_names(help_text([stage, "--help"])),
                                     f"{path.name}'s variables for {stage} are not what doxo {stage} --help names")


class InstallIsFromPyPIAtAVersion(unittest.TestCase):
    """doxo installs from PyPI, and a research project pins the exact version the package declares (ADR 0006).

    The pin is what makes committed data reproducible, so the README shows `doxo==` with the version
    `pyproject.toml` declares, and the git route it names is a tag of that version, never a branch.
    """

    def test_the_readme_installs_from_pypi_and_pins_the_declared_version(self):
        text = README.read_text()
        version = re.search(r'^version = "(.+)"$', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
        self.assertIn("uv tool install doxo\n", text, "the README shows no way to install doxo from PyPI")
        self.assertIn(f'"doxo=={version}"', text, f"the README does not pin doxo=={version}, the declared version")
        git = re.findall(r"doxo\.git@(\S+?)[`\"\s]", text)
        # The loop below checks every pin it finds and nothing at all when it finds none, so deleting the sentence
        # that carries it would leave half of this test quietly green. There is one git route in the install
        # section, and a second would be a second line to keep at the tag, so the count is part of the check.
        self.assertEqual(len(git), 1, f"the README shows {len(git)} git pins of doxo, expected exactly one")
        for pinned in git:
            self.assertEqual(pinned, f"v{version}", "the README's git pin is not the tag of the declared version")

    def test_no_doc_pins_doxo_loosely(self):
        for path in DOCS:
            words = " ".join(path.read_text().split()).lower()
            for way in ("doxo.git@main", "doxo>=", "doxo~=", '"doxo"]'):
                self.assertNotIn(way, words, f"{path.relative_to(ROOT)} pins doxo to a moving target")


class DocsNameNothingOfTheOwnersMachine(unittest.TestCase):
    """The docs read as a general tool: no host, no secret store, no stage that is not here."""

    def test_no_file_names_the_library_host_or_a_stage_that_was_never_here(self):
        for path in repository_text():
            if path == OWN:  # this file forbids these strings, so it has to spell them out
                continue
            words = path.read_text(encoding="utf-8", errors="replace").lower()
            for gone in GONE:
                self.assertNotIn(gone.lower(), words, f"{path.relative_to(ROOT)} names {gone}")

    def test_no_doc_or_package_file_names_a_secret_store_or_a_path_to_keys(self):
        for path in DOCS + sorted(PACKAGE.glob("*.py")):
            words = path.read_text().lower()
            for store in STORES:
                self.assertNotIn(store, words, f"{path.relative_to(ROOT)} names {store}")

    def test_the_readme_and_protocol_name_no_stage_script(self):
        # The one old script name the README must keep is the note doxo sync finds its own uploads by:
        # it is written into the library, so the docs quote it as data rather than run it as a command.
        for path in (README, REFERENCE, ROOT / "docs" / "protocol.md"):
            text = path.read_text()
            self.assertNotIn("scripts/lit_", text, f"{path.name} runs a stage as a script")
            for match in STAGE_SCRIPT.finditer(text):
                self.assertTrue(text[:match.start()].endswith("Uploaded by "),
                                f"{path.name} names {match.group()} as a stage")

    def test_no_other_doc_names_a_stage_as_the_script_it_replaced(self):
        """The rule above, over every document it does not already read.

        A stage is a `doxo` subcommand, so a document that runs it by path describes the layout the
        packaging deleted. CODING_STANDARDS.md did exactly that, in its own body and in ADR 0001's, for as
        long as the stages took turns landing, because no guard opened either file. `shared/` goes with
        them: it was the folder the shared modules came out of, and they are in the package now.
        """
        for path in [doc for doc in DOCS if doc not in (README, REFERENCE, ROOT / "docs" / "protocol.md")]:
            text = path.read_text()
            document = path.relative_to(ROOT).as_posix()
            for match in STAGE_SCRIPT.finditer(text):
                with self.subTest(document=document, named=match.group()):
                    self.assertTrue(text[:match.start()].endswith("Uploaded by "),
                                    f"{document} names {match.group()} as a stage")
            self.assertNotIn("shared/", text, f"{document} names the folder the modules came out of")

    def test_no_test_refers_to_a_stage_script(self):
        """The tests run the `doxo` command, and nothing reaches a stage by path any more.

        The suite used to run each stage as a file under the scripts folder. `doxo` in this process is
        the only way to run a stage now, for a researcher and for a test alike, so a test naming a path
        there would bring the deleted layout back. The folder is forbidden by name too, because that is
        how the old helper reached it. `tests/fixtures/search.toml` is not a test: it keeps old script
        names in its comments as fixture data.
        """
        for path in sorted((ROOT / "tests").rglob("*.py")):
            if path == OWN:  # this file forbids these names, so it has to spell them out
                continue
            text = path.read_text()
            lines = [f"{path.name}:{n}" for n in reaches_scripts(text)]
            self.assertFalse(lines, f"{path.relative_to(ROOT)} names the scripts folder at {lines}")
            self.assertEqual(names_stage_script(text), [], f"{path.name} names a stage script as a stage")

    def test_no_stage_opens_a_file_it_does_not_close(self):
        """Every read in `src/doxo` is opened inside a `with`, so a handle cannot outlive the expression (bautheac/doxo#186).

        `open(p).read()` and `pathlib.Path(p).read_text()` look the same to a reader and cost the same bytes;
        only the first leaves a handle for the collector to close, and that shows up as a printed warning no
        gate sees. `doxo dedupe` is the case where the two are NOT interchangeable -- it iterates the file on
        purpose so a blank line in a records file still raises -- so the rule is written over the shape of the
        code rather than over which helper was chosen.
        """
        for path in sorted((ROOT / "src" / "doxo").glob("*.py")):
            lines = unclosed_opens(path.read_text())
            self.assertEqual(lines, [], f"{path.name} opens a file outside a with at {lines}")

    def test_the_open_guard_refuses_a_leaked_handle(self):
        refused = ("data = open(p).read()", "rows = [json.loads(l) for l in open(p)]",
                   "body = pathlib.Path(p).open().read()", "def f():\n    return open(path, 'rb').read()",
                   "body = OPENER.open(req).read()", "r = _opener.open(url)",
                   "with lock(open(p).read()):\n    pass")
        allowed = ("with open(p) as f:\n    return f.read()",
                   "with open(a) as x, open(b) as y:\n    pass",
                   "def f():\n    handle = os.open(part, os.O_WRONLY)\n    os.close(handle)",
                   "with OPENER.open(req, timeout=60) as r:\n    return r.read()",
                   "with (opener or _opener).open(url, timeout=90) as r:\n    return r.read()",
                   "with path.open('rb') as opened:\n    return opened.read()")
        for source in refused:
            self.assertTrue(unclosed_opens(source), f"the guard missed {source!r}")
        for source in allowed:
            self.assertEqual(unclosed_opens(source), [], f"the guard refused {source!r}")

    def test_no_test_calls_inside_a_stage_module(self):
        """The seam is the `doxo` command: no test imports a stage module to call its functions.

        A test that imports `doxo.check.check` or `doxo.review.find` and checks a Review of its own
        making proves a Python function, not the command a researcher runs and CI gates on. A test may
        import `doxo.cli` for the stage list (tests/test_shared_modules.py does), which is reading what the
        command offers, not running a stage past it.

        `doxo.sync` and `doxo.library` are exempt for their pure names only: the library adapter seam
        (bautheac/doxo#105) is what lets `plan()` and the decision functions beside it be tested without
        HTTP. A test that needs the real write path uses `run_doxo` with `fake_network`. So `main`, `send`
        and `preview` of `doxo.sync` are refused by name, and so is a bare `import doxo.sync`, after which
        `doxo.sync.send(...)` would be invisible to a line match. Every other stage stays behind the command.
        """
        for path in sorted((ROOT / "tests").glob("*.py")):
            if path == OWN:  # this file names the modules it forbids, so it has to spell them out
                continue
            for why in refused_imports(path.read_text()):
                self.fail(f"{path.name}: {why}: run the stage with run_doxo instead")

    def test_the_import_guard_refuses_what_reaches_past_the_seam(self):
        refused = ("from doxo.sync import send", "from doxo.sync import KeptField, main",
                   "from doxo.sync import (\n    KeptField,\n    preview,\n)", "from doxo.sync import *",
                   "from doxo.library import raw", "import doxo.sync", "import os, doxo.sync", "import doxo.library as lib",
                   "from doxo.review import find", "from doxo import sync", "def f():\n    import doxo.check")
        allowed = ("from doxo.sync import KeptField, change, fingerprint, recorded, to_item",
                   "from doxo.library import MARKER, Library", "from doxo.cli import STAGES", "import doxo.cli",
                   "import unittest")
        for source in refused:
            with self.subTest(source=source):
                self.assertTrue(refused_imports(source))
        for source in allowed:
            with self.subTest(source=source):
                self.assertEqual(refused_imports(source), [])

    def test_the_scripts_folder_holds_only_this_repository_s_tooling(self):
        """The stages left the scripts folder for good. What is there now is this repository's own tooling,
        and a stage script put back there fails this check by name. `__pycache__` is not tooling and not a
        file: an import of one of these modules by hand leaves that folder behind, and the gate must not
        fail because somebody ran a test."""
        tools = sorted(p.name for p in (ROOT / "scripts").iterdir() if p.name != "__pycache__")
        self.assertEqual(tools,
                         ["check-314.sh", "check.sh", "mutation_check.py", "pr-review.sh", "release-check.sh",
                          "retro_digest.py", "secret_scan.py", "ticket_check.py"])


class TestsCiteOnlyWhatAReaderCanOpen(unittest.TestCase):
    """No test says "spec #N": that spec lives outside this repository, so a reader cannot follow it.

    State the behaviour in the docstring instead, or cite a reference this repository holds, such as
    `bautheac/doxo#N` or a path under `docs/adr/`.
    """

    UNRESOLVABLE = re.compile(r"\bspec(?:ification)?\s*#\d+", re.I)

    def test_the_pattern_catches_a_spec_citation(self):
        for cited in ("(spec #2, Out of Scope)", "Spec #2's testing decision", "for the whole of spec #2"):
            with self.subTest(cited=cited):
                self.assertTrue(self.UNRESOLVABLE.search(cited))
        self.assertFalse(self.UNRESOLVABLE.search("see bautheac/doxo#2 and docs/adr/0001-x.md"))

    def test_no_test_cites_a_spec_by_number(self):
        for path in sorted((ROOT / "tests").rglob("*.py")):
            if path == OWN:  # this file spells the pattern out
                continue
            with self.subTest(path=path.name):
                found = self.UNRESOLVABLE.findall(path.read_text())
                self.assertEqual(found, [], f"{path.name} cites {found}: say what it means, or cite an issue here")


class GoldenRecordsMayCiteTheirRevision(unittest.TestCase):
    """A golden test may say which revision and which pre-move script its bytes came from.

    The guard above is what let the scripts folder and the old seam be deleted with confidence, so it
    still refuses any other mention of the folder. Only `git show <rev>:scripts/lit_X.py` passes: it names
    a revision, and reading a file out of history reaches nothing live. CI checks out one commit, so the
    guard reads the form, not the history; each cited revision was checked with `git cat-file -e`.
    """

    CITED = "Bytes of `git show 0d0ef17:scripts/lit_search.py` at the base commit."

    def test_a_citation_that_names_a_revision_passes(self):
        self.assertEqual(reaches_scripts(self.CITED), [])
        self.assertEqual(names_stage_script(self.CITED), [])

    def test_a_citation_with_no_revision_is_refused(self):
        for bare in ("`git show scripts/lit_search.py`", "`git show :scripts/lit_search.py`",
                     "`git show HEAD:scripts/lit_search.py`", "`python3 scripts/lit_search.py <dir>`"):
            with self.subTest(bare=bare):
                self.assertEqual(reaches_scripts(bare), [1])
                self.assertEqual(names_stage_script(bare), ["lit_search.py"])

    def test_a_bare_use_beside_a_citation_is_still_refused(self):
        text = f"{self.CITED}\nsubprocess.run(['scripts/check.sh'])\nfrom scripts import lit_add\n"

        self.assertEqual(reaches_scripts(text), [2])
        self.assertEqual(names_stage_script(f"{self.CITED} then python3 lit_add.py"), ["lit_add.py"])

    def test_the_old_seam_is_still_refused(self):
        self.assertEqual(reaches_scripts("SCRIPTS = ROOT / 'x'"), [1])


class SyncSparesOnlyWhatItSays(unittest.TestCase):
    """No doc says a library item is left untouched without naming the items that claim is true of.

    `doxo sync` queues a change for every item of a work some Search still includes, and PUTs it, so a
    name corrected in the library is replaced on the next run; only an item of a work every Search
    excludes keeps its `lit-status` line. The README once said otherwise, in the bullet above the one that
    contradicts it, and a researcher who trusted it lost a hand repair.

    The condition and the claim have to share a clause, not merely a sentence: the sentence the README
    carried named the exclusion in the clause about *adding* a Work, which is a different claim, and a
    reader who skims the first half of a bullet does not read the rest of it.
    """

    def test_every_claim_about_an_untouched_item_names_the_exclusion(self):
        for path in [README, REFERENCE, *sorted(PACKAGE.glob("*.py"))]:
            for clause in clauses(path.read_text()):
                if not KEPT_ITEM.search(clause):
                    continue
                with self.subTest(path=path.relative_to(ROOT).as_posix(), clause=clause.strip()):
                    self.assertTrue(EXCLUSION.search(clause),
                                    "promises a library item is left untouched without naming the "
                                    "exclusion that makes it true")


class EveryRootDocumentIsRead(unittest.TestCase):
    """A markdown file at the root is in DOCS, the list every doc guard walks.

    The guards iterate DOCS rather than the tree, so a file left out of it is checked by nothing:
    CODING_STANDARDS.md was merged for a whole ticket's worth of merges still naming the scripts the branch
    had deleted, because no check opened it. `docs/` is walked whole, so a new document there is seen.
    """

    def test_no_markdown_file_at_the_root_sits_outside_the_list(self):
        for path in sorted(ROOT.glob("*.md")):
            with self.subTest(document=path.name):
                self.assertIn(path, DOCS, f"{path.name} is a document no guard reads")


class LinksResolve(unittest.TestCase):
    """Every link a reader can follow out of the README, the reference, the development notes and the protocol goes somewhere."""

    def test_every_relative_link_points_at_a_file_that_is_there(self):
        for path in (README, REFERENCE, ROOT / "docs" / "development.md", ROOT / "docs" / "protocol.md"):
            text = path.read_text()
            for target in LINK.findall(text):
                with self.subTest(link=target, path=path.name):
                    place, _, anchor = target.partition("#")
                    if place.startswith(("http://", "https://", "mailto:")) and not place.startswith(OWN_PAGES):
                        continue
                    if place.startswith(OWN_PAGES):
                        place = str(ROOT / place.split("/main/", 1)[1])
                    linked = (path.parent / place).resolve() if place else path
                    if place:
                        self.assertTrue(linked.exists(), f"{path.name} links {place!r}")
                    if anchor and linked.is_file():
                        self.assertIn(anchor, heading_slugs(linked.read_text()),
                                      f"{path.name} links an anchor {linked.name} has no heading for")
                    self.assertTrue(place or anchor, f"{path.name} holds an empty link")

    def test_the_readme_links_only_absolute_urls(self):
        """PyPI renders the README away from the repository, where a relative link leads nowhere."""
        for target in LINK.findall(README.read_text()):
            with self.subTest(link=target):
                self.assertTrue(target.startswith(("http://", "https://", "mailto:")),
                                f"README.md links {target!r}, which is broken on PyPI: link {OWN_PAGES[0]}...")

    def test_no_instruction_points_at_the_deleted_scripts_readme(self):
        for path in instructions():
            if path == OWN:
                continue
            self.assertNotIn("scripts/README", path.read_text(encoding="utf-8", errors="replace"),
                             f"{path.relative_to(ROOT)} points at a deleted file")
        # In the package the whole file is checked, not only its docstrings: a stage's stop line is a
        # pointer too, and the last one that named the deleted file was corrected when the scripts went.
        for path in sorted(PACKAGE.glob("*.py")):
            text = path.read_text()
            self.assertNotIn("scripts/README", text, f"{path.name} points at a deleted file")


class TheTreeWalkSkipsNestedCheckouts(unittest.TestCase):
    """An agent's worktree is a full copy of this tree, so a walk that enters one reads every file twice."""

    def test_a_planted_file_in_either_worktree_folder_is_not_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for planted in (".qwen/worktrees/x/tests/test_planted.py", ".claude/worktrees/x/tests/test_planted.py",
                            "tests/test_kept.py"):
                (root / planted).parent.mkdir(parents=True, exist_ok=True)
                (root / planted).write_text("")
            self.assertEqual([p.relative_to(root).as_posix() for p in repository_text(root)],
                             ["tests/test_kept.py"])


class SetupCommandsAreListedApartFromStages(unittest.TestCase):
    """`doxo --help` keeps two lists, and only the stage one is what the numbered docs rows come from.

    A stage writes the file the next stage reads, so it has a row in the numbered lists of README.md and
    docs/reference.md, which the classes above compare with `doxo --help` one for one. A setup command
    (`doxo guide`, and the `init`, `keys`, `new-search`, `status` and `screen` built on the same seam) has no
    such row: it sets a Review up or says what it still needs (bautheac/doxo#154). So it prints under a
    heading of its own, and these guards are what stop a setup ticket from reaching for a stage row to make
    it appear, which would tell the README that a stage now waits on `doxo guide`.
    """

    def setup_heading(self):
        """The command names `doxo --help` prints under the setup heading."""
        printed, code = run_doxo(["--help"], serve=offline)
        self.assertEqual(code, 0, printed)
        section = printed.split("setup commands:\n", 1)[1]
        # A listed command sits at a two-space indent with its one line after a gap. The heading's own
        # description runs on after one space, and a wrapped line starts deeper in than two spaces.
        return re.findall(r"^ {2}(\S+) {2,}", section, re.M)

    def test_the_setup_commands_are_listed_under_a_heading_of_their_own(self):
        self.assertEqual(self.setup_heading(), [name for name, _, _ in SETUP],
                         "doxo --help does not list the setup commands the command has")

    def test_the_stage_heading_holds_the_stages_and_only_the_stages(self):
        self.assertEqual(help_stages(), [stage for stage, _, _ in STAGES],
                         "doxo --help's stage list is not the stages the command has")

    def test_no_setup_command_is_listed_as_a_stage(self):
        setup = {name for name, _, _ in SETUP}
        self.assertEqual([stage for stage in help_stages() if stage in setup], [],
                         "a setup command is listed among the stages, so the README owes it a stage row")

    def test_the_readme_stage_section_sends_the_reader_to_the_guide(self):
        section = README.read_text().split("## The stages\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("doxo guide", section, "the README's stage list never names doxo guide")


class GuideWalksTheStagesInTheHelpOrder(unittest.TestCase):
    """`doxo guide` numbers the same stages `doxo --help` lists, in the same order.

    The walkthrough is a text file, so unlike the help it is never generated from the stages: a stage that
    landed without a line in it would send a researcher past the step that produces their next file
    (bautheac/doxo#154). The guide opens each stage step with its number and its command, which is the shape
    read here. A stage ticket adds the row to the text as well as to STAGES.
    """

    def test_the_guide_numbers_every_stage_in_the_order_the_help_lists_them(self):
        printed, code = run_doxo(["guide"], serve=offline)
        self.assertEqual(code, 0, printed)
        numbered = re.findall(r"^(\d+)\. doxo (\S+)$", printed, re.M)

        self.assertEqual([name for _, name in numbered], help_stages(),
                         "the guide's numbered stages are not the stages doxo has")
        self.assertEqual([int(number) for number, _ in numbered], list(range(1, len(numbered) + 1)),
                         "the guide numbers its stage steps out of sequence")


if __name__ == "__main__":
    unittest.main()


class ReadmeStatesTheShortTitleThreshold(unittest.TestCase):
    """The number that tells a long title from a short one is in the reference, and both sites keep to it.

    `doxo.kept_rows` and `doxo.check` each hold the number, since the checker shares no code with the
    stages (ADR 0001). docs/reference.md names it, so a reader of doxo alone knows what `doxo check` accepts.
    """

    def test_the_reference_gives_the_threshold_the_code_uses(self):
        from doxo import check, kept_rows
        stated = int(re.search(r"(\d+) characters or fewer", REFERENCE.read_text()).group(1))
        for length, long_enough in ((stated, False), (stated + 1, True)):
            title = "a" * length
            with self.subTest(length=length):
                self.assertEqual(bool(kept_rows.title_keys({"title": title})), long_enough)
                years = [{"title": title, "year": y} for y in (2020, 2021)]
                self.assertEqual(check.one_paper(years[:1], years[1:]), long_enough)
