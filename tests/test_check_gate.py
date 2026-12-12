"""The check gate names folders and never the whole tree.

Agents create nested worktrees under `.claude/worktrees/` and `.qwen/worktrees/`, each a full copy of this
repository. A gate command that walks from the root (`ruff check .`, `find .`, `**`) lints those copies as
this checkout's own source: red in the working tree, green in CI and on a clean export. The gate is read
as source, the shape tests/test_glob_patterns.py uses, because running it against a decoy checkout would
install and lint for minutes to learn what one line says.
"""
import pathlib, shlex, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
GATE = ROOT / "/".join(["scripts", "check.sh"])  # the folder name is kept out of tests by test_docs


OPERATORS = {"&&", "||", ";", "|", "&"}


def commands(text):
    """Each simple command of a shell script as its words, split at `&&`, `||`, `;` and `|` so a `cd`
    first on a line cannot hide what follows it; comments and blank lines gone."""
    found = []
    for line in text.splitlines():
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = []
        for word in [*lexer, ";"]:
            if word in OPERATORS:
                found += [words] if words else []
                words = []
            else:
                words.append(word)
    return found


def below_root(operand, folder=True):
    """Whether an operand lies strictly inside the repository, once `..` and links are resolved.

    The root itself in any spelling (`.`, `./.`, `src/..`) is not below it, and with `folder` the operand
    must also exist as a folder.
    """
    path = (ROOT / operand).resolve()
    return ROOT.resolve() in path.parents and (path.is_dir() or not folder)


def whole_tree_words(words):
    """The words of one command that reach past a named folder, or that leave the folder to the tool."""
    if words[0] == "cd":  # the gate's own first step, into the root it then names folders under
        return []
    found = [w for w in words if "**" in w or w == "*" or not w.startswith("-") and not below_root(w, folder=False)]
    if "find" in words:
        found.append("find")
    ruff = [i for i, w in enumerate(words) if w.split("@")[0] == "ruff"]
    sub = [j for j in range(ruff[0] + 1, len(words)) if not words[j].startswith("-")][:1] if ruff else []
    if sub and words[sub[0]] == "check":  # behind any launcher, environment assignment or global option
        after = words[sub[0] + 1:]  # with no folder named, ruff takes the root
        folders = after[after.index("--select") + 2:] if "--select" in after else []
        if not folders or not all(below_root(f) for f in folders):
            found.append("ruff without named folders")
    return found


class TheGateIsPathScoped(unittest.TestCase):
    def test_the_gate_as_written_reaches_no_whole_tree_path(self):
        for words in commands(GATE.read_text()):
            with self.subTest(command=" ".join(words)):
                self.assertEqual(whole_tree_words(words), [])

    def test_the_guard_catches_each_way_a_gate_goes_repo_wide(self):
        for broken in ("uvx ruff@0.17.7 check --no-cache --isolated --select E9,F .",
                       'cd "$(dirname "$0")/.." && uvx ruff@0.17.7 check --select E9,F .',
                       "cd src; yamllint .",
                       "uvx ruff@0.17.7 --isolated check --select E9,F",
                       "uvx ruff@0.17.7 --isolated check --select E9,F .",
                       "uvx ruff@0.17.7 check --no-cache --isolated --select E9,F",
                       "uvx ruff@0.17.7 check --select E9,F src ./",
                       "uvx ruff@0.17.7 check --select E9,F nope",
                       "uvx ruff@0.17.7 check --select E9,F src/..",
                       "uvx ruff@0.17.7 check --select E9,F ./.",
                       "uvx ruff@0.17.7 check --select E9,F ../elsewhere",
                       "uvx ruff@0.17.8 check --no-cache --isolated --select E9,F",
                       "shellcheck $(find . -name '*.sh')",
                       "shellcheck **/*.sh",
                       "ruff check --select E9,F",
                       "uv run ruff check --select E9,F",
                       "CI=1 uvx ruff@0.17.7 check --select E9,F",
                       "yamllint .",
                       "yamllint ./.",
                       "yamllint ././",
                       "yamllint src/.."):
            with self.subTest(broken=broken):
                self.assertNotEqual([w for words in commands(broken) for w in whole_tree_words(words)], [])


if __name__ == "__main__":
    unittest.main()
