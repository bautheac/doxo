"""Write a file whole or not at all, so that an interrupted run leaves the old one."""
import json
import os


def write_text(path, text):
    part = f"{path}.tmp"
    try:
        with open(part, "w") as f:
            f.write(text)
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def write_jsonl(path, rows):
    write_text(path, "".join(json.dumps(r) + "\n" for r in rows))
