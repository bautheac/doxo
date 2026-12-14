# doxo

A repeatable, auditable literature search for one research question: what was found, what was judged, and what is in the included set. One `doxo` command, one subcommand per stage, one `doxo.toml` per **Review**.

doxo is a tool, not a research project. Each project holds its own **Search** data and its own **Review** config, and pins the doxo version that produced that data. [ADR 0003](docs/adr/0003-doxo-is-its-own-repo.md) records why the pipeline lives here rather than in the project it came from.

- [docs/protocol.md](docs/protocol.md): the method, stage by stage, with the sources, the criteria and the credentials each service needs.
- [GLOSSARY.md](GLOSSARY.md): **Review**, **Search**, **Record**, **Work**, **Shortlist**, **Included work**.
- [docs/adr/](docs/adr/): the three decisions the layout rests on.
- `bash scripts/check.sh`: every offline check. See [Checks](#checks).

## Install and pin

Install doxo from its git repository, at a tag. It is not published on a package index, and a research project does not track a moving branch: the tag is what makes committed data reproducible. Python 3.11 or later and [uv](https://docs.astral.sh/uv/) are needed. The examples use `v0.2.3`, the version this package declares.

On a machine, once:

```
uv tool install "git+https://github.com/bautheac/doxo.git@v0.2.3"
doxo --version
```

In a research project with an environment of its own, name the tag in its `pyproject.toml`, so the pin is committed with the data it produced:

```
[project]
dependencies = ["doxo @ git+https://github.com/bautheac/doxo.git@v0.2.3"]
```

Then `uv sync`, and run the command as `uv run doxo ...` from anywhere inside the project. Record the version in the search log, as `doxo --version` prints it. `git ls-remote --tags https://github.com/bautheac/doxo.git` lists the tags to choose between.

## Write the Review config

A **Review** config is `doxo.toml`, at the root of a research project. Every subcommand finds it by walking up from the current folder to the filesystem root, the way git finds `.git`, so doxo runs from any subfolder. Paths in the file are relative to the file, so the project works wherever it is cloned.

All four fields are required. This is one project's file, as an example:

```
format = 1
searches = "docs/research"                      # holds the search-* folders
bibliography = "docs/research/references.bib"
collection = "Digital Financial Analyst"        # the collection doxo sync writes to
```

| Field | What doxo reads it as |
| --- | --- |
| `format` | The data format the project's files are in. Format 1 is a `searches` folder of `search-*` folders, each holding its own `search.toml`, and one bibliography for the whole **Review**. |
| `searches` | A folder: the one that holds the **Search** folders. |
| `bibliography` | A file: the BibTeX `doxo bibliography` writes and `doxo check` reads. |
| `collection` | A name: the library collection `doxo sync` writes to. It comes from the config alone, so a mistyped name cannot create a second collection. |

Use your own folders and your own collection. Those values are an example, not a default.

doxo reads the config and checks `format` before any stage opens a data file or asks a source anything, and a run that cannot go on stops with one line and writes nothing.

- No `doxo.toml` in this folder or any folder above it: the line names the file and where to write it.
- A field missing, empty, or not the kind above: the line names the field.
- A field doxo does not know: the line names it, so a misspelt field is never ignored.
- `format` missing, or a value this doxo does not read: the line states the format found and the formats doxo reads. Pin a doxo that reads the stated format. There is no upgrade command, because there is no second format yet.
- A path pointing at a place doxo cannot use: the line names the field and the place. The **Review**'s `searches` folder has to exist for anything to be read from it; the bibliography only has to sit somewhere doxo can write, because a **Review** that has not exported yet has no bibliography file, and `doxo check` says to run `doxo bibliography` when one is owed and missing.

## Stages

The stages run in this order, and `doxo --help` lists them the same way. `doxo <stage> --help` gives that stage's arguments and what it writes. A stage that works on one **Search** takes its folder name, such as `search-2026-12-10`, never a path: a name doxo has no folder for stops the run and lists the **Searches** the **Review** holds. Each line ends with the environment variables that stage asks with, and the environment is the only place doxo reads credentials from.

1. **`doxo search <search> [source:query]`** the seed search, across OpenAlex, Semantic Scholar, CORE and arXiv, writing `<search>/records.jsonl` and `<search>/hits.tsv`. Asks with `openalex_api_key` and `core_api_key`, and with `semantic_scholar_api_key` where it is set.
2. **`doxo dedupe [--retry-not-held] <search>`** turns the **Records** into **Works** by DOI, arXiv ID and normalised title, writing `<search>/works.jsonl`. It asks arXiv, which needs nothing, and Semantic Scholar only to find the DOI or arXiv ID a new **Work** lacks (see [Data traps](#data-traps)), with `semantic_scholar_api_key` where it is set. `--retry-not-held` asks Semantic Scholar again for the keys it did not hold; the answers are kept in `<search>/lookups.jsonl`.
3. **`doxo snowball [--retry-not-held] <search> <round> <seed file>`** runs one snowball round through OpenAlex citations of the work IDs in `<seed file>`, writing `<search>/snowball-<round>.jsonl`. Screen what it finds by hand. Asks with `openalex_api_key`, and with `semantic_scholar_api_key` where it is set, as `doxo dedupe` does, and takes `--retry-not-held` as it does.
4. **`doxo expand [--retry-not-held] <search>`** looks up the sources the earlier stages left out, writing `<search>/expand.jsonl`. Screen what it finds by hand. Asks with `semantic_scholar_api_key` and `crossref_mailto`, and takes `--retry-not-held` as `doxo dedupe` does.
5. **`doxo add <search>`** appends the works the screens mark `inc` or `unres` to the **Shortlist**, writing `<search>/included.jsonl`. A new **Search** has no such file, so this creates it. Asks with `unpaywall_email` and `core_api_key`.
6. **`doxo access <search>`** looks up an open-access route for each **Included work** that lacks one, adding `access_route` and `oa_url` to `<search>/included.jsonl`. Asks with `unpaywall_email` and `core_api_key`.
7. **`doxo versions <search>`** hunts a free copy of each work that still lacks full text, filing each PDF that identifies the work at `<search>/fulltext/<work id>.pdf` and writing `<search>/versions.tsv`. Asks with `openalex_api_key`, `semantic_scholar_api_key` and `serpapi_key`.
8. **`doxo inbox <search>`** files the hand-downloaded PDFs in `<search>/fulltext/inbox/` under their work IDs, only where a PDF's first pages identify the work. It asks nothing.
9. **`doxo bibliography`** writes the **Review**'s one bibliography, of every **Work** any **Search** includes, to the file `doxo.toml` names. Asks with `crossref_mailto`.
10. **`doxo sync [--overwrite] [--dry-run]`** syncs the collection named in `doxo.toml` with the **Shortlist**s of every **Search**. Asks the library with `altero_api_url`, `altero_api_key` and `altero_user_id`.
11. **`doxo agreement <search>`** reports how far a **Search**'s second screener agrees with the first screen. It writes nothing and asks nothing.
12. **`doxo check`** checks that the **Review**'s committed data agrees with itself, and its bibliography with that data. It exits 1 on a problem and 0 otherwise, so CI can run it. It writes nothing and asks nothing.

`doxo bibliography`, `doxo sync` and `doxo check` work on the whole **Review**, so they take no **Search** name. Run `doxo sync --dry-run` first: it lists what it would create, change and attach, old and new value for each field, and writes nothing. It also lists each field it would keep because a person changed it in the library. After changing `included.jsonl`, run `doxo bibliography` and `doxo sync`, then update the counts in the search log.

## Credentials

doxo reads every key from an environment variable, under the names the stage list above gives. Not a field of `doxo.toml`, not a key file, not a word on the command line. Where you keep them is your own business: set them in your shell, in your secret store, or in CI secrets, and the run inherits them.

The names are lower-case, one per service, and [docs/protocol.md](docs/protocol.md) says what each service needs and where to get a key: `openalex_api_key`, `semantic_scholar_api_key`, `core_api_key`, `unpaywall_email`, `crossref_mailto`, `serpapi_key`, `altero_api_url`, `altero_api_key`, `altero_user_id`.

A stage missing a variable it needs stops before it opens a data file or asks a source anything. Its one line names every missing variable, so one run tells you everything to set. doxo never prints a key value, and writes none into a data file, so its output is safe to paste into a log or a review.

Shadow libraries are never a source. A paywalled PDF comes from your own library login, downloaded by hand into `<search>/fulltext/inbox/` for `doxo inbox`.

A PDF fetched from a source you did not choose is untrusted input. Read it with `python3 -I`, never plain `python3`: plain `python3` puts the current directory and the environment's packages on the path of the code that parses the file.

## Data traps

`doxo <stage> --help` holds each stage's arguments and what it writes. These are the things it cannot say: what destroys data.

- **Run a stage that rewrites a committed file on a scratch copy first, and read the diff.** The safe way is a copy of the whole **Review**, because a `search-*` folder beside a **Search** is taken for a **Search** of it. See [Several Searches in one Review](#several-searches-in-one-review).
- **Work IDs are permanent.** `W####`, `S<round>-####`, `E-####` and `H-####` are never reused, and every **Search** of one **Review** shares the same set ([ADR 0002](docs/adr/0002-one-id-space-across-searches.md)). Screening files, seed lists, PDF names and library items refer to the bare ID, so renumbering one breaks all of them.
- **These files are written by hand:** `search.toml`, `screening*.txt`, `seeds-*.txt`, `title_pass.txt`, `hand.jsonl`, `manual.bib`, and every `search-log-<date>.md`.
- **These files are stage output but also carry hand repairs:** `works.jsonl`, `snowball-*.jsonl`, `expand.jsonl`, `included.jsonl`. A repair is data, and a rerun must not lose it.
- **`doxo search <search>` truncates** `<search>/records.jsonl` and `<search>/hits.tsv`. To rerun part of a **Search**, give the third argument, `source:query`, which appends. One pair is enough to settle a row that failed.
- **A rerun of `doxo dedupe`, `doxo snowball` or `doxo expand` keeps every row and every ID.** A stored value wins, the run fills blanks and adds to `found_by` or `via`, and each value that differs is printed. To take the new value, edit the row. A value you blank is filled again.
- **A rerun finds a row again by DOI, arXiv ID or source ID**, or by title where no identifier that both carry differs. A repair that leaves the row none of those gets the work a second ID on the next run. So does another version of a work that has identifiers of its own and only the title in common.
- **Only a DOI, arXiv ID or source ID marks two rows as one, never a title.** `doxo dedupe` still takes the **Records** of one long title together as one **Work**, whatever else differs, unless identifiers find them earlier rows of their own.
- `merged_into` on a row says that a **Work** is the same as the one under the ID it names, followed through any chain of `merged_into`, in every **Search**. The stages that make the mark point it at an earlier row (see below); the code only follows the mark, so one set by hand may point either way. Both rows and both IDs stay, and the stages take them as one **Work**: a PDF may match the title and authors of either and is filed under the first ID, and where their screens differ `doxo add` takes `inc` over `unres` over `exc`. The bibliography keys the **Work** by its first ID, whichever row speaks, and its fields come from the row that does; a new library item takes that ID as its `lit-id`, and `doxo check` expects that key. Delete the field and the next run that sees the same evidence sets it again. `doxo check` fails while the later row is included and the first is not, so settle the two rows' `status` by hand. It also fails when two included rows of one **Search** share a DOI, an arXiv ID (an arXiv DOI counts as one) or a source ID and neither carries `merged_into`: the line names both IDs and the key. A shared title alone does not fail it there.
- `distinct_from` on a row of an `included.jsonl` is a list of IDs, set by hand, that says this **Work** is not the same as each of those, in any **Search**. `doxo check` fails when two included works share a title, unless either row of the pair names the other in `distinct_from`; three works that share a title need all three pairs marked, and the failure names each pair left unmarked. It does not touch the DOI, arXiv ID and source ID rule above: a shared key still means one work. It also fails when `distinct_from` is not a list of strings, or names an ID that no **Search** has a record for, and a malformed field marks no pair.
- **One work does not get two IDs inside one Search.** When `doxo dedupe`, `doxo snowball` or `doxo expand` creates a row, it looks in the Search's other files (`works.jsonl`, `snowball-*.jsonl`, `hand.jsonl`, `expand.jsonl`) for a row that shares a DOI, arXiv ID or source ID with it, and sets `merged_into` on the new row to that row's ID, printing `<new> is the same work as <first>`. An arXiv DOI counts as its arXiv ID. Where several rows match, the earlier file wins (in the order `works.jsonl`, `snowball-*.jsonl`, `hand.jsonl`, `expand.jsonl`), then the lower number. That order settles which ID a row keeps, not what the **Work** says. Which row speaks is `doxo work_ids`'s, as two answers to two questions: for a **Work**, the row of its First ID, else the earliest of its rows; for one ID, the last row of it in the stage reading above. So `doxo add` takes a work's fields from the last of the four files that holds that ID, and a snowball round resolves a seed by its work's row of the latest round ahead of the one it is writing. Once a **Work** is on a **Shortlist**, `doxo add` never changes the row it wrote there, so a repair typed into `hand.jsonl` afterwards reaches neither the library nor `doxo expand`, which lets the **Search**'s own `included.jsonl` row overwrite the works rows of the same ID and asks Semantic Scholar to match a seed with that row's title. Nothing prints when they differ. So repair a shortlisted **Work** in `included.jsonl`: in the file that speaks for it, as the rule for several **Searches** below says, for the library, and in this **Search**'s own for its `doxo expand` request. A title is never used. A new row that has a DOI and no arXiv ID, or the reverse, and finds no match, is looked up in Semantic Scholar (`semantic_scholar_api_key` is sent where it is set) for the key it lacks, when another file holds a row with a key of that kind; the keys Semantic Scholar gives are matched too, and are not written onto the row, so only `merged_into` is ever added. Each answer is appended to `<search>/lookups.jsonl` as it comes, one line `{"asked": "doi:<DOI>" or "arxiv:<ID>", "found": [the keys Semantic Scholar gave] or null}`, and a key found there is never asked again, so a rerun that makes its rows anew sends no request and leaves the file as it was. `null` says Semantic Scholar does not hold the work; it never expires on its own, and `--retry-not-held`, which `doxo dedupe`, `doxo snowball` and `doxo expand` take, asks again for those keys only, when a run has a new row to look up, and adds a line where the answer changed. A row that exists is never looked up, with or without the flag, so the flag matters for rows a run makes anew. Commit the file with the **Search**'s data, and never edit it by hand except to delete a line you want asked again. A rerun finds the rows it made by their keys and looks nothing up, and a row that exists never gets `merged_into` from this rule: `merged_into` you set by hand is kept, and a pair that predates the rule is marked by hand.
- **`lookups.jsonl` is stage output that only grows.** `doxo dedupe`, `doxo snowball` and `doxo expand` append to it and never rewrite or sort it. Deleting it makes the next run ask Semantic Scholar again.
- **`doxo access` looks up only the rows in `included.jsonl` with no route or `none found`**, so a route you set by hand survives. `doxo add` looks up only the rows it appends.
- **`doxo add` reads every screen on each run and never changes a row.** To drop a **Work**, set its row's `status` to `exc` by hand and record `exc` in a screen. Recording `exc` alone leaves the row as it is, and deleting the row alone brings it back on the next run. Settling an `unres` row is the same: edit the row, not only the screen.
- **`doxo sync` leaves a library item untouched only where every Search holding that Work excludes it**, so that item's `lit-status` line keeps its old value, and it never adds a **Work** that every **Search** holding it excludes.
- **`doxo sync` keeps a hand-corrected field and says so** ([ADR 0005](docs/adr/0005-sync-keeps-what-a-person-corrected.md)). It records a digest of what it wrote in a `lit-wrote:` line of the item's Extra. A title, authors, date, DOI, URL, abstract, venue or item type follows the **Shortlist** row only while the library still holds what `doxo sync` wrote, or holds nothing. Any other value is yours: it stays, `--dry-run` and the run list it as `kept` or `would keep`, and the other fields still follow. An item made before this record existed has no baseline, so a different value there counts as yours. `doxo sync --overwrite` takes the row's value back for every kept field, so run it after reading the `--dry-run` list. `lit-id`, `lit-status` and `arXiv` lines always follow the row, and `--dry-run` lists every change. It uploads a PDF only into an attachment carrying its own note, `Uploaded by lit_altero.py`, never by filename. An upload stopped before that note existed is reported and left alone: delete the empty attachment by hand to have the PDF sent. Test `doxo sync` against a throwaway collection, pointed at by `collection`, and delete it afterwards. Delete its items before the collection, because deleting a collection leaves its items in the library, and deleting a parent item deletes its attachments. Leave the tags, which the real items share.
- **When a request still fails after retries**, some stages stop and some go on. `doxo dedupe`, `doxo snowball`, `doxo expand`, `doxo add`, `doxo access` and `doxo bibliography` stop and write nothing, and that includes the Semantic Scholar lookup of a new row's missing DOI or arXiv ID. The one exception is `<search>/lookups.jsonl`: each lookup answer is appended as it comes, so a stage stopped by a later lookup has kept the answers it already got and its rerun asks only the keys still unanswered. `doxo search` goes on and puts `failed:<status or error>` in the `http` column of `hits.tsv`, so the **Records** kept for that row are partial and that `source:query` needs a rerun. `doxo versions` tries each download once, with no retry, goes on, and records the **Work** as `failed` in `versions.tsv` unless it found a copy or the row already read `found` or `rejected`. Rerun it to settle those works. A download over 60 MB is never saved: the work is recorded as `toolarge` (unless a copy turns up elsewhere), and the run ends by listing each with its link and the size the server stated, to fetch by hand into `<search>/fulltext/inbox/` for `doxo inbox`.

## The Search definition

`<search dir>/search.toml` holds what is particular to one **Search**. Copy an earlier one when you start a **Search**.

| Key | What it is | Read by |
| --- | --- | --- |
| `[queries.<name>]` | One query family: `boolean`, `plain` and `arxiv` strings. `doxo expand` records the part of `<name>` before the first `_`, so give each family its own | `doxo search`, `doxo expand` (`plain`) |
| `from_year` | The seed search asks for nothing published earlier | `doxo search` |
| `[topic_rule]` | `topic`, `ai` and `role`: regular expressions, case ignored. A snowball candidate passes if its title and abstract match `topic`, and `ai` or `role` | `doxo snowball` |
| `semantic_scholar_seeds` | IDs of seed **Works** that OpenAlex lacks, or `[]` | `doxo expand` |
| `tag` | Tag on each library item of a **Work** this **Search** has and does not exclude. Items of a **Work** no other **Search** has are tagged only when created, so a later change does not retag them | `doxo sync` |
| `log` | Path of the search log, named at the head of the bibliography with those of the other **Searches**. Keep it beside the **Search** folders: the head's paths to each `included.jsonl` are built from the log's folder | `doxo bibliography` |
| `[agreement]` | How the second screener's sample was drawn. Add it once there is one | `doxo agreement` |

A **Search** is any folder in the `searches` folder whose name starts with `search-`. Anything else there is not a **Search**, and no command takes a path.

## Starting a new Search

1. Make a `search-<date>` folder in the `searches` folder and copy an earlier `search.toml` into it. Set `tag`, `log`, `from_year`, the queries and `[topic_rule]`, set `semantic_scholar_seeds = []`, and delete `[agreement]`.
2. Run `doxo search` and `doxo dedupe`, then screen by hand into `screening_decisions.txt`.
3. Write the included IDs to `seeds-1.txt` and run `doxo snowball`. Put any seed it prints as unresolved in OpenAlex into `semantic_scholar_seeds`.
4. Run `doxo add` **before** `doxo expand`: `doxo expand` reads `included.jsonl`, which only `doxo add` creates.
5. Run `doxo expand`, screen, and run `doxo add` again.
6. Go on from `doxo access`, then `doxo versions` and `doxo inbox` for the PDFs you download by hand. Finish with `doxo bibliography`, `doxo sync --dry-run`, `doxo sync`, and `doxo check`.

## Several Searches in one Review

The **Searches** of a **Review** are the `search-*` folders that sit side by side in the `searches` folder, and they share one set of **Work** IDs ([ADR 0002](docs/adr/0002-one-id-space-across-searches.md)). So a folder of that name beside them is taken for a **Search**: put a scratch copy elsewhere, and copy all the **Search** folders into it. A scratch copy of one folder alone numbers **Works** as if the others did not exist.

- `doxo dedupe`, `doxo snowball` and `doxo expand` give a **Work** another **Search** holds, in any of its files, the ID and the stored values it has there, and put the row into this **Search**'s file for screening. A new **Work** takes the next number no **Search** has used. The other **Searches**' files are only read.
- A title alone finds another **Search**'s **Work** only where it is long, or short with the same year and no DOI or arXiv ID on either side (short is 25 characters or fewer, counted on the title's words, lower case, joined by single spaces, so punctuation and accents do not count), and only where no family name or, with no authors to compare, no year within one tells the two apart. A **Work** this misses gets a second ID: set `merged_into` on its row.
- A title screen or a seed list names such a **Work** by its whole ID, such as `E-0042`, which a bare number does not.
- `hand.jsonl` is numbered by hand. Give a **Work** another **Search** holds that ID, and a new one an `H-####` that no **Search**'s files use.
- Each **Search** has its own screens and its own `included.jsonl`. `doxo bibliography` and `doxo sync` read them all: a **Work** is included if any **Search** includes it, and its row comes from the earliest **Search** that does. The row of the highest status speaks for the **Work**, the earliest **Search**'s among equals, and a repair made in another **Search**'s row is not exported. So make a repair in the file that speaks. `doxo bibliography` and `doxo sync` print one line for each **Work** whose rows differ in title, authors, year, DOI or venue (spacing, the spelling of a DOI and a year written as text do not count; a field set on one row and empty on another does), naming the files, the fields and the file that speaks. They change nothing else, and print nothing with one **Search**. To drop a **Work**, set `exc` in every **Shortlist** that has it. `doxo add` says when its screens and another **Search**'s **Shortlist** disagree on excluding a **Work**.
- An access route that any **Search** records counts for the **Work** in every one, so `doxo add` and `doxo access` copy it instead of looking one up, and `doxo versions` and `doxo sync` judge by it. No stage writes to another **Search**'s files.
- A PDF in one **Search**'s `fulltext/` serves them all.
- `doxo bibliography` and `doxo sync` stop, writing nothing, if one ID names two different **Works**, and `doxo check` reports it. `doxo access` and `doxo add` stop too rather than take such a **Work**'s access route.

## Shared modules

The stages share the modules in `src/doxo/`. `src/doxo/review.py` finds and reads `doxo.toml`, and `src/doxo/search_name.py` owns the rule that a **Search** is named, not pathed, and which folders of a **Review**'s `searches` folder are its **Searches**. `src/doxo/work_identity.py` owns how titles, DOIs and arXiv IDs are normalised, and published or preprint, so compare through it. `src/doxo/kept_rows.py` owns what a rerun of `doxo dedupe`, `doxo snowball` or `doxo expand` does with the rows already there, and who gets which ID. `src/doxo/search_files.py` owns the files a **Search** holds its works in and the order to read them in, so `doxo add` reads the four of them and `doxo snowball` and `doxo expand` read the earlier stages' ahead of the file each is about to write, all through that one reader, and which folders are the **Searches** of a **Review**, a rule it asks of `doxo search_name`. The **Records** are `doxo dedupe`'s: no module but `src/doxo/dedupe.py` names `records*.jsonl` in a glob pattern, which is the claim a test walks the package for. `src/doxo/search_files.py`'s `rows_with_ids` and `src/doxo/check.py` glob every `*.jsonl` a **Search** holds, so they match a Records file, and take no row from it: each reads only rows carrying an ID, which `doxo search` never writes into a **Record**. A stage that asks what a **Search** has already seen asks `src/doxo/dedupe.py` for the DOIs, arXiv IDs and titles those records hold, never for their rows, since a stage reads an ID as the **Work** it names, and a **Record** numbered by hand would speak for a **Work** it is not. `src/doxo/work_ids.py` owns which IDs name one **Work**, which of its rows speaks for it, and which row speaks for a single ID, so a stage asks rather than folding the rows it read into a dict of its own, which is where that last rule lived and what a test walks the package for (bautheac/doxo#141). `src/doxo/source_fetch.py` makes requests, owns retry and throttle, and tells "not found" from "failed", and `src/doxo/credentials.py` stops a stage missing a key before it asks. Every stage that asks a source uses those two; `doxo sync` talks to the library with requests of its own, made in `src/doxo/library.py`. `src/doxo/shortlist.py` owns `included.jsonl`, including which **Works** need a copy, which an excluded **Work** never does. `src/doxo/pdf_identity.py` is what decides whether a PDF is filed by `doxo versions` and `doxo inbox`. `src/doxo/check.py` parses the bibliography with its own code on purpose ([ADR 0001](docs/adr/0001-checker-reads-the-bibliography-itself.md)). `src/doxo/safe_write.py` replaces a file whole, so an interrupted write leaves the old one. `src/doxo/search_definition.py` reads `search.toml`.

## Checks

`bash scripts/check.sh` runs every offline check: the lockfile against `pyproject.toml`, the tests, a mutation check (`scripts/mutation_check.py`: remove one branch of sync's `change()`, `upload_for()` or `plan()` at a time, and the test that names it must fail; a stopgap until shem's `mutator` gate is installed here, so do not extend it), the lint, and shellcheck over the repository scripts. CI runs it on each pull request.

`bash scripts/release-check.sh [tag]` stays out of that file because it asks GitHub, which every offline run should not have to survive. It checks the promise a pin rests on: the tag a research project names is readable from a machine holding no credentials for this repository, and it resolves to a commit `main` contains. CI runs it on each `v*` tag push; run it by hand before pushing a tag.

Enable the hooks once per clone with `git config core.hooksPath .githooks`. The pre-commit hook scans staged content for credential values, then runs the checks on the staged tree, with every `GIT_*` variable removed so no test can reach the repository being committed to. The scan reads the credential names from the file `DOXO_SECRETS_FILE` names, and has no default path. With the variable unset, the hook fails and names both fixes: set `DOXO_SECRETS_FILE` to an encrypted file of credential names and values, or set `DOXO_SKIP_SECRET_SCAN=1` to skip the scan on purpose, which prints `secret scan SKIPPED on purpose` and carries on with the checks, so a skipped scan never reads as a clean one. With it set to something that is not a file, the hook fails too. The reasoning is in [ADR 0004](docs/adr/0004-the-secret-scan-names-no-store-of-its-own.md). The scan is this repository's own tooling, not something doxo reads. The commit-msg hook rejects a `Co-authored-by` trailer: commits here name no co-author, human or agent.

The files under `scripts/` are that tooling. No stage lives there: every stage is a `doxo` subcommand.
