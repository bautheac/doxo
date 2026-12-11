#!/usr/bin/env python3
"""Compare the second screening sample with the first screen.

Usage: python3 scripts/lit_agreement.py <search dir>
Reads screening-second.txt, title_pass.txt, screening_decisions.txt and the
[agreement] table of search.toml, which says how the sample was drawn. Prints
percentage agreement and Cohen's kappa for the title and abstract screens, then
every disagreement. The title sample is every sampled title: some drawn from the
first screen's exclusions and some from its passes.
"""
import json, random, sys

from shared import search_definition

D = sys.argv[1]
SAMPLE = search_definition.read(D, "agreement")["agreement"]
wid = lambda n: f"W{int(n):04d}" if n.isdigit() else n  # a work another search numbered keeps its ID


def rows(name):
    return [l.split() for l in open(f"{D}/{name}") if l.strip() and not l.startswith("#")]


def kappa(pairs):
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    labels = {x for p in pairs for x in p}
    pe = sum(sum(a == l for a, _ in pairs) * sum(b == l for _, b in pairs) for l in labels) / n ** 2
    return po, (po - pe) / (1 - pe)


second = rows("screening-second.txt")
title_keep = {wid(n) for r in second if r[0] == "title" for n in r[1:]}
abstract2 = {wid(r[0]): r[1:] for r in second if r[0] != "title"}
first_title = {wid(n) for n in open(f"{D}/title_pass.txt").read().split()}
first_abs = {wid(r[0]): r[1:] for r in rows("screening_decisions.txt")}

# Rows marked merged_into stay in: they were works when the sample was drawn.
works = {w["id"] for w in map(json.loads, open(f"{D}/works.jsonl"))}
# IDs already visible to the second screener were not sampled.
seen = set(SAMPLE["already_seen"])
rng = random.Random(SAMPLE["random_seed"])
passed = sorted(first_title - seen)
rng.sample(passed, SAMPLE["abstract"])  # the abstract sample was drawn first
sample = rng.sample(sorted(works - first_title - seen), SAMPLE["title_excluded"]) + rng.sample(passed, SAMPLE["title_passed"])

title = [(i in first_title, i in title_keep) for i in sample]
po, k = kappa(title)
print(f"title: n={len(title)} agreement={po:.1%} kappa={k:.2f}")
for i, (a, b) in zip(sample, title):
    if a != b:
        print(f"  {i} first={'pass' if a else 'drop'} second={'pass' if b else 'drop'}")

both = [(first_abs[i][0], d[0]) for i, d in abstract2.items()]
po, k = kappa(both)
print(f"abstract: n={len(both)} agreement={po:.1%} kappa={k:.2f}")
firm = [(a, b) for a, b in both if "unc" not in (a, b)]
po, k = kappa(firm)
print(f"abstract, both decided: n={len(firm)} agreement={po:.1%} kappa={k:.2f}")
for i, d in abstract2.items():
    if first_abs[i][0] != d[0]:
        print(f"  {i} first={' '.join(first_abs[i])} second={' '.join(d)}")
