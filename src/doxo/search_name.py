"""Choosing a **Search**: the one rule that turns a Search *name* into its folder.

A stage that works on a single Search takes its folder name -- `doxo agreement search-2026-12-10` --
and calls `doxo.review.Review.search` with it, which is this rule. Every stage that names one Search
gets the same answer from it: what counts as a name, and what a refusal says. Nobody re-decides it.
The same goes for the words the stage uses to ask for the name: `add_argument` is the one help text, so
nine parsers cannot drift into nine ways of saying it.

A name, never a path, because a path would make the same command mean different things depending on
where the researcher stands, and would let doxo open a folder the **Review**'s config does not own.
A path is refused even when it points at a real Search.

A Search is a folder inside the Review's searches folder whose name starts with `search-` (the
layout format 1 states, see `doxo.review`). Anything else there is not a Search, and a name doxo
cannot find stops the stage before it reads or writes anything, listing the Searches that exist with
the nearest first: the usual reason for a name that is not there is a mistyped one.
"""
import difflib, sys

# What a Search folder is called, and an example of one for an error message to show the shape.
PREFIX = "search-"
EXAMPLE = PREFIX + "2026-12-10"


def add_argument(parser):
    """Declare the `<search>` argument, in the one wording every stage that names a Search uses.

    Nine stages take a Search name, and each of them wrote the same two lines of help into its own parser.
    The words are this module's rule, told to whoever types the word, so they live here with it: one copy,
    and the example folder name is the one above rather than a tenth place it is spelled out.

    The rendered text is what the stage tests read, so it stays as it was: argparse wraps the help at the
    terminal's width, and `not a path` has to land on one line for `doxo <stage> --help` to show it.
    """
    parser.add_argument("search", metavar="<search>",
                        help="name of the Search folder inside the Review's searches folder, "
                             f"such as {EXAMPLE}; not a path")


def names(searches):
    """The names of the Searches a searches folder holds, alphabetically. A folder that is not there,
    or cannot be read, holds none: the caller says so with the path it looked in."""
    try:
        found = sorted(searches.iterdir())
    except OSError:
        return []
    return [folder.name for folder in found if folder.name.startswith(PREFIX) and folder.is_dir()]


def nearest(name, held):
    """`held` ordered so the Search a mistyped name meant comes first, and alphabetically among the
    equally near, so the same typo always lists the same way."""
    return sorted(held, key=lambda search: (-difflib.SequenceMatcher(None, name, search).ratio(), search))


def path_shaped(word):
    """Whether a word names a place rather than a folder: a separator, `.` or `..` standing for itself,
    or nothing at all. An absolute path always holds a separator, so this refuses those too. Dots
    inside a name stay part of it: `search-2026..2027` is a folder, and format 1 calls it a Search."""
    return not word or word in (".", "..") or "/" in word or "\\" in word


def resolve(searches, name):
    """The folder of the Search called `name`, inside a Review's searches folder.

    Exits on anything that is not one of this Review's Searches: a word that is a path says a name was
    expected, and a name with no folder behind it lists the Searches that do exist, nearest to what was
    typed first. Because what comes back is always one of the searches folder's own entries, no word
    names anything outside it. A stage that calls this before it reads a file or asks a source leaves
    the Review exactly as it found it.
    """
    if path_shaped(name):
        sys.exit(f"expected a Search name, not a path: {name!r}; name the folder inside {searches}, "
                 f"such as {EXAMPLE}")
    held = names(searches)
    if name not in held:
        if not held:
            sys.exit(f"no Search {name} in {searches}: it holds no {PREFIX}* folders")
        listed = "\n".join(f"  {search}" for search in nearest(name, held))
        sys.exit(f"no Search {name} in {searches}: name one of the Searches it holds\n{listed}")
    return searches / name
