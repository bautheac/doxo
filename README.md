# doxo

A repeatable, auditable literature search for one research question: from a seed search to an included set, a bibliography and a library collection.

This repository is mid-move. The scripts and their history have just arrived from the project where they began. The packaging and the `doxo` command come next, so for now the stages run as plain scripts.

- [`scripts/README.md`](scripts/README.md): the stages, their order and the data traps.
- [`docs/protocol.md`](docs/protocol.md): the search protocol.

Run every offline check with `bash scripts/check.sh`.

Enable the pre-commit hook once per clone: `git config core.hooksPath .githooks`. It scans staged content for credential values, then runs the checks on the staged tree.
