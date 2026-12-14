"""`doxo keys set`: store one credential from a line the researcher gives, never from a word on the command.

A key that stands on a command line is a key that has been written down twice: once in the shell's history
and once wherever that history is read -- and for an agent, once in the transcript of the run. So this command
takes its value from standard input instead: `doxo keys set openalex_api_key` reads one line, strips the
newline, and hands it to `doxo.credentials.store`, which owns the file, the folder's mode, the lock, the
shapes a value has to have to be worth storing, and the refusal of anything it will not write
(bautheac/doxo#158, ADR 0007). Nothing here repeats any of that, and nothing here reads the environment:
where the file lives is the credentials module's to answer.

What the command owns is the name and the voice. A name doxo never reads is refused here, in a line that
lists the names it does, because a typo would otherwise store a key nobody asks for and say nothing about it.
And the run prints one line, naming the name it stored and the file it went into -- never the value, and never
a question. `doxo keys set` reads what it is given; at a terminal it reads without echo, so the key does not
stand on the screen while it is typed, and with a pipe it takes the line the pipe holds. Neither one asks.
"""
import argparse
import getpass
import sys

from doxo import credentials


def read_line():
    """The one line the researcher gives, with its line ending taken off.

    A terminal and a pipe are read the same way and answered the same way, so no branch here prints a
    question. On a terminal the echo is off while the line is typed: `getpass` is passed an empty prompt,
    which prints nothing and is the point -- the screen shows the researcher nothing to look at, rather than
    their key. From a pipe this is simply the next line. A terminal read that never got a line -- a key held
    against `Ctrl-D`, a console that went away mid-run -- ends the same way an empty pipe does, with nothing
    on it, which is the one value the credentials module refuses rather than files.
    """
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
    researcher kept exporting a variable. An empty value, and every value whose shape doxo would not read
    back as a credential, is the credentials module's to refuse; its line names the file it spared and
    quotes nothing that came in on it.
    """
    file = credentials.credentials_file()
    if name not in credentials.CREDENTIAL_NAMES:
        sys.exit(f"doxo has no credential named {name}: the names doxo reads are "
                 f"{', '.join(credentials.CREDENTIAL_NAMES)}, {credentials.write_tail(file)}")
    credentials.store(name, read_line())
    print(f"stored {name} in {file}")


def main(argv):
    """Store a credential of the researcher's own. `argv` is the words after `doxo keys`."""
    parser = argparse.ArgumentParser(
        prog="doxo keys",
        description="Keep a credential in your own credentials file, outside every project, where doxo reads "
                    "it after the environment. Nothing a key is worth is ever printed, and no stage of doxo "
                    "takes a key on its command line.")
    actions = parser.add_subparsers(dest="action")
    set_action = actions.add_parser(
        "set", help="read one credential from standard input and store it under that name",
        description="Store one credential. The value is the next line of standard input, not a word on the "
                    "command line, so it reaches no shell history and no log: run doxo keys set <name> and "
                    "give the key. An older value for that name is replaced and every other name the file "
                    "holds is kept; the file and its folder are made readable by you alone. A name doxo does "
                    "not read and a blank value are both refused, and write nothing. Nothing is prompted for "
                    "and no value is printed.")
    set_action.add_argument("name", metavar="<name>",
                            help="the credential to store, such as openalex_api_key: one of the names doxo "
                                 "reads, and the only one this run's value goes under")
    args = parser.parse_args(argv)
    if args.action is None:
        parser.error("doxo keys needs an action: run doxo keys set <name>")
    set_key(args.name)
