"""The rows of a file of works that a rerun adds to: works.jsonl, snowball-<round>.jsonl, expand.jsonl.

A work's ID is permanent (docs/adr/0002), so a row is never removed and its number never
given again. What is stored wins, since it may be a repair made by hand: a run fills the
blanks, adds to the provenance and prints where what it found differs. When two rows turn
out to be one work, both stay and the later is marked "merged_into" the first.
lit_check.py does not use this (docs/adr/0001).
"""
import glob
import json
import os
import re

from shared.safe_write import write_jsonl
from shared.work_identity import arxiv_in_doi, norm_doi, title_key, unversioned

# How a value is compared with the stored one, where spelling alone is no difference.
COMPARED_AS = {"doi": norm_doi, "arxiv": unversioned}
COUNTS = ("cited_by",)  # these move on their own: say how many differ, not each one


def identifiers(r):
    """The keys that make two descriptions one work: DOI, arXiv ID and a title long enough to tell."""
    doi, arxiv = norm_doi(r.get("doi")), r.get("arxiv")
    if arxiv_in_doi(doi):
        arxiv, doi = arxiv or arxiv_in_doi(doi), None
    title = title_key(r.get("title"))
    return ([f"doi:{doi}"] if doi else []) + ([f"arxiv:{unversioned(arxiv)}"] if arxiv else []) + \
        ([f"title:{title}"] if len(title) > 25 else [])


def source_ids(r):
    """The IDs the sources give. They still find a row whose title or DOI was repaired."""
    return [f"{name}:{r[name]}" for name in ("openalex", "s2") if r.get(name)]


def blank(value):
    return value is None or value == "" or value == []


def number(wid):
    return int(re.search(r"\d+$", wid)[0])


def first_of(merged, wid):
    """The ID that wid was merged into, through any chain, or wid itself."""
    seen = set()
    while wid in merged and wid not in seen:
        seen.add(wid)
        wid = merged[wid]
    return wid


def merged_ids(search):
    """{ID: the ID it was merged into} over every file of the search."""
    merged = {}
    for path in sorted(glob.glob(f"{search}/*.jsonl")):
        with open(path) as f:
            merged.update({r["id"]: r["merged_into"] for r in map(json.loads, f) if r.get("merged_into")})
    return {wid: first_of(merged, wid) for wid in merged}


class Kept:
    """The rows of one file, found again by their keys.

    id_form makes a new ID from its number, keys_of gives the keys of a row and
    provenance names the list field that says how a work was found.
    """

    def __init__(self, path, id_form, keys_of, provenance):
        self.path, self.id_form, self.keys_of, self.provenance = path, id_form, keys_of, provenance
        self.rows, self.by_id, self.by_key = [], {}, {}
        self.moved = dict.fromkeys(COUNTS, 0)
        if os.path.exists(path):
            with open(path) as f:
                for line in f:
                    self._hold(json.loads(line))
        self.last = max((number(i) for i in self.by_id), default=0)

    def _hold(self, row):
        self.rows.append(row)
        self.by_id[row["id"]] = row
        for key in self.keys_of(row):
            self.by_key.setdefault(key, []).append(row)

    def matching(self, keys):
        """The works holding any of keys, earliest first. A row merged into another of
        this file answers for that one."""
        merged = {r["id"]: r["merged_into"] for r in self.rows if r.get("merged_into") in self.by_id}
        ids = {first_of(merged, r["id"]) for k in keys for r in self.by_key.get(k, [])}
        return [self.by_id[i] for i in sorted(ids, key=number)]

    def one_work(self, matches):
        """The first of matches. The others are the same work: mark them merged into it."""
        first, *later = matches
        for row in later:
            if row.get("merged_into"):  # marked by hand as a work of another file
                continue
            row["merged_into"] = first["id"]
            self._add_provenance(first, row.get(self.provenance))
            print(f"{row['id']} is the same work as {first['id']}: both kept, {row['id']} marked merged_into")
        return first

    def new(self, row):
        """Hold row under the next free number, and give it that ID."""
        self.last += 1
        row["id"] = self.id_form.format(self.last)
        self._hold(row)
        return row

    def _add_provenance(self, row, found):
        held = row.get(self.provenance) or []
        row[self.provenance] = held + [x for x in found or [] if x not in held]

    def fill(self, row, found):
        """Bring what a run found into a stored row, without replacing anything stored."""
        for field, value in found.items():
            if field == self.provenance:
                self._add_provenance(row, value)
            elif blank(value):
                continue
            elif blank(row.get(field)):
                row[field] = value
            else:
                same = COMPARED_AS.get(field, lambda v: v)
                if same(value) == same(row[field]):
                    continue
                if field in COUNTS:
                    self.moved[field] += 1
                else:
                    print(f"{row['id']} {field}: kept {short(row[field])}, found {short(value)}")

    def write(self):
        for field, n in self.moved.items():
            if n:
                print(f"{field} differs on {n} works: the stored values are kept")
        write_jsonl(self.path, self.rows)


def short(value):
    text = repr(value)
    return text if len(text) <= 120 else f"{text[:117]}..."
