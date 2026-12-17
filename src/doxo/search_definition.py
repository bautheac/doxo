"""What is particular to one search, from <search dir>/search.toml.

A stage reads it before it asks anything or writes anything. docs/reference.md
describes the keys.
"""
import os
import re
import sys
import tomllib

from doxo import query_translation


def read(search, *needed):
    """The definition. Exits, saying what is wrong, if there is none or it lacks a needed key."""
    path = os.path.join(search, "search.toml")
    if not os.path.exists(path):
        sys.exit(f'no {path}: see https://github.com/bautheac/doxo/blob/main/docs/reference.md#starting-a-new-search')
    with open(path, "rb") as f:
        try:
            definition = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            sys.exit(f"{path}: {e}")
    missing = [k for k in needed if k not in definition]
    if missing:
        sys.exit(f"{path} lacks {', '.join(missing)}")
    return definition


def queries(search, definition):
    """Each query family's three strings, under `boolean`, `plain` and `arxiv`, from [queries], the `openalex`
    string, which is `boolean` except that a hand-written one reads a leading `title:` as it always did, and its
    `scholar` string for Google Scholar, which is None where the family has none.

    A block holds either one `query` line, which doxo translates for every source, or the three
    strings to send as written. Beside a `query` line, any of the three keys is sent as written in
    place of the translation, to the sources of that form alone; the other sources keep theirs. A
    block holding neither stops the run naming itself, and every block is settled before the caller
    opens a file or asks a source anything. The `scholar` string is sent as written, in Scholar's own syntax,
    and is never translated from the other forms; a family without one is not asked of Scholar.
    """
    path = os.path.join(search, "search.toml")
    strings = {}
    for qid, block in definition["queries"].items():
        scholar = block.get("scholar")
        if scholar is not None and (not isinstance(scholar, str) or not scholar.strip()):
            sys.exit(f"{path}: [queries.{qid}] has scholar = {scholar!r}: write the Google Scholar query as text")
        if "query" not in block:
            missing = [form for form in query_translation.FORMS if form not in block]
            if missing:
                sys.exit(f"{path}: [queries.{qid}] has no query, and lacks {', '.join(missing)}")
            strings[qid] = {form: block[form] for form in query_translation.FORMS} | {"scholar": scholar}
            strings[qid]["openalex"] = query_translation.hand_written(block["boolean"])
            continue
        try:
            translated = query_translation.forms(block["query"])
        except query_translation.QueryError as e:
            sys.exit(f"{path}: [queries.{qid}]: {e}")
        strings[qid] = {form: block.get(form, translated[form]) for form in query_translation.FORMS} | {
            "scholar": scholar}
        strings[qid]["openalex"] = (query_translation.hand_written(block["boolean"]) if "boolean" in block
                                    else translated["boolean"])
    return strings


def topic_rule(search):
    """The patterns of [topic_rule], compiled to ignore case: (topic, ai, role). None when the
    search has no [topic_rule] at all. Exits if the table is there but one is missing or is no
    regular expression."""
    definition = read(search)
    if "topic_rule" not in definition:
        return None
    rule = definition["topic_rule"]
    path, names = os.path.join(search, "search.toml"), ("topic", "ai", "role")
    missing = [f"topic_rule.{k}" for k in names if k not in rule]
    if missing:
        sys.exit(f"{path} lacks {', '.join(missing)}")
    try:
        return tuple(re.compile(rule[k], re.I) for k in names)
    except re.error as e:
        sys.exit(f"{path}: topic_rule: {e}")
