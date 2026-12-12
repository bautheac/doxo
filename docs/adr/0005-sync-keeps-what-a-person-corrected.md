# doxo sync keeps a library field a person corrected

`doxo sync` used to bring every field it manages on an existing library item in line with the **Shortlist** row, so a hand-corrected author list or a tidied title came back to the row's value on the next run, silently (issue #49). A researcher's repair in the library is work we cannot recreate, while a stale value in the library costs one `--overwrite`. So the default now preserves the edit and reports it.

**The rule.** A title, authors, date, DOI, URL, abstract, venue or item type follows the row only while the library still holds what sync last wrote, or holds nothing and sync never recorded it. Any other value is a person's: sync keeps it, prints `kept` (`would keep` under `--dry-run`) with both values, and goes on updating the other fields. `lit-id`, `lit-status` and `arXiv` lines are machine state, not prose, and always follow the row. `doxo sync --overwrite` takes the row's value back for every kept field. A kept item type sync never writes, such as a presentation or a patent, leaves every other prose field to the person too: such a type has fields of its own (a patent has no `date`, a presentation's names are presenters), and Zotero refuses the whole update over one field the type lacks. Sync still keeps its Extra lines and tags in step.

**The record.** Sync writes a `lit-wrote:` line in the item's Extra: a short digest per field it wrote. A kept field keeps its old digest, so it is reported until the library and the row agree again, or until `--overwrite`. Items made before this record have no baseline: a different value there counts as the person's, which is the safe reading, and a run records the baseline for the fields that agree.

## Considered Options

- **Leave it: the row is the source of truth.** Simple, but it destroys edits silently, and the researcher learns only afterwards.
- **Only report the overwrite in `--dry-run`.** Cheapest, but a plain `doxo sync` still replaces the edit, and nothing stops a researcher who skips the dry run.
- **Keep a separate state file of what sync wrote.** Survives a library reset, but a second place to lose or commit by mistake. The Extra line travels with the item.

Confirmed by the owner on 2026-12-12: keep by default, and `--overwrite` as the flag.
