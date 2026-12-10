#!/usr/bin/env python3
"""Appends to included.jsonl the works that the later screens marked "inc" and it lacks.

Reads decisions from screening-rescreen.txt and screening-extra.txt, and metadata from
works.jsonl (W ids), snowball-*.jsonl (S ids), hand.jsonl (H ids) and expand.jsonl (E ids). Existing rows are
never changed. Access routes are looked up with lit_access.py on the new rows alone, so
that it cannot overwrite routes already recorded.

Usage:
  sops exec-env /srv/repos/homelab/secrets/research.sops.yaml \
    'python3 scripts/lit_add.py <search dir>'
"""
import glob, html, json, os, subprocess, sys, tempfile

D = sys.argv[1]
KEEP = ["title", "year", "doi", "arxiv", "openalex", "venue", "authors", "abstract", "retracted"]


def clean(v):  # Crossref titles and abstracts carry HTML entities
    return " ".join(html.unescape(v).split()) if isinstance(v, str) else v


def rows(path):
    return [json.loads(l) for l in open(path)]


meta = {}
for path in [f"{D}/works.jsonl", *sorted(glob.glob(f"{D}/snowball-*.jsonl")), f"{D}/hand.jsonl", f"{D}/expand.jsonl"]:
    meta.update({r["id"]: r for r in rows(path)})

wanted = {}
for name in ("screening-rescreen.txt", "screening-extra.txt"):
    for line in open(f"{D}/{name}"):
        p = line.split()
        if len(p) >= 3 and p[1] == "inc":
            wid = f"W{int(p[0]):04d}" if p[0].isdigit() else p[0]
            wanted[wid] = (p[2], name)

have = {w["id"] for w in rows(f"{D}/included.jsonl")}
new = [{"id": wid, "status": "inc", "code": code, **{k: clean(meta[wid].get(k)) for k in KEEP},
        "note": f"Added after the first run ({name})."}
       for wid, (code, name) in wanted.items() if wid not in have]
if not new:
    sys.exit("nothing to add")

with tempfile.TemporaryDirectory() as tmp:
    with open(f"{tmp}/included.jsonl", "w") as f:
        f.writelines(json.dumps(w) + "\n" for w in new)
    subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "lit_access.py"), tmp], check=True)
    new = rows(f"{tmp}/included.jsonl")

for w in new:  # a hand record may already name its open copy
    if w["access_route"] == "none found" and meta[w["id"]].get("oa_url"):
        w["access_route"], w["oa_url"] = meta[w["id"]]["access_route"], meta[w["id"]]["oa_url"]
with open(f"{D}/included.jsonl", "a") as f:
    f.writelines(json.dumps(w) + "\n" for w in new)
print("added", len(new))
