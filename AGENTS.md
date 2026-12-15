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

The bot reads text and runs nothing: its reviews carry the line `static inspection; repository scripts and tests were not executed`, so its pass says nothing about whether `scripts/check.sh` agrees. Ask once per head. That script exits 1 when no review arrives, which is an absent verdict and not a clean head.

## Session records

To review how a run went, mine its transcript with `python3 scripts/retro_digest.py` rather than reading the file: a two-day session is tens of megabytes, mostly telemetry. `docs/development.md` lists what it prints.

After a merge wave, `python3 scripts/ticket_check.py` reads the open tickets' file citations back against the tree and names the ones that no longer resolve.
