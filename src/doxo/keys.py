"""`doxo keys`: which credentials are set and where from, and `doxo keys set` to store one from standard input.

Run with no action, the command prints one row per credential doxo reads: the name, the place a value would
come from -- the environment, the credentials file, neither, with the two blanks told apart -- and the stages
that stop without it. `--check` is the same reading for a setup script: the names nothing sets and exit 1, or
one line and exit 0. Neither form prints a value, asks a **Source** anything, or waits for a keystroke, so a
researcher and an agent's transcript both see only names (bautheac/doxo#154, stories 18 and 19). The places and
their words are `doxo.credentials`'s, and so is its list of names: this command reports what that module says
rather than working out the same thing again here, and the stages come from their own `ASKS_WITH`, read out of
their files, because a report about the stages runs none of them.

`doxo keys set <name>` stores one credential from a line the researcher gives, never from a word on the command.
A key that stands on a command line is a key that has been written down twice: once in the shell's history
and once wherever that history is read -- and for an agent, once in the transcript of the run. So this command
takes its value from standard input instead: `doxo keys set openalex_api_key` reads one line, strips its
ending, and hands it to `doxo.credentials.store`, which owns the file, the folder's mode, the lock, the named
utf-8, the shapes a value has to have to be worth storing, and the refusal of anything it will not write
(bautheac/doxo#158, ADR 0007). Nothing here repeats any of that, and nothing here reads the environment:
where the file lives is the credentials module's to answer.

What the command owns is the name, the words around it, and the voice. A name doxo never reads is refused in
a line that lists the names it does, because a typo would otherwise store a key nobody asks for and report
success, except for one of the three names doxo retired -- a fixed pair, said from the list that holds it --
where the line names the replacement instead. Nothing a researcher typed is repeated: a key reaches the name
slot as easily as a typo does, and echoing it is exactly how a command built to keep a key out of a
transcript puts one in (bautheac/doxo#222). A word after the name -- the shape an older command suggests, or
a line copied out of a log -- is refused in a line that quotes nothing of it. The word that would be an
action is turned away the same way and before the parser sees it, because that slot holds a key whenever
someone runs `doxo keys <the key>` expecting the older single-argument shape, and argparse's complaint about
an unknown action prints what it was given. So is any option written with a value attached to it
(`doxo keys --check=<key>`), the one misuse the action scan cannot see because the word begins with a dash:
argparse answers an option that takes no value by naming the value that stood after the `=` (bautheac/doxo#226).
Nothing is prompted for, ever. At a terminal the read has no echo, so the key does not stand on the screen
while it is typed; from a pipe it takes the line the pipe holds; with standard input shut it gets no line, and
every one of those three ends on the same one line the credentials module already says for a value that is not
there.
"""
import argparse
import ast
import getpass
import pathlib
import sys

from doxo import credentials

# The package's own folder: a report on the stages reads their files rather than importing them.
PACKAGE = pathlib.Path(__file__).parent

# What the report says for a name no command stops for. Every credential doxo reads gets a row whether or not a
# stage declares it, because a name that leaves the report when its stage does would leave it in a rename too.
# The line is printed today, not held in reserve: `zotero_api_url` is a name doxo reads and no stage stops for,
# since `doxo sync` asks for the key and the user ID alone.
NO_STAGE = "no stage stops for it"


def stops_with(module):
    """The names one stage declares it stops without, read out of its file rather than imported.

    `doxo keys` reports on the stages and runs none of them: importing every stage module to print a table
    would do at import the work the command's own design rules out (see `doxo.cli`), and one stage that
    failed to import would take the report with it. The declaration is a literal tuple at the top of the file,
    which is what lets it be read this way -- the same reason `tests/test_credentials.py` reads it with `ast`.
    """
    for node in ast.iter_child_nodes(ast.parse((PACKAGE / f"{module}.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "ASKS_WITH" for t in node.targets):
            return ast.literal_eval(node.value)
    return ()


def rows():
    """One row per credential doxo reads: its name, where it is read from, and the stages that stop without it.

    The rows are the credentials module's list, in its order, and every place a name comes from is said in that
    module's words: `states` is the report of the two places, told apart, and this command prints what it says
    rather than working out the same thing from the environment and the file a second time (ADR 0007).

    Both of `doxo --help`'s lists are scanned, the stages and the setup commands, because `ASKS_WITH` is a
    declaration a command makes about itself and a setup module makes one too (`screen.py`). Reading the stages
    alone would answer "no stage stops for it" beside a name a setup command stops for, which is the one thing
    this report exists not to do: a row that quietly omits what it was written to say. No setup command declares
    a name today, so every name the column prints is still a stage's.

    The file is read once here rather than only for the names the environment leaves to it, because a command
    whose whole job is to say what doxo can read is the wrong place to stay quiet about a file it cannot read --
    which is what `preflight` is for, and what a stage that stops for no key reaches for too (bautheac/doxo#162).
    """
    from doxo import cli  # here, not at import: `doxo` dispatches this module, and the stages are its list

    credentials.preflight()
    return [(name, credentials.state(name),
             ", ".join(command for command, module, _ in (*cli.STAGES, *cli.SETUP)
                       if name in stops_with(module)) or NO_STAGE)
            for name, _ in credentials.states()]


def print_rows(shown):
    """The rows as a table: three columns, each padded to the widest of that column, so the rows read down."""
    names = max(len(row[0]) for row in shown)
    places = max(len(row[1]) for row in shown)
    for name, place, stages in shown:
        print(f"{name:<{names}}  {place:<{places}}  {stages}")


def check():
    """`--check`: the names nothing sets, with the exit code a setup script can branch on.

    One line per credential nothing sets, in the same three columns the report uses, and exit 1; one line
    saying the whole set is there, and exit 0, when nothing is missing. No value in either.

    What is deliberately not here is a rule about which credentials a run needs. `doxo search` gives up the one
    **Source** whose key is missing rather than stopping (bautheac/doxo#162), and `doxo expand` stops for a key
    the earlier stages sent only where set (bautheac/doxo#163): the stages own that difference, in
    `ASKS_WITH` and in `SKIPS_WITHOUT`, and the report prints the stages that stop for a name in its third
    column rather than deciding it again here. So a missing name is a state, not a fault: `doxo keys --check`
    answers "is anything unreadable", which is the question a setup script has, and leaves "does anything need
    it" to the row beside it.
    """
    shown = rows()
    # The word for a state is the credentials module's, so a name is unreadable here exactly where that module
    # says it is: reword it there and this line moves with it instead of starting to disagree.
    missing = [row for row in shown if row[1].startswith(credentials.NOT_SET)]
    if missing:
        print_rows(missing)
        sys.exit(1)
    print(f"all {len(shown)} credentials doxo reads are set")


def read_line():
    """The one line the researcher gives, with its line ending taken off, from whichever of the three it comes from.

    No branch prints a question, and no branch is allowed to raise. On a terminal the echo is off while the
    line is typed: `getpass` is handed an empty prompt, which prints nothing and is the point, and a key held
    against `Ctrl-D` is the same nothing as a pipe with nothing on it. A shut standard input -- the command run
    with `<&-`, where `sys.stdin` is not a stream at all -- is the third nothing. All three arrive as an empty
    line, because an empty line is the one value `credentials.store` refuses in the single line this command's
    every other failure answers with; a traceback there would be both a crash and an unclosed promise.
    """
    if sys.stdin is None:
        return ""
    if sys.stdin.isatty():
        try:
            return getpass.getpass("")
        except EOFError:
            return ""
    return sys.stdin.readline().rstrip("\r\n")


def set_key(name):
    """Write the line on stdin under `name`, or stop with one line and write nothing.

    The name is checked against the list the credentials module keeps, rather than against a list of this
    command's own: a typo stopped here is a key that would otherwise sit unreadable in the file while its
    researcher kept exporting a variable. The refusal repeats no word of what it was handed -- a key arrives
    in this slot as easily as a typo does, and the line is read by a screen, a shell log and a transcript
    (bautheac/doxo#222) -- apart from the three retired names, which are doxo's own and are said with the one
    that replaces them. An empty value, and every value whose shape doxo would not read back as a credential,
    is the credentials module's to refuse; its line names the file it spared and quotes nothing that came in
    on it.
    """
    file = credentials.credentials_file()
    if name not in credentials.CREDENTIAL_NAMES:
        said = dict(credentials.RENAMED).get(name)
        names = (f"named {name}: doxo reads {said} now" if said else
                 f"of that name: the names doxo reads are {', '.join(credentials.CREDENTIAL_NAMES)}")
        sys.exit(f"doxo has no credential {names}, {credentials.write_tail(file)}")
    credentials.store(name, read_line())
    print(f"stored {name} in {file}")


def main(argv):
    """Report the credentials doxo reads, or store one of them. `argv` is the words after `doxo keys`.

    With no action the command reports: one row per credential, and no value among them. The value of a
    credential is never one of the words after `doxo keys` either, and this function is what keeps that true of
    its own error output: the words left over after the name are turned away by a line written here, which names
    none of them, rather than by argparse's own complaint, which prints the argument it did not understand. So a
    key typed where it does not belong is refused without being copied into the terminal, the shell log, or the
    transcript.
    """
    parser = argparse.ArgumentParser(
        prog="doxo keys",
        description="Report which credentials doxo reads, and where each one is read from, without ever printing "
                    "what one holds; with --check, name only the credentials nothing sets and stop for a setup "
                    "script. Store one with `doxo keys set <name>`, which takes its value from standard input, so "
                    "a key never stands on a command line.")
    parser.add_argument("--check", action="store_true",
                        help="name only the credentials nothing sets, and exit 1 if there are any: a setup "
                             "script's answer, and no value in it either")
    actions = parser.add_subparsers(dest="action")
    set_action = actions.add_parser(
        "set", help="read one credential from standard input and store it under that name",
        description="Store one credential under the name given, and take its value from the line that follows "
                    "rather than from any word of the command: typed at the terminal, where doxo reads it with "
                    "the echo off, or sent in on a pipe. An older value for that name is replaced and every "
                    "other name the file holds is kept; the file and its folder are made readable by you "
                    "alone. A name doxo does not read, a blank, and any extra word after the name are all "
                    "refused, and none of them writes anything or repeats what was given.")
    set_action.add_argument("name", metavar="<name>",
                            help="the credential to store, such as openalex_api_key: one of the names doxo "
                                 "reads, and the only word this command takes")
    # The action slot needs the care the value slot already gets, and before the parse rather than after it:
    # argparse answers a word it has no action for by printing that word, and the word a researcher puts there
    # by mistake is as likely to be a key copied out of a log -- `doxo keys <the key>` from someone who expects
    # one argument after the command -- as it is to be a typo. So the unexpected word is turned away here, in a
    # line that quotes none of it. The first word that is not an option is the one argparse reads as the action,
    # and no word at all is no action: the report.
    given = next((word for word in argv if not word.startswith("-")), None)
    if given is not None and given not in actions.choices:
        parser.error("no action of that name: run doxo keys to report which credentials are set, doxo keys "
                     "--check for a setup script, or doxo keys set <name> to store one")
    # And the same for the shape the action guard cannot see, because it begins with a dash: an option written
    # with its value attached. `--check` takes no value, and argparse answers `--check=<key>` -- or the
    # abbreviation `--c=<key>`, or `-h=<key>`, or the same attached to `doxo keys set --help=<key>` -- with
    # "ignored explicit argument '<key>'": the word it refused, printed. Nothing of this command's own takes a
    # value on the command line, so no such word is what a researcher meant, and it goes before the parse.
    if any(word.startswith("-") and "=" in word for word in argv):
        parser.error("no option of doxo keys takes a value written onto it: run doxo keys to report which "
                     "credentials are set, doxo keys --check for a setup script, or doxo keys set <name> with "
                     "the key on standard input")
    args, extra = parser.parse_known_args(argv)
    if args.action is None:
        if extra:
            parser.error("nothing to report on that word: run doxo keys to report which credentials are set, "
                         "or doxo keys --check to name the ones nothing sets")
        if args.check:
            check()
        else:
            print_rows(rows())
        return
    if args.check:
        parser.error("--check reports and stores nothing: run doxo keys --check on its own, or doxo keys "
                     "set <name> to store one")
    if extra:
        set_action.error("a credential is not a word on the command line: run doxo keys set <name> with the "
                         "name alone, then give the key on standard input")
    set_key(args.name)
