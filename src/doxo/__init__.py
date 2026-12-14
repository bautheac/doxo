"""doxo: the literature search pipeline, its stages in stage order, and its setup commands.

The stage modules and the modules they share live flat in this package: `doxo.shortlist`, not
`doxo.shared.shortlist`. A stage takes a helper as `from doxo.source_fetch import fetch`.
"""
from importlib.metadata import version

# The version of the installed doxo, which is what `doxo --version` records in a search log.
__version__ = version("doxo")
