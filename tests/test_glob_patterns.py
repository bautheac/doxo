"""No glob pattern in the package may read a folder it was given as pattern syntax.

Every glob in `src/doxo` starts from a folder `doxo.toml` names: a Search's folder, the searches folder, or
the folder beside it. Until #14 a stage reached a Search through the relative path the researcher typed
(`docs/research/search-a`), so no folder above the searches folder ever entered its patterns. #14 made
`find().search(name)` hand back an absolute path, and four of those globs kept interpolating it raw. Read as
pattern syntax a bracketed folder is a character class, so a Review cloned into `review [2026]` left
`doxo dedupe` with no **Records** at all: it wrote an empty `works.jsonl` over the Review's own, printed
`records 0` and exited 0. A `*` fails the other way -- it matches the folder beside it -- and the stage reads
another Review's files as its own.

The globs that were already right escape their folder, and this guard takes its shapes from them:
`glob.escape(...)` at the interpolation, and a local assigned `here = glob.escape(search)` as `doxo check`
writes. The third shape it accepts is one the package writes nowhere today: `os.path.join(glob.escape(folder),
"search-*")`, with which `doxo search_files` listed the Searches beside a Search until bautheac/doxo#113 made it
ask `doxo search_name`'s rule instead. It stays accepted because the guard is about the escape and not about
which folders a pattern lists, and a glob of a folder `doxo.toml` names may well be written that way again. The
rule is blunt on purpose: a glob pattern interpolates nothing that did not go through `glob.escape`, so an
eleventh glob cannot be written the way these four were. It reads only each call's pattern argument, and only
what an f-string interpolates -- a path handed to `open` is a path and not a pattern, which is the distinction
the four sites lost.

The file walks those calls for a second question, because the walk is the answer to both: which module of the
package may name a **Records** file in a pattern at all. `doxo dedupe` owns `records*.jsonl`, so a second
module naming it is a second rule for what the **Records** are and how they are read, which is what the
accessor `doxo dedupe` lends a stage exists to remove (bautheac/doxo#113, bautheac/doxo#140).
"""
import ast, unittest

from fake_network import ROOT

PACKAGE = ROOT / "src" / "doxo"

# Every call that takes a glob pattern: the module's two functions, and the same shape on a Path.
GLOBBER = ("glob", "iglob", "rglob")


def glob_calls(source):
    """Each call in this source whose first positional argument is a glob pattern."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in GLOBBER:
            yield node


def escaped_locals(source):
    """The names this file assigns from `glob.escape`, as `here = glob.escape(search)`."""
    held = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign) and "glob.escape" in ast.unparse(node.value):
            held |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    return held


def unescaped_patterns(source):
    """(line, pattern) for each glob pattern in this source that interpolates something unescaped."""
    escaped, found = escaped_locals(source), []
    for call in glob_calls(source):
        if not call.args:
            continue
        for joined in (n for n in ast.walk(call.args[0]) if isinstance(n, ast.JoinedStr)):
            for value in joined.values:
                if not isinstance(value, ast.FormattedValue) or isinstance(value.value, ast.JoinedStr):
                    continue
                written = ast.unparse(value.value)
                if "glob.escape" in written:
                    continue
                if isinstance(value.value, ast.Name) and value.value.id in escaped:
                    continue
                found.append((call.lineno, ast.unparse(call.args[0])))
                break
    return found


def records_patterns(source):
    """The lines in this source where a glob pattern names a **Records** file."""
    found = []
    for call in glob_calls(source):
        named = [c.value for c in ast.walk(call) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
        if any("records" in value for value in named):
            found.append(call.lineno)
    return found


# What forgetting the rule looks like, and what following it looks like. Both are planted here so this guard
# is known to bite on the first and stay quiet on the second: a check nothing ever fails is not a check.
PLANTED = (
    ("glob.glob of a Search's records", 'glob.glob(f"{D}/records*.jsonl")', "D"),
    ("glob.iglob of a search folder", 'glob.iglob(f"{search}/*.jsonl")', "search"),
    ("Path.glob of a folder's PDFs", 'fulltext.glob(f"{folder}/*.pdf")', "folder"),
)
ACCEPTED = (
    ("the escape at the interpolation", 'glob.glob(f"{glob.escape(D)}/records*.jsonl")'),
    ("the doxo check shape", 'here = glob.escape(search)\nglob.glob(f"{here}/screening*.txt")'),
    ("the sibling-folder glob search_files used to write",
     'glob.glob(os.path.join(glob.escape(os.path.dirname(here)), "search-*", ""))'),
    ("a pattern with nothing interpolated", 'glob.glob("*.jsonl")'),
)


class GlobPatternsEscapeTheFolderPath(unittest.TestCase):
    def test_no_package_glob_interpolates_an_unescaped_path(self):
        offenders = {}
        for path in sorted(PACKAGE.glob("*.py")):
            named = unescaped_patterns(path.read_text())
            if named:
                offenders[f"{path.name}:" + ",".join(str(line) for line, _ in named)] = [p for _, p in named]

        self.assertEqual(offenders, {}, "a glob pattern interpolates a folder it never escaped")

    def test_the_guard_names_a_planted_site_that_forgets_to_escape(self):
        for label, source, interpolated in PLANTED:
            with self.subTest(site=label):
                found = unescaped_patterns(source)

                self.assertEqual(len(found), 1, f"{label} passes a guard that must fail it")
                self.assertIn(interpolated, found[0][1], f"{label} is reported without its pattern")

    def test_the_guard_leaves_alone_a_site_that_escapes_the_folder(self):
        for label, source in ACCEPTED:
            with self.subTest(site=label):
                self.assertEqual(unescaped_patterns(source), [], f"{label} fails a guard it should pass")


class RecordsFilesAreGlobbedByOneModule(unittest.TestCase):
    """One module of the package names the **Records** files in a glob pattern, and it is `doxo dedupe`'s."""

    def test_no_module_of_the_package_names_the_records_files_in_a_glob_pattern(self):
        globs = {path.name: len(records_patterns(path.read_text())) for path in sorted(PACKAGE.glob("*.py"))}

        self.assertEqual({name: n for name, n in globs.items() if n}, {"dedupe.py": 1},
                         "one glob of the Records files in the package, and it is dedupe's")


if __name__ == "__main__":
    unittest.main()
