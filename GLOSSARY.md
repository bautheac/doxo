# doxo

A repeatable, auditable literature search for one research question: what was found, what was judged, and what is in the included set.

## Language

**Review**:
One literature review: its **Searches**, their shared **Work** IDs, one bibliography and one library collection.
_Avoid_: project

**Search**:
One dated run of the search protocol. All **Searches** in a **Review** share one set of **Work** IDs.
_Avoid_: run, round (a round is one snowball pass inside a **Search**)

**Record**:
One source's description of a paper. Several records can describe the same **Work**.
_Avoid_: hit, result

**Work**:
One paper, with a permanent ID, however it was found.
_Avoid_: paper entry, item

**First ID**:
The ID the other IDs of one **Work** are marked `merged_into`, through any chain, or that **Work**'s only ID when nothing marks it: in practice the lowest-numbered, but the mark decides. Bibliography keys, PDF names and library items use it.
_Avoid_: canonical ID, main ID

**Shortlist**:
The **Works** with a recorded eligibility result: included, excluded or unresolved.
_Avoid_: included set (for the whole shortlist)

**Included work**:
A **Work** on the **Shortlist** that was judged eligible. Together they are the included set.
