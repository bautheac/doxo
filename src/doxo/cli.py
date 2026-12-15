"""The `doxo` command: the stages in order, and the setup commands around them.

The command reads the first word and nothing else. Each subcommand parses its own arguments, so the
words after it reach the subcommand unchanged and `doxo <stage> --help` shows that stage's arguments and
what it writes rather than the command's.

A stage ticket adds a stage in two edits:

1. Write `src/doxo/<stage>.py` with `main(argv)`, where `argv` is the words after the subcommand.
   Inside `main` -- never at import -- build `argparse.ArgumentParser(prog="doxo <stage>")` with
   the stage's arguments and a description saying what the stage writes, then parse `argv` and do
   what the script it replaces does. Failure keeps the script's shape: `sys.exit("why it stopped")`
   to write nothing, `sys.exit(1)` to report problems. Nothing happens at import time: no
   arguments read, no file touched, no request made.
2. Add its row to STAGES below, in stage order: the subcommand, the module in this package, and
   the one line `doxo --help` shows for it.

A setup command -- one that is not a stage -- is added the same two edits, with its row in SETUP instead of
STAGES: write `src/doxo/<command>.py` with `main(argv)`, and add the row. What makes it a setup command is
that it has no place in the stage order: it sets a Review up, reports on one, or explains it. It is
therefore not a row of the numbered stage lists of `README.md` and `docs/reference.md`, which the docs
tests check against the stages alone; `doxo guide` was the first of them, and `SETUP` below is the list a
version actually has. Its arguments belong to its own parser: nothing here parses a setup
command, and `setup_help` below only prints one line for it.

No module is imported unless its subcommand runs.
"""
import argparse
import importlib
import shutil
import sys
import textwrap

from doxo import __version__

# `doxo --help` prints this as the purpose of the command.
PURPOSE = "Run a repeatable literature search of one Review: the stages in stage order, and the setup commands around them."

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
    ("agreement", "agreement", "report how far one Search's second screener agrees with the first screen, or with --agent how far an agent Screener's draft agrees with your own lines"),
    ("check", "check", "check that the committed search data of the Review agrees with itself"),
)

# Rows of the same shape as STAGES, for the subcommands that are not stages. `main` dispatches them exactly
# as it dispatches a stage, and `setup_help` prints them under their own heading after the stages. A setup
# ticket adds one row here and its module: see the docstring.
SETUP = (
    ("guide", "guide", "print the workflow of the installed version, for the researcher and their agent"),
    ("init", "init", "create the doxo.toml and the searches folder of a new Review in this folder"),
    ("new-search", "new_search", "create a Search and its search.toml from the queries you give"),
    ("status", "status", "report where each Search of the Review stands: which stages wrote their output, what awaits screening, how many agent lines await acceptance, the one step to run next, and the credentials that step waits on"),
    ("keys", "keys", "report which credentials are set and where each is read from, with --check for a setup "
                     "script, and keep one you give on standard input in your own credentials file"),
    ("import", "import_export", "bring a search you ran by hand in Scopus, Web of Science or another database into one Search from its export file, as the Records of a Source you name, logging the query as you ran it"),
    ("screen", "screen", "accept an agent's screening decisions into the Search's own screening file, for each work that file has no line on yet"),
)

# The line under that heading. Its first word is followed by one space, which is how a reader of `doxo
# --help` tells the note apart from a listed command.
SETUP_NOTE = "not stages: run them before and between the stages"


def setup_help(width):
    """The setup commands as lines of `doxo --help`, wrapped at `width` the way argparse wraps its own.

    argparse allows one set of subcommands per parser, so a second heading cannot be a second
    `add_subparsers` call, and a listed command that is not a stage cannot be a subparser. The stages keep
    the section argparse prints from them, which is what the docs tests read and what gives a stage its usage
    line; a setup command is dispatched by `main` by name and never parsed here, so its row is laid out by
    hand: two spaces, the name, two spaces, and its line wrapped under itself.
    """
    names = max(len(name) for name, _, _ in SETUP)
    start = 2 + names + 2
    note = textwrap.wrap(SETUP_NOTE, max(width - 2, 20), initial_indent="  ", subsequent_indent="  ")
    lines = ["setup commands:", *note, ""]
    for name, _, summary in SETUP:
        wrapped = textwrap.wrap(summary, max(width - start, 20))
        lines.append(f"  {name:<{names}}  {wrapped[0]}")
        lines += [" " * start + line for line in wrapped[1:]]
    return lines


class Help(argparse.ArgumentParser):
    """The top-level parser, whose help carries a second command heading argparse will not make itself.

    Overriding the parser's help rather than the formatter's is deliberate: `--version` formats its line with
    the same formatter, so a formatter that appended a section would append it to the version too.
    """

    def format_help(self):
        columns = shutil.get_terminal_size().columns - 2  # the usable width argparse itself writes at
        return super().format_help().rstrip("\n") + "\n\n" + "\n".join(setup_help(columns)) + "\n"


def command_module(name):
    """The module of a subcommand, stage or setup, or None if doxo has no command of that name."""
    return next((module for command, module, _ in (*STAGES, *SETUP) if command == name), None)


def build_parser():
    """The command's parser: its purpose, --version, the stages in order, and the setup commands."""
    parser = Help(prog="doxo", description=PURPOSE)
    parser.add_argument("--version", action="version", version=f"doxo {__version__}",
                        help="print the installed version and exit")
    # The stages keep a plain parser, so their help and their usage lines stay argparse's own: a subclass
    # here would otherwise be copied into every one of them by add_subparsers.
    stages = parser.add_subparsers(dest="stage", title="stages", metavar="<stage>", required=True,
                                   parser_class=argparse.ArgumentParser)
    for name, _, summary in STAGES:  # a subparser holds no arguments: the stage parses its own
        stages.add_parser(name, help=summary, description=summary)
    return parser


def main(argv=None):
    """Run doxo with these words: the ones after the command name."""
    words = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if words and not words[0].startswith("-"):
        module = command_module(words[0])
        if module is None:
            parser.error(f"no command {words[0]}: run doxo --help for the stages and setup commands")
        importlib.import_module(f"doxo.{module}").main(words[1:])
        return
    parser.parse_args(words)  # --help and --version answer themselves; a bare doxo names a stage
