"""Export the Review's one bibliography: its included works, as BibTeX.

`doxo bibliography` takes no arguments. It writes the file the **Review** config names as `bibliography`,
and it exports every **Search** of the Review: a **Work** is in the bibliography if any Search includes
it, and its row comes from the earliest that does. The searches folder in the config is what groups the
Searches, which is why the stage needs neither a Search named on the command line nor an output path.

An entry is a DOI through Crossref content negotiation, an arXiv-only work as @misc. A work with neither
DOI nor arXiv ID takes its hand-made entry from a Search's manual.bib, the earliest that has one. An
entry made under another ID of the same work (merged_into) serves it. An entry is keyed by the work's
first ID (the ID merged_into leads to), whichever row speaks, the ID a library item's lit-id carries; its
fields come from the speaking row.
The head of the file names the "log" of each Search's search.toml, and each Search folder beside it.

A request that still fails after retries stops the run before the bibliography is written, and so does
one ID naming two different works. Asks with the crossref_mailto variable, never prints a key, and stops
before any request when that variable is missing.
"""
import argparse, html, os, re, sys

from doxo import credentials, search_definition, shortlist
from doxo.kept_rows import first_of, merged_ids
from doxo.review import find
from doxo.safe_write import write_text
from doxo.source_fetch import Failed, fetch, in_path, stop_unwritten
from doxo.work_identity import arxiv_in_doi

RAW = {"url", "doi", "eprint"}  # identifiers: no LaTeX escaping
ASKS_WITH = ("crossref_mailto",)


def clean(text):
    """Crossref metadata can hold HTML (doubly encoded, even): decode it, drop tags, escape LaTeX."""
    for _ in range(3):
        text = html.unescape(text)
    text = re.sub(r"<[^>]+>", "", text).replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"(?<!\\)([&%$#_])", r"\\\1", text)


def clean_fields(bib):
    """Apply clean() to every brace-delimited field value except identifiers."""
    out, i = [], 0
    for m in re.finditer(r"(\w+)\s*=\s*\{", bib):
        if m.start() < i:
            continue
        depth, j = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(bib[j], 0)
            j += 1
        value = bib[m.end():j - 1]
        out += [bib[i:m.end()], value if m.group(1).lower() in RAW else clean(value), "}"]
        i = j
    return "".join(out) + bib[i:]


def hand_made(searches):
    """{work id: the entry made by hand for it}, over these Search folders, the earliest Search's kept."""
    manual = {}
    for folder in reversed(searches):  # so that the earliest search's entry stays
        if os.path.exists(f"{folder}/manual.bib"):
            for block in re.split(r"^(?=% (?:W|S\d-|H-|E-)\d+$)", open(f"{folder}/manual.bib").read(), flags=re.M):
                m = re.match(r"% (\S+)\n(@.*)", block, re.S)
                if m:
                    manual[m[1]] = m[2].strip()
    return manual


def by_hand(manual, merged, wid):
    """The entry made by hand for wid's work, keyed to wid (the work's first ID), or None."""
    if wid in manual:
        return manual[wid]
    first = first_of(merged, wid)
    other = min((i for i in manual if first_of(merged, i) == first), key=lambda i: (i != first, i), default=None)
    key = wid.replace("-", "_")
    return other and re.sub(r"^(@\w+\{)[^,]*,", lambda m: f"{m[1]}{key},", manual[other], count=1)


def entry_for(w, manual, merged, out):
    """The marker line and entry of one included work, or None: no identifier and nothing made by hand.

    Takes the work's row as the stage always has, and settles an arXiv DOI on it while it is here. A
    request that still fails after retries stops the run inside, before `out` is written. The entry is
    keyed by the work's first ID, not the ID of the row that speaks.
    """
    key = first_of(merged, w["id"])
    doi = w.get("doi")
    if arxiv_in_doi(doi):
        w["arxiv"], doi = w.get("arxiv") or arxiv_in_doi(doi), None
    bib = None
    if doi:
        with stop_unwritten(out, on=w["id"]):
            r = fetch(f"https://api.crossref.org/works/{in_path(doi)}/transform/application/x-bibtex",
                      params={"mailto": os.environ["crossref_mailto"]})
            if r:
                bib = r.text.strip()
                if not bib.startswith("@"):
                    raise Failed(r.source, "answer is not a BibTeX entry")
    if not bib and (w.get("arxiv") or doi):
        authors = " and ".join(w.get("authors") or []) or "Unknown"
        url = f"https://arxiv.org/abs/{w['arxiv']}" if w.get("arxiv") else f"https://doi.org/{doi}"
        bib = (f"@misc{{{key},\n  title = {{{w['title']}}},\n  author = {{{authors}}},\n  year = {{{w.get('year') or ''}}},\n"
               + (f"  eprint = {{{w['arxiv']}}},\n  archivePrefix = {{arXiv}},\n" if w.get("arxiv") else f"  doi = {{{doi}}},\n")
               + f"  url = {{{url}}}\n}}")
    if not bib and (entry := by_hand(manual, merged, key)):
        return f"% {key} {w.get('code')}\n{entry}"  # already LaTeX-clean
    if not bib:
        return None
    bib = clean_fields(bib)
    # Some Crossref records lack a title or authors (e.g. 10.23977/infse.2026.070108): take ours.
    for field, value in (("title", w.get("title")), ("author", " and ".join(w.get("authors") or []))):
        if value and not re.search(rf"\b{field}\s*=", bib, re.I):
            bib = re.sub(r"^(@\w+\{[^,]*,)", lambda m: f"{m[1]} {field}={{{clean(value)}}},", bib, count=1)
    # Some Crossref records list an author twice (e.g. 10.18653/v1/2025.finnlp-2.18).
    bib = re.sub(r"(\bauthor\s*=\s*\{)(.*?)(\}\s*[,}\n])",
                 lambda m: m[1] + " and ".join(dict.fromkeys(m[2].split(" and "))) + m[3], bib, count=1)
    bib = re.sub(r"^@(\w+)\{[^,]*,", lambda m: f"@{m.group(1)}{{{key.replace('-', '_')},", bib, count=1)
    return f"% {key} {w.get('code')}\n{bib}"


def export(search, out):
    """Write the bibliography of every Search beside `search`, to `out`. The whole of the old stage."""
    search_definition.read(search, "log")  # stop now if this search has no definition
    combined = shortlist.across_searches(search)
    works = [w for w in combined.works if shortlist.included(w)]
    for line in shortlist.differences(search):
        print(line)
    logs, shortlists = [], []
    for folder in combined.searches:
        log = search_definition.read(folder, "log")["log"]
        logs.append(log)
        shortlists.append(os.path.join(os.path.dirname(log), os.path.basename(os.path.abspath(folder)), "included.jsonl"))

    manual = hand_made(combined.searches)
    merged = merged_ids(search)
    entries, failed = [], []
    for w in works:
        entry = entry_for(w, manual, merged, out)
        if entry is None:
            failed.append(w["id"])
        else:
            entries.append(entry)
    searched = "search" if len(logs) == 1 else "searches"
    head = f"% Included set of the literature {searched} logged in {', '.join(logs)}\n% Keys are the work ids in {', '.join(shortlists)}\n\n"
    write_text(out, head + "\n\n".join(entries) + "\n")
    print(f"{len(entries)} entries; failed: {failed}")


def main(argv):
    """Write the bibliography of the Review of the current folder, at the path its config names."""
    parser = argparse.ArgumentParser(
        prog="doxo bibliography",
        description="Write the Review's one bibliography -- every included work of every Search, as BibTeX -- "
                    "to the file doxo.toml names as bibliography. Takes no arguments: the Searches are those in "
                    "the Review's searches folder, and a work is exported when any Search includes it, from the "
                    "earliest row that does. An entry is a DOI through Crossref content negotiation, an "
                    "arXiv-only work as @misc; a work with neither takes its entry from a Search's manual.bib, "
                    "the earliest that has one, and an entry made under another ID of the same work serves it. "
                    "An entry is keyed by the work's first ID, whichever row speaks. The head of the file names the \"log\" of each Search's "
                    "search.toml and each Search folder. A request that still fails after retries stops the run "
                    "before the bibliography is written, and so does one ID naming two different works. Asks "
                    "with the crossref_mailto variable, never prints a key, and stops before any request "
                    "when that variable is missing.",
    )
    parser.parse_args(argv)  # the Searches and the output path come from doxo.toml, never the command line
    review = find()
    # Before any request: a bibliography doxo cannot write is a config mistake, not a run to lose.
    review.stop_if_unusable("searches", "bibliography")
    credentials.stop_if_missing(*ASKS_WITH)
    searches = review.all_searches()
    if not searches:
        sys.exit(f"no Search in {review.searches}: nothing to export, so {review.bibliography} was not written")
    export(str(searches[0]), str(review.bibliography))
