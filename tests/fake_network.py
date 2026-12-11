"""Run a whole stage offline, with the network faked.

serve(request) answers every request a stage makes and returns a Response. It may
raise OSError to stand for a dropped connection. urllib, which every stage uses, is
faked below its redirect and error handling, so those run for real. Importing
`requests` fails, so that it cannot reach the live network. A stage's subprocesses
are not reached.

pypdf is stood in for too: a fake PDF is b"%PDF\n" followed by the text of its one page.
Anything else is unreadable. Library is an in-memory Altero for lit_altero.py.
"""
import contextlib, email.message, hashlib, io, json, os, pathlib, runpy, shutil, sys, tempfile, time, types, unittest
import urllib.parse, urllib.request, urllib.response
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
DEFINITION = pathlib.Path(__file__).parent / "fixtures/search.toml"
# Distinct values, so a test can assert that none is ever printed.
ENV = {name: f"SECRET-{name}" for name in (
    "openalex_api_key", "semantic_scholar_api_key", "core_api_key", "serpapi_key",
    "crossref_mailto", "unpaywall_email", "altero_api_key", "altero_user_id")}
ENV["altero_api_url"] = "https://library.example"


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
    def __init__(self, source):  # a stream or a path, as pypdf takes both
        blob = source.read() if hasattr(source, "read") else pathlib.Path(source).read_bytes()
        if not blob.startswith(b"%PDF\n"):
            raise ValueError("not a PDF")
        text = blob.decode().split("\n", 1)[1]
        self.pages = [types.SimpleNamespace(extract_text=lambda: text)]


class Library:
    """An in-memory Altero, as far as lit_altero.py uses it. items maps each key to that item's data.

    Listings are paged as Zotero pages them: 25 unless limit asks for more, never over 100.
    A PUT replaces the item and is refused (412) if the item changed since the version it names.
    A file reaches an item in three requests: authorise, send the bytes, register. Only
    registering gives the item its md5.
    """

    STORAGE = "https://files.example/upload/"

    def __init__(self, *items):
        self.collections, self.items = {}, {}
        self.versions, self.version = {}, 0
        self.files, self.uploads = {}, {}  # md5 -> bytes, upload key -> [item key, md5, bytes]
        for data in items:
            self.add_item(data)

    def add_item(self, data):
        key = f"K{len(self.items) + 1}"
        self.put(key, data)
        return key

    def put(self, key, data):
        self.version += 1
        self.items[key], self.versions[key] = data, self.version

    def add_collection(self, name):
        key = f"C{len(self.collections) + 1}"
        self.collections[key] = name
        return key

    def page(self, request, rows):
        start, limit = int(request.params.get("start", 0)), int(request.params.get("limit", 25))
        return Response(rows[start:start + min(limit, 100)])

    def listing(self, request, wanted):
        return self.page(request, [
            {"key": k, "version": self.versions[k], "data": {**d, "key": k, "version": self.versions[k]}}
            for k, d in self.items.items() if wanted(d)])

    def __call__(self, request):
        if request.url.startswith(self.STORAGE):
            self.uploads[request.url[len(self.STORAGE):]][2] = request.body[1:-1]  # between prefix and suffix
            return Response("", 201)
        path = request.url.split(f"/users/{ENV['altero_user_id']}", 1)[-1]
        parts, post = path.strip("/").split("/"), request.method == "POST"
        if path == "/collections":
            if post:
                key = self.add_collection(json.loads(request.body)[0]["name"])
                return Response({"successful": {"0": {"key": key}}})
            return self.page(request, [{"key": k, "data": {"name": n}} for k, n in self.collections.items()])
        if path.endswith("/items/top"):
            return self.listing(request, lambda d: not d.get("parentItem") and parts[1] in d.get("collections", []))
        if path == "/items" and post:
            new = [self.add_item(d) for d in json.loads(request.body)]
            return Response({"successful": {str(n): {"key": k} for n, k in enumerate(new)}})
        if path.endswith("/children"):
            return self.listing(request, lambda d: d.get("parentItem") == parts[1])
        if path.endswith("/file") and post:
            return self.upload(parts[1], dict(urllib.parse.parse_qsl(request.body.decode())))
        if request.method == "PUT":
            named = {k.lower(): v for k, v in request.headers.items()}.get("if-unmodified-since-version")
            if named is None:
                return Response("no version named", 428)
            if int(named) < self.versions[parts[1]]:
                return Response("item has changed", 412)
            self.put(parts[1], {k: v for k, v in json.loads(request.body).items() if k not in ("key", "version")})
            return Response("", 204)
        raise AssertionError(f"unexpected library request: {request.method} {path}")

    def upload(self, key, form):
        """Authorise an upload to the item, or register one that arrived."""
        data = self.items[key]
        if data.get("linkMode") not in ("imported_file", "imported_url"):
            return Response("not a stored file", 400)
        if "upload" in form:
            item, md5, blob = self.uploads.pop(form["upload"])
            if item != key or blob is None or hashlib.md5(blob).hexdigest() != md5:
                return Response("upload does not match", 412)
            self.files[md5] = blob
            self.put(key, {**data, "md5": md5})
            return Response("", 204)
        if data.get("md5"):
            return Response("item has a file", 412)
        if form["md5"] in self.files:
            self.put(key, {**data, "md5": form["md5"]})
            return Response({"exists": 1})
        upload = f"U{len(self.uploads) + 1}"
        self.uploads[upload] = [key, form["md5"], None]
        return Response({"url": self.STORAGE + upload, "contentType": "multipart/form-data; boundary=b",
                         "prefix": "<", "suffix": ">", "uploadKey": upload})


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
    """A throwaway search folder in self.dir, defined as the current search is."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Folders named search-* beside it are searches too, so it gets a parent of its own.
        self.dir = pathlib.Path(tmp.name, "search-under-test")
        self.dir.mkdir()
        shutil.copy(DEFINITION, self.dir)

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
