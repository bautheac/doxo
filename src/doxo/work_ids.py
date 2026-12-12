"""Which IDs name one Work, and which of them is its First ID.

A row marked `merged_into` and the row it names are one work, so a work's IDs form a chain ending at
its First ID. The searches of a review share one set of IDs (docs/adr/0002), so the marks of every
search are read together, and every chain is resolved once, when the object is built.

Deciding which ID names a work is all this module does. It never chooses which of a work's rows
speaks for it, which is `doxo kept_rows` and `doxo shortlist`, and it never writes a file.
`doxo check` does not use this (docs/adr/0001).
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

    def ids_of(self, wid):
        """Every ID that names wid's Work, in the order to try them: wid, its First ID, then the other
        IDs of that Work in the order their marks were read, none of them twice. The order decides
        which copy of a Work a caller finds, so it is the reading order of the marks, never a sort."""
        first = self.first(wid)
        every = (wid, first, *(i for i, end in self.marks.items() if end == first))
        return list(dict.fromkeys(every))
