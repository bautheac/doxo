# doxo

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues for bautheac/doxo, through the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Literature search

Before running or changing anything under `scripts/`, read `scripts/README.md`: some stages overwrite committed data.

## Pull requests

After opening or pushing to a pull request, run `bash scripts/pr-review.sh <number>` in the background to get the reviewer bot's verdict on that head.
