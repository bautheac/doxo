"""`doxo new-search`: a new **Search** -- its folder and its `search.toml` -- from the queries.

Nobody writes a `search.toml` by hand to start a **Search**. The researcher types their queries, and the
dated folder name, the library tag, the search-log path and the start year all follow from the date the
run starts on: one call to the clock settles all four, so they cannot disagree. The file holds one
`[queries.Q<n>]` family per argument, in the order given, each with the query as written -- `doxo search`
translates it for every **Source** (bautheac/doxo#154, stories 35, 36 and 38).

This is a setup command, not a stage: its row is in `doxo.cli.SETUP`, so `doxo --help` lists it under
"setup commands" and it takes no row in the numbered stage lists of `README.md` and `docs/reference.md`.

It asks no **Source**, reads no credential, and waits for no input. It translates nothing either: a query
line doxo cannot read is `doxo search`'s to name, before it sends a request, and it names the file and the
family that hold it -- so a query typed here reaches its family as typed, and one bad line costs no
**Search** folder.

The file is built whole, read back with the parser `doxo search` uses, and only then is the folder made and
the file written through `doxo safe_write`, which is why a run ends with a **Search** doxo can read or with
the **Review** as it was.
"""
import argparse
import datetime
import json
import os
import re
import sys
import tomllib

from doxo import search_name
from doxo.review import find
from doxo.safe_write import write_text

# How many of a query's words go into its family's name, and how long one of them may run.
WORDS = 3
WORD_LENGTH = 16

# The words the query language joins terms with rather than searches for, so they say nothing about what
# a family is looking for.
JOINS = ("and", "or", "not")


def today():
    """The date a new **Search** is named for -- the one place this command reads the clock."""
    return datetime.date.today()


# What no TOML string holds raw, of either quoting: the control characters, and DEL besides.
CONTROL = {chr(code) for code in range(0x20)} | {"\x7f"}


def quoted(value):
    """The value as a **Search** definition writes a string, in the form it reads back from.

    Double quotes while the value can carry them, single quotes when it holds a double one -- a query is
    full of those, and an escaped `\\"` is not what a researcher wants to edit -- and an escaped string for
    what neither can hold. No TOML string holds a control character raw, so a query pasted over two lines is
    written as one line with `\\n` in it, which is the same query to `doxo search`.
    """
    raw = not any(char in CONTROL for char in value)
    if raw and not any(char in '"\\' for char in value):
        return f'"{value}"'
    if raw and "'" not in value:
        return f"'{value}'"
    # json's own default would write a character beyond the Basic Plane as a pair of surrogates, which is no
    # Unicode scalar value and so no TOML character; DEL is the one control character json leaves raw.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007F")


def family(query, number):
    """The `[queries]` block name of one query: its number, then a few of the words it searches for.

    The number alone keeps the names unique and in order -- `doxo expand` records a family by the part
    before the first underscore, which is the number. The words are for the researcher reading the file
    back and for the query column of `records.jsonl`.
    """
    words = [word[:WORD_LENGTH] for word in re.findall(r"[a-z0-9]+", query.lower())
             if word not in JOINS][:WORDS]
    return f"Q{number}_{'_'.join(words)}" if words else f"Q{number}"


def definition(day, log, queries):
    """The text of the `search.toml` for a **Search** begun on `day`, logging to `log`, asking `queries`.

    No `[topic_rule]`: since `doxo snowball` keeps every candidate without one, a rule this command
    invented would filter a **Search** its author never chose.
    """
    tag = f"lit-search-{day.isoformat()}"
    lines = ["# What is particular to this Search, written by doxo new-search. The stages read it:",
             "# https://github.com/bautheac/doxo/blob/main/docs/reference.md#the-search-definition",
             "",
             f"tag = {quoted(tag)}  # tag on the library items doxo sync creates",
             f"log = {quoted(log)}  # your search log, named at the head of the bibliography",
             f"from_year = {day.year - 10}  # the seed search asks for nothing published earlier",
             "semantic_scholar_seeds = []  # IDs of seed Works that OpenAlex lacks"]
    for number, query in enumerate(queries, 1):
        lines += ["", f"[queries.{family(query, number)}]", f"query = {quoted(query)}"]
    return "\n".join(lines) + "\n"


def folder_name(requested, day):
    """The folder the researcher asked to call it, or today's. Stops the run on a name that is no name."""
    if requested is None:
        return f"{search_name.PREFIX}{day.isoformat()}"
    if not requested.startswith(search_name.PREFIX) or search_name.path_shaped(requested):
        sys.exit(f"--name {requested!r} is not a Search folder name: it must start with "
                 f"{search_name.PREFIX!r} and not be a path, such as {search_name.EXAMPLE}")
    return requested


def main(argv):
    """Write the new **Search** of the **Review** in the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo new-search",
        description="Create a Search: its search-<date> folder inside the Review's searches folder and "
                    "the search.toml in it, with one query family per argument, in order. The tag, the "
                    "search-log path and from_year are filled in from today's date, the seeds are empty "
                    "and there is no [topic_rule]. Writes that one file, asks no Source and waits for no "
                    "input; a Search of that name the Review already has stops it with nothing written.",
    )
    parser.add_argument("--name", metavar="<search>",
                        help=f"call the folder something other than search-<today>. It must start with "
                             f"{search_name.PREFIX}, such as {search_name.EXAMPLE}, and is a name, not "
                             "a path")
    parser.add_argument("query", metavar="<query>", nargs="+",
                        help="one query family, written once as you would search for it: words, "
                             "\"quoted phrases\", AND, OR, NOT and brackets, which doxo translates "
                             "for each Source")
    args = parser.parse_args(argv)

    review = find()  # find() first, as every stage does: a config doxo cannot read writes nothing
    review.stop_if_unusable("searches")
    day = today()
    name = folder_name(args.name, day)
    folder = review.searches / name
    if folder.exists():
        sys.exit(f"{folder} is already a Search of this Review: search.toml not written, nothing lost. "
                 f"Give --name another folder name to keep both, or delete that folder to start over")

    path = folder / "search.toml"
    log = os.path.relpath(review.searches / f"search-log-{day.isoformat()}.md", review.root)
    written = definition(day, log, args.query)
    tomllib.loads(written)  # read back before a folder exists to hold it: a bad file costs no Search
    folder.mkdir()
    write_text(path, written)
    families = len(args.query)
    print(f"created {name} with {families} {'query' if families == 1 else 'queries'}: "
          f"{os.path.relpath(path, review.root)}")
