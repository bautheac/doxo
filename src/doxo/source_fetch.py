"""Requests to sources, with one retry and throttle rule and three outcomes.

    answered    fetch() returns an Answer
    not found   fetch() returns None (HTTP 404)
    failed      fetch() raises Failed

A failure is never an empty answer. The calling stage chooses to stop, skip or
log; one that does nothing stops before it writes. A Failed names the source and
status only, never a URL, parameter or header, which can hold a key. A redirect
to another host, or off HTTPS, takes none of the caller's headers with it.
"""
import contextlib
import http.client
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# host: (name, seconds to wait after each request to it)
SOURCES = {
    "api.crossref.org": ("Crossref", 0.2),
    "api.openalex.org": ("OpenAlex", 0.2),
    "api.semanticscholar.org": ("Semantic Scholar", 2.5),
    "api.unpaywall.org": ("Unpaywall", 0.2),
    "api.core.ac.uk": ("CORE", 2),
    "export.arxiv.org": ("arXiv", 3),
    "serpapi.com": ("SerpAPI", 0),
}
ATTEMPTS = 6  # for 429, 5xx and dropped connections; waits 5, 10, 20, 40, 80 s


class Failed(Exception):
    """status is an HTTP status, or words for what else went wrong."""

    def __init__(self, source, status):
        self.source, self.status = source, status
        # True if asking again could go better: no HTTP answer, 429 or a server error.
        self.transient = not isinstance(status, int) or status == 429 or status >= 500
        super().__init__(f"{source} failed: {f'HTTP {status}' if isinstance(status, int) else status}")


class TooLarge(Exception):
    """The body is longer than the limit given to fetch. size is the length the server stated, or None."""

    def __init__(self, size):
        self.size = size
        super().__init__("download over the size limit")


@contextlib.contextmanager
def stop_unwritten(path, on=None):
    """For a stage that stops on a Failed: exit saying what failed, on what, and that path was not written."""
    try:
        yield
    except Failed as e:
        sys.exit(f"{e}{f' on {on}' if on else ''}; {path} not written")


class Answer:
    def __init__(self, source, content):
        self.source, self.content = source, content

    @property
    def text(self):
        return self.content.decode("utf-8", "replace")

    def json(self):
        try:
            return json.loads(self.content)
        except ValueError:
            raise Failed(self.source, "unreadable answer") from None

    def atom(self):
        """The root of an Atom feed, which is what arXiv answers with."""
        try:
            root = ET.fromstring(self.content)
        except ET.ParseError:
            root = None
        if root is None or root.tag != "{http://www.w3.org/2005/Atom}feed":
            raise Failed(self.source, "unreadable answer")
        return root


class Redirects(urllib.request.HTTPRedirectHandler):
    """urllib would send Authorization and x-api-key on to whatever host a redirect names."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        old, to = (urllib.parse.urlsplit(u)[:2] for u in (req.full_url, newurl))
        if new and old != to:
            new.headers = {k: v for k, v in new.headers.items() if k == "User-agent"}
        return new


_opener = urllib.request.build_opener(Redirects)


def in_path(identifier):
    """An identifier made safe to put in a URL's path: a "#" or "?" in a DOI would end the path early."""
    return urllib.parse.quote(identifier, safe="/:;,()@!$&'*+=")


def check(url):
    """Raise ValueError for a link that no request could be made to, such as a relative one."""
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port  # raises if the port is not a number
        if parts.scheme in ("http", "https") and parts.hostname and parts.hostname.encode("idna"):
            return
    except ValueError:
        pass
    raise ValueError("bad url")  # without the URL, which can hold a key


def source_and_pause(url):
    """(name of the source at url, seconds to wait after a request to it)"""
    host = urllib.parse.urlsplit(url).hostname
    return SOURCES.get(host, (host, 0))


def require(url, **request):
    """fetch() for a request that has no honest "not found": there a 404 is a failure."""
    answer = fetch(url, **request)
    if answer is None:
        raise Failed(source_and_pause(url)[0], 404)
    return answer


def fetch(url, *, params=None, headers=None, body=None, opener=None, retry=True, limit=None):
    """GET url, or POST body to it as JSON.

    opener replaces the default, e.g. to refuse some redirects; build it on a
    subclass of Redirects, so that headers are still dropped. What its handlers
    raise, other than urllib's errors, reaches the caller. retry=False tries once,
    for a link where there are others to try. limit caps the bytes accepted: a longer body raises TooLarge. A url that
    is not an absolute HTTP link raises ValueError: nothing was asked, so it has no
    outcome.
    """
    check(url)
    source, pause = source_and_pause(url)
    url = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%")  # download links can hold spaces
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {"User-Agent": "lit-search/1.0", **(headers or {})}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    for attempt in range(ATTEMPTS if retry else 1):
        if attempt:
            time.sleep(5 * 2 ** (attempt - 1))
        try:
            with (opener or _opener).open(urllib.request.Request(url, data, headers), timeout=90) as r:
                length = r.headers.get("Content-Length", "")
                wanted = int(length) if length.isdigit() else 0
                if limit is not None and wanted > limit:
                    raise TooLarge(wanted)
                content = r.read(None if limit is None else limit + 1)
                if limit is not None and len(content) > limit:
                    raise TooLarge(wanted or None)
                # read() returns a body that was cut short without raising.
                if len(content) < wanted:
                    raise http.client.IncompleteRead(content)
        except urllib.error.HTTPError as e:
            status = e.code
            e.close()
        except (OSError, http.client.HTTPException) as e:
            status = type(getattr(e, "reason", e)).__name__
        except ValueError:  # urllib's message would quote the URL or header
            raise Failed(source, "request could not be sent") from None
        else:
            time.sleep(pause)
            return Answer(source, content)
        time.sleep(pause)
        if status == 404:
            return None
        failure = Failed(source, status)
        if not failure.transient:
            break
    raise failure
