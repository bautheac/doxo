"""Run a whole stage offline, with the network faked.

serve(request) answers every request a stage makes and returns a Response. It may
raise OSError to stand for a dropped connection. urllib, which every stage uses, is
faked below its redirect and error handling, so those run for real. Importing
`requests` fails, so that it cannot reach the live network. A stage's subprocesses
are not reached.

pypdf is stood in for too: a fake PDF is b"%PDF\n" followed by the text of its one page.
Anything else is unreadable. Library is an in-memory Zotero library for `doxo sync`.

run_doxo(argv, cwd, serve, stdin) runs the `doxo` command in this process, from a folder of the test's
choosing, and returns what it printed and its exit code. It installs the offline world with
faked(serve). `stdin` is the text the researcher types or pipes, for the one command that reads it.
Each run drops every `doxo` module first, so a stage's modules are fresh; a name this file's importer
bound at module scope (`from doxo.library import MARKER`) is the pre-run copy, not the one the stage
uses, so patch a stage attribute or assert a stage exception through the module, not that name.
throwaway_review(case, ...) builds the throwaway Review those runs work on.
assert_stopped(case, argv, cwd, path, serve, *named) is the assertion they share: a run that stopped
left that file untouched, said why in one line, and printed no key. credentials_home(*lines) holds a
folder for the one credentials file doxo reads, so a run never reads or writes this machine's own.
"""
import atexit, collections, contextlib, email.message, hashlib, importlib, io, json, os, pathlib, shutil, sys, tempfile, time, types
import urllib.parse, urllib.request, urllib.response
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFINITION = pathlib.Path(__file__).parent / "fixtures/search.toml"
# Distinct values, so a test can assert that none is ever printed.
ENV = {name: f"SECRET-{name}" for name in (
    "openalex_api_key", "semantic_scholar_api_key", "core_api_key", "serpapi_key",
    "crossref_mailto", "unpaywall_email", "zotero_api_key", "zotero_user_id")}
# Not the default: `zotero_api_url` is set here to the self-hosted case, so a run that ignores it and asks
# api.zotero.org anyway is caught by every library test at once. The default is pinned on purpose in
# tests/test_library_sync.py.
ENV["zotero_api_url"] = "https://library.example"

# Where a faked run looks for a credentials file. doxo reads one through XDG_CONFIG_HOME (ADR 0007), so a run
# must never reach the folder this machine really uses: an empty throwaway folder means "no file" for a plain
# run, and a test that wants a file calls credentials_home below (bautheac/doxo#158).
#
# The name is kept out of ENV on purpose: every value in ENV is one a test asserts was never printed, and a
# stop line about a credentials file is allowed -- and needs -- to name the file it could not read.
NO_CREDENTIALS = tempfile.TemporaryDirectory(prefix="doxo-no-credentials-")
# Removed at exit, before the finalizer runs: left to it, the folder is cleaned up during interpreter shutdown
# with a ResourceWarning no gate sees (bautheac/doxo#269).
atexit.register(NO_CREDENTIALS.cleanup)
CONFIG_HOME = [None]  # what the runs inside name as their config folder, or None for the throwaway one


@contextlib.contextmanager
def credentials_home(*lines, xdg=True):
    """Hold a credentials file for the runs inside, and yield its path: `doxo/credentials.toml` in it.

    `faked` points XDG_CONFIG_HOME at that folder for the block, so a test writes a key and reads it back
    without touching this machine's own config. One `line` is one line of the file, written as given; with
    none, the folder is there and the file is not. `xdg=False` sets the name empty instead, which is the unset
    case: doxo then reads `~/.config/doxo/credentials.toml`, and the test stands in for HOME itself. The
    folder is deleted on the way out.
    """
    home = pathlib.Path(tempfile.mkdtemp(prefix="doxo-credentials-"))
    (home / "doxo").mkdir()
    file = home / "doxo" / "credentials.toml"
    if lines:
        file.write_text("".join(f"{line}\n" for line in lines))
    held, CONFIG_HOME[0] = CONFIG_HOME[0], (str(home) if xdg else "")
    try:
        yield file
    finally:
        CONFIG_HOME[0] = held
        shutil.rmtree(home, ignore_errors=True)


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
    """An in-memory Zotero library, as far as `doxo sync` uses it. items maps each key to that item's data.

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
        path = request.url.split(f"/users/{ENV['zotero_user_id']}", 1)[-1]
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


Run = collections.namedtuple("Run", "printed code")


@contextlib.contextmanager
def faked(serve, stderr=False):
    """Install the offline world for the code inside, and yield the buffer it prints into.

    Every urllib request asks `serve` for an answer, `requests` cannot be imported, pypdf is the
    fake reader, `time.sleep` costs nothing, and the credential variables hold values a test can
    assert are never printed. XDG_CONFIG_HOME names an empty folder, so a run reads no credentials file
    unless the test made one with credentials_home. With `stderr`, error output joins the transcript, as it
    does on a terminal. Each use starts afresh: patch.dict forgets the modules the run imported.
    """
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
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(printed))
        if stderr:
            stack.enter_context(contextlib.redirect_stderr(printed))
        stack.enter_context(mock.patch.dict(sys.modules, {"requests": None, "pypdf": pypdf}))
        # `doxo` itself goes too: a package imported before the run keeps the submodules of an earlier run as
        # attributes, and `from doxo import x` reads those before sys.modules, so two stages could hold two
        # copies of one module and a stage's `except Failed` would miss another's (bautheac/doxo#201).
        for name in [n for n in sys.modules if n == "doxo" or n.startswith("doxo.")]:
            del sys.modules[name]
        # A run reads a credentials file through XDG_CONFIG_HOME, so the overlay always names a folder: the
        # one credentials_home set up, or an empty throwaway one (bautheac/doxo#158).
        overlay = dict(ENV, XDG_CONFIG_HOME=NO_CREDENTIALS.name if CONFIG_HOME[0] is None else CONFIG_HOME[0])
        stack.enter_context(mock.patch.dict(os.environ, overlay))
        stack.enter_context(mock.patch.object(urllib.request.HTTPSHandler, "https_open", urllib_open))
        stack.enter_context(mock.patch.object(urllib.request.HTTPHandler, "http_open", urllib_open))
        stack.enter_context(mock.patch.object(time, "sleep"))
        yield printed


@contextlib.contextmanager
def chdir(path):
    """Work in `path` for the code inside, then go back. None leaves the folder alone."""
    if path is None:
        yield
        return
    came_from = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(came_from)


# The size of the terminal a run prints its help at, whatever launched the suite. argparse wraps to the
# terminal in front of it: COLUMNS and LINES first, then the standard output's tty, and 80x24 when there is
# no terminal at all, which is what a CI runner has. That is the width these help assertions were written
# against; a 42-column shell failed eleven of them on an untouched tree while CI stayed green on the code.
HELP_SIZE = {"COLUMNS": "80", "LINES": "24"}


def run_doxo(argv, cwd=None, serve=offline, stdin=""):
    """Run the `doxo` command in this process, and return what it printed and its exit code.

    argv is the words after the command name; cwd is the folder the researcher runs from, inside
    the Review. A stage that stops with `sys.exit("why")` gives code 1 and that message in the
    transcript, as it does on a terminal; an exception still escapes, so a request `serve` has no
    answer for fails the test. The help comes back at HELP_SIZE, so it does not depend on the width
    of the shell that ran the suite; the variables go back as they were with the rest of the fake.

    `stdin` is what the researcher gives the command: a string is the text (one line, for the command that
    reads a credential -- bautheac/doxo#159), anything else is installed as the stream itself, and the default
    is an empty input. Every run gets its own standard input rather than this machine's, so a test can never
    wait on the terminal that launched the suite, `stdin=None` is a shut descriptor rather than an empty one,
    and an object of the test's making can answer `isatty` when a run has to be proved on a terminal.
    """
    incoming = io.StringIO(stdin) if isinstance(stdin, str) else stdin
    with faked(serve, stderr=True) as printed, mock.patch.dict(os.environ, HELP_SIZE), \
            mock.patch.object(sys, "stdin", incoming):
        code = 0
        with chdir(cwd):
            try:
                importlib.import_module("doxo.cli").main(list(argv))
            except SystemExit as stopped:
                if isinstance(stopped.code, int):
                    code = stopped.code
                elif stopped.code is None:
                    code = 0
                else:
                    print(stopped.code, file=sys.stderr)
                    code = 1
    return Run(printed.getvalue(), code)


def assert_stopped(case, argv, cwd, path, serve, *named, stdin=""):
    """Prove that a run stopped: exit 1, that file as it was, one line saying why, and no key printed.

    The shape every stage's "a request that survives retries writes nothing" test needs. Six of them had
    written it out again for themselves, differing only in which file they snapshotted and how they reached
    the stage, so this is that shape once: `argv` the words after the command name, `cwd` the folder the
    researcher stands in, `path` the committed file the stage must leave alone, and `named` the words its
    line has to carry (the source, the status). The file's own name and "not written" are wanted always,
    because that is how a stage says which file it spared. `stdin` is the text the run reads, for a command
    that takes its value that way rather than from the command line.
    """
    before = path.read_text() if path.exists() else None

    printed, code = run_doxo(argv, cwd, serve, stdin)

    case.assertEqual(code, 1, printed)
    case.assertEqual(path.read_text() if path.exists() else None, before, f"{path.name} was written")
    for expected in (*named, path.name, "not written"):
        case.assertIn(expected, printed)
    for secret in ENV.values():
        case.assertNotIn(secret, printed)


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def work(wid, **extra):
    """An included work, as a row of included.jsonl."""
    return {"id": wid, "status": "inc", "code": "I1", "title": f"Title of {wid}", "year": 2025,
            "authors": ["Ada Lovelace"], "doi": f"10.1/{wid.lower()}", "arxiv": None, **extra}


# The fields of a Review config, as the reference's example Review has them.
# Paths are relative to doxo.toml, so the Review works wherever it is cloned.
REVIEW_CONFIG = {"format": 1, "searches": "docs/research",
                 "bibliography": "docs/research/references.bib", "collection": "Digital Financial Analyst"}


def review_toml(fields):
    """The text of doxo.toml: one `name = value` line each. JSON quotes strings as TOML does."""
    lines = []
    for name, value in fields.items():
        if isinstance(value, bool):
            value = "true" if value else "false"
        elif isinstance(value, (str, list)):
            value = json.dumps(value)
        elif not isinstance(value, int):
            raise TypeError(f"doxo.toml holds no {name} = {value!r}")
        lines.append(f"{name} = {value}")
    return "".join(f"{line}\n" for line in lines)


class Review:
    """A throwaway Review on disk: its doxo.toml, its searches folder, its Search folders.

    The paths are this Review's, absolute for the test to work in; doxo.toml keeps them relative
    to itself, as doxo reads them. `fields` are the fields the file holds, or None when there is no
    file. A field left out still counts as its default here, so a test knows where the folders are.
    """

    def __init__(self, root, fields):
        self.root = root
        self.config = root / "doxo.toml"
        self.fields = fields
        held = {**REVIEW_CONFIG, **(fields or {})}
        self.searches = root / held["searches"]
        self.bibliography = root / held["bibliography"]
        self.collection = held["collection"]
        self.format = held["format"]

    def search(self, name):
        """The folder of one Search of this Review."""
        return self.searches / name


def throwaway_review(case, *searches, no_config=False, **fields):
    """Build a throwaway Review in a folder of its own; the TestCase `case` deletes it afterwards.

    Each name in `searches` is a Search folder inside the Review's searches folder, holding a copy
    of the fixture search.toml, so each Search is defined as the current one is.

    doxo.toml holds REVIEW_CONFIG, unless a keyword says otherwise: another format (`format=2`), a
    field left out (`collection=None`), a field doxo does not know (`collection_name="Test"`), a
    searches folder of another name (`searches="papers"`), or no file at all (`no_config=True`).
    """
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    root = pathlib.Path(tmp.name, "review")
    root.mkdir()
    written = {name: value for name, value in {**REVIEW_CONFIG, **fields}.items() if value is not None}
    review = Review(root, None if no_config else written)
    if not no_config:
        review.config.write_text(review_toml(written))
    review.searches.mkdir(parents=True)
    review.bibliography.parent.mkdir(parents=True, exist_ok=True)
    for name in searches:
        folder = review.search(name)
        folder.mkdir()
        shutil.copy(DEFINITION, folder)
    return review

