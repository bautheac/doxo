#!/usr/bin/env python3
"""Stage 5: find a legal open-access copy for each included work (Unpaywall, then arXiv, then CORE).

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_access.py <search dir>'
Adds access_route and oa_url to included.jsonl. Only rows with no route or "none found" are
looked up; the rest are left as they are.
A lookup that still fails after retries stops the run before included.jsonl is written.
"""
import json, sys
from collections import Counter

from shared.open_copy import look_up
from shared.source_fetch import Failed

D = sys.argv[1]
with open(f"{D}/included.jsonl") as f:
    works = [json.loads(l) for l in f]
for w in works:
    if w.get("access_route") not in (None, "none found"):  # settled, perhaps by hand
        continue
    try:
        look_up(w)
    except Failed as e:
        sys.exit(f"{e} on {w['id']}; {D}/included.jsonl not written")
with open(f"{D}/included.jsonl", "w") as f:
    for w in works:
        f.write(json.dumps(w) + "\n")
print(Counter(w["access_route"].split(" (")[0] for w in works))
