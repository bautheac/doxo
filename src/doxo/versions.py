"""Find free copies of works that still lack full text, via other versions.

`doxo versions <search>` writes `<search>/versions.tsv`, one row per work it hunted, and files every
copy it can verify at `<search>/fulltext/<id>.pdf`. The sources, in order, per work: every location's
pdf_url at OpenAlex, then Semantic Scholar's openAccessPdf, then Google Scholar (SerpAPI) -- the PDF
link of the result matching the title and every version in its cluster ("All N versions"). A candidate
is saved only if it is a PDF with the work's full title as one phrase near the top of page 1 or 2, plus
an author name or the DOI on those pages; anything weaker is left for a manual download, which
`doxo inbox` files. Shadow libraries are skipped.

Asks with the openalex_api_key, semantic_scholar_api_key and serpapi_key variables, never prints a key,
and stops before any request when one of them is missing. The failure behaviour is this stage's own, and
is best-effort where most stages stop: a lookup or download that does not answer records the work as
"failed", prints what failed and goes on, so rerunning the stage settles those works. Each download is
tried once, with no retry. A download the host refuses
(403 and the like) counts as no copy there. Rows from earlier runs are kept: a work is only rewritten
when it is searched again, and a "found" or "rejected" row is never replaced by "none", "failed" or "toolarge".
A download over 60 MB is never saved: the work is "toolarge" unless a copy is found elsewhere, and the
run ends by listing each such work with its link and the size the server stated.
Where several rows are one work (merged_into), any of them may supply the title, authors and DOI,
and the PDF takes the first work's ID.
"""
import argparse
import io
import os
import re
import urllib.parse
import urllib.request

from pypdf import PdfReader

from doxo import credentials, search_name, shortlist
from doxo.pdf_identity import mismatch
from doxo.review import find
from doxo.safe_write import write_bytes, write_text
from doxo.source_fetch import Failed, Redirects, TooLarge, fetch, in_path, require
from doxo.work_identity import norm

UA = "Mozilla/5.0 (X11; Linux x86_64) lit-search-client/0.1"
BLOCK = re.compile(r"sci-hub|scihub|libgen|library\.lol|z-lib|zlibrary|booksc|annas-archive|albayanres", re.I)
STOP = {"a", "an", "the", "of", "and", "or", "in", "on", "for", "to", "from", "by", "with", "do", "is", "at"}
HEADER = "id\tresult\thost\tcandidates_tried\tscholar\turl"
MAX_PDF = 60_000_000
ASKS_WITH = ("openalex_api_key", "semantic_scholar_api_key", "serpapi_key")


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
    Raise Failed if the download did not get an answer, TooLarge if it is over MAX_PDF bytes."""
    if BLOCK.search(url):
        return "blocked domain"
    try:
        r = fetch(url, headers={"User-Agent": UA, "Accept": "application/pdf,*/*"},
                  opener=OPENER, retry=False, limit=MAX_PDF)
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


def record(D, row):
    """Merge one result into versions.tsv, keeping every other row."""
    path = os.path.join(D, "versions.tsv")
    rows = {}
    if os.path.exists(path):
        with open(path) as f:
            rows = {l.split("\t")[0]: l.rstrip("\n") for l in f.read().splitlines()[1:]}
    old = rows.get(row[0])
    unsettled = ("none", "failed", "toolarge")
    if old and row[1] in unsettled and old.split("\t")[1] not in unsettled:
        return
    rows[row[0]] = "\t".join(map(str, row))
    write_text(path, "\n".join([HEADER, *rows.values()]) + "\n")


def hunt(D):
    todo, described = shortlist.needing_copy(D), shortlist.descriptions(D)
    os.makedirs(shortlist.fulltext_dir(D), exist_ok=True)
    rows, too_large = [], []
    for w in todo:
        tried, note, got, failed, large = [], "", None, [], []
        cands = []
        for urls_of in (openalex_urls, s2_urls):
            try:
                cands += urls_of(w)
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
                except TooLarge as e:
                    large.append((w["id"], u, e.size))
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
        result = "found" if got else "toolarge" if large else "failed" if failed else "none"
        too_large += large
        rows.append((w["id"], result, host, len(tried), note, got or ""))
        record(D, rows[-1])  # now, so a later failure cannot lose a saved PDF's source
        print(*rows[-1][:5], sep="\t", flush=True)
        if result == "failed":
            print(f"{w['id']}: " + "; ".join(dict.fromkeys(failed)), flush=True)
    count = [r[1] for r in rows].count
    print(f"found {count('found')} of {len(rows)}; failed {count('failed')}")
    if too_large:
        print(f"over {MAX_PDF} bytes, not saved; download by hand into {shortlist.fulltext_dir(D)}/inbox:")
        for wid, u, size in too_large:
            print(f"{wid}\t{u}\t{f'{size} bytes' if size else 'size not stated'}")


def main(argv):
    """Hunt a free copy of every work of the Search named that lacks full text, in the Review of the
    current folder."""
    parser = argparse.ArgumentParser(
        prog="doxo versions",
        description="Find a free legal copy of each work of the Search that still lacks full text, and file "
                    "each one it verifies at <search>/fulltext/<id>.pdf. Tries, in order: OpenAlex's locations, "
                    "then Semantic Scholar's openAccessPdf, then Google Scholar (SerpAPI) -- the PDF link of the "
                    "result matching the title, plus every version in its cluster. Saves a candidate only where "
                    "it is a PDF with the work's full title as one phrase near the top of page 1 or 2, and an "
                    "author name or the DOI on those pages; anything weaker is left for you to download by hand "
                    "into <search>/fulltext/inbox for doxo inbox. Shadow libraries are skipped. Writes "
                    "<search>/versions.tsv, one row per work. Rows of earlier runs are kept: a work is only "
                    "rewritten when it is searched again, and a \"found\" or \"rejected\" row is never replaced "
                    "by \"none\" or \"failed\". Where several rows are one work, any of them may supply the "
                    "title, authors and DOI, and the PDF takes the first work's ID. Best-effort: a work with "
                    "no copy found is \"failed\", not \"none\", when a lookup or download that might have given "
                    "one did not answer -- what failed is printed and the run goes on, so rerun the stage to "
                    "settle those works. Each download is "
                    "tried once, with no retry; one the host refuses (403 and the like) counts as no copy there. "
                    "Asks with the openalex_api_key, semantic_scholar_api_key and serpapi_key variables, "
                    "never prints a key, and stops before any request when one of them is missing.",
    )
    search_name.add_argument(parser)
    args = parser.parse_args(argv)
    D = find().search(args.search)  # find() first: a bad format or name stops before any read
    credentials.stop_if_missing(*ASKS_WITH)
    hunt(D)
