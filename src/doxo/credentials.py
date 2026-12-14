"""The environment variables a stage asks its sources with, and nothing else.

doxo reads keys from environment variables under today's names: not a field of `doxo.toml`, not a key
file, not a word on the command line, so a researcher can supply them in whatever way their machine
uses. Where they are kept is the researcher's own business: nothing here names a place keys live, and
no message prints a value.

A stage declares what it asks with in `ASKS_WITH` and calls `stop_if_missing` once, right after it has
chosen its Review: before it opens a data file, before it asks a source anything. A variable it needs
that is not set is a mistake worth stopping for, so the run ends with one line naming it rather than
half an answer, a traceback, or a request sent with no key in it.
"""
import os
import sys


def credential(name):
    """The value of the credential `name`, or None when nothing holds it.

    The one place doxo looks a credential up, so a stage asks by name rather than reading the environment of
    its own accord. Every caller names it in the code rather than building the name, which is what lets
    tests/test_credentials.py read a stage's needs out of its file.
    """
    return os.environ.get(name)


def stop_if_missing(*names):
    """Exit with one line naming every variable in `names` the environment does not hold.

    Returns nothing when all of them are set. The names go out, never the values.
    """
    missing = [name for name in names if credential(name) is None]
    if missing:
        listed = " and ".join(missing)
        one = "variable is" if len(missing) == 1 else "variables are"
        sys.exit(f"no {listed} environment {one} set: doxo reads credentials from the environment only, "
                 "so nothing was written")
