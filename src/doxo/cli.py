"""The `doxo` command: one subcommand per stage, in stage order.

The command reads the stage name and nothing else. Each stage parses its own arguments, so the
words after the stage name reach it unchanged and `doxo <stage> --help` shows that stage's
arguments and what it writes rather than the command's.

A stage ticket adds a stage in two edits:

1. Write `src/doxo/<stage>.py` with `main(argv)`, where `argv` is the words after the subcommand.
   Inside `main` -- never at import -- build `argparse.ArgumentParser(prog="doxo <stage>")` with
   the stage's arguments and a description saying what the stage writes, then parse `argv` and do
   what the script it replaces does. Failure keeps the script's shape: `sys.exit("why it stopped")`
   to write nothing, `sys.exit(1)` to report problems. Nothing happens at import time: no
   arguments read, no file touched, no request made.
2. Add its row to STAGES below, in stage order: the subcommand, the module in this package, and
   the one line `doxo --help` shows for it.

No stage module is imported unless its subcommand runs.
"""
import argparse
import importlib
import sys

from doxo import __version__

# `doxo --help` prints this as the purpose of the command.
PURPOSE = "Run a repeatable literature search of one Review: one subcommand per stage, in stage order."

# Rows of (subcommand, module in this package, the line `doxo --help` shows for it), in stage
# order: search, dedupe, snowball, expand, add, access, versions, inbox, bibliography, sync,
# agreement, check. A stage ticket adds one row and its module; see the docstring. `check` is the
# gate a run ends on and stays last, so the ten rows of #15-#24 go above `agreement`, in that order.
STAGES = (
    ("search", "search", "run the seed search of one Search across the four sources"),
    ("dedupe", "dedupe", "merge one Search's records into works, keeping every earlier row, its ID and its values"),
    ("snowball", "snowball", "run one snowball round of one Search through OpenAlex citations, keeping every earlier candidate, its ID and its values"),
    ("expand", "expand", "look up the sources the earlier stages left out of one Search, keeping every earlier row, its ID and its values"),
    ("add", "add", "append the works one Search's screens judge eligible to its shortlist, creating that shortlist for a new Search"),
    ("access", "access", "look up an open-access route for each included work of one Search, leaving every route already settled, including one set by hand, as it is"),
    ("versions", "versions", "hunt a free copy of each work of one Search that still lacks full text, filing each PDF that identifies the work under its ID and recording every hunt in versions.tsv"),
    ("inbox", "inbox", "file one Search's hand-downloaded PDFs under their work IDs, only where a PDF's first pages identify the work, removing exact byte duplicates and leaving every other file in the inbox"),
    ("bibliography", "bibliography", "write the Review's one bibliography of the included works of every Search to the file the Review config names"),
    ("sync", "sync", "sync the library collection the Review config names with the shortlists of every Search of the Review, uploading a PDF only into an attachment this stage made"),
    ("agreement", "agreement", "report how far one Search's second screener agrees with the first screen"),
    ("check", "check", "check that the committed search data of the Review agrees with itself"),
)


def stage_module(name):
    """The module of a stage, or None if doxo has no stage of that name."""
    return next((module for stage, module, _ in STAGES if stage == name), None)


def build_parser():
    """The command's parser: its purpose, --version, and the stages in order."""
    parser = argparse.ArgumentParser(prog="doxo", description=PURPOSE)
    parser.add_argument("--version", action="version", version=f"doxo {__version__}",
                        help="print the installed version and exit")
    stages = parser.add_subparsers(dest="stage", title="stages", metavar="<stage>", required=True)
    for name, _, summary in STAGES:  # a subparser holds no arguments: the stage parses its own
        stages.add_parser(name, help=summary, description=summary)
    return parser


def main(argv=None):
    """Run doxo with these words: the ones after the command name."""
    words = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if words and not words[0].startswith("-"):
        module = stage_module(words[0])
        if module is None:
            parser.error(f"no stage {words[0]}: run doxo --help for the stages")
        importlib.import_module(f"doxo.{module}").main(words[1:])
        return
    parser.parse_args(words)  # --help and --version answer themselves; a bare doxo names a stage
