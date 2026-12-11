"""Run a whole stage offline, with the network faked.

serve(request) answers every request a stage makes and returns a Response. It may
raise OSError to stand for a dropped connection. urllib, which every stage uses, is
faked below its redirect and error handling, so those run for real. Importing
`requests` fails, so that it cannot reach the live network. A stage's subprocesses
are not reached.

pypdf is stood in for too: a fake PDF is b"%PDF\n" followed by the text of its one page.
"""
import contextlib, email.message, io, json, os, pathlib, runpy, sys, tempfile, time, types, unittest
import urllib.parse, urllib.request, urllib.response
from unittest import mock

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
# Distinct values, so a test can assert that none is ever printed.
ENV = {name: f"SECRET-{name}" for name in (
    "openalex_api_key", "semantic_scholar_api_key", "core_api_key", "serpapi_key",
    "crossref_mailto", "unpaywall_email")}


class Request:
    """url has no query string; params holds it, as strings. body is bytes or None."""

    def __init__(self, method, url, headers=None, body=None):
        parts = urllib.parse.urlsplit(url)
        self.method, self.body, self.headers = method.upper(), body, dict(headers or {})
        self.url = urllib.parse.urlunsplit(parts._replace(query=""))
        self.params = dict(urllib.parse.parse_qsl(parts.query))


class Response:
    """A dict or list body is sent as JSON."""

    def __init__(self, body="", status=200, headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        self.content = body.encode() if isinstance(body, str) else body
        self.status_code, self.headers = status, headers or {}


def offline(request):
    raise AssertionError(f"unexpected request to {request.url}")


class PdfReader:
    def __init__(self, stream):
        text = stream.read().decode().split("\n", 1)[1]
        self.pages = [types.SimpleNamespace(extract_text=lambda: text)]


def run(script, args, serve):
    """Run scripts/<script> and return what it printed."""
    def urllib_open(handler, req):
        answer = serve(Request(req.get_method(), req.full_url, headers=dict(req.header_items()), body=req.data))
        headers = email.message.Message()
        for name, value in answer.headers.items():
            headers[name] = value
        raw = urllib.response.addinfourl(io.BytesIO(answer.content), headers, req.full_url, answer.status_code)
        raw.msg = ""
        return raw

    pypdf = types.ModuleType("pypdf")
    pypdf.PdfReader = PdfReader
    printed = io.StringIO()
    # patch.dict also forgets the modules a run imports, so each run starts afresh.
    with mock.patch.dict(sys.modules, {"requests": None, "pypdf": pypdf}), mock.patch.dict(os.environ, ENV), \
         mock.patch.object(urllib.request.HTTPSHandler, "https_open", urllib_open), \
         mock.patch.object(urllib.request.HTTPHandler, "http_open", urllib_open), \
         mock.patch.object(sys, "argv", [script, *args]), mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]), \
         mock.patch.object(time, "sleep"), contextlib.redirect_stdout(printed):
        runpy.run_path(str(SCRIPTS / script), run_name="__main__")
    return printed.getvalue()


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def work(wid, **extra):
    """An included work, as a row of included.jsonl."""
    return {"id": wid, "status": "inc", "code": "I1", "title": f"Title of {wid}", "year": 2025,
            "authors": ["Ada Lovelace"], "doi": f"10.1/{wid.lower()}", "arxiv": None, **extra}


class SearchDir(unittest.TestCase):
    """A throwaway search folder in self.dir."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)

    def assert_stops(self, script, args, serve, path, *named):
        """The stage exits, leaves path as it was and names what failed, without keys."""
        before = path.read_text() if path.exists() else None
        with self.assertRaises(SystemExit) as stopped:
            run(script, args, serve)
        self.assertEqual(path.read_text() if path.exists() else None, before)
        message = str(stopped.exception.code)
        for expected in (*named, path.name, "not written"):
            self.assertIn(expected, message)
        for secret in ENV.values():
            self.assertNotIn(secret, message)
