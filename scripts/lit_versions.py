"""Find free copies of works that still lack full text, via other versions.

Sources, in order, per work:
  1. OpenAlex: every location's pdf_url.
  2. Semantic Scholar: openAccessPdf.
  3. Google Scholar (SerpAPI): the matching result's PDF link, then every
     version in its cluster ("All N versions").

Each candidate is downloaded and saved to <dir>/fulltext/<id>.pdf only if it is
a PDF with the work's full title as one phrase near the top of page 1 or 2, plus
an author name or the DOI on those pages. Anything weaker is left for a manual
download (see lit_inbox.py). Shadow libraries are skipped.

Writes <dir>/versions.tsv (one row per work). Rows from earlier runs are kept:
a work is only rewritten when it is searched again, and a "found" or "rejected"
row is never replaced by "none".

Usage (keys come from SOPS, never printed):
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'uv run --with pypdf python3 scripts/lit_versions.py docs/research/search-2026-12-10'
"""
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from pypdf import PdfReader

D = sys.argv[1]
OUT = os.path.join(D, "fulltext")
UA = "Mozilla/5.0 (X11; Linux x86_64) lit-search-client/0.1"
TITLE_BLOCK = 2500  # normalised characters; leaves room for cover-sheet headers
BLOCK = re.compile(r"sci-hub|scihub|libgen|library\.lol|z-lib|zlibrary|booksc|annas-archive", re.I)
STOP = {"a", "an", "the", "of", "and", "or", "in", "on", "for", "to", "from", "by", "with", "do", "is", "at"}


class BlockRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse a redirect to a shadow library, not only a first URL on one."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if BLOCK.search(newurl):
            raise urllib.error.HTTPError(newurl, code, "redirect to blocked domain", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPEN = urllib.request.build_opener(BlockRedirect).open


def get_json(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with OPEN(req, timeout=60) as r:
        return json.load(r)


def words(s):
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in STOP and len(w) > 2}


def norm(s):
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))


def mismatch(pages, w):
    """Return None if the page texts identify work w, else why they do not.

    pages are the texts of the first two pages. Title words scattered through
    an introduction, or the title quoted late on a page, do not count.
    """
    texts = [f" {norm(t)} " for t in pages]
    title = f" {norm(w['title'])} "
    at = [(t, t.find(title)) for t in texts]
    hits = [(t, i) for t, i in at if 0 <= i <= TITLE_BLOCK]
    if not hits:
        return "title phrase not in title block"
    if all(t[:i].endswith((" discussion of", " comment on")) for t, i in hits):
        return "discussion of the work"
    both = "".join(texts)
    if w.get("doi") and f" {norm(w['doi'])} " in both:
        return None
    for author in w.get("authors") or []:
        name = norm(author)
        surname = name.split()[-1] if name else ""
        # A short surname ("Do", "Li") is too common a word to count alone.
        if name and (f" {name} " in both or (len(surname) > 3 and f" {surname} " in both)):
            return None
    return "no author or DOI match"


def fetch_pdf(url, work):
    """Return PDF bytes if url serves a PDF of work, else a reason string."""
    if BLOCK.search(url):
        return "blocked domain"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/pdf,*/*"})
        with OPEN(req, timeout=60) as r:
            blob = r.read(60_000_000)
    except Exception as e:  # network errors are expected; try the next candidate
        return f"http {getattr(e, 'code', type(e).__name__)}"
    if not blob.startswith(b"%PDF"):
        return "not pdf"
    try:
        pages = PdfReader(io.BytesIO(blob)).pages
        texts = [p.extract_text() or "" for p in pages[:2]]
    except Exception as e:
        return f"unreadable {type(e).__name__}"
    return mismatch(texts, work) or blob


def openalex_urls(w):
    key = os.environ["openalex_api_key"]
    if w.get("openalex"):
        path = f"works/{w['openalex']}"
    elif w.get("doi"):
        path = f"works/doi:{w['doi']}"
    else:
        return []
    try:
        r = get_json(f"https://api.openalex.org/{path}?select=locations&api_key={key}")
    except Exception:
        return []
    return [l["pdf_url"] for l in r.get("locations") or [] if l.get("pdf_url")]


def s2_urls(w):
    ident = f"DOI:{w['doi']}" if w.get("doi") else None
    if not ident:
        return []
    url = f"https://api.semanticscholar.org/graph/v1/paper/{urllib.parse.quote(ident)}?fields=openAccessPdf"
    for wait in (0, 5, 20):
        time.sleep(wait)
        try:
            r = get_json(url, {"x-api-key": os.environ["semantic_scholar_api_key"]})
            pdf = (r.get("openAccessPdf") or {}).get("url")
            return [pdf] if pdf else []
        except urllib.error.HTTPError as e:
            if e.code != 429:
                return []
    return []


def serp(params):
    params = {**params, "engine": "google_scholar", "api_key": os.environ["serpapi_key"]}
    return get_json("https://serpapi.com/search.json?" + urllib.parse.urlencode(params))


def scholar_urls(w):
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
    if cluster:
        v = serp({"cluster": cluster, "num": 20})
        for res in v.get("organic_results") or []:
            urls += [x["link"] for x in res.get("resources") or [] if x.get("link")]
            if res.get("link", "").lower().endswith(".pdf"):
                urls.append(res["link"])
    return urls, f"scholar ok, cluster={'yes' if cluster else 'no'}"


HEADER = "id\tresult\thost\tcandidates_tried\tscholar\turl"


def record(row):
    """Merge one result into versions.tsv, keeping every other row."""
    path = os.path.join(D, "versions.tsv")
    rows = {}
    if os.path.exists(path):
        with open(path) as f:
            rows = {l.split("\t")[0]: l.rstrip("\n") for l in f.read().splitlines()[1:]}
    old = rows.get(row[0])
    if old and row[1] == "none" and old.split("\t")[1] != "none":
        return
    rows[row[0]] = "\t".join(map(str, row))
    with open(path + ".tmp", "w") as f:
        f.write("\n".join([HEADER, *rows.values()]) + "\n")
    os.replace(path + ".tmp", path)


def main():
    works = [json.loads(l) for l in open(os.path.join(D, "included.jsonl"))]
    todo = [w for w in works
            if (w["status"] == "unres" or w.get("access_route") == "none found")
            and not os.path.exists(os.path.join(OUT, f"{w['id']}.pdf"))]
    os.makedirs(OUT, exist_ok=True)
    rows = []
    for w in todo:
        tried, note, got = [], "", None
        cands = openalex_urls(w) + s2_urls(w)
        scholar_done = False
        while got is None:
            for u in cands:
                if u in tried:
                    continue
                tried.append(u)
                res = fetch_pdf(u, w)
                if isinstance(res, bytes):
                    got = u
                    with open(os.path.join(OUT, f"{w['id']}.pdf"), "wb") as f:
                        f.write(res)
                    break
            if got or scholar_done:
                break
            more, note = scholar_urls(w)
            cands, scholar_done = more, True
        host = urllib.parse.urlparse(got).netloc if got else "-"
        rows.append((w["id"], "found" if got else "none", host, len(tried), note, got or ""))
        record(rows[-1])  # now, so a later failure cannot lose a saved PDF's source
        print(*rows[-1][:5], sep="\t", flush=True)
    print(f"found {sum(r[1] == 'found' for r in rows)} of {len(rows)}")


main()
