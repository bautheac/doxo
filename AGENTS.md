# doxo

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues for bautheac/doxo, through the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Literature search

Before running or changing a stage, read `README.md`: it lists the stages in order, and which ones overwrite committed data. The files under `scripts/` are this repository's own tooling, not stages.

## Pull requests

After opening or pushing to a pull request, run `bash scripts/pr-review.sh <number>` in the background to get the reviewer bot's verdict on that head.
