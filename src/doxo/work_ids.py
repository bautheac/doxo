"""Which IDs name one Work, which of them is its First ID, and which row speaks.

A row marked `merged_into` and the row it names are one work, so a work's IDs form a chain ending at
its First ID. The searches of a review share one set of IDs (docs/adr/0002), so the marks of every
search are read together, and every chain is resolved once, when the object is built.

Both answers about rows are here, and neither reads a value: `one_per_work` keeps the row of the First
ID, else the earliest handed, and `one_per_id` keeps the last row handed for each ID. Reading nothing of
a row but its ID is why they sit together rather than with the fields they unlock, which the caller reads
for itself. What the order handed to them *means* is `doxo search_files`'s rule, and stays there. It never
writes a file. `doxo check` does not use this (docs/adr/0001).
"""
from doxo.search_files import rows_with_ids, searches


class WorkIds:
    """The `merged_into` marks of a Review, each one resolved to the First ID it leads to."""

    def __init__(self, marks):
        """`marks` is {ID: the ID it was merged_into}; a chain is followed here, and only here.

        What is kept is the whole resolved map, in the order it was read: every marked ID and the
        First ID it points to, which is more than `first` asks and less than a row is. Marks that
        lead back to where they started end there rather than circling, as a hand edit makes them.
        """
        self.marks = {}  # ID -> its First ID
        for wid in marks:
            end, seen = wid, set()
            while end in marks and end not in seen:
                seen.add(end)
                end = marks[end]
            self.marks[wid] = end

    @classmethod
    def of(cls, search):
        """The marks of every row of every Search of the Review that `search` is a folder of."""
        return cls({r["id"]: r["merged_into"] for s in searches(search) for _, r in rows_with_ids(s)
                    if r.get("merged_into")})

    def first(self, wid):
        """The ID wid was merged into, through any chain, or wid itself."""
        return self.marks.get(wid, wid)

    def one_per_work(self, rows):
        """One row for each Work, in the order given: the row of the First ID when it is here, else the
        earliest of that Work's rows. A row needs nothing but its ID. It settles the Work and not the row
        of an ID, so two rows that carry one ID both come back; `one_per_id` gives the one of them that
        speaks (bautheac/doxo#141)."""
        chosen = {}  # the Work's First ID -> the ID of its row here
        for row in rows:
            first = self.first(row["id"])
            if first not in chosen or row["id"] == first:
                chosen[first] = row["id"]
        kept = set(chosen.values())
        return [row for row in rows if row["id"] in kept]

    def ids_of(self, wid):
        """Every ID that names wid's Work, in the order to try them: wid, its First ID, then the other
        IDs of that Work in the order their marks were read, none of them twice. The order decides
        which copy of a Work a caller finds, so it is the reading order of the marks, never a sort."""
        first = self.first(wid)
        every = (wid, first, *(i for i, end in self.marks.items() if end == first))
        return list(dict.fromkeys(every))

    def alias_among(self, candidates, wid):
        """Among `candidates`, the ID that names wid's Work: wid, else its First ID, else the lowest of
        them. None when none of them names it."""
        first = self.first(wid)
        return min((i for i in candidates if self.first(i) == first),
                   key=lambda i: (i != wid, i != first, i), default=None)

    def marked(self):
        """Every ID that carries a mark and every ID a mark leads to: the IDs one of which had better
        not name two works. A copy, so the caller may add to it."""
        return set(self.marks) | set(self.marks.values())


def one_per_id(rows):
    """{ID: the row that speaks for it} — the last of the rows handed for each ID.

    A **Search** writes one file of works per stage, so an ID a later stage found again has a row in each of
    them, and the row of the later file speaks for its fields: the title typed in `hand.jsonl` is the one
    `doxo add` copies into the **Shortlist** row it writes, and a snowball round resolves a seed by that work's
    row of the latest round it had reached. Three stages folded this dict out of `doxo search_files`'s rows
    themselves, so the rule was a comment and no name (bautheac/doxo#141, the order settled in
    bautheac/doxo#138).

    Which position wins is decided here; what the positions mean is `doxo search_files`'s rule. So the order is
    the caller's, as it is for `one_per_work`: handed rows in the order `work_rows` yields them, the later stage
    speaks, and handed them in another order it does not.

    A row carrying no ID is left out, as `doxo expand` already left it out: an ID is the only way a stage names
    a work, so a row without one answers for nothing.
    """
    return {r["id"]: r for r in rows if r.get("id")}
