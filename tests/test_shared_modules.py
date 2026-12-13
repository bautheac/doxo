"""The modules the stages share live in the doxo package, and the package is their only home.

The stages are modules of the package now, so this is the seam: what the package offers them, that
every one of them takes it that way, and that no top-level copy is left to drift from it. Stage
behaviour is proved by the tests that run whole stages through the `doxo` command.
"""
import ast, importlib, sys, unittest

from doxo.cli import STAGES
from fake_network import ROOT

PACKAGE = ROOT / "src/doxo"

# The modules the stages share, under the name the package gives each.
SHARED = ("source_fetch", "shortlist", "work_identity", "kept_rows", "search_files", "safe_write",
          "open_copy", "pdf_identity", "search_definition", "work_ids", "sources")


def stage_modules():
    """The file of every stage the `doxo` command lists."""
    return [PACKAGE / f"{module}.py" for _, module, _ in STAGES]


def package_imports(path):
    """Each `from doxo...` line of a file: the module, and the names it takes from it."""
    taken = {}
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "doxo":
            taken[node.module] = [alias.name for alias in node.names]
    return taken


def work_row_folds(source):
    """The lines where this module folds `work_rows` into a dict keyed by an ID, row for row.

    That shape is how three stages settled which row of an ID speaks, with the rule in a comment nobody runs
    (bautheac/doxo#141). Only the fold's own shape is read: a dict comprehension whose key is the loop row's
    ID and whose value is that row, iterating over something naming `work_rows`. A fold over a variable
    holding those rows is invisible here, which is why the stages are pinned running as well.
    """
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.DictComp) or len(node.generators) != 1:
            continue
        key, value, gen = node.key, node.value, node.generators[0]
        if (isinstance(key, ast.Subscript) and isinstance(key.slice, ast.Constant)
                and key.slice.value == "id" and isinstance(key.value, ast.Name)
                and isinstance(value, ast.Name) and value.id == key.value.id == gen.target.id
                and "work_rows" in ast.unparse(gen.iter)):
            found.append(node.lineno)
    return found


class SharedModulesInThePackage(unittest.TestCase):
    def test_the_package_offers_each_shared_module_under_its_own_name(self):
        for name in SHARED:
            with self.subTest(module=name):
                self.assertEqual(importlib.import_module(f"doxo.{name}").__name__, f"doxo.{name}")

    def test_every_stage_takes_the_shared_names_the_package_offers(self):
        for script in stage_modules():
            for module, names in package_imports(script).items():
                for name in names:
                    with self.subTest(script=script.name, name=f"{module}.{name}"):
                        try:
                            getattr(importlib.import_module(module), name)
                        except AttributeError:  # as `from doxo import shortlist` takes a module
                            importlib.import_module(f"{module}.{name}")

    def test_the_checker_reads_the_bibliography_with_its_own_code(self):
        """ADR 0001: doxo check parses the bibliography itself, so it cannot accept what the writer
        gets wrong. The Review config is the only module it takes from the package."""
        self.assertEqual(list(package_imports(PACKAGE / "check.py")), ["doxo.review"])

    def test_every_stage_still_takes_something_from_the_package(self):
        unused = {s.name for s in stage_modules() if not package_imports(s)}
        self.assertEqual(unused, set())

    def test_no_copy_of_a_shared_module_remains_outside_the_package(self):
        """Importing one of these names bare would reach an old copy instead of `doxo.<name>`."""
        for name in (*SHARED, "shared"):
            with self.subTest(name=name):
                sys.modules.pop(name, None)
                with self.assertRaises(ImportError):
                    importlib.import_module(name)


class WorkRowsAreFoldedByOneModule(unittest.TestCase):
    """One module of the package folds a **Search**'s works rows into one row per ID, and it is `work_ids`.

    Which row an ID gives up its fields is one rule, and three stages answered it themselves until it had a
    name: `add.py` in a comment, `snowball.py` and `expand.py` in none at all (bautheac/doxo#141). Two
    answers that agree today are free to drift tomorrow, and nothing fails when they do -- the data moves.
    So the claim is walked, as the **Records** ownership claim is in `tests/test_glob_patterns.py`.

    What the walk cannot see is a fold over a variable that holds the rows, which is how `expand.py` reads
    them into `known` before folding. The stages are what cover that, running: `tests/test_add.py` and
    `tests/test_expand.py` each hold one ID in two files and name the row that won.
    """

    def test_no_module_folds_the_works_rows_of_a_search(self):
        folded = {path.name: work_row_folds(path.read_text()) for path in sorted(PACKAGE.glob("*.py"))}

        self.assertEqual({name: lines for name, lines in folded.items() if lines}, {},
                         "a module settles which row of an ID speaks without asking doxo work_ids")

    def test_the_walk_catches_the_fold_this_rule_replaced(self):
        """The line `add.py` carried until bautheac/doxo#141, planted here: a check nothing ever fails is
        not a check, and this one is worth nothing unless it bites on the shape it was written for."""
        self.assertEqual(work_row_folds('meta = {r["id"]: r for r in work_rows(D)}\n'), [1])

    def test_the_walk_leaves_alone_a_read_that_answers_nothing(self):
        for label, source in (
                ("the fold asked of the module that owns it", "meta = one_per_id(work_rows(D))\n"),
                ("the rows kept as the list they came as", "known = list(work_rows(D))\n"),
                ("a map of one field, which picks no row", 'codes = {w["id"]: w["code"] for w in work_rows(D)}\n')):
            with self.subTest(site=label):
                self.assertEqual(work_row_folds(source), [], f"{label} fails a guard it should pass")


if __name__ == "__main__":
    unittest.main()
