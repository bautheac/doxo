"""`doxo init`: make this folder a **Review**, so nothing has to be written by hand.

A researcher installs doxo with `uv tool install doxo` and runs `doxo init` in the folder their research
lives in. This writes `doxo.toml` with the defaults `doxo guide` shows and creates the searches folder, so
the first **Search** needs no decision about where its files go and no field name looked up
(bautheac/doxo#154). `doxo init` is a setup command, not a stage: it is listed under "setup commands" in
`doxo --help` and dispatched by `doxo.cli` outside STAGES.

It is safe to run twice, and safe for an agent to run. Where `doxo.toml` already exists it changes nothing
and says so, because a mistyped `init` must never cost a configured **Review**. In a subfolder of a
**Review** whose config sits above it stops, naming that file, because a second config below the first
would make two Reviews of one research project and split its **Work** IDs. It asks for no typed input and
sends no request, so a first run cannot hang and costs nothing.
"""
import argparse, json, os, pathlib, sys

from doxo import review

# Where a new Review puts its files. Both are relative to doxo.toml, as every path in it is, and both are the
# values `doxo guide` shows: one folder of Searches, with the bibliography inside it.
SEARCHES = "research"
BIBLIOGRAPHY = f"{SEARCHES}/references.bib"


def fields(root):
    """The config `doxo init` writes, in the order `doxo guide` shows it.

    `collection` is the folder's own name: a first Review has no collection yet, and `doxo sync` will not
    take a name from the command line, so this is the one field a bare folder can answer. `format` is the
    newest format this doxo reads, so an older doxo stops on the config rather than misreading the data.
    """
    return {"format": review.FORMATS[-1], "searches": SEARCHES, "bibliography": BIBLIOGRAPHY,
            "collection": root.name}


def quoted(value):
    """A field's value as doxo.toml states it, and as the run prints it.

    JSON quotes a string the way TOML does, but its default would write a character outside the basic plane --
    which a folder name may well hold -- as a pair of surrogate escapes, and TOML refuses those: the command
    would report a Review that every stage then stops on. UTF-8 is what `doxo.review` reads a config as.
    """
    return json.dumps(value, ensure_ascii=False)


def text(root):
    """doxo.toml for this folder: one `name = value` line each."""
    return "".join(f"{name} = {quoted(value)}\n" for name, value in fields(root).items())


def create(here):
    """Make this folder a Review, and name what it made, for the run to say so.

    The searches folder is made before the config is written, so a run stopped in the middle leaves a folder
    and no `doxo.toml` pointing at a place that is not there. A file of that name stops the run instead,
    because the config would point both the searches and the bibliography at it.
    """
    searches = here / SEARCHES
    if searches.exists() and not searches.is_dir():
        sys.exit(f"{searches} is a file, not the folder of Searches doxo.toml names: doxo init wrote nothing, "
                 "move it aside and run it again")
    made = [review.CONFIG]
    if not searches.exists():
        searches.mkdir()
        made.append(f"{SEARCHES}/")
    (here / review.CONFIG).write_text(text(here), encoding="utf-8")
    return " and ".join(made)


def main(argv):
    """Write the Review of this folder. `argv` is the words after the subcommand, and there is only ever -h."""
    parser = argparse.ArgumentParser(
        prog="doxo init",
        description="Create the Review of this folder: write doxo.toml with the defaults doxo guide shows, "
                    "naming the library collection after the folder, and make the searches folder. A Review "
                    "that already has a doxo.toml is left as it is, so running this twice changes nothing. It "
                    "asks no key, sends no request, and waits for no input.")
    parser.parse_args(argv)
    here = pathlib.Path(os.getcwd()).resolve()
    if (here / review.CONFIG).is_file():
        # The next step of this branch names no folder: the config was not written here, so its searches
        # folder is whatever the researcher chose, and sending them to `research` would put a first Search
        # where no stage looks for it.
        print(f"{review.CONFIG} is already here: doxo init leaves a Review's config as it is")
        todo = "then doxo check to see what this Review still needs"
    else:
        above = next((folder / review.CONFIG for folder in here.parents if (folder / review.CONFIG).is_file()),
                     None)
        if above is not None:
            sys.exit(f"{above} is the config of the Review this folder sits in: doxo init wrote nothing here, "
                     f"run it in {above.parent}")
        print(f"created {create(here)}: the Review {quoted(here.name)} holds its Searches in {SEARCHES}/ "
              f"and writes its bibliography to {BIBLIOGRAPHY}")
        todo = f"then make your first Search in {SEARCHES}/"
    print(f"next: run doxo guide, {todo}")
