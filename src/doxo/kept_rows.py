"""The rows of a file of works that a rerun adds to: works.jsonl, snowball-<round>.jsonl, expand.jsonl.

A work's ID is permanent, so a row is never removed and its number never given again.
What is stored wins, since it may be a repair made by hand: a run fills the blanks, adds
to the provenance and prints where what it found differs. When two rows turn out to be one
work, both stay and the later is marked "merged_into" the first.

The searches in the folders beside this one share its IDs (docs/adr/0002). A work that
only another search holds comes into this file under the ID it has there, with what is
stored of it there, and a new work takes the next number that no search has used. The
files of other searches are only read. Within one search, a work that another of its files
holds gets a second ID, and link_to_other_files marks the new row merged_into the earlier
one, so that the two IDs name one work.

A DOI, arXiv ID or source ID is evidence that two descriptions are one work. A title is
weak evidence: it finds a row only where no identifier both carry differs, and it never
marks two rows as one. For a work that only another search holds it is weaker still, and
same_title_elsewhere asks more of it.
`doxo check` does not use this (docs/adr/0001).
"""
import glob
import itertools
import json
import os
import re
from typing import NamedTuple

from doxo.safe_write import write_jsonl
from doxo.work_identity import arxiv_in_doi, norm_doi, surnames, title_key, unversioned

# What a work brings with it from another search. Counts and provenance are this run's own.
FROM_ELSEWHERE = ("title", "year", "doi", "arxiv", "openalex", "s2", "venue", "type", "authors", "abstract",
                  "retracted")
# Where one work has several shortlist rows or screens, the status of the highest rank speaks.
RANK = {"inc": 2, "unres": 1, "exc": 0}

# How a value is compared with the stored one, where spelling alone is no difference.
COMPARED_AS = {"doi": norm_doi, "arxiv": unversioned}
COUNTS = ("cited_by",)  # these move on their own: say how many differ, not each one


def doi_keys(r):
    """The DOI and arXiv ID, as keys. An arXiv DOI counts as the arXiv ID it repeats."""
    doi, arxiv = norm_doi(r.get("doi")), r.get("arxiv")
    if arxiv_in_doi(doi):
        arxiv, doi = arxiv or arxiv_in_doi(doi), None
    return ([f"doi:{doi}"] if doi else []) + ([f"arxiv:{unversioned(arxiv)}"] if arxiv else [])


def source_ids(r):
    """The IDs the sources give. They still find a row whose title or DOI was repaired."""
    return [f"{name}:{r[name]}" for name in ("openalex", "s2") if r.get(name)]


def sure_keys(r):
    return doi_keys(r) + source_ids(r)


def title_keys(r):
    """The title, as a key, if it is long enough to tell works apart."""
    title = title_key(r.get("title"))
    return [f"title:{title}"] if len(title) > 25 else []


def by_kind(records):
    """{"doi", "arxiv" or a source's name: the values of that kind among records}."""
    kinds = {}
    for key in (k for r in records for k in sure_keys(r)):
        kind, value = key.split(":", 1)
        kinds.setdefault(kind, set()).add(value)
    return kinds


def identifiers_differ(ours, theirs):
    """Whether both sets of records carry some kind of identifier and share no value of it."""
    ours, theirs = by_kind(ours), by_kind(theirs)
    return any(not ours[kind] & theirs[kind] for kind in ours.keys() & theirs.keys())


def years_of(records):
    return {r["year"] for r in records if r.get("year")}


def people_agree(records, theirs):
    """Authors, where both sides name any, must have a family name in common. Where one side
    names none, years more than one apart tell the two apart."""
    names, their_names = (set().union(*(surnames(r.get("authors")) for r in side)) for side in (records, theirs))
    if names and their_names:
        return bool(names & their_names)
    years, their_years = years_of(records), years_of(theirs)
    return not (years and their_years) or any(abs(a - b) <= 1 for a in years for b in their_years)


def same_title_elsewhere(records, theirs):
    """Whether a shared title is enough to take records and another search's records for one
    work. A short title needs the same year and no DOI or arXiv ID on either side. Authors
    and years must then pass people_agree."""
    if not any(title_keys(r) for r in records):
        if any(doi_keys(r) for r in (*records, *theirs)) or not years_of(records) & years_of(theirs):
            return False
    return people_agree(records, theirs)


def one_work_under_an_id(records, theirs):
    """Whether the rows two searches hold under one ID are one work. A shared DOI, arXiv ID or
    source ID says so. A shared title does if people_agree. A short one also needs that the
    years, where both give any, have one in common, and that the two sides do not both carry
    a DOI, or both an arXiv ID. Unlike same_title_elsewhere, which decides whether to take an
    ID, this takes what a row does not say as no evidence against."""
    if {k for r in records for k in sure_keys(r)} & {k for r in theirs for k in sure_keys(r)}:
        return True
    titles = {title_key(r.get("title")) for r in records} & {title_key(r.get("title")) for r in theirs} - {""}
    if not titles:
        return False
    if not any(title_keys({"title": t}) for t in titles):
        years, their_years = years_of(records), years_of(theirs)
        if years and their_years and not years & their_years:
            return False
        if by_kind(records).keys() & by_kind(theirs).keys() & {"doi", "arxiv"}:
            return False
    return people_agree(records, theirs)


def blank(value):
    return value is None or value == "" or value == []


def number(wid):
    return int(re.search(r"\d+$", wid)[0])


def work_id(token):
    """The ID a screen or title list names. A bare number is a W ID."""
    return f"W{int(token):04d}" if token.isdigit() else token


def first_of(merged, wid):
    """The ID that wid was merged into, through any chain, or wid itself."""
    seen = set()
    while wid in merged and wid not in seen:
        seen.add(wid)
        wid = merged[wid]
    return wid


def first_work(by_id, merged, wid):
    """The row of the work that wid was merged into, or wid's own if by_id lacks that one."""
    return by_id.get(first_of(merged, wid)) or by_id[wid]


def searches(search):
    """This search folder and the search-* folders beside it, in order of their names."""
    here = os.path.abspath(search)
    beside = glob.glob(os.path.join(glob.escape(os.path.dirname(here)), "search-*", ""))
    others = [p.rstrip(os.sep) for p in beside if p.rstrip(os.sep) != here]
    return sorted([search, *others], key=lambda p: os.path.basename(os.path.abspath(p)))


# The files of works in one search, in the order of the stages that write them.
STAGE_FILES = ("works", "snowball-", "hand", "expand")


def file_order(path):
    """Sort key of a search's files, in the order of the stages that write them."""
    name = os.path.basename(path)
    return next((i for i, s in enumerate(STAGE_FILES) if name.startswith(s)), len(STAGE_FILES)), name


def rows_with_ids(search):
    """(file, row) for every row of the search's files that has an ID."""
    for path in sorted(glob.glob(f"{glob.escape(search)}/*.jsonl"), key=file_order):
        with open(path) as f:
            for r in map(json.loads, f):
                if r.get("id"):
                    yield path, r


def merged_ids(search):
    """{ID: the ID it was merged into} over every file of every search."""
    merged = {r["id"]: r["merged_into"] for s in searches(search) for _, r in rows_with_ids(s) if r.get("merged_into")}
    return {wid: first_of(merged, wid) for wid in merged}


def clash(search, ids):
    """Why one of ids names two works, or None, as one_work_under_an_id judges. A search
    whose rows of the ID have neither an identifier nor a title says nothing."""
    held = {}  # ID -> {search folder's name: its rows there}
    for s in searches(search):
        for _, r in rows_with_ids(s):
            if r["id"] in ids and (sure_keys(r) or title_key(r.get("title"))):
                held.setdefault(r["id"], {}).setdefault(os.path.basename(os.path.abspath(s)), []).append(r)
    for wid, by_search in sorted(held.items()):
        for (a, ours), (b, theirs) in itertools.combinations(by_search.items(), 2):
            if not one_work_under_an_id(ours, theirs):
                return f"{wid} names different works in {a} and {b}"
    return None


class Place(NamedTuple):
    """Sort key of a work among those that could be reused: the lowest is taken."""

    search: str  # name of the earliest search folder that holds it
    rank: int    # minus the best RANK on that search's shortlist, 1 if it is on none
    file: tuple  # file_order of the earliest file there
    number: int  # of its first ID


class Elsewhere:
    """What the other searches hold, by work."""

    def __init__(self, search):
        merged = merged_ids(search)
        self.rows = {}    # the work's first ID -> its rows
        self.place = {}   # the work's first ID -> its Place
        self.ids = set()  # every ID in use there
        for s in searches(search):
            if s == search:
                continue
            name, held = os.path.basename(s), list(rows_with_ids(s))
            shortlisted = {}  # the work's first ID -> minus the best rank among its rows
            for _, r in held:
                if r.get("status"):
                    wid = first_of(merged, r["id"])
                    shortlisted[wid] = min(-RANK[r["status"]], shortlisted.get(wid, 0))
            for path, r in held:
                wid = first_of(merged, r["id"])
                self.ids.add(r["id"])
                self.rows.setdefault(wid, []).append(r)
                place = Place(name, shortlisted.get(wid, 1), file_order(path), number(wid))
                self.place[wid] = min(place, self.place.get(wid, place))

    def stored(self, wid):
        """The row a work comes into another search as. A shortlist row, where repairs by hand
        are likeliest, is taken before the others."""
        row = {"id": wid}
        for r in sorted(self.rows[wid], key=lambda r: "status" not in r):
            row.update({f: r[f] for f in FROM_ELSEWHERE if f in r and blank(row.get(f))})
        return row


class Kept:
    """The rows of one file, found again by their keys.

    id_form makes a new ID from its number, keys_of gives the keys of a row and
    provenance names the list field that says how a work was found. held_here is the rows
    of this search's other files whose works the stage does not list again: another
    search's work among them, by ID, by sure key or by title as by_title judges it, is
    not brought in.

    by_id and by_key also find the other searches' works, which join rows once noted or
    marked.
    """

    def __init__(self, path, id_form, keys_of, provenance, held_here=()):
        self.path, self.id_form, self.keys_of, self.provenance = path, id_form, keys_of, provenance
        self.rows, self.by_id, self.by_key = [], {}, {}
        self.waiting = {}  # ID -> a work of another search that has not joined rows
        self.only_elsewhere = set()  # IDs that only another search held when this run began
        self.noted = {}  # row ID -> the records this run has put in it
        self.titled_here = {}  # title -> the rows of held_here that have it
        self.moved = dict.fromkeys(COUNTS, 0)
        self.created = []  # the rows this run gave a new ID
        if os.path.exists(path):
            with open(path) as f:
                for line in f:
                    self._hold(json.loads(line))
        search = os.path.dirname(os.path.abspath(path))
        self.name = os.path.basename(search)
        self.elsewhere = Elsewhere(search)
        self.others = self._others(search)
        ours = re.compile(re.escape(id_form.split("{")[0]) + r"\d+")
        self.last = max((number(i) for i in {*self.by_id, *self.elsewhere.ids} if ours.fullmatch(i)), default=0)
        self._bring(held_here)

    def _others(self, search):
        """{sure key: [(file_order, ID)] over the rows of this search's other files of works}"""
        keyed = {}
        for path, r in rows_with_ids(search):
            if os.path.abspath(path) != os.path.abspath(self.path) and file_order(path)[0] < len(STAGE_FILES):
                for key in sure_keys(r):
                    keyed.setdefault(key, []).append((file_order(path), r["id"]))
        return keyed

    def _bring(self, held_here):
        """Make the other searches' works findable here."""
        def ids_and_sure_keys(rows):
            return {k for r in rows for k in (r["id"], *sure_keys(r))}

        here = ids_and_sure_keys(held_here)
        for r in held_here:
            if title_key(r.get("title")):
                self.titled_here.setdefault(title_key(r["title"]), []).append(r)
        for wid, theirs in self.elsewhere.rows.items():
            row = self.by_id.get(wid)
            if row is None:
                if here & ids_and_sure_keys(theirs) or self._titled_here(theirs, theirs):
                    continue
                row = self.by_id[wid] = self.waiting[wid] = self.elsewhere.stored(wid)
                self.only_elsewhere.add(wid)
            for r in theirs:
                self.note(row, r, joins=False)
                self._index(row, self.keys_of(r))

    def _titled_here(self, titled, records):
        """Whether a row of held_here with a title of titled is one work with records."""
        return any(not identifiers_differ([ours], records) and same_title_elsewhere([ours], records)
                   for t in {title_key(r.get("title")) for r in titled} for ours in self.titled_here.get(t, []))

    def _join_rows(self, row):
        if self.waiting.get(row["id"]) is row:
            del self.waiting[row["id"]]
            self.rows.append(row)

    def _index(self, row, keys):
        for key in keys:
            held = self.by_key.setdefault(key, [])
            if row not in held:
                held.append(row)

    def _place(self, wid):
        """Sort key: the work of the earlier search first, then the lower number."""
        if wid in self.only_elsewhere:
            return self.elsewhere.place[wid]
        here = Place(self.name, -RANK["inc"], (0, ""), number(wid))
        return min(here, self.elsewhere.place.get(wid, here))

    def _hold(self, row):
        self.rows.append(row)
        self.by_id[row["id"]] = row
        self._index(row, self.keys_of(row))

    def _merged(self):
        return {r["id"]: r["merged_into"] for r in self.rows if r.get("merged_into") in self.by_id}

    def matching(self, keys):
        """The works holding any of keys, earliest first. A row merged into another of
        this file answers for that one."""
        merged = self._merged()
        ids = {first_of(merged, r["id"]) for k in keys for r in self.by_key.get(k, [])}
        return [self.by_id[i] for i in sorted(ids, key=self._place)]

    def differs(self, work, records):
        """Whether work and records both carry some kind of identifier and share no value of it."""
        merged = self._merged()
        ids = {work["id"], *(i for i in merged if first_of(merged, i) == work["id"])}
        held = [r for wid in ids for r in (self.by_id[wid], *self.noted.get(wid, []))]
        return identifiers_differ(held, records)

    def by_title(self, keys, records, taken=()):
        """The first work not in taken that holds one of these title keys and differs from
        records in no identifier, or None. A work that only another search holds must also
        pass same_title_elsewhere. One that has not joined rows is not taken either where a
        row of held_here is one work with records by the same rules."""
        for w in self.matching(keys):
            wid = w["id"]
            if wid in taken or self.differs(w, records):
                continue
            if wid in self.only_elsewhere and not same_title_elsewhere(
                    records, [*self.elsewhere.rows[wid], *self.noted.get(wid, [])]):
                continue
            if wid in self.waiting and self._titled_here(records, records):
                continue
            return w
        return None

    def note(self, row, record, joins=True):
        """Remember that record is of this row, so its identifiers find the row from now on."""
        if joins:
            self._join_rows(row)
        self.noted.setdefault(row["id"], []).append(record)
        self._index(row, sure_keys(record))

    def join(self, keys):
        """The work holding any of keys, or None. Where several do, they are marked as one,
        so keys must be sure ones."""
        matches = self.matching(keys)
        return self.one_work(matches) if matches else None

    def works(self):
        """The rows less those merged into another of this file."""
        merged = self._merged()
        return [r for r in self.rows if r["id"] not in merged]

    def one_work(self, matches):
        """The first of matches. The others are the same work: mark them merged into it."""
        first, *later = matches
        for row in later:
            if row.get("merged_into"):  # marked by hand as a work of another file
                continue
            self._join_rows(row)
            self._mark(row, first["id"])
            self._add_provenance(first, row.get(self.provenance))
        return first

    @staticmethod
    def _mark(row, first):
        row["merged_into"] = first
        print(f"{row['id']} is the same work as {first}: both kept, {row['id']} marked merged_into")

    def new(self, row):
        """Hold row under the next free number, and give it that ID."""
        self.last += 1
        row["id"] = self.id_form.format(self.last)
        self._hold(row)
        self.created.append(row)
        return row

    def link_to_other_files(self, lookup):
        """Mark each row this run created merged_into the row of the search's other files that
        shares a DOI, arXiv ID or source ID with it or with a record noted of it: the earliest
        file's, then the lowest number. Only merged_into is set, and only on a row created in
        this run, so a rerun, which finds its rows by their keys, changes nothing.

        A row with a DOI and no arXiv ID, or the reverse, that no key finds is looked up when
        another file holds a key of the kind it lacks: lookup(its key) gives the sure keys of the
        same work that a source knows, and those are matched too. They are not written onto the row."""
        merged = self._merged()
        group = {}  # a row's ID -> the sure keys of it and of every row joined into it this run
        for row in self.created:
            keys = group.setdefault(first_of(merged, row["id"]), set())
            keys.update(k for r in (row, *self.noted.get(row["id"], [])) for k in sure_keys(r))
        for row in self.created:
            if row["id"] not in group:  # joined into another row, whose group holds its keys
                continue
            keys = group[row["id"]]
            first = self._earliest_of_others(keys)
            lacking = {"doi", "arxiv"} - {k.split(":")[0] for k in keys}
            if first is None and len(lacking) == 1:
                (kind,) = lacking
                if any(k.startswith(f"{kind}:") for k in self.others):
                    first = self._earliest_of_others(
                        {k for have in sorted(keys) if have.split(":")[0] in ("doi", "arxiv") for k in lookup(have)})
            if first:
                self._mark(row, first)

    def _earliest_of_others(self, keys):
        held = [h for k in keys for h in self.others.get(k, [])]
        return min(held)[1] if held else None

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
        shared = sum(r["id"] in self.elsewhere.ids for r in self.rows)
        if shared:
            print(f"{shared} rows have an ID that another search holds too")
        for field, n in self.moved.items():
            if n:
                print(f"{field} differs on {n} works: the stored values are kept")
        write_jsonl(self.path, self.rows)


def short(value):
    text = repr(value)
    return text if len(text) <= 120 else f"{text[:117]}..."
