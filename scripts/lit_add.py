#!/usr/bin/env python3
"""Adds to included.jsonl the works that the screens marked "inc" or "unres" and it lacks,
creating the file for a new search. A work marked "exc" gets no row. A screen may spell
"unres" as "unc". An unresolved work's code is "-", whatever follows the decision.

Reads decisions from screening_decisions.txt, screening-snowball-*.txt, screening-rescreen.txt
and screening-extra.txt, in that order: a later line on a work replaces an earlier one.
screening-second.txt is the agreement sample and is not read. Metadata comes from works.jsonl
(W ids), snowball-*.jsonl (S ids), hand.jsonl (H ids) and expand.jsonl (E ids). A search
need not have all of these files. Existing rows are never changed. A decision on a work
marked merged_into another counts for the first, which alone gets a row (if only another
search has the first, the row keeps the ID screened). Where the IDs of one
work were screened differently, "inc" wins over "unres" and that over "exc", whatever the order,
and the difference is printed. So is a work that these screens and another search's
shortlist disagree on excluding: it counts as included if any search includes it.
Access routes are looked up for the new rows alone, as lit_access.py does it.
A lookup that still fails after retries stops the run and adds nothing.

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_add.py <search dir>'
"""
import glob, json, os, sys

from shared import shortlist
from shared.kept_rows import RANK, first_of, merged_ids, work_id
from shared.open_copy import look_up
from shared.source_fetch import stop_unwritten

D = sys.argv[1]
LATER = ("screening-rescreen.txt", "screening-extra.txt")  # rows from these say so in a note


def lines(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return f.readlines()


meta = {}
for path in [f"{D}/works.jsonl", *sorted(glob.glob(f"{D}/snowball-*.jsonl")), f"{D}/hand.jsonl", f"{D}/expand.jsonl"]:
    meta.update({r["id"]: r for r in map(json.loads, lines(path))})

snowball = sorted(os.path.basename(p) for p in glob.glob(f"{D}/screening-snowball-*.txt"))
decisions = {}  # work id -> (decision, code, file)
for name in ("screening_decisions.txt", *snowball, *LATER):
    for line in lines(f"{D}/{name}"):
        p = line.split()
        if len(p) >= 2 and not line.startswith("#"):
            wid = work_id(p[0])
            decision, code = p[1], p[2] if len(p) > 2 else None
            if decision in ("unc", "unres"):  # a note may follow where the code would be
                decision, code = "unres", "-"
            decisions[wid] = (decision, code, name)

# IDs marked as one work give it one decision. Between them "inc" wins over "unres" and
# that over "exc", which on a second ID often only says "duplicate".
merged = merged_ids(D)
judged = {}  # the work's first id -> (the id screened, its decision)
for wid, said in decisions.items():
    first = first_of(merged, wid)
    other = judged.get(first)
    wins = not other or RANK.get(said[0], 0) >= RANK.get(other[1][0], 0)
    if other and other[1][0] != said[0]:
        print(f"{other[0]} and {wid} are one work, screened {other[1][0]} and {said[0]}: "
              f"taken as {said[0] if wins else other[1][0]}")
    if wins:
        judged[first] = (wid, said)

have = {first_of(merged, wid) for wid in shortlist.ids(D)}
elsewhere = shortlist.judged_elsewhere(D)
for wid, (screened, (decision, _, _)) in judged.items():
    if wid in have:
        continue
    for name, status in elsewhere.get(wid, []):
        if decision == "exc" and status != "exc":
            print(f"{screened}: {status} in {name}, excluded here: it counts as {status}")
        elif decision in ("inc", "unres") and status == "exc":
            print(f"{screened}: excluded in {name}, {decision} here: it counts as {decision}")
# The first ID of a work may be one that only another search has: the row then takes the ID screened.
new = [shortlist.new_row(rid, decision, code, meta[rid], f"Added after the first run ({name})." if name in LATER else None)
       for wid, (screened, (decision, code, name)) in judged.items() if decision in ("inc", "unres") and wid not in have
       for rid in [wid if wid in meta else screened]]
if not new:
    sys.exit("nothing to add")
uncoded = [w["id"] for w in new if not w["code"]]
if uncoded:
    sys.exit(f"{shortlist.path(D)} not written: no code on the decision for {' '.join(uncoded)}")

routes = shortlist.routes_elsewhere(D)
for w in new:
    other = routes.get(first_of(merged, w["id"]))
    if other:
        shortlist.stop_on_clash(D, {w["id"], other["id"]})
        shortlist.take_route(w, other)
        continue
    with stop_unwritten(shortlist.path(D), on=w["id"]):
        look_up(w)
    # a hand record may already name its open copy
    if w["access_route"] == "none found" and meta[w["id"]].get("oa_url"):
        w["access_route"], w["oa_url"] = meta[w["id"]]["access_route"], meta[w["id"]]["oa_url"]
shortlist.add(D, new)
print("added", len(new))
