"""Prove the unit tests of `change()` and `upload_for()` bite: delete one branch at a time, and the test
that names that branch must fail (bautheac/doxo#137).

Each mutation edits a copy of `src/doxo/sync.py` in a scratch directory, never the working tree, and
runs one test module against it. A mutation the tests do not catch is printed and the exit status is 1,
so a later refactor that makes a branch removable without a failing test shows up here.

Usage: uv run python scripts/mutation_check.py
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SYNC = "src/doxo/sync.py"

# (what is removed, text in sync.py, its replacement, the test module that must fail)
MUTATIONS = [
    ("change: a field equal to the row is left alone",
     "if held[f] == wanted[f]:", "if False:", "test_change_rule"),
    ("change: overwrite takes the row's value",
     "elif overwrite or (f in base", "elif (f in base", "test_change_rule"),
    ("change: a field still as sync wrote it follows the row",
     "(f in base and fingerprint(held[f]) == base[f])", "False", "test_change_rule"),
    ("change: a never-recorded empty field follows the row",
     '(f not in base and held[f] in ("", []))', "False", "test_change_rule"),
    ("change: a person's value is reported as kept",
     "kept.append(KeptField(w[\"id\"], f, held[f], wanted[f]))", "pass", "test_change_rule"),
    ("change: the recorded fingerprint of a kept field is carried on",
     "            if f in base:\n                digests[f] = base[f]\n", "", "test_change_rule"),
    ("change: nothing differing and nothing kept is None",
     "if not differ and not kept:\n        return None", "if False:\n        return None", "test_change_rule"),
    ("upload_for: a registered attachment adds nothing",
     'if any(k.get("md5") for k in attachments):', "if False:", "test_upload_decision"),
    ("upload_for: another's attachment is foreign",
     'if any(MARKER not in (k.get("note") or "") or k.get("filename") != os.path.basename(pdf) for k in attachments):',
     "if False:", "test_upload_decision"),
    ("upload_for: an upload that stopped is resumed",
     "if attachments:\n        return PDF_RESUME", "if False:\n        return PDF_RESUME", "test_upload_decision"),
    ("upload_for: the registered check comes before the foreign check",
     '    if any(k.get("md5") for k in attachments):\n        return PDF_REGISTERED, None\n'
     '    # Without it, one this script made is an upload that stopped halfway. Any other is the\n'
     '    # user\'s: it is not touched, and the item gets no second PDF.\n'
     '    if any(MARKER not in (k.get("note") or "") or k.get("filename") != os.path.basename(pdf) for k in attachments):\n'
     '        return PDF_FOREIGN, None\n',
     '    if any(MARKER not in (k.get("note") or "") or k.get("filename") != os.path.basename(pdf) for k in attachments):\n'
     '        return PDF_FOREIGN, None\n'
     '    if any(k.get("md5") for k in attachments):\n        return PDF_REGISTERED, None\n',
     "test_upload_decision"),
]


def survives(workdir, module):
    """True if `module` still passes against the mutated copy in `workdir`."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(workdir / "src"), str(workdir / "tests")]),
           "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-W", "ignore::ResourceWarning", "-m", "unittest", "-q", module],
                          cwd=workdir, env=env, capture_output=True, text=True)
    return done.returncode == 0


def main():
    source = (ROOT / SYNC).read_text()
    survivors = []
    with tempfile.TemporaryDirectory() as tmp:
        work = pathlib.Path(tmp)
        shutil.copytree(ROOT / "src", work / "src")
        shutil.copytree(ROOT / "tests", work / "tests")
        if survives(work, "test_change_rule") is False or survives(work, "test_upload_decision") is False:
            sys.exit("the tests fail before any mutation: fix them first")
        for what, old, new, module in MUTATIONS:
            if source.count(old) != 1:
                sys.exit(f"cannot place the mutation '{what}': its text is in sync.py {source.count(old)} times")
            (work / SYNC).write_text(source.replace(old, new))
            caught = not survives(work, module)
            print(f"{'killed  ' if caught else 'SURVIVED'} {module}: {what}")
            if not caught:
                survivors.append(what)
    if survivors:
        sys.exit(f"{len(survivors)} mutation(s) went unnoticed")


if __name__ == "__main__":
    main()
