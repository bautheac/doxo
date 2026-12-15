# Literature search protocol

10 December 2026

This protocol defines a repeatable, auditable search of the academic literature for one research question. It extends the method in the first manual literature search, which used public web search and no credentials. Each stage has fixed inputs, outputs, and an exit condition. All decisions go in a search log so a reviewer can rerun or audit the search.

Every research project keeps its own search log, beside its own **Search** folders, in the repository that holds its **Review**. This repository holds the tool and the method, and no project's data or log. doxo runs the stages that can be automated: the [README](../README.md) lists its subcommands in order, and each stage below names the subcommands that carry it out.

## Bulk reading

When an agent runs this protocol, screening (Stages 3 and 4) goes to subagents in batches, and full-text reading (Stages 5 and 6) to one subagent per paper. Running the protocol is the request to start them.

Give each subagent the Stage 0 criteria and its records. A screener writes one decision line per record to its own file in a scratch directory, and returns the counts and the uncertain cases. A reader returns the Stage 6 fields. The main agent joins the files into the screening table.

## Stage 0. Define the protocol

**Input:** the research question.

1. State the question in one sentence and split it into concepts. For example: *actor* (LLM, analyst), *task* (discovery, interpretation), *material* (earnings calls, filings), *outcome* (insight quality, report alignment).
2. For each concept, list synonyms and controlled-vocabulary terms. Use OpenAlex topics, JEL codes for economics and finance, and arXiv categories (`q-fin.*`, `cs.CL`).
3. Write the inclusion and exclusion criteria: publication window, document types (journal, conference, working paper, preprint), languages, and the outcomes that count as relevant.
4. Name 3 to 5 **benchmark papers** that any adequate search must retrieve. Recall in Stage 1 is checked against them.

**Output:** `protocol` section of the search log: question, concept table, criteria, benchmark papers.
**Exit:** criteria are specific enough that two screeners would usually agree.

## Stage 1. Seed search (`doxo search`)

**Input:** the concept table.

Run the Boolean query (concepts joined with AND, synonyms with OR), adapted to each source:

| Source | Coverage | Access |
| --- | --- | --- |
| OpenAlex | All disciplines, 250M+ works, citation graph | API (key) |
| Semantic Scholar | All disciplines, relevance ranking, TLDRs | API (key recommended) |
| alphaXiv | arXiv: CS, stats, q-fin, econ | MCP (connected) |
| arXiv | Preprints, newest submissions | API (no key) |
| SSRN | Finance and economics working papers | Web (fetch or browser) |
| NBER, IDEAS/RePEc | Economics working papers | Web |
| ACL Anthology | NLP conference papers | Web |
| Lacuna Research | ML/AI papers and research directions | MCP (connected) |
| Web search (`extended`) | Grey literature, very recent work | Built in |

Record for each source: date, exact query string, filters, and number of hits.

**Output:** raw candidate set, with every record tagged by its source.
**Exit:** every benchmark paper is retrieved. If one is missing, find out which term or source missed it, revise the query, and rerun the stage.

## Stage 2. Deduplicate and normalise (`doxo dedupe`)

1. Resolve every record to a DOI through Crossref, or to an arXiv ID or OpenAlex ID when it has no DOI.
2. Merge duplicates. A preprint and its published version form one work with two linked records. Cite the published version.
3. Flag records marked retracted or withdrawn by OpenAlex, Crossref (Retraction Watch data), or arXiv.

**Output:** deduplicated set with stable identifiers.

## Stage 3. Screen titles and abstracts (`doxo add`, `doxo agreement`)

Apply the Stage 0 criteria. Give each record one decision: *include*, *exclude* (with one coded reason), or *uncertain*. Records marked uncertain go to Stage 5.

**Output:** screening table: identifier, decision, reason code.

## Stage 4. Snowball through citations (`doxo snowball`, `doxo expand`)

**Input:** included records.

1. **Backward:** collect the reference lists from OpenAlex `referenced_works`, Semantic Scholar `/references`, or OpenCitations.
2. **Forward:** collect citing works from OpenAlex `cited_by`, Semantic Scholar `/citations`, or OpenCitations.
3. **Similar:** take Semantic Scholar recommendations and the papers in the matching Lacuna research direction.
4. Deduplicate against the existing set. Screen the new records under Stage 3 rules.
5. Repeat with the newly included records.

**Exit (saturation):** stop when a round includes no new records, or when fewer than 5% of a round's new records are included. Record the number of rounds.

## Stage 5. Retrieve full text and assess eligibility (`doxo access`, `doxo versions`, `doxo inbox`)

1. Look for a legal open-access copy, in this order: Unpaywall, CORE, arXiv, the authors' pages.
2. If none exists, use institutional access through Claude in Chrome.
3. Read the full text through alphaXiv (`get_paper_content`, `answer_pdf_queries`) or the `pdf` skill. A script that reads a downloaded PDF runs as `python3 -I`. Make the final include or exclude decision.
4. Record what remained inaccessible. It goes in the limitations.

**Output:** final included set, with full-text location and access route for each record.

## Stage 6. Extract data

For each included study, record: design, data, sample, model or method, outcome measure, main finding, and relevance to the project. Use the table format in the research repository's literature search notes.

## Stage 7. Report (`doxo bibliography`, `doxo sync`, `doxo check`)

1. Summarise the flow PRISMA-style: records identified per source, after deduplication, screened, full texts assessed, included, and excluded with reasons.
2. State the gap in its narrowest form that the included set supports.
3. List the limitations: sources not searched, full texts not obtained, the search cut-off date, and the language restriction.
4. Export the included set as BibTeX with `doxo bibliography`, which writes the file `doxo.toml` names as `bibliography`, then sync the library collection `doxo.toml` names as `collection` with `doxo sync`. Run `doxo check` before committing either.

## Search log

Keep one log per **Search** in the research project that holds the **Review**, beside its **Search** folders, named `search-log-<YYYY-MM-DD>.md`, and put that path in the `log` field of the **Search**'s own `search.toml`, so the head of the bibliography names it. The sections: protocol, queries (source, date, string, hits), deduplication counts, screening table, snowball rounds, full-text access, PRISMA counts, and the doxo version, as `doxo --version` prints it.

## Credentials

doxo reads each credential first from an environment variable, under the name the last column below gives, and then -- for a name the environment does not hold -- from `credentials.toml` in a `doxo` folder under `$XDG_CONFIG_HOME`, or `~/.config` when that is unset ([ADR 0007](adr/0007-credentials-can-come-from-a-per-user-file.md)). Never a field of `doxo.toml`, which is committed with the search, and never a word on a stage's command line. Set the variables in whatever way your machine uses, and a run inherits them. Never copy a key into a repository, and never paste one into a chat with an AI assistant.

A stage missing a variable it needs stops before it opens a data file or asks a source anything, and its one line names every variable that is missing, without a value. doxo never prints a key, so its output is safe to keep in a search log. The [README](../README.md) keeps the same list as one table of every **Source**, with the stages that use each one.

| Service | What is needed | Required? | Where to get it | Environment variable |
| --- | --- | --- | --- | --- |
| OpenAlex | API key | **Yes** for `snowball` and `versions`; `doxo search` skips OpenAlex without it. Required by the service since 13 February 2026. Free key: $1/day of usage, 30 requests/s. Without a key: $0.10/day. | openalex.org/settings/api | `openalex_api_key` |
| Semantic Scholar | API key | Recommended. Anonymous calls share one rate-limited pool and often return HTTP 429. | Request form at semanticscholar.org/product/api. The key arrives by email after review. | `semantic_scholar_api_key` |
| CORE | API key | **Yes** for `add` and `access`; `doxo search` skips CORE without it. Requests without a key return HTTP 401. | Register with an email at core.ac.uk/services/api | `core_api_key` |
| Unpaywall | Email address | **Yes.** Every request takes an `email=` parameter. | No signup | `unpaywall_email` |
| Crossref | Email address | **Yes.** `doxo expand` and `doxo bibliography` stop without it. It goes on every request as the `mailto` parameter, which uses the "polite pool", with higher limits. The paid Plus tier is not needed. | No signup | `crossref_mailto` |
| arXiv | Nothing | No | No signup | — |
| alphaXiv, Lacuna, Ragademic | Account | Already connected as MCPs | — | — |
| Institutional library | University or library login | For paywalled full text | Your institution | — (browser session) |
| Zotero (or Altero, self-hosted) | API key and user ID | **Yes** for `doxo sync`. The address is optional: unset, doxo asks Zotero's own server, `https://api.zotero.org`. | [zotero.org/settings/keys](https://www.zotero.org/settings/keys) for a zotero.org library; your own Altero instance, or any other server that speaks the Zotero Web API, by setting `zotero_api_url` | `zotero_api_url`, `zotero_api_key`, `zotero_user_id` |
| SerpAPI (optional) | Paid API key, one credit per page | Only for Google Scholar: `doxo versions` stops without it, and `doxo search` and `doxo snowball` ask Scholar only where the Review's `doxo.toml` turns it on | serpapi.com | `serpapi_key` |

Use one dedicated email address for Unpaywall, Crossref, and CORE. Services log it with each request.
