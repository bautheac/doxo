"""STOPGAP: do not extend or copy this script. It stands in until shem's `mutator` gate (zero surviving
mutants in changed code, see /srv/repos/shem README) is installed here with `uvx shem install`.

Prove the unit tests of sync's decisions bite: remove one branch at a time, and the test that names that
branch must fail (bautheac/doxo#137).

Each mutation edits a copy of the source in a scratch directory, never the working tree, and runs one test
module against it. The tests the mutation names must be among those that fail: a mutation caught only by
some other test, or not caught, is printed and the exit status is 1. So a later refactor that makes a
branch of `change()`, `upload_for()` or `plan()` removable without its test failing shows up here, and so
does a library method renamed without the memory adapter following.

Usage: uv run python scripts/mutation_check.py
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
SYNC = "src/doxo/sync.py"
LIBRARY = "src/doxo/library.py"


class Mutation(NamedTuple):
    what: str  # the branch removed
    path: str  # the file it is removed from, relative to the repository
    old: str  # its text, which must occur once in that file
    new: str
    module: str  # the test module run against the mutated copy
    tests: list  # the tests of that module that must fail: the ones that name the branch


MUTATIONS = [
    Mutation('change: a field equal to the row is left alone', SYNC, 'if held[f] == wanted[f]:', 'if False:', 'test_change_rule',
             ['test_a_field_already_equal_to_the_row_is_recorded_so_a_later_correction_is_kept']),
    Mutation("change: overwrite takes the row's value", SYNC, 'elif overwrite or (f in base', 'elif (f in base', 'test_change_rule',
             ['test_overwrite_takes_the_row_s_value_back_for_a_field_a_person_corrected']),
    Mutation('change: a field still as sync wrote it follows the row', SYNC, '(f in base and fingerprint(held[f]) == base[f])', 'False', 'test_change_rule',
             ['test_a_field_the_stage_last_wrote_follows_the_row']),
    Mutation('change: a never-recorded empty field follows the row', SYNC, '(f not in base and held[f] in ("", []))', 'False', 'test_change_rule',
             ['test_a_field_that_is_blank_and_never_recorded_is_filled']),
    Mutation("change: a person's value is reported as kept", SYNC, 'kept.append(KeptField(w["id"], f, held[f], wanted[f]))', 'pass', 'test_change_rule',
             ['test_a_field_a_person_corrected_is_kept_and_reported_as_a_kept_field']),
    Mutation('change: the recorded fingerprint of a kept field is carried on', SYNC, '            if f in base:\n                digests[f] = base[f]\n', '', 'test_change_rule',
             ['test_a_field_a_person_corrected_is_kept_and_reported_as_a_kept_field']),
    Mutation('change: nothing differing and nothing kept is None', SYNC, 'if not differ and not kept:\n        return None', 'if False:\n        return None', 'test_change_rule',
             ['test_an_item_in_line_with_the_row_and_nobody_s_correction_is_no_change']),
    Mutation("change: authors follow the row", SYNC,
             'if "creators" in take:\n        new["creators"] = with_authors(data.get("creators", []), take["creators"])',
             'if False:\n        pass', 'test_change_rule',
             ['test_the_authors_follow_the_row_and_the_editors_the_item_holds_stay']),
    Mutation("change: the venue is written to the field of the item's type", SYNC,
             '            new[VENUE_FIELD[kind]] = venue\n', '            pass\n', 'test_change_rule',
             ['test_the_venue_follows_the_row_in_the_field_its_item_type_names']),
    Mutation("change: a row with no venue empties the field", SYNC,
             '            new.pop(VENUE_FIELD[kind], None)', '            pass', 'test_change_rule',
             ['test_a_row_with_no_venue_empties_the_venue_field_of_the_item']),
    Mutation("change: the venue field of the old type is dropped on a type change", SYNC,
             'if "itemType" not in take or k not in VENUE_FIELD.values()}', 'if True}', 'test_change_rule',
             ['test_a_new_item_type_moves_the_venue_to_the_field_of_the_type_it_becomes']),
    Mutation("change: a new item type decides which venue field is written", SYNC,
             'kind = take.get("itemType", kind)', 'pass', 'test_change_rule',
             ['test_a_new_item_type_moves_the_venue_to_the_field_of_the_type_it_becomes']),
    Mutation("change: a line of extra the stage does not own stays", SYNC,
             '+ user_extra)', '+ [])', 'test_change_rule',
             ['test_a_line_of_extra_the_stage_does_not_own_stays']),
    Mutation('upload_for: a registered attachment adds nothing', SYNC, 'if any(k.get("md5") for k in attachments):', 'if False:', 'test_upload_decision',
             ['test_a_registered_pdf_is_left_alone_and_said_nothing_about']),
    Mutation("change: a type sync never writes keeps every field of the item", SYNC,
             'if f != "itemType" and kind not in VENUE_FIELD:', 'if False:', 'test_change_rule',
             ['test_an_item_type_the_stage_never_writes_keeps_every_field_of_the_item']),
    Mutation("change: an emptied venue field is reported as differing", SYNC,
             'differ += [k for k in VENUE_FIELD.values() if data.get(k) and k not in new]', 'pass', 'test_change_rule',
             ['test_a_row_with_no_venue_empties_the_venue_field_of_the_item']),
    Mutation("upload_for: another's attachment is foreign", SYNC, 'if any(not any(m in (k.get("note") or "") for m in MARKERS) or k.get("filename") != os.path.basename(pdf) for k in attachments):', 'if False:', 'test_upload_decision',
             ['test_a_pdf_the_owner_added_under_another_note_is_reported', 'test_our_note_carried_by_an_attachment_of_another_file_is_reported']),
    Mutation('upload_for: an upload that stopped is resumed', SYNC, 'if attachments:\n        return PDF_RESUME', 'if False:\n        return PDF_RESUME', 'test_upload_decision',
             ['test_our_own_upload_that_stopped_halfway_is_resumed_at_its_attachment_key']),
    Mutation('upload_for: the registered check comes before the foreign check', SYNC, '    if any(k.get("md5") for k in attachments):\n        return PDF_REGISTERED, None\n    # Without it, one this script made is an upload that stopped halfway. Any other is the\n    # user\'s: it is not touched, and the item gets no second PDF.\n    if any(not any(m in (k.get("note") or "") for m in MARKERS) or k.get("filename") != os.path.basename(pdf) for k in attachments):\n        return PDF_FOREIGN, None\n', '    if any(not any(m in (k.get("note") or "") for m in MARKERS) or k.get("filename") != os.path.basename(pdf) for k in attachments):\n        return PDF_FOREIGN, None\n    if any(k.get("md5") for k in attachments):\n        return PDF_REGISTERED, None\n', 'test_upload_decision',
             ['test_a_registered_pdf_decides_the_item_before_a_foreign_one_is_looked_at']),
    Mutation('plan: a work held by one search is not retagged by it', SYNC, 'wanted = tags[w["id"]] if w["id"] in combined.shared else []', 'wanted = tags[w["id"]]', 'test_library_sync',
             ['test_an_update_keeps_the_owner_s_tags_notes_collections_and_fields']),
    Mutation('plan: an item whose lit-id is on no shortlist is left as is', SYNC, 'print(f"unknown lit-id {lid}: item left as is")', 'pass', 'test_plan_through_adapter',
             ['test_an_item_whose_lit_id_is_on_no_shortlist_is_neither_changed_nor_uploaded']),
    Mutation('plan: two collections of the name stop the run', SYNC, 'if len(named) > 1:', 'if False:', 'test_plan_through_adapter',
             ['test_two_collections_of_the_configured_name_stop_the_run_before_anything_is_written']),
    Mutation('plan: a work the library holds under another ID is not added', SYNC, 'elif w["id"] not in have:', 'elif False:', 'test_plan_through_adapter',
             ['test_a_shared_work_whose_item_sits_under_the_later_id_is_changed_once']),
    Mutation("plan: a new work's held PDF is uploaded with it", SYNC, '    uploads += [Upload(lid, None, held[w["id"]], None) for w, _, lid in new if w["id"] in held]\n', '    pass\n', 'test_plan_through_adapter',
             ['test_a_held_pdf_for_a_work_the_library_lacks_is_an_upload_with_no_item_key_yet']),
    Mutation('library: attach_pdf renamed, so the memory adapter drifts from it', LIBRARY, 'def attach_pdf(', 'def attach_pdfs(', 'test_plan_through_adapter',
             ['test_the_memory_adapter_declares_exactly_the_library_methods']),
]


def failing(workdir, module):
    """The names of the tests of `module` that fail against the copy in `workdir`; "<import>" if it does not load."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(workdir / "src"), str(workdir / "tests")]),
           "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-W", "ignore::ResourceWarning", "-m", "unittest", "-q", module],
                          cwd=workdir, env=env, capture_output=True, text=True)
    if done.returncode == 0:
        return []
    return re.findall(r"^(?:FAIL|ERROR): (\w+) \(", done.stderr, re.M) or ["<import>"]


def main():
    survivors = []
    with tempfile.TemporaryDirectory() as tmp:
        work = pathlib.Path(tmp)
        shutil.copytree(ROOT / "src", work / "src")
        shutil.copytree(ROOT / "tests", work / "tests")
        for module in sorted({m.module for m in MUTATIONS}):
            if failing(work, module):
                sys.exit(f"{module} fails before any mutation: fix it first")
        for m in MUTATIONS:
            source = (ROOT / m.path).read_text()
            if source.count(m.old) != 1:
                sys.exit(f"cannot place '{m.what}': its text is in {m.path} {source.count(m.old)} times")
            (work / m.path).write_text(source.replace(m.old, m.new))
            failed = failing(work, m.module)
            (work / m.path).write_text(source)
            missing = [t for t in m.tests if t not in failed]
            print(f"{'killed  ' if not missing else 'SURVIVED'} {m.module}: {m.what}")
            if missing:
                survivors.append(m.what)
                print(f"           did not fail: {', '.join(missing)}; failed instead: {', '.join(failed) or 'nothing'}")
    if survivors:
        sys.exit(f"{len(survivors)} mutation(s) not caught by the test that names them")


if __name__ == "__main__":
    main()
