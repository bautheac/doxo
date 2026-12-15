# doxo

A repeatable, auditable literature search for one research question: what was found, what was judged, and what is in the included set.

## Language

**Review**:
One literature review: its **Searches**, their shared **Work** IDs, one bibliography and one library collection.
_Avoid_: project

**Search**:
One dated run of the search protocol. All **Searches** in a **Review** share one set of **Work** IDs.
_Avoid_: run, round (a round is one snowball pass inside a **Search**)

**Source**:
An outside service doxo searches or asks about papers, such as OpenAlex or arXiv. A **Review** can turn sources off. Google Scholar, through SerpAPI, is a source only where a **Review** turns it on, because it is paid.
_Avoid_: database, provider, API

**Record**:
One **Source**'s description of a paper. Several records can describe the same **Work**.
_Avoid_: hit, result

**Export file**:
The file a database writes when you export the results of a search you ran by hand, such as RIS from Scopus or plain text from Web of Science. `doxo import` reads one and keeps its entries as **Records** of the **Source** you name.
_Avoid_: dump, download

**Import**:
Bringing an **Export file** into a **Search** with `doxo import`, which logs the query as you ran it and the file's hash in `hits.tsv`. Importing a file again changes nothing.
_Avoid_: upload, load

**Work**:
One paper, with a permanent ID, however it was found.
_Avoid_: paper entry, item

**First ID**:
The ID the other IDs of one **Work** are marked `merged_into`, through any chain, or that **Work**'s only ID when nothing marks it: in practice the lowest-numbered, but the mark decides. Bibliography keys, PDF names and library items use it.
_Avoid_: canonical ID, main ID

**Screener**:
A person or an AI agent who judges whether a **Work** is eligible. A person's judgment overrides an agent's.
_Avoid_: reviewer, rater

**Shortlist**:
The **Works** with a recorded eligibility result: included, excluded or unresolved.
_Avoid_: included set (for the whole shortlist)

**Included work**:
A **Work** on the **Shortlist** that was judged eligible. Together they are the included set.
