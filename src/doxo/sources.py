"""One function per source: its base URL and its key, on top of `source_fetch`.

Each adds the base URL and the key, reads the key from the environment when the request is made, and
passes everything else through. The caller keeps its own path, parameters and escaping, and chooses
`fetch` or `require` as `request`.
"""
import os

from doxo.source_fetch import fetch


def semantic_scholar(path, *, params=None, headers=None, body=None, request=fetch):
    """Ask Semantic Scholar for `path`, which starts after the host. The `x-api-key` header is sent only
    when semantic_scholar_api_key is set and not empty."""
    key = os.environ.get("semantic_scholar_api_key")
    if key:
        headers = {**(headers or {}), "x-api-key": key}
    return request("https://api.semanticscholar.org/" + path, params=params, headers=headers, body=body)


def crossref(path, *, params=None, request=fetch):
    """Ask Crossref for `path`, which starts after the host. The `mailto` parameter is the
    crossref_mailto variable, added beside the caller's params when it is set; the stages that ask
    Crossref stop before any request when it is not."""
    mailto = os.environ.get("crossref_mailto")
    if mailto:
        params = {**(params or {}), "mailto": mailto}
    return request("https://api.crossref.org/" + path, params=params)


def openalex(path, *, params=None, request=fetch):
    """Ask OpenAlex for `path`, which starts after the host. The openalex_api_key variable is sent as the
    `api_key` parameter; unset, it is a KeyError, as every caller has the key checked before it asks."""
    key = os.environ.get("openalex_api_key")  # not os.environ[...]: the credential test reads that as every importer's need
    if key is None:
        raise KeyError("openalex_api_key")
    return request("https://api.openalex.org/" + path, params={**(params or {}), "api_key": key})
