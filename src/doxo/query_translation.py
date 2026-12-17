"""One query line, in the form each **Source** is asked with.

A `[queries.<name>]` block of search.toml may hold a single `query` line, and doxo translates it
into the three strings the sources take: `boolean` for OpenAlex and CORE, `plain` for Semantic
Scholar and Crossref, `arxiv` for arXiv. search_definition asks for them, and asks `openalex_request` how far
a `title:` reaches: that is where OpenAlex's question is settled, and not at the request. Nothing here reads a
file, makes a request or prints.

The line is a Boolean query: words, `"quoted phrases"`, `AND`, `OR` and `NOT` in upper case alone,
brackets to group, and two terms with nothing between them meaning AND. `title:` right before a word, a
phrase or a bracketed group limits it to titles: `title:"equity research" LLM` wants the phrase in the title
and the word anywhere. arXiv and CORE are asked for titles where the line says so; OpenAlex is when every
term of the line is limited, and is asked for plain words when only some are, since its search cannot mix
the two, which `title_scope` says so the stage can tell the researcher. Semantic Scholar and Crossref have no
title field, so they are asked the words as they are. `NOT` excludes what follows
it from what precedes it, so it needs the words to keep before it: `a NOT b` and `a AND NOT b` are
the same query, and both leave `b` out of what Semantic Scholar is asked. `forms` is the entry point
a stage takes the three strings from, and the only one: reading a new shape off the line means
changing how it is parsed inside this module, never how it is asked for. A line that cannot be read
raises QueryError naming what is wrong and where, so the stage stops naming the query instead of
asking a source a query doxo did not mean.
"""

FORMS = ("boolean", "plain", "arxiv")  # the names search.toml uses for the same three strings

OPERATORS = {"AND": "and", "OR": "or", "NOT": "not"}  # upper case only, so `a or b` searches for "or"
TERMS = ("word", "phrase", "open", "title")  # what an operator, or a bare juxtaposition, has to be followed by
FOLLOWERS = TERMS + ("and", "not")  # what carries on an AND-chain
OPERAND = "a word, a phrase or a bracket"
TITLE = "title:"  # lower case only, like the operators; it limits the one term it is written against


class QueryError(ValueError):
    """A query line doxo cannot translate. Raised before any request, so it costs no API quota."""


def forms(query):
    """The three strings one query line gives the sources, under the names of FORMS."""
    tree = _parse(query)
    return {"boolean": _render(tree, "boolean"), "plain": " ".join(_keywords(tree)),
            "arxiv": _render(tree, "arxiv")}


def title_scope(line):
    """(`all`, `some` or `none`, the line without its `title:` prefixes): how many of its terms are limited.

    A line doxo cannot read has no scope: it comes back as `none` and as it was, for the **Source** to ask.
    """
    try:
        tree = _parse(line)
    except QueryError:
        return "none", line
    scoped = {limited for _, limited in _leaves(tree)}
    return ("all" if scoped == {True} else "some" if True in scoped else "none"), _render(tree, "bare")


def openalex_request(boolean, hand_written):
    """(`all`, `some` or `none`, the string) OpenAlex is asked: a title filter, plain words, or a search as it stands.

    A translated string says what it limits through `title_scope`. A string a researcher wrote by hand is read
    as it always was, and only by OpenAlex: one starting with `title:` is a title search of the rest of it
    verbatim, whether or not doxo can read it, and no other is touched, so a `title:` inside it is CORE's field.

    A translated string asked as a title filter gives up its commas, because that text is a filter *value*.
    OpenAlex keeps a comma inside a search filter's text only until the next filter starts right after it,
    something shaped `,name:value` (help.openalex.org/api/filtering), and that is what it did here:
    `title.search:cancer,has_fulltext:true` answers 830816 works where `title.search:cancer` answers 1741944,
    and `title.search:cancer,bogus_filter:>5` is a 400 naming `bogus_filter`. Encoding the comma as `%2C` does
    not help, which the same page says outright. A space asks what the comma asked
    wherever the comma was not starting a filter -- `new york,ny` and `new york ny` are 2852 works each,
    `machine,learning` and `machine learning` 525457 -- so the substitution costs the search nothing and takes
    away the one way query text could add a filter the researcher never asked for. A quoted comma cannot split
    (`"new york,bogus_filter:>5"` answers instead of failing) and goes the same way, so the value has one rule.
    The hand-written string keeps its commas, which is what reading it verbatim means, and CORE keeps them:
    only OpenAlex's filter value is at issue. OpenAlex's own `search=`, which is where a `some` or `none` scope
    goes, keeps them too -- measured inert, `cancer,has_fulltext:true` and `cancer has_fulltext:true` both
    answer 0 -- so the same phrase can carry a comma down one path and lose it down the other, by that reason
    and not by accident.
    """
    if hand_written:
        return ("all", boolean[len(TITLE):]) if boolean.startswith(TITLE) else ("none", boolean)
    scope, bare = title_scope(boolean)
    if scope == "none":
        return scope, boolean
    if scope == "all":
        bare = bare.replace(", ", " ").replace(",", " ")
    return scope, bare


def _parse(line):
    """The tree of the query, of ("word" | "phrase" | "group" | "and" | "or" | "not", ...) nodes."""
    tokens = _tokens(line)
    if not tokens:
        raise QueryError("the query is empty")
    try:
        tree, rest = _alternation(tokens, 0)
    except RecursionError:
        raise QueryError("the brackets are nested deeper than doxo can read") from None
    if rest < len(tokens):
        raise QueryError(f'"{tokens[rest][1]}" at character {tokens[rest][2] + 1} has no "(" before it')
    return tree


def _tokens(line):
    """(kind, text, character) for every word, phrase, bracket and operator of the line, in order."""
    found, i = [], 0
    while i < len(line):
        if line[i].isspace():
            i += 1
        elif line[i] in "()":
            found.append(("open" if line[i] == "(" else "close", line[i], i))
            i += 1
        elif line[i] == '"':
            end = line.find('"', i + 1)
            if end < 0:
                raise QueryError(f'the quotation opened at character {i + 1} is never closed')
            found.append(("phrase", line[i + 1:end], i))
            i = end + 1
        elif line.startswith(TITLE, i):
            found.append(("title", TITLE, i))
            i += len(TITLE)
        else:
            word = line[i:_word_end(line, i)]
            found.append((OPERATORS.get(word, "word"), word, i))
            i += len(word)
    return found


def _word_end(line, start):
    """Where the word begun at `start` ends: at the next space, quote or bracket."""
    i = start
    while i < len(line) and not line[i].isspace() and line[i] not in '()"':
        i += 1
    return i


def _alternation(tokens, i):
    """An `OR`-chain of conjunctions from token i, and where to carry on reading."""
    node, i = _conjunction(tokens, i, None)
    while i < len(tokens) and tokens[i][0] == "or":
        right, i = _conjunction(tokens, i + 1, tokens[i])
        node = ("or", node, right)
    return node, i


def _conjunction(tokens, i, after):
    """An `AND`-chain of terms and groups from token i, and where to carry on reading.

    Two terms with nothing between them are one AND the researcher left unwritten. `NOT` joins a term
    to the terms it excludes, with or without an `AND` in front of it, and always needs something on
    its left, which is why an `OR` and a bracket are the ends of the chain. `after` is the operator
    that demanded this chain, when one came just before it.
    """
    node, i = _primary(tokens, i, after)
    while i < len(tokens) and tokens[i][0] in FOLLOWERS:
        kind = tokens[i][0]
        if kind in TERMS:
            operand, i = _primary(tokens, i, None)
            node = ("and", node, operand, False)
            continue
        following = tokens[i + 1][0] if i + 1 < len(tokens) else None
        and_not = kind == "and" and following == "not"
        operator = i + 1 if and_not else i
        operand, i = _primary(tokens, operator + 1, tokens[operator])
        node = ("not", node, operand, and_not) if and_not or kind == "not" else ("and", node, operand, True)
    return node, i


def _primary(tokens, i, after):
    """The next word, phrase or bracketed group from token i, and where to carry on reading."""
    if i >= len(tokens):
        raise QueryError(_hanging(after) if after else f"the query ends where {OPERAND} was expected")
    kind, text, at = tokens[i]
    if kind == "title":
        return _title(tokens, i)
    if kind == "word":
        return ("word", text), i + 1
    if kind == "phrase":
        if not text.strip():
            raise QueryError(f'the phrase quoted at character {at + 1} is empty')
        return ("phrase", text), i + 1
    if kind == "open":
        return _group(tokens, i)
    if kind == "not":
        raise QueryError(f'"NOT" at character {at + 1} excludes nothing: write the words to keep before it')
    if after:
        raise QueryError(_hanging(after))
    if kind == "close":
        raise QueryError(f'")" at character {at + 1} has no "(" before it')
    raise QueryError(f'"{text}" at character {at + 1} comes before any words to keep')


def _title(tokens, i):
    """The term limited to titles by the `title:` at token i, and where to carry on reading."""
    at = tokens[i][2]
    following = tokens[i + 1] if i + 1 < len(tokens) else None
    if following is None or following[2] != at + len(TITLE) or following[0] not in ("word", "phrase", "open"):
        raise QueryError(f'"{TITLE}" at character {at + 1} must be followed at once by a word, a phrase or a bracket')
    inner, j = _primary(tokens, i + 1, None)
    return ("title", inner), j


def _group(tokens, i):
    """The bracketed group begun at token i, and where to carry on reading."""
    at = tokens[i][2]
    if i + 1 >= len(tokens):
        raise QueryError(f'the bracket opened at character {at + 1} is never closed')
    if tokens[i + 1][0] == "close":
        raise QueryError(f'the bracket opened at character {at + 1} holds nothing')
    node, j = _alternation(tokens, i + 1)
    if j >= len(tokens) or tokens[j][0] != "close":
        raise QueryError(f'the bracket opened at character {at + 1} is never closed')
    return ("group", node), j + 1


def _hanging(operator):
    """The line naming the operator left with nothing to join."""
    return f'"{operator[1]}" at character {operator[2] + 1} is not followed by {OPERAND}'


def _render(node, form):
    """The node as query text: as written for the Boolean sources, in arXiv's fields for `arxiv`, with no field at all for `bare`.

    An explicit stack rather than recursion: a chain of a thousand synonyms builds a tree a thousand
    deep, and a researcher's synonym list can be that long. Nesting is the only thing that branches a
    tree the other way, and its depth is the brackets the researcher wrote.
    """
    parts, stack = [], [(node, False)]
    while stack:
        item = stack.pop()
        if isinstance(item, str):  # an operator between two sides, or the ")" that closes a group
            parts.append(item)
            continue
        item, limited = item
        kind = item[0]
        if kind in ("word", "phrase"):
            parts.append(_term(item, form, limited))
        elif kind == "title":
            stack.append((item[1], True))
        elif kind == "group":
            parts.append("(")
            stack.extend((")", (item[1], limited)))
        else:
            stack.extend(((item[2], limited), _joiner(item, form), (item[1], limited)))
    return "".join(parts)


def _leaves(node):
    """(word or phrase, whether a `title:` limits it) for every one of the tree's terms."""
    found, stack = [], [(node, False)]
    while stack:
        item, limited = stack.pop()
        kind = item[0]
        if kind in ("word", "phrase"):
            found.append((item, limited))
        elif kind == "title":
            stack.append((item[1], True))
        elif kind in ("and", "or", "not"):
            stack.extend(((item[2], limited), (item[1], limited)))
        else:
            stack.append((item[1], limited))
    return found


def _term(node, form, limited):
    """One word or quoted phrase, as that form spells a term; `bare` is the line with no field written."""
    prefix = ("ti:" if limited else "all:") if form == "arxiv" else ("title:" if limited and form == "boolean" else "")
    return f"{prefix}{node[1]}" if node[0] == "word" else f'{prefix}"{node[1]}"'


def _joiner(node, form):
    """The text between the two sides of one operator, in that form's syntax.

    arXiv takes no NOT and spells an exclusion ANDNOT. An AND the researcher left unwritten stays the
    single space they wrote, and becomes an AND where a source needs the operator named.
    """
    kind = node[0]
    if kind == "or":
        return " OR "
    if kind == "not":
        return " ANDNOT " if form == "arxiv" else (" AND NOT " if node[3] else " NOT ")
    return " " if form != "arxiv" and not node[3] else " AND "


def _keywords(node):
    """The words and quoted phrases doxo asks a keyword **Source** for, a NOT's exclusions left out.

    Stacked for the same reason as _render, and read left to right, which is the order the researcher
    wrote them in.
    """
    kept, stack = [], [node]
    while stack:
        item = stack.pop()
        kind = item[0]
        if kind in ("word", "phrase"):
            kept.append(f'"{item[1]}"' if kind == "phrase" else item[1])
        elif kind in ("and", "or"):
            stack.extend((item[2], item[1]))
        else:  # a group is only brackets round its own text, and a NOT keeps its left and drops its right
            stack.append(item[1])
    return kept
