"""Find free copies of works that still lack full text, via other versions.

Sources, in order, per work:
  1. OpenAlex: every location's pdf_url.
  2. Semantic Scholar: openAccessPdf.
  3. Google Scholar (SerpAPI): the matching result's PDF link, then every
     version in its cluster ("All N versions").

Where several rows are one work (merged_into), any of them may supply the title,
authors and DOI below, and the PDF takes the first work's ID.

Each candidate is downloaded and saved to <dir>/fulltext/<id>.pdf only if it is
a PDF with the work's full title as one phrase near the top of page 1 or 2, plus
an author name or the DOI on those pages. Anything weaker is left for a manual
download (see lit_inbox.py). Shadow libraries are skipped.

Writes <dir>/versions.tsv (one row per work). A work with no copy found is "failed",
not "none", when a lookup or download that might have given one did not answer;
what failed is printed, and the run goes on. A download the host refuses (403 and
the like) counts as no copy there. Rows from earlier runs are kept: a work is only
rewritten when it is searched again, and a "found" or "rejected" row is never
replaced by "none" or "failed".

Usage (keys come from SOPS, never printed):
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'uv run --with pypdf python3 scripts/lit_versions.py docs/research/search-2026-12-10'
"""
import io
import os
import re
import sys
import urllib.parse
import urllib.request

from pypdf import PdfReader

from shared import shortlist
from shared.pdf_identity import mismatch
from shared.safe_write import write_bytes, write_text
from shared.source_fetch import Failed, Redirects, fetch, in_path, require
from shared.work_identity import norm

D = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) lit-search-client/0.1"
BLOCK = re.compile(r"sci-hub|scihub|libgen|library\.lol|z-lib|zlibrary|booksc|annas-archive|albayanres", re.I)
STOP = {"a", "an", "the", "of", "and", "or", "in", "on", "for", "to", "from", "by", "with", "do", "is", "at"}


class Blocked(Exception):
    pass


class BlockRedirect(Redirects):
    """Refuse a redirect to a shadow library, not only a first URL on one."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if BLOCK.search(newurl):
            raise Blocked
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(BlockRedirect)


def lookup(url, **request):
    """The JSON answer, or {} if the source does not have the work."""
    r = fetch(url, **request)
    return r.json() if r else {}


def words(s):
    return {w for w in norm(s).split() if w not in STOP and len(w) > 2}


def fetch_pdf(url, rows):
    """Return PDF bytes if url serves a PDF of the work that rows describe, else a reason string.
    Raise Failed if the download did not get an answer."""
    if BLOCK.search(url):
        return "blocked domain"
    try:
        r = fetch(url, headers={"User-Agent": UA, "Accept": "application/pdf,*/*"},
                  opener=OPENER, retry=False, limit=60_000_000)
    except Blocked:
        return "blocked domain"
    except ValueError:
        return "bad url"
    except Failed as e:
        if not e.transient:
            return f"http {e.status}"  # the host answered: not for us
        raise
    if r is None:
        return "http 404"
    blob = r.content
    if not blob.startswith(b"%PDF"):
        return "not pdf"
    try:
        pages = PdfReader(io.BytesIO(blob)).pages
        texts = [p.extract_text() or "" for p in pages[:2]]
    except Exception as e:
        return f"unreadable {type(e).__name__}"
    reasons = [mismatch(texts, r) for r in rows]
    return blob if None in reasons else reasons[0]


def openalex_urls(w):
    key = os.environ["openalex_api_key"]
    if w.get("openalex"):
        path = f"works/{w['openalex']}"
    elif w.get("doi"):
        path = f"works/doi:{in_path(w['doi'])}"
    else:
        return []
    r = lookup(f"https://api.openalex.org/{path}", params={"select": "locations", "api_key": key})
    return [l["pdf_url"] for l in r.get("locations") or [] if l.get("pdf_url")]


def s2_urls(w):
    ident = f"DOI:{w['doi']}" if w.get("doi") else None
    if not ident:
        return []
    r = lookup(f"https://api.semanticscholar.org/graph/v1/paper/{urllib.parse.quote(ident)}",
               params={"fields": "openAccessPdf"}, headers={"x-api-key": os.environ["semantic_scholar_api_key"]})
    pdf = (r.get("openAccessPdf") or {}).get("url")
    return [pdf] if pdf else []


def serp(params):
    params = {**params, "engine": "google_scholar", "api_key": os.environ["serpapi_key"]}
    r = require("https://serpapi.com/search.json", params=params).json()
    # SerpAPI can report a failure inside a 200 answer; "no results" arrives the same way.
    if r.get("error") and "returned any results" not in r["error"]:
        raise Failed("SerpAPI", "error answer")
    return r


def scholar_urls(w, failed):
    """PDF links from the best-matching Scholar result and all its versions."""
    r = serp({"q": f'"{w["title"]}"', "num": 5})
    want = words(w["title"])
    best = None
    for res in r.get("organic_results") or []:
        if len(want & words(res.get("title"))) / max(len(want), 1) >= 0.8:
            best = res
            break
    if not best:
        return [], "no scholar match"
    urls = [x["link"] for x in best.get("resources") or [] if x.get("link")]
    cluster = ((best.get("inline_links") or {}).get("versions") or {}).get("cluster_id")
    note = f"scholar ok, cluster={'yes' if cluster else 'no'}"
    if cluster:
        try:
            v = serp({"cluster": cluster, "num": 20})
        except Failed as e:
            failed.append(str(e))
            v, note = {}, "scholar versions failed"
        for res in v.get("organic_results") or []:
            urls += [x["link"] for x in res.get("resources") or [] if x.get("link")]
            if res.get("link", "").lower().endswith(".pdf"):
                urls.append(res["link"])
    return urls, note


HEADER = "id\tresult\thost\tcandidates_tried\tscholar\turl"


def record(row):
    """Merge one result into versions.tsv, keeping every other row."""
    path = os.path.join(D, "versions.tsv")
    rows = {}
    if os.path.exists(path):
        with open(path) as f:
            rows = {l.split("\t")[0]: l.rstrip("\n") for l in f.read().splitlines()[1:]}
    old = rows.get(row[0])
    unsettled = ("none", "failed")
    if old and row[1] in unsettled and old.split("\t")[1] not in unsettled:
        return
    rows[row[0]] = "\t".join(map(str, row))
    write_text(path, "\n".join([HEADER, *rows.values()]) + "\n")


def main():
    todo, described = shortlist.needing_copy(D), shortlist.descriptions(D)
    os.makedirs(shortlist.fulltext_dir(D), exist_ok=True)
    rows = []
    for w in todo:
        tried, note, got, failed = [], "", None, []
        cands = []
        for find in (openalex_urls, s2_urls):
            try:
                cands += find(w)
            except Failed as e:
                failed.append(str(e))
        scholar_done = False
        while got is None:
            for u in cands:
                if u in tried:
                    continue
                tried.append(u)
                try:
                    res = fetch_pdf(u, described[w["id"]])
                except Failed as e:
                    failed.append(str(e))
                    continue
                if isinstance(res, bytes):
                    got = u
                    write_bytes(shortlist.new_copy_path(D, w["id"]), res)
                    break
            if got or scholar_done:
                break
            try:
                cands, note = scholar_urls(w, failed)
            except Failed as e:
                failed.append(str(e))
                cands, note = [], "scholar failed"
            scholar_done = True
        host = urllib.parse.urlparse(got).netloc if got else "-"
        result = "found" if got else "failed" if failed else "none"
        rows.append((w["id"], result, host, len(tried), note, got or ""))
        record(rows[-1])  # now, so a later failure cannot lose a saved PDF's source
        print(*rows[-1][:5], sep="\t", flush=True)
        if result == "failed":
            print(f"{w['id']}: " + "; ".join(dict.fromkeys(failed)), flush=True)
    count = [r[1] for r in rows].count
    print(f"found {count('found')} of {len(rows)}; failed {count('failed')}")


main()
