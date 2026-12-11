# Coding standards

Review rules for what `scripts/check.sh` cannot decide. When a check can enforce a rule, the check replaces its line here.

## Literature search scripts

- A rerun keeps every ID, earlier row and hand edit. A stage that writes a committed file has a rerun test in `tests/test_rerun.py`.
- A reader of work rows takes a row marked `merged_into` and the work it names as one work. `lit_agreement.py` is the exception: it keeps both, as its sample was drawn from them.
- A failed request is distinct from an empty result: it stops the run before anything is written, or is recorded as a failure.
- A downloaded PDF is filed only when `shared/pdf_identity.mismatch` accepts it.
- A change to a value that scripts select on (`status`, `code`, `access_route`) updates every script that reads it.
- Full text comes from legal copies. Shadow libraries and re-hosted publisher copies are blocked.
- During the packaging work (spec #2), a change to an existing test's assertion is a behaviour change: flag it.
