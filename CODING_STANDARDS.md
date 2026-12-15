# Coding standards

Review rules for what `scripts/check.sh` cannot decide. When a check can enforce a rule, the check replaces its line here.

## The `doxo` stages

- A rerun keeps every ID, earlier row and hand edit. A stage that writes a committed file has a rerun test in `tests/test_rerun.py`.
- A reader of work rows takes a row marked `merged_into` and the work it names as one work. `doxo agreement` is the exception: it keeps both, as its sample was drawn from them.
- A reader of a **Search**'s works rows asks `doxo work_ids` which of them speaks (`one_per_work`, `one_per_id`) rather than folding them into a map of its own, which is a claim `tests/test_shared_modules.py` walks the package for.
- A failed request is distinct from an empty result: it stops the run before anything is written, or is recorded as a failure.
- A downloaded PDF is filed only when `doxo.pdf_identity.mismatch` accepts it.
- A change to a value that stages select on (`status`, `code`, `access_route`) updates every stage that reads it.
- Full text comes from legal copies. Shadow libraries and re-hosted publisher copies are blocked.

## Prose that outlives the turn

A PR body, an issue body and a comment are read long after they are written, usually by someone deciding
whether a change is safe.

- Every count, revision, issue title and file citation in one is read from the tracker or the tree in the same turn that writes it. A number carried from notes is a snapshot: this repository's test count and tip move with every merge, and the record cannot be repaired once a reader has acted on it.
- A citation names a symbol, or a revision with `git show <rev>:<path>`, rather than a bare line number, because a merge wave moves lines and leaves the citation pointing at a blank line. `python3 scripts/ticket_check.py` finds the ones already filed by number. It reads that revision-qualified form at the revision it names, so citing a file this repository deleted stays correct and a revision that holds no such path is still a finding.
- A path written inside a fence marked `quote` is a quotation, not a claim, which is how a ticket about citation rot can print the dead path it is about. The word is the marker: an unmarked fence is read as prose, so its paths are still checked. An inline code span is always a citation. A path belonging to another repository has to carry that repository's name, because a bare path is read against this tree.
