"""Searches the first run left out: Crossref for SSRN and NBER, and Semantic Scholar.

`doxo expand <search>` writes `<search>/expand.jsonl`: a row for each work its sources name that none
of the Search's works files holds. A **Record** of the Search suppresses a new row too, by the DOI,
arXiv ID or title it carries, which is asked of `doxo dedupe` rather than read from the file: one work
row cannot hold every identifier of the records folded into it.

  SSRN and NBER: each query family's plain string against Crossref, restricted to
    the SSRN (10.2139) and NBER (10.3386) DOI prefixes, 50 hits each.
  Semantic Scholar recommendations: one call with every included work as a positive
    example, then the top 20 for each included work.
  Semantic Scholar references and citations of the seeds OpenAlex lacks.

The query strings and those seeds come from the Search's own search.toml. The included works come
from its included.jsonl, the **Shortlist**, which only `doxo add` creates: run that stage once
before this one, as README.md says.

Asks with the semantic_scholar_api_key and crossref_mailto variables, never prints a key, and stops
before any request when one of them is missing.
A rerun keeps every earlier row, its ID (E-####) and its stored values, as src/doxo/kept_rows.py
describes, and prints where the sources differ from them.
Any request that still fails after retries stops the run before anything is written.
"""
import argparse, os, re

from doxo import credentials, dedupe, other_key, search_definition, search_name, search_files, shortlist
from doxo.kept_rows import Kept, blank, sure_keys
from doxo.review import find
from doxo.source_fetch import fetch, require, stop_unwritten
from doxo.work_identity import norm_doi, title_key, unversioned
from doxo.work_ids import WorkIds, one_per_id

FIELDS = "title,abstract,year,authors,externalIds,venue"
ASKS_WITH = ("semantic_scholar_api_key", "crossref_mailto")


def from_s2(p):
    x = p.get("externalIds") or {}
    return dict(title=p.get("title"), year=p.get("year"), abstract=p.get("abstract") or "",
                authors=[a["name"] for a in p.get("authors") or []], venue=p.get("venue") or None,
                doi=norm_doi(x.get("DOI")), arxiv=x.get("ArXiv"), s2=p.get("paperId"))


def ident(w):
    if w.get("s2"):
        return w["s2"]
    if w.get("arxiv"):
        return f"ARXIV:{w['arxiv']}"
    if w.get("doi"):
        return f"DOI:{w['doi']}"
    return None


def any_title_key(w):
    t = title_key(w.get("title"))
    return [f"anytitle:{t}"] if t else []


def main(argv):
    """Look up the sources the earlier stages left out of the Search named, in the Review of the
    current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo expand",
        description="Look up the sources the earlier stages left out: each query family's plain string "
                    "against Crossref, restricted to the SSRN and NBER DOI prefixes; Semantic Scholar "
                    "recommendations from every included work; and the references and citations of the "
                    "seeds OpenAlex lacks. Reads the Search's own search.toml and its included.jsonl, "
                    "which only doxo add creates, and writes <search>/expand.jsonl (a row for each "
                    "work no other file of the Search names by DOI, arXiv ID or title). A rerun keeps "
                    "every earlier row, its E-#### ID and its stored "
                    "values, and prints where the sources differ from them. A request that still fails "
                    "after retries stops the run before expand.jsonl is written. Asks with the "
                    "semantic_scholar_api_key and crossref_mailto variables, never prints a key, and "
                    "stops before any request when one of them is missing. A new row is marked merged_into "
                    "the row of the Search's other files that shares a DOI, arXiv ID or source ID with "
                    "it, and one with a DOI and no arXiv ID, or the reverse, is looked up in Semantic "
                    "Scholar for the one it lacks. Each lookup answer is added to lookups.jsonl as it "
                    "comes, even if a later request then stops the run, and a key answered is not asked "
                    "again; a key Semantic Scholar did not hold is asked again only with --retry-not-held.",
    )
    search_name.add_argument(parser)
    other_key.add_argument(parser)
    args = parser.parse_args(argv)
    D = find().search(args.search)  # find() first: a bad format or name stops before any read
    credentials.stop_if_missing(*ASKS_WITH)
    S2 = {"x-api-key": os.environ["semantic_scholar_api_key"]}

    def get(url, request=require, **kw):
        """The JSON answer. request=fetch where Semantic Scholar may not know the
        paper: that gives None."""
        with stop_unwritten(f"{D}/expand.jsonl"):
            r = request(url, **kw)
            return r and r.json()

    DEFINITION = search_definition.read(D, "queries", "semantic_scholar_seeds")
    MISSING_SEEDS = DEFINITION["semantic_scholar_seeds"]
    # The plain string of each query family, under the family's name up to its first "_".
    QUERIES = [(qid.split("_")[0], q["plain"]) for qid, q in DEFINITION["queries"].items()]
    known = list(search_files.work_rows(D, before="expand"))  # the earlier stages' works, in stage order
    included = [w for w in shortlist.one_per_work(D) if shortlist.included(w)]
    work_ids = WorkIds.of(D)
    in_works = one_per_id(w for w in known if "id" in w)
    # The Shortlist row overwrites the works rows of the same ID: it is the row `doxo bibliography` and
    # `doxo sync` export, so a repair made after a work was shortlisted goes there (bautheac/doxo#143).
    by_id = {**in_works, **one_per_id(included)}
    found = []  # (record, route)

    for name, prefix in (("ssrn", "10.2139"), ("nber", "10.3386")):
        for q, text in QUERIES:
            j = get("https://api.crossref.org/works", params={
                "query.bibliographic": text, "filter": f"prefix:{prefix}", "rows": 50,
                "mailto": os.environ["crossref_mailto"]})
            for i in j["message"]["items"]:
                found.append((dict(
                    title=" ".join(i.get("title") or []), doi=norm_doi(i["DOI"]),
                    year=(i.get("issued", {}).get("date-parts") or [[None]])[0][0],
                    authors=[f"{a.get('given', '')} {a.get('family', '')}".strip() for a in i.get("author") or []],
                    abstract=re.sub(r"<[^>]+>", "", i.get("abstract") or ""), venue=name.upper(), arxiv=None), f"{name}:{q}"))

    # Resolve included works to Semantic Scholar paper IDs.
    ids = [(w["id"], ident(w)) for w in included if ident(w)]
    resolved = {}
    for k in range(0, len(ids), 400):
        batch = ids[k:k + 400]
        res = get("https://api.semanticscholar.org/graph/v1/paper/batch", headers=S2,
                  params={"fields": "paperId"}, body={"ids": [i for _, i in batch]})
        resolved.update({wid: p["paperId"] for (wid, _), p in zip(batch, res) if p})
    print(f"included {len(included)}, known to Semantic Scholar {len(resolved)}")

    j = get("https://api.semanticscholar.org/recommendations/v1/papers/", headers=S2,
            params={"fields": FIELDS, "limit": 500}, body={"positivePaperIds": list(resolved.values())[:100]})
    found += [(from_s2(p), "s2rec:all") for p in j["recommendedPapers"]]
    for wid, pid in resolved.items():
        j = get(f"https://api.semanticscholar.org/recommendations/v1/papers/forpaper/{pid}", fetch, headers=S2,
                params={"fields": FIELDS, "limit": 20, "from": "all-cs"})
        found += [(from_s2(p), f"s2rec:{wid}") for p in (j or {}).get("recommendedPapers", [])]

    for wid in MISSING_SEEDS:
        w = by_id.get(work_ids.first(wid)) or by_id[wid]
        pid = resolved.get(w["id"])
        if not pid:
            if w["title"] != in_works.get(w["id"], w)["title"]:
                print(f"{wid}: asked with the title included.jsonl holds, not the one the works files give it; "
                      "a repair goes in included.jsonl")
            j = get("https://api.semanticscholar.org/graph/v1/paper/search/match", fetch, headers=S2,
                    params={"query": w["title"], "fields": "paperId"})
            pid = j["data"][0]["paperId"] if j else None
        if not pid:
            print(f"{wid}: not in Semantic Scholar")
            continue
        for route, key in (("references", "citedPaper"), ("citations", "citingPaper")):
            offset, n = 0, 0
            while offset is not None:
                # Only a first page can mean "not found": a later one was promised by "next".
                j = get(f"https://api.semanticscholar.org/graph/v1/paper/{pid}/{route}",
                        require if offset else fetch, headers=S2,
                        params={"fields": FIELDS, "limit": 500, "offset": offset})
                for row in (j or {}).get("data") or []:
                    if row[key].get("title"):
                        found.append((from_s2(row[key]), f"{route}:{wid}"))
                        n += 1
                offset = (j or {}).get("next")
            print(f"{wid} {route}: {n}")

    # What is known comes from the works rows read above and from the Records, both read the same way, through
    # `dedupe.Seen.of`. The Records are asked of `doxo dedupe` rather than read from their file here, because
    # that stage folds a group of them into one work row, which cannot carry every identifier of the group, so
    # a DOI, an arXiv ID or a title can live in no works file (bautheac/doxo#138, the accessor of
    # bautheac/doxo#140).
    works_seen = dedupe.Seen.of(known)
    records_seen = dedupe.seen_in_records(D)
    known_doi = works_seen.doi | records_seen.doi
    known_ax = works_seen.arxiv | records_seen.arxiv
    known_t = works_seen.title | records_seen.title

    # Rows from earlier runs are all kept, with their IDs: screening decisions refer to them,
    # even when a source stops returning one or a later search finds the same work.
    rows = Kept(f"{D}/expand.jsonl", "E-{:04d}", lambda w: sure_keys(w) + any_title_key(w), "via",
                held_here=[w for w in known if "id" in w])
    row_of, added = {}, set()  # position in found -> ID of its row; IDs new in this run
    # Records that an identifier finds an earlier row for go first, so that a title is
    # weighed against every identifier the row has.
    for i, (r, _) in enumerate(found):
        row = rows.join(sure_keys(r))
        if row:
            row_of[i] = row["id"]
            rows.note(row, r)
    for i, (r, _) in enumerate(found):
        if i in row_of:
            continue
        t = title_key(r["title"])
        row = rows.join(sure_keys(r)) or rows.by_title(any_title_key(r), [r])
        if not row:
            if not t or t in known_t or r["doi"] in known_doi or unversioned(r["arxiv"]) in known_ax:
                continue
            row = rows.new({"id": None, **r, "via": []})
            added.add(row["id"])
        row_of[i] = row["id"]
        rows.note(row, r)

    said = {}  # row ID -> what this run's records say of it
    for i, (r, route) in enumerate(found):
        if i not in row_of:
            continue
        one = said.setdefault(row_of[i], {"via": []})
        for field, value in r.items():
            if blank(one.get(field)) or (field == "abstract" and len(value) > len(one[field])):
                one[field] = value
        if route not in one["via"]:
            one["via"].append(route)

    for wid, one in said.items():
        if wid in added:
            rows.by_id[wid].update(one)
        else:
            rows.fill(rows.by_id[wid], one)
    rows.link_to_other_files(other_key.Lookups(D, f"{D}/expand.jsonl", args.retry_not_held))
    rows.write()
    routes = {}
    for r, route in found:
        k = route.split(":")[0]
        routes[k] = routes.get(k, 0) + 1
    held = rows.works()
    print("records by route", routes, "| added", sum(w["id"] in added for w in held), "| rows", len(held))
