"""The Review: what is particular to one research project, read from its `doxo.toml`.

A stage calls `find()` first -- before it opens a data file or asks a source anything -- and takes its
searches folder, its bibliography path and its library collection from what comes back. None of the
three is ever a constant of this package or an argument on the command line, which is what lets one
doxo drive any number of research projects and a mistyped name create no second collection. A stage
that works on one **Search** goes on to name it: `find().search(name)`, the rule of `doxo.search_name`.

`doxo.toml` sits at the root of a research project and is found by walking up from the current folder
to the filesystem root, the way git finds `.git`. Its paths are relative to itself, so the project works
wherever it is cloned. The first four fields are required and the rest are optional; the shape, with one
project's values, is:

    format = 1
    searches = "docs/research"                   # holds the search-* folders
    bibliography = "docs/research/references.bib"
    collection = "Digital Financial Analyst"     # the library collection doxo sync writes to
    sources = ["openalex", "arxiv"]              # the Sources doxo search asks; the first four without it
    scholar_pages = 2                            # pages of Google Scholar per query, 20 results each
    scholar_cited_by = true                      # doxo snowball also asks Scholar's "cited by"

A stage that works on the whole Review also asks `Review.stop_if_unusable` about the paths it is about to
use, so a config that names a place which is not there costs one line naming the field rather than a
traceback, or a check that passed having read nothing.
"""
import json
import os
import pathlib
import sys
import tomllib
from typing import NamedTuple

from doxo import search_name

CONFIG = "doxo.toml"

# The data formats this doxo reads, oldest first. Format 1 is today's layout: a searches folder of
# search-* folders, each holding its own search.toml, and one bibliography for the whole Review.
# A config in another format stops doxo, so a newer or older doxo cannot misread the data and rewrite
# it. There is no upgrade command: pin the doxo that reads the format the Review states.
FORMATS = (1,)

# Each text field, and what doxo reads it as. With format and sources these are all a config may hold:
# the sentence below is what an error tells a reader who has written something else.
TEXT = (("searches", "a folder"), ("bibliography", "a file"), ("collection", "a name"))
FIELDS = ("format", "sources", "scholar_pages", "scholar_cited_by") + tuple(name for name, _ in TEXT)
HOLDS = ("a Review config holds format, searches, bibliography and collection, and optionally sources, "
         "scholar_pages and scholar_cited_by")

# The Sources a Review may name in `sources`: the five `doxo search` asks. The services it contacts for
# something else -- Crossref, Unpaywall and the library -- answer a stage's question rather than a Search's,
# so a Review cannot turn them off. Google Scholar, through SerpAPI, is a Source only where the Review names
# it, because every page asked costs a SerpAPI credit: without the field, a Review searches the first four.
SOURCES = ("openalex", "semanticscholar", "core", "arxiv", "scholar")
DEFAULT_SOURCES = SOURCES[:4]
SCHOLAR_PAGES = 2  # pages of 20 results a Scholar query asks for when the Review says nothing
LISTED = ", ".join(SOURCES[:-1]) + f" and {SOURCES[-1]}"
DEFAULT_LISTED = ", ".join(DEFAULT_SOURCES[:-1]) + f" and {DEFAULT_SOURCES[-1]}"


class Review(NamedTuple):
    """One research project's Review, as its config states it."""

    root: pathlib.Path  # the folder holding doxo.toml
    config: pathlib.Path  # the doxo.toml itself, for error messages
    searches: pathlib.Path  # the folder holding the search-* folders
    bibliography: pathlib.Path  # the .bib file the bibliography stage writes
    collection: str  # the library collection the sync stage writes to
    format: int  # the data format the Review's files are in
    sources: tuple  # the Source names this Review searches, in the order doxo asks them
    scholar_pages: int = SCHOLAR_PAGES  # the most pages of Google Scholar one query is asked for
    scholar_cited_by: bool = False  # whether doxo snowball also asks Scholar who cites a seed

    def uses(self, source):
        """Whether this **Review** searches the **Source** named `source`.

        `doxo.toml` may leave a Source out, and a **Search** then asks it nothing, whatever keys the
        environment holds. A stage that asks a Source asks this first. The names a config may hold are
        this module's `SOURCES`, checked when the config is read, so a Source missing from the answer was
        turned off on purpose rather than misspelt.
        """
        return source in self.sources

    def search(self, name):
        """The folder of the **Search** this Review holds under the name `name`.

        Every stage that works on one Search takes that name on the command line and calls this. The
        rule is `doxo.search_name`'s: a name rather than a path, and a name this Review holds no folder
        for stops the stage with the Searches it does have listed, before it reads or writes anything.
        """
        return search_name.resolve(self.searches, name)

    def all_searches(self):
        """Every **Search** this Review holds, earliest first, as the folders themselves.

        The two stages that work on the whole Review -- the bibliography and the library sync -- take no
        Search name and read all of them: a Work is theirs if any Search includes it, and its row comes
        from the earliest that has one. The order is `doxo.search_name`'s, the order of the folder names,
        which is the same "earliest" the stages that name one Search mean by it. A searches folder that
        holds no Search gives none, and these stages say so rather than write an empty file over the
        Review's.
        """
        return [self.search(name) for name in search_name.names(self.searches)]

    def stop_if_unusable(self, *fields):
        """Stop, naming the field, when the config points a path at a place doxo cannot use.

        The stages that work on the whole Review call this after `find()`, and ask about the paths they
        are about to use: `doxo check` and `doxo bibliography` take both, `doxo sync` only the searches
        folder, because it never opens the bibliography. A stage that found no Search because the folder
        is not there would report a Review that is merely empty, and one that went to write a bibliography
        it cannot write would die in the middle of a run, after its requests.

        The two rules are different, because the two cases are: `searches` must be a folder, since the
        Review's Searches live in it, while `bibliography` need only sit in a folder that exists -- the
        file itself may be absent, since a fresh Review has no bibliography until `doxo bibliography` first
        writes one. `read` has already refused a field that is not text, so what is left to say here is
        that the place it names is not there.
        """
        if "searches" in fields and not self.searches.is_dir():
            sys.exit(f"{self.config} points searches at {self.searches}, which is not a folder: "
                     "make it, or fix the field")
        if "bibliography" not in fields:
            return
        if not self.bibliography.parent.is_dir():
            sys.exit(f"{self.config} points bibliography at {self.bibliography}, which doxo cannot write: "
                     f"{self.bibliography.parent} is not a folder")
        if self.bibliography.is_dir():
            sys.exit(f"{self.config} points bibliography at {self.bibliography}, which is a folder, "
                     "not a file: doxo writes the bibliography there")



def find(start=None):
    """The Review this folder belongs to, read from its doxo.toml.

    Exits with one line naming the file or the field: no doxo.toml here or above it, a file that is
    not TOML or not UTF-8, a field missing, unknown or not of the shape doxo reads, a format this doxo
    does not read, a `sources` list that is empty or names a Source doxo does not search. A stage calls
    it before it opens a data file, so a wrong config leaves it writing nothing.
    """
    here = pathlib.Path(os.getcwd() if start is None else start).resolve()
    for folder in (here, *here.parents):
        if (folder / CONFIG).is_file():
            return read(folder / CONFIG)
    sys.exit(f"no {CONFIG} in {here} or any folder above it: write one at the root of the Review")


def shown(value):
    """A field's value as an error message quotes it. A TOML date has no JSON spelling, so one is
    rendered as the text the file held rather than crashing the message that names it."""
    return json.dumps(value, default=str)


def read(path):
    """The Review one doxo.toml describes. Paths in it are relative to the file."""
    try:
        with open(path, "rb") as f:
            fields = tomllib.load(f)
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        # A file doxo cannot read at all, for either reason: one line naming it, as for a bad field.
        sys.exit(f"{path}: {error}")

    unknown = [name for name in fields if name not in FIELDS]
    if unknown:
        sys.exit(f"{path} holds {', '.join(unknown)}: {HOLDS}")

    reads = " or ".join(str(n) for n in FORMATS)
    stated = fields.get("format")
    if stated is None:
        sys.exit(f"{path} has no format: doxo reads format {reads}; add format = {reads} "
                 "to say how this Review's files are laid out")
    found = shown(stated)
    if isinstance(stated, bool) or not isinstance(stated, int):
        sys.exit(f"{path} has format = {found}: doxo reads an integer")
    if stated not in FORMATS:
        sys.exit(f"{path} has format = {found}: doxo reads format {reads}; "
                 f"pin a doxo version that reads format {found}")

    text, lacking = {}, []
    for name, kind in TEXT:
        value = fields.get(name)
        if value is None or value == "":
            lacking.append(name)
        elif not isinstance(value, str):
            sys.exit(f"{path} has {name} = {shown(value)}: doxo reads {kind}")
        else:
            text[name] = value
    if lacking:
        sys.exit(f"{path} lacks {', '.join(lacking)}: {HOLDS}")

    named = fields.get("sources")
    if named is None:
        sources = DEFAULT_SOURCES
    elif not isinstance(named, list):
        sys.exit(f"{path} has sources = {shown(named)}: doxo reads a list of Source names: {LISTED}")
    elif not named:
        sys.exit(f"{path} has sources = []: name at least one of {LISTED}, or drop the field to "
                 f"search {DEFAULT_LISTED}")
    else:
        strangers = [shown(name) for name in named if name not in SOURCES]
        if strangers:
            sys.exit(f"{path} has sources = {shown(named)}: no Source named "
                     f"{', '.join(strangers)}; doxo searches {LISTED}")
        sources = tuple(name for name in SOURCES if name in named)

    pages = fields.get("scholar_pages", SCHOLAR_PAGES)
    if isinstance(pages, bool) or not isinstance(pages, int) or pages < 1:
        sys.exit(f"{path} has scholar_pages = {shown(pages)}: doxo reads a whole number of pages, 1 or more")
    cited_by = fields.get("scholar_cited_by", False)
    if not isinstance(cited_by, bool):
        sys.exit(f"{path} has scholar_cited_by = {shown(cited_by)}: doxo reads true or false")

    root = path.parent
    return Review(root, path, root / text["searches"], root / text["bibliography"], text["collection"],
                  stated, sources, pages, cited_by)
