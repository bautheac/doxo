"""`doxo keys`: which credentials doxo can read, where each one comes from, and how to set one for good.

The command is for a researcher who does not want to open a shell and export a variable before every run. It
reports which of doxo's credentials something already sets and from where, and writes one into their own
credentials file: outside every project, where no `git add` of a research project can carry a key into it
(ADR 0007). It reads no **Review** and writes no data file of one, so it runs from any folder and needs no
`doxo.toml`.

Nothing here prints a value: not the report, not a refusal, not the line about an unreadable file. A name is
always safe to say; what it holds never is. And the report says *where* each name comes from -- the
environment, the file, or neither -- because the two places are not the same thing, and a name that looks set
but reads empty is the confusion this command exists to end.

The rules about what a credential may be, and where the file lives, are the credentials module's: this file
turns the words a researcher typed into a call and prints the answer. `doxo keys` is not wired into
`cli.py` yet (that is what makes it a setup command, listed beside `doxo guide`), so `main` is what the
ticket's tests call.
"""
import argparse
import sys

from doxo.credentials import CREDENTIAL_NAMES, NOT_SET, credentials_file, state, states, store

# One line per name, so the second column starts at the same place for every one of them.
WIDTH = 26


def main(argv):
    """Run `doxo keys` with these words: the ones after the command name."""
    parser = argparse.ArgumentParser(
        prog="doxo keys",
        description="Report which credentials doxo can read, where each one comes from, and set one in the "
                    "researcher's own file. doxo reads a credential from the environment first and then from "
                    "that file, and from nowhere else: not from doxo.toml, which is committed with the "
                    'search, and not from a word on the command line. The file is doxo/credentials.toml under '
                    "the config folder XDG_CONFIG_HOME names, or under ~/.config when that is unset; one name "
                    'per line, written `name = "value"`, readable by you alone. Nothing doxo prints is ever a '
                    "value -- this help, the report and every stop line name a credential only. `doxo keys "
                    "list` reports every credential and where it comes from; `doxo keys where <name>` says "
                    "where that one comes from; `doxo keys set <name> <value>` writes it into that file, "
                    "refusing a value that does not look like a credential for the name; `doxo keys --check` "
                    "prints the names nothing sets and exits 1 when there is one, so a setup script can ask.",
    )
    parser.add_argument("--check", action="store_true",
                        help="print the credentials nothing sets, and exit 1 if there is one")
    parser.add_argument("action", nargs="?", choices=("list", "set", "where"), help="what to do")
    parser.add_argument("name", nargs="?", help="the credential to set, or to ask about, as doxo names it")
    parser.add_argument("value", nargs="?", help="the value to store for it")
    args = parser.parse_args(argv)

    if args.check:
        check()
    elif args.action == "list":
        for name, where in states():
            print(f"{name:<{WIDTH}}{where}")
    elif args.action == "where":
        where_one(args.name)
    elif args.action == "set":
        set_one(args.name, args.value)
    else:
        sys.exit("say what to do: `doxo keys list`, `doxo keys where <name>`, "
                 "`doxo keys set <name> <value>`, or `doxo keys --check`")


def check():
    """The names nothing sets, one per line, and exit 1 with any: what a setup script asks for."""
    missing = [name for name, where in states() if where.startswith(NOT_SET)]
    for name in missing:
        print(name)
    sys.exit(1 if missing else 0)


def known(name, file=None):
    """Stop with one line unless the researcher named a credential doxo reads. `file` is the one spared."""
    if name not in CREDENTIAL_NAMES:
        spared = f", so {file} is not written" if file else ""
        sys.exit(f"doxo has no credential {name}: run `doxo keys list` for the names it reads{spared}")


def where_one(name):
    """Which source answers for one credential, in the same words the report uses. Never its value."""
    if name is None:
        sys.exit("doxo keys where needs a name: run `doxo keys where <name>`, or `doxo keys list` for all")
    known(name)
    print(f"{name} comes from {state(name)}")


def set_one(name, value):
    """Write one credential into the file, after saying why a value is not worth writing. Prints no value."""
    if name is None:
        sys.exit(f"doxo keys set needs a name: run `doxo keys set <name> <value>`, "
                 f"so {credentials_file()} is not written")
    known(name, credentials_file())
    if value is None:
        sys.exit(f"doxo keys set {name} needs a value: run `doxo keys set {name} <value>` -- doxo never asks "
                 "for it on stdin, so a key stays out of a terminal's history and out of a log")
    print(f"{name} written to {store(name, value)}")
