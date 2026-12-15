"""One function per source: its base URL and its key, on top of `source_fetch`.

Each adds the base URL and the key, asks the credentials module for the key when the request is made, and
passes everything else through. The caller keeps its own path, parameters and escaping, and chooses
`fetch` or `require` as `request`.
"""
import re

from doxo.credentials import credential
from doxo.source_fetch import Failed, fetch, require
from doxo.work_identity import norm_doi, unversioned


def _required(name, value):
    """`value`, which the caller looked up by the same literal `name`, or a KeyError if it is None.
    The name is written twice on purpose: tests/test_credentials.py finds the variables a source needs by
    the literal name in the lookup call, and a name built at run time would be invisible to it."""
    if value is None:
        raise KeyError(name)
    return value


def semantic_scholar(path, *, params=None, headers=None, body=None, request=fetch):
    """Ask Semantic Scholar for `path`, which starts after the host. The `x-api-key` header is sent only
    when semantic_scholar_api_key is set and not empty."""
    key = credential("semantic_scholar_api_key")
    if key:
        headers = {**(headers or {}), "x-api-key": key}
    return request("https://api.semanticscholar.org/" + path, params=params, headers=headers, body=body)


def semantic_scholar_has_key():
    """Whether a Semantic Scholar request will carry a key. A stage asks so it can say it had none: the
    anonymous pool answers without one, so the lookups go out either way."""
    return bool(credential("semantic_scholar_api_key"))


def crossref(path, *, params=None, request=fetch):
    """Ask Crossref for `path`, which starts after the host. The `mailto` parameter is the
    crossref_mailto variable, added beside the caller's params; unset, it is a KeyError, as every caller
    has the variable checked before it asks."""
    params = {**(params or {}), "mailto": _required("crossref_mailto", credential("crossref_mailto"))}
    return request("https://api.crossref.org/" + path, params=params)


def core(path, *, params=None, request=fetch):
    """Ask CORE for `path`, which starts after the host. The core_api_key variable is sent as a bearer
    token; unset, it is a KeyError, as every caller has the key checked before it asks."""
    key = _required("core_api_key", credential("core_api_key"))
    return request("https://api.core.ac.uk/" + path, params=params, headers={"Authorization": f"Bearer {key}"})


def core_has_key():
    """Whether a CORE request will carry a key. `doxo search` asks so it can skip CORE rather than stop the
    whole Search for a key the researcher never set."""
    return credential("core_api_key") is not None


def unpaywall(path, *, request=fetch):
    """Ask Unpaywall for `path`, which starts after the host. The unpaywall_email variable is sent as the
    `email` parameter; unset, it is a KeyError, as every caller has the key checked before it asks."""
    email = _required("unpaywall_email", credential("unpaywall_email"))
    return request("https://api.unpaywall.org/" + path, params={"email": email})


def openalex(path, *, params=None, request=fetch):
    """Ask OpenAlex for `path`, which starts after the host. The openalex_api_key variable is sent as the
    `api_key` parameter; unset, it is a KeyError, as every caller has the key checked before it asks."""
    key = _required("openalex_api_key", credential("openalex_api_key"))
    return request("https://api.openalex.org/" + path, params={**(params or {}), "api_key": key})


def openalex_has_key():
    """Whether an OpenAlex request will carry a key. `doxo search` asks so it can skip OpenAlex rather than
    stop the whole Search for a key the researcher never set. A variable set to nothing is a key, the way
    `_required` and every preflight have always read it."""
    return credential("openalex_api_key") is not None


def serpapi(params, *, request=require):
    """Ask SerpAPI's Google Scholar engine for `params` and give the answer as a dict. The serpapi_key
    variable is sent as `api_key`; unset, it is a KeyError, as every caller has the key checked before it
    asks. SerpAPI can report a failure inside a 200 answer: that raises Failed, except "no results", which
    arrives the same way and is an answer with no `organic_results`. Each call is one SerpAPI credit."""
    key = _required("serpapi_key", credential("serpapi_key"))
    answer = request("https://serpapi.com/search.json",
                     params={**params, "engine": "google_scholar", "api_key": key}).json()
    if answer.get("error") and "returned any results" not in answer["error"]:
        raise Failed("SerpAPI", "error answer")
    return answer


def serpapi_has_key():
    """Whether a SerpAPI request will carry a key. `doxo search` asks so it can skip Google Scholar rather
    than stop the whole Search for a key the researcher never set."""
    return credential("serpapi_key") is not None


def arxiv(params, *, request=fetch):
    """Ask the arXiv API for `params`. It has no key."""
    return request("https://export.arxiv.org/api/query", params=params)


_ATOM = {"a": "http://www.w3.org/2005/Atom", "o": "http://a9.com/-/spec/opensearch/1.1/"}


def arxiv_total(feed):
    """The number of results the arXiv feed reports, as the text it gave, or None."""
    return feed.findtext("o:totalResults", namespaces=_ATOM)


def arxiv_entries(feed):
    """The entries of an arXiv Atom feed (the root `Response.atom()` gives) as dicts of `arxiv` (the ID
    without its version, new-style or old-style such as `hep-th/9901001`), `title`, `abstract`, `year`,
    `authors` and `doi`."""
    return [{
        "arxiv": unversioned(re.sub(r".*/abs/", "", e.findtext("a:id", namespaces=_ATOM))),
        "title": " ".join(e.findtext("a:title", namespaces=_ATOM).split()),
        "abstract": " ".join(e.findtext("a:summary", namespaces=_ATOM).split()),
        "year": int(e.findtext("a:published", namespaces=_ATOM)[:4]),
        "authors": [a.findtext("a:name", namespaces=_ATOM) for a in e.findall("a:author", _ATOM)],
        "doi": norm_doi(e.findtext("{http://arxiv.org/schemas/atom}doi")),
    } for e in feed.findall("a:entry", _ATOM)]
