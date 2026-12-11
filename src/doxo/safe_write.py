"""Write a file whole or not at all, so that an interrupted run leaves the old one."""
import json
import os


def _replace(path, data, mode):
    part = f"{path}.tmp"
    try:
        with open(part, mode) as f:
            f.write(data)
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def write_text(path, text):
    _replace(path, text, "w")


def write_bytes(path, blob):
    _replace(path, blob, "wb")


def jsonl(rows):
    return "".join(json.dumps(r) + "\n" for r in rows)


def write_jsonl(path, rows):
    write_text(path, jsonl(rows))
