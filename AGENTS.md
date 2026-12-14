# doxo

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues for bautheac/doxo, through the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Literature search

Before running or changing a stage, read `docs/reference.md`: it lists the stages in order, and its Data traps section says which ones overwrite committed data. `README.md` is the user-facing summary. The files under `scripts/` are this repository's own tooling, not stages; `docs/development.md` describes them.

## Pull requests

After opening or pushing to a pull request, run `bash scripts/pr-review.sh <number>` in the background to get the reviewer bot's verdict on that head.
