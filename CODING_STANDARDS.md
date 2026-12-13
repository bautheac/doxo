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
