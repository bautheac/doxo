"""The check gate names folders and never the whole tree.

Agents create nested worktrees under `.claude/worktrees/` and `.qwen/worktrees/`, each a full copy of this
repository. A gate command that walks from the root (`ruff check .`, `find .`, `**`) lints those copies as
this checkout's own source: red in the working tree, green in CI and on a clean export. The gate is read
as source, the shape tests/test_glob_patterns.py uses, because running it against a decoy checkout would
install and lint for minutes to learn what one line says.
"""
import pathlib, re, shlex, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
GATE = ROOT / "/".join(["scripts", "check.sh"])  # the folder name is kept out of tests by test_docs
MUTATOR = "/".join(["scripts", "mutation_check.py"])  # the same reason
GITIGNORE = ROOT / ".gitignore"
LOCK = ".doxo-check.lock"


OPERATORS = {"&&", "||", ";", "|", "&"}
REDIRECT = re.compile(r"^\d*&?>+$")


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
    """The words of one command that reach past a named folder, or that leave the folder to the tool.

    A word after a redirection arrow is where output goes rather than what a tool reads, so the gate can
    silence a probe without that device counting as a tree it walks. The arrow eats one word only, because
    the guard reads by position and a destination is the only thing an arrow owns.
    """
    if words[0] == "cd":  # the gate's own first step, into the root it then names folders under
        return []
    destinations = {index + 1 for index, word in enumerate(words) if REDIRECT.match(word)}
    found = [word for index, word in enumerate(words) if index not in destinations
             and ("**" in word or word == "*" or not word.startswith("-") and not below_root(word, folder=False))]
    if "find" in words:
        found.append("find")
    if any(w.split("@")[0] == "ruff" for w in words):
        # Whatever options come first, and however many take values, ruff lints the trailing folders,
        # and with none it takes the root. So a ruff command must end in folders that exist below it, after
        # a word that is not an option, since an option's value can look like a folder.
        trailing = []
        for w in reversed(words):
            if w.startswith("-") or not below_root(w):
                break
            trailing.append(w)
        before = words[len(words) - len(trailing) - 1] if trailing else ""
        if "check" not in words or not trailing or before.startswith("-"):  # `--exclude src` names no path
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
                       "uvx ruff@0.17.7 --config pyproject.toml check",
                       "uvx ruff@0.17.7 --config pyproject.toml check --select E9,F",
                       "uvx ruff@0.17.7 check --select E9,F --exclude src",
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
                       "yamllint src/..",
                       "yamllint . > /dev/null",
                       "find / > /dev/null",
                       "shellcheck src tests scripts docs README.md > out.txt && yamllint ."):
            with self.subTest(broken=broken):
                self.assertNotEqual([w for words in commands(broken) for w in whole_tree_words(words)], [])

    def test_an_arrow_speaks_for_the_destination_alone(self):
        """Silencing a probe is not the gate reaching outside a folder, which is what let the lock exist.

        The scan reads operands by position, so it has to know that the word an arrow points at is a
        destination. It stops there: the word after the destination is an operand again, and a redirect cannot
        excuse a whole tree handed to the tool before it.
        """
        for line in ('mkdir "$lock" 2>/dev/null', "git rev-parse --absolute-git-dir 2>/dev/null || true",
                     f"uv run -q python {MUTATOR} > /dev/null",
                     "printf %s x | tr -d ' ' > /dev/null"):
            with self.subTest(command=line):
                self.assertEqual([w for words in commands(line) for w in whole_tree_words(words)], [])


def lock_problems(text, ignores=None):
    """Every way the gate can leave a second run in the same tree unrefused, named.

    Read as text, with the same shape as the scan above: the property is about the order the steps run in, so
    it is the position of the mutating step that gives the lock its meaning. A lock taken after that step is
    a lock around nothing, and a lock nobody removes is a gate that blocks its own tree. `ignores` is the
    `.gitignore` list the lock has to appear in, so the case where it does not can be run and not argued.
    """
    if ignores is None:
        ignores = GITIGNORE.read_text(encoding="utf-8").splitlines()
    step = text.find(MUTATOR)
    held = text.find('mkdir "$lock"')
    if step == -1:
        return ["the step that rewrites sources in place is gone, so nothing here needs a lock"]
    if held == -1 or held > step:
        return ["the gate takes no lock before the step that rewrites sources in place"]
    setup, contended = text[:step], text[held:step]
    problems = []
    if f"lock={LOCK}" not in setup.splitlines():
        problems.append("the lock is not a folder of the tree itself, so a container mounting that tree takes a "
                        "different lock from the host running beside it")
    if LOCK not in ignores:
        problems.append("the lock is not ignored, so an interrupted run leaves the checkout looking dirty")
    if not re.search(r"\bexit [1-9]\b", contended):
        problems.append("a contended lock lets the second run carry on and print a verdict anyway")
    if 'rmdir "$lock"' not in contended or "EXIT" not in contended:
        problems.append("nothing removes the lock, so one interrupted run blocks every later one")
    return problems


class TheGateRunsOncePerTree(unittest.TestCase):
    """Two gates in one tree edit the same sources, so neither verdict describes anything.

    The mutation step rewrites a file under the package and restores it, row by row. Measured: a run measured
    three interpreters by starting three gates in one checkout, all three printed the clean line, and the
    numbers were only believed after a rerun with one worktree each (bautheac/doxo#259). The gate is read as
    text here for the same reason the scan above reads it as text, and the contended lock was also driven for
    real: the second gate exited 1 while the first held it.
    """

    def test_the_gate_as_written_locks_its_tree_before_it_writes(self):
        self.assertEqual(lock_problems(GATE.read_text()), [])

    def test_the_guard_catches_each_way_the_gate_can_share_a_tree(self):
        gate = GATE.read_text()
        for broken in (gate.replace('if ! mkdir "$lock" 2>/dev/null; then', 'if false; then'),
                       gate.replace("    exit 1\nfi", "    echo carried on anyway\nfi"),
                       gate.replace("trap 'rmdir \"$lock\" 2>/dev/null || true' EXIT\n", ""),
                       gate.replace(f"lock={LOCK}", "lock=/tmp/doxo-check.lock"),
                       gate.replace(f"lock={LOCK}", 'lock="$git_dir/doxo-check.lock"'),
                       gate.replace(f"uv run -q python {MUTATOR}", "uv run -q echo gone")):
            with self.subTest(broken=broken[:60]):
                self.assertNotEqual(lock_problems(broken), [])

    def test_a_lock_outside_the_tree_is_two_locks_for_one_tree(self):
        """The rule the container taught the design.

        `check-314.sh` mounts the working tree alone at /w, so for a linked worktree the git directory is not
        reachable from inside that container: `git rev-parse --absolute-git-dir` over a `.git` file pointing
        outside the mount exits 128, which was reproduced. A lock stored beside that metadata is a different
        folder for the host run and the container run of one tree, and each edits what the other is judging.
        """
        moved = GATE.read_text().replace(f"lock={LOCK}", 'lock="$git_dir/x"')
        self.assertTrue(any("container" in problem for problem in lock_problems(moved)))

    def test_a_lock_nobody_ignores_leaves_the_checkout_looking_dirty(self):
        self.assertTrue(any("ignored" in problem
                            for problem in lock_problems(GATE.read_text(), ignores=[])))


if __name__ == "__main__":
    unittest.main()
