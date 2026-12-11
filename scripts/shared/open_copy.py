"""Find a legal open copy of a work: arXiv, then Unpaywall, then CORE.

Shared by lit_access.py and lit_add.py.
"""
import os

from shared.source_fetch import Failed, fetch, in_path
from shared.work_identity import arxiv_in_doi, norm, norm_doi


def look_up(w):
    """Set access_route and oa_url on work w. Raises Failed: "none found" is only ever a real answer."""
    route, url = "none found", None
    if not w.get("arxiv") and arxiv_in_doi(w.get("doi")):
        w["arxiv"] = arxiv_in_doi(w["doi"])
    if w.get("arxiv"):
        route, url = "arXiv", f"https://arxiv.org/abs/{w['arxiv']}"
    elif w.get("doi"):
        r = fetch(f"https://api.unpaywall.org/v2/{in_path(w['doi'])}", params={"email": os.environ["unpaywall_email"]})
        loc = r and r.json().get("best_oa_location")
        if loc:
            route, url = f"Unpaywall ({loc.get('host_type')})", loc.get("url_for_pdf") or loc.get("url")
            if "arxiv.org" in (url or ""):
                route = "arXiv (via Unpaywall)"
    if route == "none found" and w.get("title"):
        r = fetch("https://api.core.ac.uk/v3/search/works/", params={"q": f'title:"{w["title"][:200]}"', "limit": 1},
                  headers={"Authorization": f"Bearer {os.environ['core_api_key']}"})
        if r is None:  # a search with no hits still answers, so this is a fault
            raise Failed("CORE", 404)
        hits = r.json().get("results")
        if hits is None:
            raise Failed(r.source, "answer has no results")
        if hits and hits[0].get("downloadUrl") and norm(w["title"]) and norm(hits[0].get("title")) == norm(w["title"]):
            route, url = "CORE", hits[0]["downloadUrl"]
    # An SSRN page is only a place to try by hand, not a copy in hand: the route
    # stays "none found" so the versions search, inbox and Altero still pick it up.
    doi = norm_doi(w.get("doi")) or ""
    if route == "none found" and doi.startswith("10.2139/ssrn"):
        w["try_first"] = f"SSRN (free account): https://doi.org/{doi}"
    w["access_route"], w["oa_url"] = route, url
