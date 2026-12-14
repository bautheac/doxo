"""`doxo init`: make this folder a **Review**, so nothing has to be written by hand.

A researcher installs doxo with `uv tool install doxo` and runs `doxo init` in the folder their research
lives in. This writes `doxo.toml` with the defaults `doxo guide` shows and creates the searches folder, so
the first **Search** needs no decision about where its files go and no field name looked up
(bautheac/doxo#154). `AGENTS.md` and `CLAUDE.md` each gain one line telling an agent to run `doxo guide`
before it runs a stage, so the workflow is read rather than guessed. `doxo init` is a setup command, not a
stage: it is listed under "setup commands" in `doxo --help` and dispatched by `doxo.cli` outside STAGES.

It is safe to run twice, and safe for an agent to run. Where `doxo.toml` already exists it leaves the file as
it is and says so, because a mistyped `init` must never cost a configured **Review**; the agent pointer is
still added, so an older **Review** gains it without its config moving. In a subfolder of a
**Review** whose config sits above it stops, naming that file, because a second config below the first
would make two Reviews of one research project and split its **Work** IDs. It asks for no typed input and
sends no request, so a first run cannot hang and costs nothing.
"""
import argparse, json, os, pathlib, sys, tomllib

from doxo import review

# Where a new Review puts its files. Both are relative to doxo.toml, as every path in it is, and both are the
# values `doxo guide` shows: one folder of Searches, with the bibliography inside it.
SEARCHES = "research"
BIBLIOGRAPHY = f"{SEARCHES}/references.bib"

# The line that sends an agent to `doxo guide` before it runs a stage, and the two files an agent reads when it
# starts work in a folder. A researcher names their own instructions, so the line is added to what is there.
POINTER = "Before running doxo, run `doxo guide` and follow it."
AGENT_FILES = ("AGENTS.md", "CLAUDE.md")


def point_agents(here):
    """Add the pointer line at the end of each agent instruction file, creating the ones that are missing.

    Bytes, and the file is written back as it came: a researcher's own instructions are theirs, and a setup
    command that re-encoded or tidied them would cost more than the pointer is worth. A file saved without a
    final newline keeps that, with the line added on a new one after it. A file that already carries the line
    is left alone, wherever it stands in it, so a second run and a folder copied from another **Review** both
    add nothing. A folder where a file goes stops the run naming it, as `create` does.
    """
    line = POINTER.encode("utf-8")
    for name in AGENT_FILES:
        path = here / name
        if path.exists() and not path.is_file():
            sys.exit(f"{path} is a folder, not a file: doxo init cannot add the pointer line to it, "
                     "move it aside and run it again")
        held = path.read_bytes() if path.is_file() else b""
        if any(row.rstrip(b"\r") == line for row in held.splitlines()):
            continue
        gap = b"" if not held or held.endswith(b"\n") else b"\n"
        path.write_bytes(held + gap + line + b"\n")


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

    JSON quotes a string the way TOML does, but two things it does not do are this file's to make up for. Its
    default would write a character outside the basic plane -- which a folder name may well hold -- as a pair of
    surrogate escapes, and TOML refuses those: the command would report a Review that every stage then stops on.
    UTF-8 is what `doxo.review` reads a config as. And it escapes every control character *below* `0x20` while
    leaving DEL raw, and `tomllib` refuses a raw DEL in a basic string, so a folder named with one writes a
    config no stage can open (CARRY.md C48, and the same lesson `doxo new-search` learned at bautheac/doxo#172).
    """
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007F")


def text(root):
    """doxo.toml for this folder: one `name = value` line each."""
    return "".join(f"{name} = {quoted(value)}\n" for name, value in fields(root).items())


def create(here):
    """Make this folder a Review, and name what it made, for the run to say so.

    The config is built, read back with the parser every stage uses, and only then is anything made or written:
    a file `doxo.review` cannot open is no Review, so a run that cannot write a whole one leaves the folder as it
    found it rather than a searches folder and a `doxo.toml` pointing at a place that is not a Review. The same
    four steps, in the same order, as `doxo new-search` (C48). A file of that name stops the run instead, because
    the config would point both the searches and the bibliography at it.
    """
    searches = here / SEARCHES
    if searches.exists() and not searches.is_dir():
        sys.exit(f"{searches} is a file, not the folder of Searches doxo.toml names: doxo init wrote nothing, "
                 "move it aside and run it again")
    written = text(here)
    tomllib.loads(written)  # read back before a folder exists to hold it: a bad file costs no Review
    made = [review.CONFIG]
    if not searches.exists():
        searches.mkdir()
        made.append(f"{SEARCHES}/")
    (here / review.CONFIG).write_text(written, encoding="utf-8")
    return " and ".join(made)


def main(argv):
    """Write the Review of this folder. `argv` is the words after the subcommand, and there is only ever -h."""
    parser = argparse.ArgumentParser(
        prog="doxo init",
        description="Create the Review of this folder: write doxo.toml with the defaults doxo guide shows, "
                    "naming the library collection after the folder, and make the searches folder. Add one "
                    "line to AGENTS.md and CLAUDE.md sending an agent to doxo guide before it runs a stage. A "
                    "Review that already has a doxo.toml is left as it is, so running this twice changes "
                    "nothing. It asks no key, sends no request, and waits for no input.")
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
    point_agents(here)
    print(f"next: run doxo guide, {todo}")
