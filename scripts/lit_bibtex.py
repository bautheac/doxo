#!/usr/bin/env python3
"""Stage 7: export included works (status inc) to BibTeX. DOIs via Crossref content negotiation; arXiv-only works as @misc.
A work with neither takes its hand-made entry from <search dir>/manual.bib.
A request that still fails after retries stops the run before <out.bib> is written.
The head of <out.bib> names the "log" of <search dir>/search.toml, and the search folder beside it.

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_bibtex.py <search dir> <out.bib>'
"""
import html, os, re, sys

from shared import search_definition, shortlist
from shared.safe_write import write_text
from shared.source_fetch import Failed, fetch, in_path, stop_unwritten
from shared.work_identity import arxiv_in_doi

D, OUT = sys.argv[1], sys.argv[2]
LOG = search_definition.read(D, "log")["log"]
FOLDER = os.path.join(os.path.dirname(LOG), os.path.basename(os.path.abspath(D)))
RAW = {"url", "doi", "eprint"}  # identifiers: no LaTeX escaping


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


manual = {}
if os.path.exists(f"{D}/manual.bib"):
    for block in re.split(r"^(?=% (?:W|S\d-|H-|E-)\d+$)", open(f"{D}/manual.bib").read(), flags=re.M):
        m = re.match(r"% (\S+)\n(@.*)", block, re.S)
        if m:
            manual[m[1]] = m[2].strip()
works = [w for w in shortlist.one_per_work(D) if shortlist.included(w)]
entries, failed = [], []
for w in works:
    doi = w.get("doi")
    if arxiv_in_doi(doi):
        w["arxiv"], doi = w.get("arxiv") or arxiv_in_doi(doi), None
    bib = None
    if doi:
        with stop_unwritten(OUT, on=w["id"]):
            r = fetch(f"https://api.crossref.org/works/{in_path(doi)}/transform/application/x-bibtex",
                      params={"mailto": os.environ["crossref_mailto"]})
            if r:
                bib = r.text.strip()
                if not bib.startswith("@"):
                    raise Failed(r.source, "answer is not a BibTeX entry")
    if not bib and (w.get("arxiv") or doi):
        authors = " and ".join(w.get("authors") or []) or "Unknown"
        url = f"https://arxiv.org/abs/{w['arxiv']}" if w.get("arxiv") else f"https://doi.org/{doi}"
        bib = (f"@misc{{{w['id']},\n  title = {{{w['title']}}},\n  author = {{{authors}}},\n  year = {{{w.get('year') or ''}}},\n"
               + (f"  eprint = {{{w['arxiv']}}},\n  archivePrefix = {{arXiv}},\n" if w.get("arxiv") else f"  doi = {{{doi}}},\n")
               + f"  url = {{{url}}}\n}}")
    if not bib and w["id"] in manual:
        entries.append(f"% {w['id']} {w.get('code')}\n{manual[w['id']]}")  # already LaTeX-clean
        continue
    if not bib:
        failed.append(w["id"]); continue
    bib = clean_fields(bib)
    # Some Crossref records lack a title or authors (e.g. 10.23977/infse.2026.070108): take ours.
    for field, value in (("title", w.get("title")), ("author", " and ".join(w.get("authors") or []))):
        if value and not re.search(rf"\b{field}\s*=", bib, re.I):
            bib = re.sub(r"^(@\w+\{[^,]*,)", lambda m: f"{m[1]} {field}={{{clean(value)}}},", bib, count=1)
    # Some Crossref records list an author twice (e.g. 10.18653/v1/2025.finnlp-2.18).
    bib = re.sub(r"(\bauthor\s*=\s*\{)(.*?)(\}\s*[,}\n])",
                 lambda m: m[1] + " and ".join(dict.fromkeys(m[2].split(" and "))) + m[3], bib, count=1)
    bib = re.sub(r"^@(\w+)\{[^,]*,", lambda m: f"@{m.group(1)}{{{w['id'].replace('-', '_')},", bib, count=1)
    entries.append(f"% {w['id']} {w.get('code')}\n{bib}")
head = f"% Included set of the literature search logged in {LOG}\n% Keys are the work ids in {FOLDER}/included.jsonl\n\n"
write_text(OUT, head + "\n\n".join(entries) + "\n")
print(f"{len(entries)} entries; failed: {failed}")
