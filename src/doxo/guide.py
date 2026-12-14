"""`doxo guide`: the workflow of the installed version, printed from inside the package.

The walkthrough is a text file beside this module rather than strings in code: the ticket that rewrites the
guide edits `guide.txt`, and nothing here has to know what it says. Being in the package is the point -- it
rides in the wheel, so `uv tool install doxo` answers a reader who has no repository beside them, and the
text is always the one that matches the code they ran.

`doxo guide` is a setup command, not a stage: it is listed under "setup commands" in `doxo --help` and
dispatched by `doxo.cli` outside STAGES. It asks no Source and writes no file.
"""
import argparse
from importlib.resources import files


def main(argv):
    """Print the walkthrough and end. `argv` is the words after the subcommand, and there is only ever -h."""
    parser = argparse.ArgumentParser(prog="doxo guide",
                                     description="print the workflow of this doxo, for the researcher and the agent "
                                                 "working with them: it asks nothing and writes nothing")
    parser.parse_args(argv)
    print(files("doxo").joinpath("guide.txt").read_text(encoding="utf-8"), end="")
