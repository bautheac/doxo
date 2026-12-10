#!/usr/bin/env python3
"""Stage 5: find a legal open-access copy for each included work (Unpaywall, then arXiv, then CORE).

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_access.py <search dir>'
Adds access_route and oa_url to included.jsonl.
"""
import json, os, sys, time
import requests

D = sys.argv[1]
works = [json.loads(l) for l in open(f"{D}/included.jsonl")]
for w in works:
    route, url = "none found", None
    if not w.get("arxiv") and (w.get("doi") or "").startswith("10.48550/arxiv."):
        w["arxiv"] = w["doi"].split("arxiv.", 1)[1]
    if w.get("arxiv"):
        route, url = "arXiv", f"https://arxiv.org/abs/{w['arxiv']}"
    elif w.get("doi"):
        r = requests.get(f"https://api.unpaywall.org/v2/{w['doi']}", params={"email": os.environ["unpaywall_email"]}, timeout=60)
        if r.status_code == 200 and r.json().get("best_oa_location"):
            loc = r.json()["best_oa_location"]
            route, url = f"Unpaywall ({loc.get('host_type')})", loc.get("url_for_pdf") or loc.get("url")
            if "arxiv.org" in (url or ""):
                route = "arXiv (via Unpaywall)"
    if route == "none found" and w.get("title"):
        r = requests.get("https://api.core.ac.uk/v3/search/works/", params={"q": f'title:"{w["title"][:200]}"', "limit": 1},
                         headers={"Authorization": f"Bearer {os.environ['core_api_key']}"}, timeout=60)
        hits = r.json().get("results", []) if r.status_code == 200 else []
        if hits and hits[0].get("downloadUrl"):
            route, url = "CORE", hits[0]["downloadUrl"]
        time.sleep(1)
    # An SSRN page is only a place to try by hand, not a copy in hand: the route
    # stays "none found" so the versions search, inbox and Altero still pick it up.
    if route == "none found" and (w.get("doi") or "").startswith("10.2139/ssrn"):
        w["try_first"] = f"SSRN (free account): https://doi.org/{w['doi']}"
    w["access_route"], w["oa_url"] = route, url
with open(f"{D}/included.jsonl", "w") as f:
    for w in works:
        f.write(json.dumps(w) + "\n")
from collections import Counter
print(Counter(w["access_route"].split(" (")[0] for w in works))
