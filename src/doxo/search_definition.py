"""What is particular to one search, from <search dir>/search.toml.

A stage reads it before it asks anything or writes anything. docs/reference.md
describes the keys.
"""
import os
import re
import sys
import tomllib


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
