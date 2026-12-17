"""One snowball round of one **Search** through OpenAlex: backward references and forward citations.

`doxo snowball <search> <round> <seed file>` asks OpenAlex for the works the seeds cite and the works
that cite them. The seed file holds one work id per line (e.g. W0018), taken from works.jsonl or an
earlier round's snowball file; it stays a path to a file. Writes `<search>/snowball-<round>.jsonl`
with every new candidate, tagged by whether it passes the topic rule used before manual screening: the
[topic_rule] of the Search's own search.toml. A Search with no [topic_rule] keeps every candidate, and
its rows and its summary record `none` in place of a verdict. The round number keeps rounds comparable:
it names the file and every ID in it.
A request that still fails after retries stops the run before that file is written.
A round whose `works.jsonl` or an earlier round's file is missing stops the run before any request,
naming the file: one reader gives the earlier rounds, and to it a file that is not there is no rows,
which would otherwise snowball over a shorter history than the researcher asked for.
A rerun of a round keeps every earlier row, its ID and its stored values, as src/doxo/kept_rows.py
describes, and prints where OpenAlex differs from them.
Asks OpenAlex with the openalex_api_key variable, never prints a key, and stops before any request
when it is missing.
A Review that sets scholar_cited_by = true in its doxo.toml also asks Google Scholar, through SerpAPI,
which works cite each seed (`cites=<cluster id>`), for up to scholar_pages pages of 20 results a seed,
one SerpAPI credit a page, logged in <search>/scholar_log.tsv. A seed's cluster ID is the
`scholar_cluster` of its works row, or the one the Search's search.toml names for it under [scholar_seeds];
a seed with neither is not asked, and the run says so. It then asks with the serpapi_key variable too and
stops before any request when it is missing. Scholar's candidates join the round's file as rows with a
`scholar` ID, no OpenAlex ID and `via` of `fwd-scholar:<seed>`.
"""
import argparse, os, pathlib, sys

from doxo import credentials, other_key, scholar, search_definition, search_name, sources
from doxo.kept_rows import Kept, sure_keys, title_keys
from doxo.review import find
from doxo.search_files import work_rows
from doxo.source_fetch import fetch, in_path, require, stop_unwritten
from doxo.work_identity import norm_doi, title_key
from doxo.work_ids import WorkIds, one_per_id

ASKS_WITH = ("openalex_api_key",)
NO_RULE = "none"  # the row value when the Search has no [topic_rule]; a blank value is refilled on a rerun


def main(argv):
    """Run one snowball round of the Search named, in the Review of the current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo snowball",
        description="Run one snowball round through OpenAlex: the works the seeds cite and the works that "
                    "cite them. Reads one work id per line from <seed file>, taken from works.jsonl or an "
                    "earlier round's snowball file, and writes <search>/snowball-<round>.jsonl with every "
                    "new candidate, tagged by whether it passes the topic rule used before manual "
                    "screening: the [topic_rule] of the Search's own search.toml, which a Search may leave "
                    "out; with no topic rule every candidate is kept and the round records none instead of "
                    "a verdict. A rerun of a round keeps "
                    "every earlier row, its ID and its stored values, and prints where OpenAlex differs "
                    "from them. A request that still fails after retries stops the run before that file "
                    "is written. Asks with the openalex_api_key variable, never prints a key, and stops "
                    "before any request when it is missing. A new candidate that shares a DOI, arXiv ID "
                    "or source ID with a row of the Search's other files is marked merged_into the "
                    "earliest such row; one with a DOI and no arXiv ID, or the reverse, is looked up in "
                    "Semantic Scholar for the one it lacks, and the semantic_scholar_api_key variable is "
                    "sent too where it is set. Each lookup answer is added to lookups.jsonl as it comes, "
                    "even if a later request then stops the run, and a key answered is not asked again; "
                    "a key Semantic Scholar did not hold is asked again only with --retry-not-held. "
                    "Where doxo.toml sets scholar_cited_by = true it also asks Google Scholar who cites "
                    "each seed, with the serpapi_key variable (one SerpAPI credit per page, up to "
                    "scholar_pages pages of 20 a seed, logged in <search>/scholar_log.tsv), for the seeds "
                    "whose cluster ID is on their works row or under [scholar_seeds] in search.toml; "
                    "it stops before any request when serpapi_key is missing.",
    )
    search_name.add_argument(parser)
    other_key.add_argument(parser)
    parser.add_argument("round", metavar="<round>",
                        help="the round number, such as 2; names snowball-<round>.jsonl and the S<round>- "
                             "ids in it, so rounds stay comparable")
    parser.add_argument("seed_file", metavar="<seed file>",
                        help="path to a file of one work id per line, such as search-2026-12-10/"
                             "seeds-2.txt, taken from works.jsonl or an earlier round's snowball file; "
                             "blank lines and lines starting with # are ignored")
    args = parser.parse_args(argv)
    review = find()  # find() first: a bad format or name stops before any read
    D = review.search(args.search)
    credentials.stop_if_missing(*ASKS_WITH)
    if review.scholar_cited_by:
        credentials.stop_if_missing("serpapi_key")
    ROUND, SEEDS = args.round, args.seed_file
    rule = search_definition.topic_rule(D)  # None when this search has no [topic_rule]

    def passes(text):
        """Whether the topic rule is satisfied, or the record that this search has no topic rule."""
        if rule is None:
            return NO_RULE
        topic, ai, role = rule
        return bool(topic.search(text) and (ai.search(text) or role.search(text)))

    # Named by number, as the bound below is: work_rows answers a file that is not there with no rows,
    # so a round the researcher never ran would pass for a round that held nothing.
    for path in [f"{D}/works.jsonl"] + [f"{D}/snowball-{r}.jsonl" for r in range(1, int(ROUND))]:
        if not os.path.exists(path):
            sys.exit(f"no {path}: round {ROUND} reads works.jsonl and the rounds before it, "
                     "so nothing was asked of OpenAlex")
    # The stages ahead of this round's own file, which the `Kept` below reads for itself.
    known = one_per_id(work_rows(D, before=f"snowball-{ROUND}"))
    # Splitting the text rather than iterating the file is safe here where `dedupe._records` refuses it: this
    # filter already dropped a blank line, and one after a seed's first word was never an ID to begin with.
    seed_ids = [l.split()[0] for l in pathlib.Path(SEEDS).read_text().split("\n") if l.strip() and not l.startswith("#")]

    def oa(path, request=require, **params):
        """The JSON answer. request=fetch where OpenAlex may not have the work: that
        gives None. A request that still fails stops the run before anything is
        written, so a partial round never replaces a full one."""
        with stop_unwritten(f"{D}/snowball-{ROUND}.jsonl", on=path):
            r = sources.openalex(path, params=params, request=request)
            return r and r.json()

    def resolve(w):
        if w.get("openalex"):
            return w["openalex"]
        if w.get("doi"):
            j = oa(f"works/doi:{in_path(w['doi'])}", fetch, select="id")
            if j:
                return j["id"].rsplit("/", 1)[-1]
        if w.get("arxiv"):
            j = oa("works", filter=f"locations.landing_page_url:https://arxiv.org/abs/{w['arxiv']}", select="id")
            if j["results"]:
                return j["results"][0]["id"].rsplit("/", 1)[-1]
        return None

    from_year = search_definition.read(D, "from_year")["from_year"] if review.scholar_cited_by else None
    known_oa = {w.get("openalex") for w in known.values()} - {None}
    known_doi = {norm_doi(w.get("doi")) for w in known.values()} - {None}
    known_t = {title_key(w.get("title")) for w in known.values()}

    cand = {}  # openalex id -> set of (direction, seed)
    unresolved = []
    from_scholar, credits = {}, 0  # Scholar's candidates by title or result, and the SerpAPI pages spent
    named = search_definition.read(D).get("scholar_seeds", {}) if review.scholar_cited_by else {}
    no_cluster = []
    work_ids = WorkIds.of(D)
    for sid in seed_ids:
        w = known.get(work_ids.first(sid)) or known[sid]
        oid = resolve(w)
        if not oid:
            unresolved.append(sid)
        else:
            for ref in oa(f"works/{oid}", select="referenced_works").get("referenced_works") or []:
                cand.setdefault(ref.rsplit("/", 1)[-1], set()).add(f"back:{sid}")
            cursor = "*"
            while cursor:
                j = oa("works", filter=f"cites:{oid}", select="id", **{"per-page": 200, "cursor": cursor})
                for c in j["results"]:
                    cand.setdefault(c["id"].rsplit("/", 1)[-1], set()).add(f"fwd:{sid}")
                cursor = j.get("meta", {}).get("next_cursor") if j["results"] else None
        if not review.scholar_cited_by:
            continue
        cluster = named.get(sid) or w.get("scholar_cluster")
        if not cluster:
            no_cluster.append(sid)
            continue
        pages = scholar.cited_by(cluster, from_year, review.scholar_pages)
        scholar.log(D, "cited_by", sid, cluster, from_year, pages.counts)
        credits += len(pages.counts)
        if pages.code != 200:
            sys.exit(f"SerpAPI {pages.code} on the works citing {sid}; {D}/snowball-{ROUND}.jsonl not written")
        for result in pages.results:
            c = scholar.record(result)
            key = c.get("scholar") or c.get("link")  # a result keeps its own ID: `Kept` decides what is one work
            c = from_scholar.setdefault(key, {**c, "via": set()})
            c["via"].add(f"fwd-scholar:{sid}")

    # Every earlier candidate of this round stays, under its ID: screening files, seed lists,
    # PDFs and Zotero items refer to it.
    round_rows = Kept(f"{D}/snowball-{ROUND}.jsonl", f"S{ROUND}-{{:04d}}", lambda w: sure_keys(w) + title_keys(w), "via",
                      held_here=known.values())
    held_oa = {w.get("openalex") for w in round_rows.rows}
    cand = {k: v for k, v in cand.items() if k not in known_oa or k in held_oa}

    ids = list(cand)
    out = []
    for i in range(0, len(ids), 50):
        j = oa("works", filter="openalex_id:" + "|".join(ids[i:i + 50]), **{"per-page": 50},
               select="id,title,publication_year,doi,abstract_inverted_index,primary_location,type,cited_by_count,is_retracted,authorships")
        for w in j["results"]:
            inv = w.get("abstract_inverted_index") or {}
            pos = {p: t for t, ps in inv.items() for p in ps}
            abstract = " ".join(pos[p] for p in sorted(pos))
            doi = norm_doi(w.get("doi"))
            title = w.get("title") or ""
            text = f"{title} {abstract}"
            oid = w["id"].rsplit("/", 1)[-1]
            out.append(dict(
                openalex=oid, title=title, year=w.get("publication_year"), doi=doi,
                authors=[a["author"]["display_name"] for a in w.get("authorships") or []],
                venue=((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
                type=w.get("type"), cited_by=w.get("cited_by_count"), retracted=w.get("is_retracted"),
                abstract=abstract[:3000], via=sorted(cand[oid]),
                passes_rule=passes(text),
            ))

    # Scholar's candidates: one that OpenAlex gave under the same title only adds its seed to that row's `via`.
    held = [title_keys(c)[0] for c in out if title_keys(c)]
    openalex_by_title = {title_keys(c)[0]: c for c in out if title_keys(c) and held.count(title_keys(c)[0]) == 1}
    titled = [title_keys(c)[0] for c in from_scholar.values() if title_keys(c)]
    named_before = {}  # a title -> the Scholar IDs the file already holds for it: a different one is `Kept`'s to judge
    for r in round_rows.rows:
        if title_keys(r) and r.get("scholar"):
            named_before.setdefault(title_keys(r)[0], set()).add(r["scholar"])
    for c in from_scholar.values():
        via = sorted(c.pop("via"))
        twin = openalex_by_title.get(title_keys(c)[0]) if title_keys(c) else None
        # Only a title no other Scholar result holds, on an OpenAlex row Scholar has not named already, and with
        # no DOI of the two that differs: anything else stays its own candidate, for `Kept` to judge.
        if twin and named_before.get(title_keys(c)[0], {c.get("scholar")}) == {c.get("scholar")} and (
                titled.count(title_keys(c)[0]) == 1) and not (
                twin.get("doi") and c.get("doi") and twin["doi"] != c["doi"]):
            twin["via"] = sorted({*twin["via"], *via})
            for field in ("scholar", "scholar_cluster", "doi"):  # what Scholar gave that OpenAlex lacks
                if c.get(field) and not twin.get(field):
                    twin[field] = c[field]
        else:
            out.append({**c, "via": via, "passes_rule": passes(f"{c.get('title', '')} {c.get('snippet', '')}")})

    # A candidate is an earlier row if it has that row's OpenAlex ID or DOI. Those are
    # matched first, so that a title alone cannot take a row from its own candidate.
    taken, unmatched, new = set(), [], []

    def put(row, c):
        taken.add(row["id"])
        round_rows.fill(row, c)
        round_rows.note(row, c)

    for c in out:
        row = round_rows.join(sure_keys(c))
        if row:
            put(row, c)
        else:
            unmatched.append(c)
    for c in unmatched:
        row = round_rows.by_title(title_keys(c), [c], taken)
        if row:
            put(row, c)
        elif not ((c.get("doi") and c["doi"] in known_doi) or title_key(c.get("title")) in known_t):
            new.append(c)
    for c in sorted(new, key=lambda w: (not w["passes_rule"], -len(w["via"]))):
        round_rows.new(c)
    for c in new:  # two new candidates can be one work
        round_rows.join(sure_keys(c))
    round_rows.link_to_other_files(other_key.Lookups(D, f"{D}/snowball-{ROUND}.jsonl", args.retry_not_held))
    round_rows.write()
    works = round_rows.works()
    if not sources.semantic_scholar_has_key():
        print("no semantic_scholar_api_key environment variable is set: no key was sent to Semantic Scholar")
    # `is True`, not truthiness: a row of an earlier run of this round can record that no rule applied.
    verdict = f"pass topic rule {sum(w['passes_rule'] is True for w in works)}" if rule else f"topic rule: {NO_RULE}"
    print(f"seeds {len(seed_ids)} (unresolved in OpenAlex: {unresolved}); "
          f"candidates {len(works)}, new {sum(c in works for c in new)}; {verdict}")
    if review.scholar_cited_by:
        print(f"scholar cited by: {credits} SerpAPI credits spent, one per page; no cluster ID for {no_cluster}")
