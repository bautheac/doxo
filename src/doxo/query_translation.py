"""One query line, in the form each **Source** is asked with.

A `[queries.<name>]` block of search.toml may hold a single `query` line, and doxo translates it
into the three strings the sources take: `boolean` for OpenAlex and CORE, `plain` for Semantic
Scholar and Crossref, `arxiv` for arXiv. search_definition asks for them; nothing here reads a
file, makes a request or prints.

`forms` is the entry point a stage takes the three strings from, and the only one: reading an
operator or a quoted phrase off the line means changing how the line is parsed inside this module,
never how it is asked for. A line that cannot be read raises QueryError, so the stage stops naming
the query instead of asking a source a query doxo did not mean.
"""

FORMS = ("boolean", "plain", "arxiv")  # the names search.toml uses for the same three strings


class QueryError(ValueError):
    """A query line doxo cannot translate. Raised before any request, so it costs no API quota."""


def forms(query):
    """The three strings one query line gives the sources, under the names of FORMS."""
    words = _words(query)
    if not words:
        raise QueryError("the query is empty")
    boolean = " ".join(words)
    return {"boolean": boolean, "plain": boolean, "arxiv": " AND ".join(f"all:{word}" for word in words)}


def _words(query):
    """The words of the line, in the order the researcher wrote them."""
    return query.split()
