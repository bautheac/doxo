"""`doxo keys set`: store one credential from a line the researcher gives, never from a word on the command.

A key that stands on a command line is a key that has been written down twice: once in the shell's history
and once wherever that history is read -- and for an agent, once in the transcript of the run. So this command
takes its value from standard input instead: `doxo keys set openalex_api_key` reads one line, strips its
ending, and hands it to `doxo.credentials.store`, which owns the file, the folder's mode, the lock, the named
utf-8, the shapes a value has to have to be worth storing, and the refusal of anything it will not write
(bautheac/doxo#158, ADR 0007). Nothing here repeats any of that, and nothing here reads the environment:
where the file lives is the credentials module's to answer.

What the command owns is the name, the words around it, and the voice. A name doxo never reads is refused in
a line that lists the names it does, because a typo would otherwise store a key nobody asks for and report
success. A word after the name -- the shape an older command suggests, or a line copied out of a log -- is
refused in a line that quotes nothing of it: repeating what arrived is exactly how a command built to keep a
key out of a transcript puts one in. Nothing is prompted for, ever. At a terminal the read has no echo, so the
key does not stand on the screen while it is typed; from a pipe it takes the line the pipe holds; with
standard input shut it gets no line, and every one of those three ends on the same one line the credentials
module already says for a value that is not there.
"""
import argparse
import getpass
import sys

from doxo import credentials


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
    """Store a credential of the researcher's own. `argv` is the words after `doxo keys`.

    The value is never one of those words, and this function is what keeps that true of its own error output:
    the words left over after the name are turned away by a line written here, which names none of them, rather
    than by argparse's own complaint, which prints the argument it did not understand. So a key typed where it
    does not belong is refused without being copied into the terminal, the shell log, or the transcript.
    """
    parser = argparse.ArgumentParser(
        prog="doxo keys",
        description="Keep a credential in your own credentials file, outside every project, where doxo reads "
                    "it after the environment. Nothing a key is worth is ever printed, and no stage of doxo "
                    "takes a key on its command line.")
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
    args, extra = parser.parse_known_args(argv)
    if args.action is None:
        parser.error("doxo keys needs an action: run doxo keys set <name>")
    if extra:
        set_action.error("a credential is not a word on the command line: run doxo keys set <name> with the "
                         "name alone, then give the key on standard input")
    set_key(args.name)
