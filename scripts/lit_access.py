#!/usr/bin/env python3
"""Stage 5: find a legal open-access copy for each included work (Unpaywall, then arXiv, then CORE).

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_access.py <search dir>'
Adds access_route and oa_url to included.jsonl. Only rows with no route or "none found" are
looked up, and never an excluded work or a row merged into another's; the rest are left as
they are. A work for which another search records a route takes that one, with no lookup.
A lookup that still fails after retries stops the run before included.jsonl is written.
"""
import sys
from collections import Counter

from shared import shortlist
from shared.kept_rows import first_of, merged_ids
from shared.open_copy import look_up
from shared.source_fetch import stop_unwritten

D = sys.argv[1]
works = shortlist.read(D)
looked_at = {w["id"] for w in shortlist.one_per_work(D)}
merged, elsewhere = merged_ids(D), shortlist.routes_elsewhere(D)
for w in works:
    if w["id"] not in looked_at or shortlist.excluded(w) or shortlist.has_route(w):  # settled, perhaps by hand
        continue
    other = elsewhere.get(first_of(merged, w["id"]))
    if other:
        shortlist.stop_on_clash(D, {w["id"], other["id"]})
        shortlist.take_route(w, other)
        continue
    with stop_unwritten(shortlist.path(D), on=w["id"]):
        look_up(w)
shortlist.write(D, works)
print(Counter(w["access_route"].split(" (")[0] for w in works if w.get("access_route")))
