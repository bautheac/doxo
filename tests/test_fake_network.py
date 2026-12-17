"""A faked run starts afresh, whichever module of `doxo` a test module imported before it (bautheac/doxo#201).

`faked` forgets the `doxo` modules a run imported. Left to the import system alone, a package imported before
the run keeps the submodules of an earlier run as attributes, so `from doxo import source_fetch` in one stage
and `from doxo.source_fetch import Failed` in another could name two copies of the module, and a stage's
`except Failed` missed the `Failed` another stage raised.
"""
import importlib, unittest

import doxo.cli  # noqa: F401  -- imported at module scope on purpose: it is what loads the package before any run

from fake_network import faked, offline


class EachRunStartsAfresh(unittest.TestCase):
    def test_a_module_of_an_earlier_run_is_not_reachable_through_the_package(self):
        with faked(offline):
            importlib.import_module("doxo.source_fetch")
        with faked(offline):
            package = importlib.import_module("doxo")
            self.assertFalse(hasattr(package, "source_fetch"), "a module of the earlier run is still there")


if __name__ == "__main__":
    unittest.main()
