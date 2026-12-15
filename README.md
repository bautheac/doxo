# doxo

doxo runs a literature search you can repeat and audit. You give it one research question, as queries. It searches OpenAlex, Semantic Scholar, CORE and arXiv, and Google Scholar if you turn it on, merges duplicates, follows citations, finds open-access copies, and writes a BibTeX bibliography. Every step writes plain files that you commit with your project. A reviewer can then see what was found, what you judged, and why each paper is in the final set.

You do the judging. doxo does the searching, matching, fetching and bookkeeping around your screening decisions.

## How a search runs

1. **Search.** doxo sends your queries to every source and merges the results, so each paper gets one row and a permanent ID such as `W0042`.
2. **Screen.** You read titles and abstracts, and mark each paper `inc` (include), `exc` (exclude) or `unres` (unresolved) in a text file, with a reason code from your own criteria; an agent may draft the lines, but only you accept them into that file.
3. **Snowball.** The papers you included become seeds. doxo follows their citations, both the papers they cite and the papers that cite them, and you screen what it finds.
4. **Shortlist.** doxo collects every paper you marked `inc` or `unres` into the shortlist.
5. **Full text.** doxo finds an open-access copy of each shortlisted paper. You download the rest yourself.
6. **Report.** doxo writes the bibliography, checks the data, and can copy the shortlist into a reference library.

[GLOSSARY.md](https://github.com/bautheac/doxo/blob/main/GLOSSARY.md) defines the terms, such as **Review**, **Search**, **Work** and **Shortlist**.

## What you need

- Python 3.11 or later. CI runs doxo's whole gate on each of 3.11, 3.12, 3.13 and 3.14, so the range named here is the range tested. [uv](https://docs.astral.sh/uv/) is the easiest way to install and pin doxo.
- A key or an email address for the **Sources** you use. [The Sources table](https://github.com/bautheac/doxo/blob/main/README.md#the-sources-table) below is the whole list: one row per service, with the variable doxo reads it under, whether a stage stops without it or only sends it when it is set, where to get it, and which stages ask it. Each line of [The stages](https://github.com/bautheac/doxo/blob/main/README.md#the-stages) names the variables for one stage alone, so a sign-up can wait for the stage that wants it.
- Nothing else before the first run: `doxo search` runs without `openalex_api_key` or `core_api_key` by skipping the **Source** whose key is missing and asking the rest, and sends `semantic_scholar_api_key` only where it is set. The seed search asks Semantic Scholar without it, too. A stage that cannot do its job without a variable stops and names it, as the table below says.

## The Sources table

doxo contacts eight services. All but arXiv want a credential, listed below by the variable doxo reads it under, which it never prints. A stage that needs one stops before it reads a data file or asks anything, and names every variable it is missing. A stage that only uses one asks that service anyway and sends the key where it is set. One stage gives up a single service rather than stopping: `doxo search` skips a **Source** whose key is missing, prints one line naming the variable, and records the skip in that **Search**'s `hits.tsv`, so the services that need no key still answer. [docs/protocol.md](https://github.com/bautheac/doxo/blob/main/docs/protocol.md#credentials) holds what each service asks for and its rate limits.

| Source | Credential | Required? | Where to get it | Stages that use it |
| --- | --- | --- | --- | --- |
| OpenAlex | `openalex_api_key` | **Yes** for `snowball` and `versions`; optional for `search` | [openalex.org/settings/api](https://openalex.org/settings/api) | `search`, `snowball`, `versions` |
| Semantic Scholar | `semantic_scholar_api_key` | **Yes** for `expand` and `versions`; optional for `search`, `dedupe` and `snowball` | [semanticscholar.org/product/api](https://www.semanticscholar.org/product/api) | `search`, `dedupe`, `snowball`, `expand`, `versions` |
| CORE | `core_api_key` | **Yes** for `add` and `access`; optional for `search` | [core.ac.uk/services/api](https://core.ac.uk/services/api) | `search`, `add`, `access` |
| arXiv | none | No | No signup | `search`, `dedupe` |
| Crossref | `crossref_mailto` | **Yes** | No signup: any email you control, sent as the `mailto` parameter | `expand`, `bibliography` |
| Unpaywall | `unpaywall_email` | **Yes** | No signup: [unpaywall.org/products/api](https://unpaywall.org/products/api) | `add`, `access` |
| SerpAPI (Google Scholar) | `serpapi_key` | **Yes** for `versions`; optional for `search` and `snowball` | [serpapi.com](https://serpapi.com) — paid, one credit per page asked. Without it, skip `doxo versions` and download the PDFs yourself. `doxo search` and `doxo snowball` ask Google Scholar only where the **Review**'s `doxo.toml` turns it on: see [Google Scholar](https://github.com/bautheac/doxo/blob/main/docs/reference.md#google-scholar). | `search`, `snowball`, `versions` |
| Reference library (Zotero) | `zotero_api_url` (optional), `zotero_api_key`, `zotero_user_id` | **Yes** | [zotero.org/settings/keys](https://www.zotero.org/settings/keys) — the key and the library ID from your Zotero settings. Altero, or any other Zotero-compatible server, is reached by setting `zotero_api_url`: [docs/protocol.md](https://github.com/bautheac/doxo/blob/main/docs/protocol.md#credentials) | `sync` |

## Install

doxo is on PyPI. Install the command with [uv](https://docs.astral.sh/uv/), then run it in the folder that holds your research:

```
uv tool install doxo
doxo init
```

`doxo init` writes `doxo.toml` with the defaults `doxo guide` shows, naming the library collection after the folder, and creates the `research` folder that holds your **Searches**, so nothing has to be configured by hand. It adds one line to `AGENTS.md` and to `CLAUDE.md` telling an agent to run `doxo guide` before it runs a stage, creating either file if it is missing and never adding the line twice. Where `doxo.toml` already exists it leaves that file alone and says so, and points the agent files at the guide all the same: you or your agent can run it without checking first.

`pipx install doxo` or `pip install doxo` work too.

In a research project, pin an exact version in `pyproject.toml`, then run `uv sync` and use `uv run doxo ...`:

```
[project]
dependencies = ["doxo==0.5.0"]
```

Pin an exact version, and commit `uv.lock` with your data. The version records which doxo produced your data, so the search stays reproducible. Each version is also a git tag, so `doxo @ git+https://github.com/bautheac/doxo.git@v0.5.0` pins the same code.

## Quick start

The whole short path, run in the folder your research lives in:

```
uv tool install doxo
doxo init
doxo keys set openalex_api_key
doxo new-search 'large language model "analyst report" AND moon'
doxo status
```

**1. Create the Review.** `doxo init` writes `doxo.toml` with the defaults `doxo guide` shows, names the library collection after the folder, and makes the `research` folder that holds your **Searches**. It adds one line to `AGENTS.md` and to `CLAUDE.md` sending an agent to `doxo guide` before it runs a stage. Running it again leaves a `doxo.toml` that already exists as it is, so a researcher and an agent can both run it without checking first.

**2. Set your keys.** This one step belongs to a person: a key that reaches a command line lands in a shell history and in whatever read that run, so doxo reads it from standard input instead. One command per key, and the value on the line after it -- at a terminal with no prompt and no echo, from a pipe whatever the pipe holds:

```
doxo keys set openalex_api_key
doxo keys set core_api_key
doxo keys set unpaywall_email
```

The run prints the name back rather than the value, replaces whatever that name already held, and keeps every other name in the file. `doxo keys` lists which credentials are set and where each is read from; `doxo keys --check` is that answer for a setup script. An environment variable of the same name still wins, which is how a CI job supplies its own. Later stages want more variables: each line of [The stages](https://github.com/bautheac/doxo/blob/main/README.md#the-stages) says which, and [The Sources table](https://github.com/bautheac/doxo/blob/main/README.md#the-sources-table) where to get them.

**3. Make a Search.** One argument is one query family, written the way you would type it into a search box:

```
doxo new-search 'large language model "analyst report" AND moon' 'tide OR "tidal power"'
```

The command makes the `search-<date>` folder and writes its `search.toml` -- the `tag` and the search-log path come from that date -- and copies `from_year`, the seeds, any `[topic_rule]` and any `[agreement]` from the **Review**'s latest **Search**. doxo translates each query per **Source**: OpenAlex and CORE are asked it as written, Semantic Scholar and Crossref get its words and phrases, arXiv each term as `all:<term>`. Google Scholar, where your `doxo.toml` turns it on, is asked a `scholar = '...'` string you write in a query block, never a translation. Write the file by hand only to change what is copied; [The Search definition](https://github.com/bautheac/doxo/blob/main/docs/reference.md#the-search-definition) explains every key.

**4. Run the stages**, and let doxo say which one is next:

```
doxo status
doxo search search-2026-12-14
doxo dedupe search-2026-12-14
# screen by hand: one line per paper in research/search-2026-12-14/screening_decisions.txt --
#   ID, decision, reason code, such as "W0042 inc I1" (the codes are yours; doxo add stops on an
#   inc line without one)
# or an agent can draft the lines into research/search-2026-12-14/screening-agent.txt, never the
#   file above. You read the draft and run doxo screen --accept search-2026-12-14: it appends
#   only the works no screen has decided yet, so your call wins. An agent never accepts its own
#   draft. Then doxo agreement --agent search-2026-12-14 reports how far it agreed with you.
# seeds: the IDs you included, one per line, in research/search-2026-12-14/seeds-1.txt
doxo snowball search-2026-12-14 1 research/search-2026-12-14/seeds-1.txt
# screen the snowball results the same way
doxo add search-2026-12-14
doxo expand search-2026-12-14
...
doxo check
```

`doxo status` reports, for each **Search**, which stages have written their output, how many **Works** still await your decision, how many agent lines still await acceptance, the one step to run next, and the credentials that step waits on. It asks no **Source** and writes no file, so run it whenever you lose your place. An agent reads `doxo status --json` instead: one document, a format version first, with each next step given as the list of words to run it with. `doxo guide` prints the whole workflow of the version you installed, and marks the steps that are a person's.

[Starting a new Search](https://github.com/bautheac/doxo/blob/main/docs/reference.md#starting-a-new-search) walks through the whole sequence and names each file you write by hand.

## The stages

`doxo --help` lists the same stages, and `doxo <stage> --help` shows each stage's arguments and the files it writes. Each line ends with the environment variables that stage needs. Run `doxo guide` for the whole workflow in one read, from the setup commands that start a **Review** to the step where you do the screening.

1. **`doxo search <search> [source:query]`** searches all four sources with your queries, skipping OpenAlex when `openalex_api_key` is not set and CORE when `core_api_key` is not set, and uses `semantic_scholar_api_key` if it is set. A **Review** that names `scholar` in `sources` also asks Google Scholar, with `serpapi_key`, skipping it when that is not set.
2. **`doxo dedupe [--retry-not-held] <search>`** merges the results into one row per paper, each with a permanent ID. Uses `semantic_scholar_api_key` if it is set.
3. **`doxo snowball [--retry-not-held] <search> <round> <seed file>`** follows the citations of your seed papers. Needs `openalex_api_key`, and uses `semantic_scholar_api_key` if it is set. Where `doxo.toml` sets `scholar_cited_by = true` it also asks Google Scholar who cites each seed, and then needs `serpapi_key`.
4. **`doxo expand [--retry-not-held] <search>`** finds papers the earlier stages missed. Run `doxo add` once first, because this stage reads the shortlist. Needs `semantic_scholar_api_key` and `crossref_mailto`.
5. **`doxo add <search>`** adds the papers you screened in to the shortlist. Needs `unpaywall_email` and `core_api_key`.
6. **`doxo access <search>`** finds an open-access route for each shortlisted paper. Needs `unpaywall_email` and `core_api_key`.
7. **`doxo versions <search>`** downloads a free PDF of each paper that still lacks one. Needs `openalex_api_key`, `semantic_scholar_api_key` and `serpapi_key`.
8. **`doxo inbox <search>`** files the PDFs you downloaded yourself under their paper IDs. Needs nothing.
9. **`doxo bibliography`** writes one BibTeX file of every included paper. Needs `crossref_mailto`.
10. **`doxo sync [--overwrite] [--dry-run]`** copies the **Shortlist** into your Zotero library. Needs `zotero_api_key` and `zotero_user_id`; `zotero_api_url` only to reach Altero or another server that speaks the Zotero API.
11. **`doxo agreement [--agent] <search>`** reports how far a second screener agrees with the first, or with `--agent` how far your agent **Screener** agrees with you. Needs nothing.
12. **`doxo check`** checks that your committed data and bibliography agree, and prints a coverage line for each source a search skipped for want of its key. It exits 1 on a problem, so CI can run it. Needs nothing.

A database doxo cannot ask for you, such as Scopus or Web of Science through your library, joins a **Search** by hand: run the query there, export the results, and run `doxo import <search> <source-name> <file> --query "<the query as you typed it>"` before `doxo dedupe`. It reads RIS, a Scopus CSV or a Web of Science plain-text file, asks nothing, needs no key, and records the query and the file's hash in `hits.tsv`. Import a query's files one by one: importing a file again changes nothing.

## Keep your data safe

- Before a stage rewrites committed data, run it on a scratch copy and read the diff.
- Paper IDs never change and are never reused. Your screening files and PDF names depend on them.
- `doxo import` only adds to its own `records_<source-name>.jsonl`. `doxo search` overwrites its own output. `doxo dedupe`, `doxo snowball`, `doxo expand`, `doxo add` and `doxo access` keep the rows already there, with your hand repairs.
- Run `doxo sync --dry-run` before `doxo sync`. It lists every change and writes nothing.
- doxo never uses shadow libraries. Download a paywalled PDF yourself, through your own library login.

[Data traps](https://github.com/bautheac/doxo/blob/main/docs/reference.md#data-traps) covers each of these rules, and the rest, in full.

## Learn more

- [docs/protocol.md](https://github.com/bautheac/doxo/blob/main/docs/protocol.md): the search method, stage by stage, with the sources and the screening criteria.
- [docs/reference.md](https://github.com/bautheac/doxo/blob/main/docs/reference.md): every file, every field and every rerun rule.
- [GLOSSARY.md](https://github.com/bautheac/doxo/blob/main/GLOSSARY.md): the terms doxo uses, such as **Review**, **Search**, **Work** and **Shortlist**.
- [docs/development.md](https://github.com/bautheac/doxo/blob/main/docs/development.md): how the code is laid out and checked, for contributors.
- [docs/adr/](https://github.com/bautheac/doxo/tree/main/docs/adr/): the design decisions.

## License

MIT. See [LICENSE](https://github.com/bautheac/doxo/blob/main/LICENSE).
