"""A faked run starts afresh, whichever module of `doxo` a test module imported before it (bautheac/doxo#201).

`faked` forgets the `doxo` modules a run imported. Left to the import system alone, a package imported before
the run keeps the submodules of an earlier run as attributes, so `from doxo import source_fetch` in one stage
and `from doxo.source_fetch import Failed` in another could name two copies of the module, and a stage's
`except Failed` missed the `Failed` another stage raised.
"""
import importlib, pathlib, subprocess, sys, unittest

import doxo.cli  # noqa: F401  -- imported at module scope on purpose: it is what loads the package before any run

from fake_network import faked, offline


class EachRunStartsAfresh(unittest.TestCase):
    def test_a_module_of_an_earlier_run_is_not_reachable_through_the_package(self):
        with faked(offline):
            importlib.import_module("doxo.source_fetch")
        with faked(offline):
            package = importlib.import_module("doxo")
            self.assertFalse(hasattr(package, "source_fetch"), "a module of the earlier run is still there")


class NoHandleIsLeftForTheCollector(unittest.TestCase):
    """The handles the harness used to leave open are closed, so no ResourceWarning reaches a run.

    A warning raised inside `__del__` is printed and dropped: the suite reports OK under
    `-W error::ResourceWarning` while still printing the leaked handle, so the child run reads stderr
    instead (bautheac/doxo#269).
    """
    TESTS = pathlib.Path(__file__).resolve().parent
    CASES = ("test_library_sync.Writes.test_a_failed_read_stops_the_run_before_anything_is_written",
             "test_search_definition.Snowball.test_the_topic_rule_is_the_definition_s")

    def test_the_harness_leaves_no_handle_open(self):
        run = subprocess.run([sys.executable, "-W", "error::ResourceWarning", "-m", "unittest", "-q", *self.CASES],
                             cwd=self.TESTS, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("ResourceWarning", run.stderr)


if __name__ == "__main__":
    unittest.main()
