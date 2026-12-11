"""The modules the stages share live in the doxo package, not beside the stage scripts.

The stage scripts are their users, so this is the seam: what the package offers them, and that the
old copy under `scripts/` is gone rather than left behind to drift. Stage behaviour is proved by the
tests that run whole stages, unchanged.
"""
import ast, importlib, sys, unittest
from unittest import mock

from fake_network import ROOT, SCRIPTS

PACKAGE = ROOT / "src/doxo"

# The modules the stages share, under the name the package gives each.
SHARED = ("source_fetch", "shortlist", "work_identity", "kept_rows", "safe_write", "open_copy",
          "pdf_identity", "search_definition")


def package_imports(path):
    """Each `from doxo...` line of a file: the module, and the names it takes from it."""
    taken = {}
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "doxo":
            taken[node.module] = [alias.name for alias in node.names]
    return taken


class SharedModulesInThePackage(unittest.TestCase):
    def test_the_package_offers_each_shared_module_under_its_own_name(self):
        for name in SHARED:
            with self.subTest(module=name):
                self.assertEqual(importlib.import_module(f"doxo.{name}").__name__, f"doxo.{name}")

    def test_every_stage_takes_the_shared_names_the_package_offers(self):
        for script in sorted(SCRIPTS.glob("lit_*.py")):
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

    def test_every_other_script_still_takes_something_from_the_package(self):
        unused = {s.name for s in SCRIPTS.glob("lit_*.py") if not package_imports(s)}
        self.assertEqual(unused, set())

    def test_no_copy_of_the_shared_modules_remains_beside_the_scripts(self):
        self.assertFalse((SCRIPTS / "shared").exists())
        with mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            for name in (*SHARED, "shared"):
                with self.subTest(name=name):
                    sys.modules.pop(name, None)
                    with self.assertRaises(ImportError):
                        importlib.import_module(name)


if __name__ == "__main__":
    unittest.main()
