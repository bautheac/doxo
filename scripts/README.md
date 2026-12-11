# Literature search scripts

Each script's header holds its usage line. This file holds what the headers cannot: the order, and what can destroy data. The method and screening rules are in the [protocol](../docs/protocol.md).

## Order

1. `lit_search.py`: seed search
2. `lit_dedupe.py`: records to works
3. `lit_snowball.py`: one run per round, then screen by hand
4. `lit_expand.py`: sources the earlier stages left out, then screen by hand
5. `lit_add.py`: add the screens' includes and unresolved works to `included.jsonl`. A new search has no such file: this creates it, so run it once before step 4, which reads it
6. `lit_access.py`: open-access routes
7. `lit_versions.py`, then `lit_inbox.py` for hand-downloaded PDFs (both file a PDF only on `shared/pdf_identity.py`'s say-so)
8. `lit_bibtex.py <search dir> docs/research/references.bib`: one bibliography from every search
9. `lit_altero.py <search dir> "Digital Financial Analyst"`: one collection for every search. Run it with `--dry-run` first, which lists what it would write, old and new value for each changed field, and writes nothing

`lit_authors.py` was a one-off repair, and it stays in the research repository that holds the Review. `lit_agreement.py` recomputes screener agreement.

## The search definition

`<search dir>/search.toml` holds what is particular to one search. `docs/research/search-2026-12-10/search.toml` is the example to copy.

| Key | What it is | Read by |
| --- | --- | --- |
| `[queries.<name>]` | One query family: `boolean`, `plain` and `arxiv` strings. `lit_expand.py` records the part of `<name>` before the first `_`, so give each family its own | `lit_search.py`, `lit_expand.py` (`plain`) |
| `from_year` | The seed search asks for nothing published earlier | `lit_search.py` |
| `[topic_rule]` | `topic`, `ai` and `role`: regular expressions, case ignored. A snowball candidate passes if its title and abstract match `topic`, and `ai` or `role` | `lit_snowball.py` |
| `semantic_scholar_seeds` | IDs of seed works that OpenAlex lacks, or `[]` | `lit_expand.py` |
| `tag` | Tag on each library item of a work this search has and does not exclude. Items of a work no other search has are tagged only when created, so a later change does not retag them | `lit_altero.py` |
| `log` | Path of the search log, named at the head of the bibliography with those of the other searches. Keep it beside the search folders: the head's paths to each `included.jsonl` are built from the log's folder | `lit_bibtex.py` |
| `[agreement]` | How the second screener's sample was drawn. Add it once there is one | `lit_agreement.py` |

## Starting a new search

1. Make `docs/research/search-<date>/` and copy an earlier `search.toml` into it. Set `tag`, `log`, `from_year`, the queries and `[topic_rule]`, set `semantic_scholar_seeds = []`, and delete `[agreement]`.
2. Run steps 1 and 2 above, then screen by hand into `screening_decisions.txt`.
3. Write the included IDs to `seeds-1.txt` and run step 3. Put any seed it prints as unresolved in OpenAlex into `semantic_scholar_seeds`.
4. Run step 5, `lit_add.py`, **before** step 4: `lit_expand.py` reads `included.jsonl`, which only `lit_add.py` creates.
5. Run step 4, screen, and run step 5 again. Then go on from step 6.

## Several searches

The searches are the `search-*` folders that sit side by side, and they share one set of work IDs ([ADR 0002](../docs/adr/0002-one-id-space-across-searches.md)). So a folder of that name beside them is taken for a search: put a scratch copy elsewhere, and copy all the search folders into it, or it numbers works as if the others did not exist.

- Steps 2 to 4 give a work another search holds, in any of its files, the ID and stored values it has there; the row goes into this search's file for screening. A new work takes the next number no search has used. The other searches' files are only read.
- A title alone finds another search's work only where it is long, or short with the same year and no DOI or arXiv ID on either side, and only where no family name or, with no authors to compare, no year within one tells the two apart. A work this misses gets a second ID: set `merged_into` on its row.
- A title screen or seed list names such a work by its whole ID (`E-0042`), which a bare number does not.
- `hand.jsonl` is numbered by hand: give a work any search holds that ID, and a new one an `H-####` that no search's files use.
- Each search has its own screens and `included.jsonl`. Steps 8 and 9 read them all: a work is included if any search includes it, and its row comes from the earliest search that does. To drop a work, set `exc` in every shortlist that has it. `lit_add.py` says when its screens and another search's shortlist disagree on excluding a work.
- An access route that any search records counts for the work in every one: steps 5 and 6 copy it instead of looking one up, and steps 7 and 9 judge by it. No stage writes to another search's files.
- A PDF in one search's `fulltext/` serves them all.
- Steps 8 and 9 stop, writing nothing, if one ID names two different works, and `lit_check.py` reports it. `lit_access.py` and `lit_add.py` stop too rather than take such a work's access route. Rows under one ID are one work if they share a DOI, arXiv ID or source ID. A shared title also needs a family name in common (where one side names no author, years at most one apart), and a title of 25 characters or fewer needs no two different years, DOIs or arXiv IDs.

Stages share the modules in `shared/`. `shared/work_identity.py` owns how titles, DOIs and arXiv IDs are normalised, and published or preprint; compare through it. `shared/kept_rows.py` owns what a rerun of steps 2 to 4 does with the rows already there, and who gets which ID. `shared/source_fetch.py` makes requests, owns retry and throttle, and tells "not found" from "failed". Every stage that asks a source uses it; `lit_altero.py` talks to the library with its own requests. `shared/shortlist.py` owns `included.jsonl`, including which works need a copy; an excluded work never does. `lit_check.py` reads the file with its own code on purpose ([ADR 0001](../docs/adr/0001-checker-reads-the-bibliography-itself.md)). `shared/safe_write.py` replaces a file whole, so an interrupted write leaves the old one. `shared/search_definition.py` reads `search.toml`.

When a request still fails after retries (`lit_versions.py` tries each download only once):

- `lit_dedupe.py`, `lit_snowball.py`, `lit_expand.py`, `lit_bibtex.py`, `lit_access.py` and `lit_add.py` stop and write nothing.
- `lit_search.py` goes on and puts `failed:<status or error>` in the `http` column of `hits.tsv`. Records kept for that row are partial; rerun that `source:query`.
- `lit_versions.py` goes on and records the work as `failed` in `versions.tsv`, unless it found a copy or the row was already `found` or `rejected`. Rerun it to settle those works.

After changing `included.jsonl`, run steps 8 and 9, then update the counts in the search log.

## Data rules

- Work IDs (`W####`, `S<round>-####`, `E-####`, `H-####`) are permanent and shared by all searches. Screening files, seed lists, PDF names and Altero items refer to them.
- `search.toml`, `screening*.txt`, `seeds-*.txt`, `title_pass.txt`, `hand.jsonl` and `manual.bib` are written by hand. `works.jsonl`, `snowball-*.jsonl`, `expand.jsonl` and `included.jsonl` also carry hand repairs.
- A rerun of `lit_dedupe.py`, `lit_snowball.py` or `lit_expand.py` keeps every row and ID. A stored value wins; the run fills blanks, adds to `found_by` or `via`, and prints each value that differs. To take the new value, edit the row. A value you blank is filled again.
- A rerun finds a row again by DOI, arXiv ID or source ID, or by title where no identifier that both carry differs. A repair that leaves neither gets that work a second row on the next run. So does another version of a work that has identifiers of its own and only the title in common.
- Only a DOI, arXiv ID or source ID marks two rows as one, never a title. `lit_dedupe.py` still takes the records of one long title together as one work, whatever else differs, unless identifiers find them earlier rows of their own.
- `merged_into` on a row says, for every search, that it is the same work as that earlier ID. Both rows and both IDs stay, and stages take them as one work: a PDF may match the title and authors of any of them and is filed under the first ID, and where their screens differ `lit_add.py` takes `inc` over `unres` over `exc`. Delete the field and the next run that sees the same evidence sets it again. `lit_check.py` fails while the later row is included and the first is not: settle the two rows' `status` by hand.
- `lit_search.py <dir>` truncates `records.jsonl` and `hits.tsv`. To rerun part of a search, give the third argument, `source:query`, which appends.
- `lit_access.py <dir>` looks up only the rows in `included.jsonl` with no route or `none found`, so a route set by hand stays. `lit_add.py` looks up only the rows it appends.
- `lit_add.py` reads every screen on each run and never changes a row. To drop a work, set its row's `status` to `exc` by hand and record `exc` in a screen. Recording `exc` alone leaves the row as it is; deleting the row alone brings it back on the next run. Settling an `unres` row is the same: edit the row, not only the screen.
- `lit_altero.py` never adds a work that every search holding it excludes, and leaves an item it already has untouched, so that item's `lit-status` line keeps its old value.
- `lit_altero.py` overwrites the fields it manages, authors among creators included; its header lists them. It uploads only into attachments carrying its note `Uploaded by lit_altero.py`. An upload stopped before that note existed is reported and left: delete the empty attachment by hand to have the PDF sent.
- Before running a stage that rewrites a committed file, run it on a scratch copy and read the diff.

## Credentials and services

- Keys live in `/srv/repos/homelab/secrets/research.sops.yaml` and reach a script only through `sops exec-env <file> '<command>'`. `test-research-keys.sh` checks each one.
- Shadow libraries are never a source. Paywalled PDFs come from the user's library login, through `fulltext/inbox/`.
- Test `lit_altero.py` in a throwaway collection and delete it afterwards. Delete its items before the collection: deleting a collection leaves its items in the library. Deleting a parent item deletes its attachments. Leave the tags: they are shared with the real items.
- Read downloaded PDFs with `python3 -I`.

## Checks

`bash scripts/check.sh` runs every offline check. CI runs it on each pull request.

Enable the pre-commit hook once per clone: `git config core.hooksPath .githooks`. It scans staged content for credential values, then runs the checks on the staged tree.
