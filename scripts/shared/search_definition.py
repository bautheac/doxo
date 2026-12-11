"""What is particular to one search, from <search dir>/search.toml.

A stage reads it before it asks anything or writes anything. scripts/README.md
describes the keys.
"""
import os
import sys
import tomllib


def read(search, *needed):
    """The definition. Exits, saying what is wrong, if there is none or it lacks a needed key."""
    path = os.path.join(search, "search.toml")
    if not os.path.exists(path):
        sys.exit(f'no {path}: see "Starting a new search" in scripts/README.md')
    with open(path, "rb") as f:
        try:
            definition = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            sys.exit(f"{path}: {e}")
    missing = [k for k in needed if k not in definition]
    if missing:
        sys.exit(f"{path} lacks {', '.join(missing)}")
    return definition
