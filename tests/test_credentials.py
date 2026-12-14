"""Credentials: name the variable, never a store.

doxo asks its sources with credentials it finds in two places: the environment first, then one file of the
researcher's own, outside every project (bautheac/doxo#158, ADR 0007). Not a field of doxo.toml, which is
committed with the search, and not a word on the command line. Four rules, each proved through the command
with the network faked, on a throwaway **Review**.

A stage missing a credential it needs stops before it opens or asks anything, and names it and says where to
set it: so a key never set costs one line rather than half a run and a traceback. `doxo search` asks for none
up front, and is the exception: a key never set costs it that Source alone, which tests/test_search_skips.py
proves. No run ever prints or
writes a value: the fake values are distinct strings, and none of them may appear anywhere a researcher would
paste a log. Every subcommand's --help says which credentials that stage asks with, and nothing about where
they came from: no store, no path, no tool. The file is read only for a name the environment does not hold, and an
empty value written in the file is a placeholder rather than a credential while an empty one in the
environment is a value -- said apart, so neither is silently ignored. And nothing a test runs reaches the
config folder this machine really uses: `faked` points XDG_CONFIG_HOME at a throwaway one.

The stages that ask with a key are the eight that reach a source. dedupe asks arXiv, and Semantic Scholar with
a key only where set, and inbox, agreement and check ask nothing, so they declare none and their help must
name none. `doxo search` declares none too: it asks OpenAlex and CORE with their keys, and skips the Source
whose key is missing rather than stopping the Search, so it stops for no key while its help still names the
two it sends. Each stage names its variables in ASKS_WITH, read here out of the file rather than by importing
it, and what it declares is checked against what its code actually reads: a preflight cannot quietly fall
behind a new lookup.
"""
import ast, contextlib, fcntl, importlib, io, os, pathlib, re, tempfile, threading, time, tomllib, unittest
from unittest import mock

from fake_network import (ENV, Response, assert_stopped, credentials_home, faked, offline, run_doxo,
                          throwaway_review, work, write)

SEARCH = "search-2026-12-10"
EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
# A value to plant in a credentials file, distinct from every ENV value, so a leak out of the file is as
# visible to a test as a leak out of the environment already is.
SECRET = "SECRET-not-really-a-key-4711"
DIGITS = "471147114711"
ROOT = pathlib.Path(__file__).resolve().parent.parent
PKG = ROOT / "src" / "doxo"


def home_config(home, line):
    """A stand-in home folder holding `~/.config/doxo/credentials.toml` with that line, and the file's path."""
    folder = pathlib.Path(home) / ".config" / "doxo"
    folder.mkdir(parents=True)
    path = folder / "credentials.toml"
    path.write_text(line + "\n")
    return path


def assigned(constant, source):
    """The value a module-level constant holds, read out of the file's text.

    These tests read the package rather than import it on purpose: importing a stage module pulls in
    the real pypdf, which the offline world stands in for once per run and forgets afterwards.
    """
    for node in ast.iter_child_nodes(ast.parse(source)):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == constant for t in node.targets):
            return ast.literal_eval(node.value)
    raise LookupError(f"nothing assigns {constant} at the top of that file")


def text(module):
    return (PKG / f"{module}.py").read_text()


# (subcommand, module) in stage order, taken from the command itself so a new stage is covered here too.
STAGES = [(stage, module) for stage, module, _ in assigned("STAGES", text("cli"))]

# Where a key is kept is the researcher's own business: none of these belongs in the package or its help.
STORES = ("sops", "homelab", "/srv", "exec-env", "keyring", "dotenv", "secrets", ".yaml", "vault",
          "1password", "bitwarden", "lastpass", "gpg")

# The two ways a stage reads a variable: outright (so it is needed) or with a default (so it is not).
HARD = re.compile(r"""os\.environ\[\s*['"](\w+)['"]""")
SOFT = re.compile(r"""os\.environ\.get\(\s*['"](\w+)['"]""")

# The one lookup. A stage asks for a credential by name, so this is where a need is written now.
LOOKUP = re.compile(r"""credential\(\s*['"](\w+)['"]""")
CALLED = re.compile(r"""credential\(""")

# Every way a file can reach past that lookup into the environment. The scan reads the file's text rather
# than its syntax, so it names each spelling instead of relying on the two regexes above alone.
ENVIRONMENT = re.compile(r"""os\.(?:environ|getenv)\b|\bgetenv\s*\(|(?<![\w.])environ\s*\[|import\s+environ\b""")


def tree(root):
    """Every file under root, with its bytes: what a refused run must leave untouched."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def refused(asked):
    """A serve that records the request and then refuses to answer it, as `offline` does.

    A stage that asks fails twice over: on the list recorded here, and on the assertion `offline`
    raises, so a green run proves no source was reached even if the list check is removed.
    """
    def serve(request):
        asked.append(request.url)
        return offline(request)
    return serve


@contextlib.contextmanager
def unset(*names):
    """Run with these credential variables not set at all, then put them back.

    `faked` overlays ENV on the environment without clearing it, so deleting a name from os.environ
    alone only puts it straight back; a value exported in the shell running the tests would stay
    visible through the overlay, too. Both copies have to go: out of the overlay, and out of the
    environment the overlay is laid on.
    """
    held = {name: (ENV.get(name), os.environ.get(name)) for name in names}
    for name in names:
        ENV.pop(name, None)
        os.environ.pop(name, None)
    try:
        yield
    finally:
        for name, (overlayed, exported) in held.items():
            if overlayed is not None:
                ENV[name] = overlayed
            if exported is not None:
                os.environ[name] = exported


def asks_with(module):
    """The variables a stage module declares it asks its sources with."""
    return tuple(assigned("ASKS_WITH", text(module)))


def doxo_imports(source):
    """The doxo modules an import line names, which is what this code can reach."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("doxo."):
            found.append(node.module.split(".", 1)[1])
        elif isinstance(node, ast.ImportFrom) and node.module == "doxo":
            found += [a.name for a in node.names]
        elif isinstance(node, ast.Import):
            found += [a.name.split(".", 1)[1] for a in node.names if a.name.startswith("doxo.")]
    return found


def reachable(module):
    """The module and every doxo module it imports, however deep: one stage's whole code."""
    seen, todo = set(), [module]
    while todo:
        name = todo.pop()
        if name in seen or not (PKG / f"{name}.py").exists():
            continue
        seen.add(name)
        todo += doxo_imports(text(name))
    return seen


def direct_reads(source):
    """The ways this file text reaches the environment for a value of its own."""
    return [match.group(0).strip() for match in ENVIRONMENT.finditer(source)]


def looked_up(source):
    """The credentials this file text asks the credentials module for, each named in the code."""
    return set(LOOKUP.findall(source))


def read_names(modules):
    """(read outright, read with a default) across these modules.

    A lookup is a read with a default: it answers None rather than raising, so what a stage must
    preflight is what it declares, and its own file is checked against that declaration.
    """
    hard, soft = set(), set()
    for name in modules:
        source = text(name)
        hard |= set(HARD.findall(source))
        soft |= set(SOFT.findall(source)) | looked_up(source)
    return hard, soft


def every_source_refuses(request):
    """A host that answers nothing, however often it is asked: the failure path of each stage."""
    return Response("", 500)


def nothing_found(asked):
    """A serve that answers every source with no hits, and records that it was asked.

    The reruns below must go on rather than stop, so unlike `refused` this one answers.
    """
    def serve(request):
        asked.append(request.url)
        if "arxiv" in request.url:
            return Response(EMPTY_FEED)
        return Response({"results": [], "meta": {"count": 0}, "total": 0, "data": [], "totalHits": 0})
    return serve


class MissingVariableStops(unittest.TestCase):
    """With one required variable unset, the stage stops before any ask, names it, writes nothing.

    `doxo search` no longer stops for a key it asks only one Source with: it skips that Source and runs the
    rest, which is what tests/test_search_skips.py proves. Its rerun of a single Source still stops here,
    because a keyless Source is all that run had to ask.
    """

    def setUp(self):
        """The stage takes a Search name, so it needs a Review to name a Search in."""
        self.review = throwaway_review(self, SEARCH)
        self.dir = self.review.search(SEARCH)

    def shortlist(self, *ids, status="inc"):
        """Rows with no route and no copy, so the stage has a lookup to make and something to write."""
        write(self.dir / "included.jsonl", [work(i, status=status) for i in ids])

    def screened(self):
        """One work the screens judge eligible and the Shortlist lacks, which is what add looks up."""
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Title of W0001", "doi": "10.1/w0001"}])
        (self.dir / "screening_decisions.txt").write_text("1 inc I1\n")

    def seeds(self):
        """The works.jsonl snowball lists known ids from, and the seed file it reads one id per line."""
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Title of W0001"}])
        (self.review.root / "seeds.txt").write_text("W0001\n")

    def stops(self, argv, *names):
        """Run the stage with each of `names` unset in turn: one line naming it, no ask, no byte written."""
        for name in names:
            with self.subTest(stage=argv[0], variable=name):
                asked = []
                before = tree(self.review.root)

                with unset(name):
                    run = run_doxo(argv, self.review.root, refused(asked))

                self.assertEqual(run.code, 1)
                self.assertIn(name, run.printed)
                self.assertIn("environment", run.printed, "the line says what kind of thing to set")
                self.assertEqual(run.printed.count("\n"), 1, f"a stop is one line, not a traceback: {run.printed!r}")
                self.assertEqual(asked, [], "doxo asked a source with the variable unset")
                self.assertEqual(tree(self.review.root), before, "doxo wrote with the variable unset")
                self.assertNotIn("Traceback", run.printed)
                for value in ENV.values():
                    self.assertNotIn(value, run.printed, f"a value reached the output of doxo {argv[0]}")
                for store in STORES:
                    self.assertNotIn(store, run.printed.lower(), f"doxo {argv[0]} named where keys live")

    def test_it_goes_on_without_a_semantic_scholar_key(self):
        """The one optional key of the seed search stays optional: no stop, and no key header sent."""
        asked = []

        def serve(request):
            asked.append(request)
            if "openalex" in request.url:
                return Response({"results": [], "meta": {"count": 0}})
            return Response({"total": 0, "data": [], "results": [], "totalHits": 0})

        with unset("semantic_scholar_api_key"):
            run = run_doxo(["search", SEARCH], self.review.root, serve)

        self.assertEqual(run.code, 0, run.printed)
        scholar = [r for r in asked if "semanticscholar" in r.url]
        self.assertTrue(scholar, "the run still asked Semantic Scholar")
        # urllib capitalises header names on the way through, so they are read back lowercased.
        sent = {name.lower(): value for name, value in scholar[0].headers.items()}
        self.assertFalse(sent.get("x-api-key"), "an absent key was sent as if it were one")
        self.assertNotIn("semantic_scholar_api_key", run.printed)

    def test_a_rerun_of_one_source_needs_that_source_s_key_alone(self):
        """arXiv asks for no key at all, and an OpenAlex rerun has no use for CORE's."""
        for pair, missing, host in (("arxiv:Q1_llm_analyst_report", "openalex_api_key", "arxiv.org"),
                                    ("arxiv:Q1_llm_analyst_report", "core_api_key", "arxiv.org"),
                                    ("openalex:Q1_llm_analyst_report", "core_api_key", "openalex.org")):
            with self.subTest(pair=pair, missing=missing):
                asked = []

                with unset(missing):
                    run = run_doxo(["search", SEARCH, pair], self.review.root, nothing_found(asked))

                self.assertEqual(run.code, 0, run.printed)
                self.assertTrue(any(host in url for url in asked), f"the rerun never asked {host}")

    def test_a_rerun_stops_for_the_key_its_own_source_needs(self):
        self.stops(["search", SEARCH, "openalex:Q1_llm_analyst_report"], "openalex_api_key")

    def test_snowball_stops_for_the_openalex_key(self):
        self.seeds()
        self.stops(["snowball", SEARCH, "2", "seeds.txt"], "openalex_api_key")

    def test_expand_stops_for_the_semantic_scholar_and_crossref_keys(self):
        self.shortlist("W0001")
        self.stops(["expand", SEARCH], "semantic_scholar_api_key", "crossref_mailto")

    def test_add_stops_for_the_keys_its_lookups_ask_with(self):
        self.screened()
        self.stops(["add", SEARCH], "unpaywall_email", "core_api_key")

    def test_access_stops_for_the_keys_its_lookups_ask_with(self):
        self.shortlist("W0001")
        self.stops(["access", SEARCH], "unpaywall_email", "core_api_key")

    def test_versions_stops_for_the_three_keys_of_the_hunt(self):
        self.shortlist("W0001", "W0002", status="unres")
        self.stops(["versions", SEARCH], "openalex_api_key", "semantic_scholar_api_key", "serpapi_key")

    def test_bibliography_stops_for_the_crossref_mailto(self):
        self.shortlist("W0001")
        self.stops(["bibliography"], "crossref_mailto")

    def test_sync_stops_for_the_two_library_credentials_it_needs(self):
        """Not the address: `zotero_api_url` has a default, which tests/test_library_sync.py pins."""
        self.shortlist("W0001", status="unres")
        self.stops(["sync", "--dry-run"], "zotero_api_key", "zotero_user_id")


class NoValueIsPrinted(unittest.TestCase):
    """The failure paths, where a message is built out of what a source said, leak nothing either."""

    def setUp(self):
        """A Search with a shortlist, screens and seeds: every stage here has something to ask about."""
        self.review = throwaway_review(self, SEARCH)
        self.dir = self.review.search(SEARCH)
        write(self.dir / "included.jsonl", [work("W0001", status="unres"), work("W0002")])
        write(self.dir / "works.jsonl", [{"id": "W0001", "title": "Title of W0001", "doi": "10.1/w0001"}])
        (self.dir / "screening_decisions.txt").write_text("1 inc I1\n")
        (self.review.root / "seeds.txt").write_text("W0001\n")

    def test_a_stage_answering_a_refusing_source_prints_and_writes_no_value(self):
        # sync is not here: it builds its own library requests, and test_library_sync.py proves its
        # prints and its failures hold no value.
        for argv in (["search", SEARCH], ["snowball", SEARCH, "1", "seeds.txt"], ["expand", SEARCH],
                     ["add", SEARCH], ["access", SEARCH], ["versions", SEARCH], ["bibliography"]):
            with self.subTest(stage=argv[0]):
                run = run_doxo(argv, self.review.root, every_source_refuses)
                written = "".join(blob.decode("utf-8", "replace") for blob in tree(self.review.root).values())
                for value in ENV.values():
                    self.assertNotIn(value, run.printed, f"{argv[0]} printed a value")
                    self.assertNotIn(value, written, f"{argv[0]} wrote a value into the Review")


class HelpNamesTheVariables(unittest.TestCase):
    """Every subcommand's --help names the variables that stage asks with, and no others."""

    def words_of_the_help(self, stage):
        printed, code = run_doxo([stage, "--help"], serve=offline)

        self.assertEqual(code, 0, f"doxo {stage} --help failed")
        # argparse wraps the description at its own width, so it is read back unwrapped.
        return " ".join(printed.split())

    def test_each_subcommand_names_every_variable_it_asks_with(self):
        for stage, module in STAGES:
            with self.subTest(stage=stage):
                words = self.words_of_the_help(stage)
                for name in asks_with(module):
                    self.assertIn(name, words, f"doxo {stage} --help does not name {name}")

    def test_no_subcommand_names_a_variable_it_does_not_ask_with(self):
        """The help is exact: what the stage really needs, plus what it sends only when it is set."""
        for stage, module in STAGES:
            with self.subTest(stage=stage):
                declared = set(asks_with(module))
                hard, optional = read_names(reachable(module))
                named = {name for name in ENV if name in self.words_of_the_help(stage)}
                self.assertEqual(named, declared | (named & optional),
                                 f"doxo {stage} --help names {sorted(named)}, asks with {sorted(declared)}")

    def test_a_stage_that_needs_no_key_says_nothing_about_keys(self):
        for stage, module in STAGES:
            if asks_with(module):
                continue
            with self.subTest(stage=stage):
                words = self.words_of_the_help(stage)
                _, optional = read_names(reachable(module))
                for name in set(ENV) - optional:  # a key it sends only where set is no need
                    self.assertNotIn(name, words, f"doxo {stage} needs no key but names {name}")


class NoStoreIsNamed(unittest.TestCase):
    """Nothing in the package or its help says where a key is kept."""

    def test_no_package_file_names_a_secret_store_or_a_path_to_one(self):
        for path in sorted(PKG.glob("*.py")):
            written = path.read_text().lower()
            for store in STORES:
                self.assertNotIn(store, written, f"{path.name} names {store}")

    def test_no_help_names_a_secret_store_or_a_path_to_one(self):
        for argv in [[stage, "--help"] for stage, _ in STAGES] + [["--help"]]:
            with self.subTest(argv=" ".join(argv)):
                printed, code = run_doxo(argv, serve=offline)

                self.assertEqual(code, 0)
                for store in STORES:
                    self.assertNotIn(store, printed.lower(), f"doxo {argv[0]} --help names {store}")


class OneLookupReadsEveryCredential(unittest.TestCase):
    """The credentials module holds the lookup, and is the only module that reaches the environment.

    The gate is deliberately wider than credentials: a file that reads the environment at all can read a
    key out of it, so any such line is refused, not only one naming a key. Being text, the scan still
    misses a read that never spells the word, as `getattr(os, "en" + "viron")` would; it is written to
    catch the ordinary spellings a refactor reaches for, not deliberate concealment.
    """

    def files(self):
        """Every package file but the one that owns the lookup."""
        return [path for path in sorted(PKG.glob("*.py")) if path.stem != "credentials"]

    def test_no_module_reads_a_credential_from_the_environment_itself(self):
        reach = {path.name: direct_reads(path.read_text()) for path in self.files()}
        self.assertEqual({name: hits for name, hits in reach.items() if hits}, {},
                         "these files reach the environment instead of asking doxo.credentials")

    def test_every_lookup_names_the_credential_in_the_code(self):
        """A name built at run time is invisible to the checks here, so asking with one is refused."""
        loose = {}
        for path in self.files():
            source = path.read_text()
            unnamed = len(CALLED.findall(source)) - len(LOOKUP.findall(source))
            if unnamed:
                loose[path.name] = unnamed
        self.assertEqual(loose, {}, "these files ask for a credential by a name not written in the file")

    def test_the_scan_sees_each_way_of_reaching_the_environment(self):
        """The gate above reads text, so it is only as wide as the spellings it names."""
        for spelling in ('os.environ["serpapi_key"]', "os.environ.get('crossref_mailto')",
                         'os.getenv("zotero_api_key")', 'environ["openalex_api_key"]',
                         'from os import environ', 'list(os.environ.keys())'):
            with self.subTest(spelling=spelling):
                self.assertNotEqual(direct_reads(spelling), [], f"{spelling} slips past the scan")


class DeclarationsMatchTheCode(unittest.TestCase):
    """What a stage declares is what its code can read, so its preflight can never be one name short."""

    def test_a_variable_a_stage_declares_is_one_its_code_can_read(self):
        """The declaration is not a wish: a name none of the stage's code can reach is refused.

        The other direction -- a name the code reads is one the stage declares -- is carried by
        `test_a_credential_the_stage_itself_looks_up_is_one_it_declares` below for a stage's own file, and by
        `OneLookupReadsEveryCredential` above for the shared one: a stage reads a credential only by naming it
        in a lookup, since no module but the credentials one may read the environment at all. What this test
        used to add, an outright `os.environ[...]` read that skipped the preflight, is out of reach by that
        gate -- nothing in the package spells one since bautheac/doxo#156 moved every stage onto the lookup --
        so its first assertion could no longer fail, and it has gone rather than sit there looking like
        coverage.
        """
        for stage, module in STAGES:
            with self.subTest(stage=stage):
                hard, optional = read_names(reachable(module))
                declared = set(asks_with(module))
                self.assertTrue(declared <= hard | optional,
                                f"doxo {stage} declares {sorted(declared - hard - optional)} it never reads")

    def test_a_credential_the_stage_itself_looks_up_is_one_it_declares(self):
        """The stage's own lookups, apart from the shared source module's: a name asked here is preflighted."""
        for stage, module in STAGES:
            with self.subTest(stage=stage):
                looked = looked_up(text(module))
                declared = set(asks_with(module))
                self.assertTrue(looked <= declared,
                                f"doxo {stage} looks up {sorted(looked - declared)} with no preflight")

    def test_every_variable_is_one_of_todays_names(self):
        """Story 37: the names doxo uses are today's, and only those."""
        for stage, module in STAGES:
            with self.subTest(stage=stage):
                hard, optional = read_names(reachable(module))
                used = set(asks_with(module)) | hard | optional
                unknown = used - set(ENV)
                self.assertEqual(unknown, set(), f"doxo {stage} uses a name doxo has never heard: {sorted(unknown)}")


class ACredentialFileIsTheSecondPlace(unittest.TestCase):
    """A credential is read from the researcher's own file when the environment does not hold it.

    doxo looks a name up in the environment first, then in `credentials.toml` under the config folder
    XDG_CONFIG_HOME names (bautheac/doxo#158, ADR 0007). Every run points that folder at a throwaway one, so
    the config this machine really uses is read by nothing and written by nothing.

    `snowball` is the stage these runs use: it declares `openalex_api_key`, asks OpenAlex with it as an
    `api_key` parameter, and stops for a key nothing sets -- so a stop is seen before it opens a data file,
    and the value it sent is read back off the ask rather than off anything it prints.
    """

    def setUp(self):
        """The stage takes a Search name and a seed list, and reads works.jsonl to resolve the seed."""
        self.review = throwaway_review(self, SEARCH)
        # The seed carries an OpenAlex id, which is what the round asks the citations of: a row with a title
        # alone is reported unresolved and the run asks nothing, which would prove no lookup at all.
        write(self.review.search(SEARCH) / "works.jsonl",
              [{"id": "W0001", "title": "Title of W0001", "openalex": "W42"}])
        (self.review.root / "seeds.txt").write_text("W0001\n")

    def snowballed(self, *lines, without=(), holds=None, home=None, xdg=True, asked=None):
        """Run `doxo snowball` against a credentials file of `lines`, standing in HOME where one is given.

        A name in `without` is set nowhere at all, so the file is the only place it can come from; `holds`
        goes into the overlay rather than the shell, because the faked world is what a run reads. `xdg=False`
        leaves the config variable empty, which is the unset case: doxo then reads the file under HOME.
        """
        seen = asked if asked is not None else []
        answers = self.answers(seen)

        with credentials_home(*lines, xdg=xdg):
            with unset(*without):
                with mock.patch.dict(ENV, holds or {}):
                    with mock.patch.dict(os.environ, {"HOME": home} if home else {}):
                        return run_doxo(["snowball", SEARCH, "1", "seeds.txt"], self.review.root, answers)

    def answers(self, asked):
        """A serve that records each request and answers OpenAlex with no citations, so a run finishes."""
        def serve(request):
            asked.append(request)
            return Response({"results": [], "meta": {"count": 0}})
        return serve

    def sent(self, asked):
        """The `api_key` parameter of the ask that went to OpenAlex, or None where there was none."""
        return next((r.params.get("api_key") for r in asked if "openalex" in r.url), None)

    def test_a_value_from_the_file_is_the_one_sent(self):
        asked = []
        run = self.snowballed('openalex_api_key = "key-from-the-file"', without=("openalex_api_key",),
                              asked=asked)

        self.assertEqual(run.code, 0, run.printed)
        self.assertEqual(self.sent(asked), "key-from-the-file")

    def test_the_environment_wins_over_the_file(self):
        """Both places hold the name: the environment's value is what goes out, and the file is not read
        for it -- which is what a researcher's launcher and CI depend on (ADR 0007)."""
        asked = []
        run = self.snowballed('openalex_api_key = "key-from-the-file"', asked=asked)

        self.assertEqual(run.code, 0, run.printed)
        self.assertEqual(self.sent(asked), ENV["openalex_api_key"])

    def test_an_empty_environment_value_is_still_the_environments(self):
        """Set-but-empty in the environment means set to nothing: the file is not reached for it.

        That is what a shell that exports a name and forgets the value has always meant, and adding a second
        source does not change it. The other empty -- a blank value in the file -- is the test after this one
        and the opposite answer, on purpose: a file is edited by hand, and a blank line means "to fill in".
        """
        asked = []
        run = self.snowballed('openalex_api_key = "key-from-the-file"', holds={"openalex_api_key": ""},
                              asked=asked)

        self.assertEqual(run.code, 0, f"an empty variable stopped a run it used to let through: {run.printed}")
        self.assertIn("openalex", "".join(r.url for r in asked))
        self.assertNotEqual(self.sent(asked), "key-from-the-file",
                            "the file's value went out beside an environment that already holds the name")

    def test_an_empty_value_in_the_file_leaves_the_name_unset(self):
        """A blank line in the file is a placeholder, so the stage stops and names what to set."""
        asked = []
        run = self.snowballed('openalex_api_key = ""', without=("openalex_api_key",), asked=asked)

        self.assertEqual(run.code, 1, run.printed)
        self.assertIn("openalex_api_key", run.printed)
        self.assertIn("environment", run.printed, "the line says the other place it could be set")
        self.assertIn("credentials.toml", run.printed, "the line does not name where the fix goes")
        self.assertNotIn("doxo keys", run.printed, "the line names a command this tree does not ship")
        self.assertEqual(run.printed.count("\n"), 1, f"a stop is one line, not a traceback: {run.printed!r}")
        self.assertEqual(asked, [], "the stage asked a source on a credential the file left blank")

    def test_no_credentials_file_means_not_set_and_is_not_an_error(self):
        """The folder is there and the file is not: the run stops for the key it lacks, not for the file."""
        run = self.snowballed(without=("openalex_api_key",))

        self.assertEqual(run.code, 1, run.printed)
        self.assertIn("openalex_api_key", run.printed)
        self.assertNotIn("TOML", run.printed, "a file that is simply not there is not an unreadable file")

    def test_an_unreadable_file_stops_a_run_whose_keys_are_all_in_the_environment(self):
        """The file is read at the preflight, not at the first lookup that happens to need it.

        Every name this stage declares is set in the environment, so a naive reading would open the file only
        when an *optional* key comes up -- Semantic Scholar's, which `sources.py` asks for mid-run, after
        `doxo search` has already truncated its own files. Stopping there would print "your files are not
        written" over a run that had written them (found by the reviewer bot on the PR for this ticket).
        """
        with mock.patch.dict(ENV, {"planted-in-the-file": SECRET}):
            with credentials_home(f"openalex_api_key = {SECRET}") as file:
                asked, before = [], tree(self.review.root)

                assert_stopped(self, ["snowball", SEARCH, "1", "seeds.txt"], self.review.root, file,
                               refused(asked), "not TOML")

                self.assertEqual(tree(self.review.root), before, "the unreadable file was found too late")
                self.assertEqual(asked, [], "a source was asked with a file doxo cannot read")

    def test_a_file_that_is_not_toml_stops_the_run_and_keeps_its_values(self):
        self.unreadable_file(f"openalex_api_key = {SECRET}", SECRET, "not TOML")

    def test_a_name_held_as_a_number_stops_the_run_naming_the_file(self):
        """doxo would send `471147114711` where a key belongs, so it stops instead -- and does not print it."""
        self.unreadable_file(f"openalex_api_key = {DIGITS}", DIGITS, "other than text")

    def unreadable_file(self, line, planted, *named):
        """One stage run against a file holding `line`, which doxo cannot use: one line naming the file.

        `assert_stopped` is the shape a stopped run leaves -- exit 1, that file as it was, one line naming it
        and saying nothing was written, and no key printed -- with the file's own text planted as one of the
        overlay's values, so the loop it was written for holds the file to that rule too. The run must also
        ask no source and write nothing into the **Review** with a credential it could not read.
        """
        with mock.patch.dict(ENV, {"planted-in-the-file": planted}):
            with credentials_home(line) as file:
                with unset("openalex_api_key"):
                    asked, before = [], tree(self.review.root)

                    assert_stopped(self, ["snowball", SEARCH, "1", "seeds.txt"], self.review.root, file,
                                   refused(asked), *named)

                    self.assertEqual(tree(self.review.root), before, "doxo wrote with an unreadable file")
                    self.assertEqual(asked, [], "a source was asked on a file doxo cannot read")
                    run = run_doxo(["snowball", SEARCH, "1", "seeds.txt"], self.review.root, refused([]))
                    self.assertEqual(run.printed.count("\n"), 1, f"one line, not a traceback: {run.printed!r}")

    def test_an_optional_key_held_as_a_number_leaves_the_round_output_as_it_was(self):
        """A name this stage never asks about is still checked, because the file is one thing it reads.

        Only OpenAlex is declared by `snowball`, and Semantic Scholar's key arrives from the file -- as a
        number, which is valid TOML and no credential. Parsing is not validating, so the type of every name
        doxo reads is settled at the read, not when a lookup happens to reach for it: the round file this run
        would rewrite, and the sources it would ask, must both be untouched (reviewer P1-2 on the PR).
        """
        asked = []
        folder = self.review.search(SEARCH)
        (folder / "snowball-01.jsonl").write_text('{"id": "S1-0001", "title": "An earlier round"}\n')
        before = tree(self.review.root)

        with unset("semantic_scholar_api_key"):
            run = self.snowballed(f"semantic_scholar_api_key = {DIGITS}", asked=asked)

        self.assertEqual(run.code, 1, run.printed)
        self.assertIn("other than text", run.printed)
        self.assertIn("credentials.toml", run.printed)
        self.assertEqual((folder / "snowball-01.jsonl").read_text().splitlines(),
                         ['{"id": "S1-0001", "title": "An earlier round"}'], "the round file was rewritten")
        self.assertEqual(tree(self.review.root), before, "the run wrote before it stopped")
        self.assertEqual(asked, [], "a source was asked on a file doxo cannot use")

    def test_search_stops_on_the_file_before_it_opens_its_own_results(self):
        """`doxo search` never calls `stop_if_missing` on the normal path, so it checks the file itself.

        With OpenAlex and CORE set in the environment the run skips nothing, and the one credential that
        would have read the file was Semantic Scholar's -- which `search` used to resolve only inside
        `sources.semantic_scholar`, after `ask()` had opened `records.jsonl` and `hits.tsv` in write mode. So
        the previous results were gone before the run said it had written nothing (reviewer P1-1, and P1-3:
        the optional name was never resolved by the preflight at all).
        """
        asked = []
        folder = self.review.search(SEARCH)
        (folder / "records.jsonl").write_text("an earlier record\n")
        (folder / "hits.tsv").write_text("an earlier row\n")
        before = tree(self.review.root)

        with credentials_home(f"semantic_scholar_api_key = {SECRET}"):  # unquoted: not TOML at all
            with unset("semantic_scholar_api_key"):
                run = run_doxo(["search", SEARCH], self.review.root, refused(asked))

        self.assertEqual(run.code, 1, run.printed)
        self.assertIn("credentials.toml", run.printed)
        self.assertNotIn(SECRET, run.printed, "the line printed what the file held")
        self.assertEqual((folder / "records.jsonl").read_text(), "an earlier record\n", "results were truncated")
        self.assertEqual((folder / "hits.tsv").read_text(), "an earlier row\n", "the log was truncated")
        self.assertEqual(tree(self.review.root), before, "the run wrote before it stopped")
        self.assertEqual(asked, [], "a source was asked on a file doxo cannot use")

    def test_a_file_that_is_not_utf8_stops_the_run_in_one_line(self):
        """Bytes that are not text at all answer with the promised line, not with a UnicodeDecodeError."""
        asked = []
        with credentials_home() as file:
            file.write_bytes(b'openalex_api_key = "\xff\xfe not utf-8"\n')
            with unset("openalex_api_key", "core_api_key"):
                run = run_doxo(["snowball", SEARCH, "1", "seeds.txt"], self.review.root, refused(asked))

        self.assertEqual(run.code, 1, run.printed)
        self.assertEqual(run.printed.count("\n"), 1, f"one line, not a traceback: {run.printed!r}")
        self.assertNotIn("Traceback", run.printed)
        self.assertIn("credentials.toml", run.printed)
        self.assertEqual(asked, [])

    def test_dedupe_meets_the_file_before_it_rewrites_works(self):
        """`doxo dedupe` declares no credential, so nothing stopped for one -- and its only lookup is late.

        Its last act is a notice about Semantic Scholar's key, which is the first moment the file used to be
        read, by which point `works.jsonl` had been rewritten and the line still said nothing was written. So
        the file is met at the top of the run, like every other stage's: the existing bytes stay, no source is
        asked, and the line names the file and nothing in it.
        """
        asked = []
        folder = self.review.search(SEARCH)
        write(folder / "records.jsonl", [{"id": "R1", "title": "Title of W0001", "doi": "10.1/w0001",
                                         "source": "openalex", "query": "Q1"}])
        kept = '{"id": "W0001", "title": "An earlier works row"}\n'
        (folder / "works.jsonl").write_text(kept)
        before = tree(self.review.root)

        with mock.patch.dict(ENV, {"planted-in-the-file": SECRET}):
            with credentials_home(f"semantic_scholar_api_key = {SECRET}") as file:  # unquoted: not TOML
                with unset("semantic_scholar_api_key"):
                    run = run_doxo(["dedupe", SEARCH], self.review.root, refused(asked))

        self.assertEqual(run.code, 1, run.printed)
        self.assertEqual(run.printed.count("\n"), 1, f"one line, not a traceback: {run.printed!r}")
        self.assertIn(file.name, run.printed)
        self.assertIn("not written", run.printed)
        self.assertNotIn(SECRET, run.printed, "the line printed what the file held")
        self.assertEqual((folder / "works.jsonl").read_text(), kept, "works.jsonl was rewritten")
        self.assertEqual(tree(self.review.root), before, "the run wrote before it stopped")
        self.assertEqual(asked, [], "a source was asked on a file doxo cannot use")

    def test_a_relative_config_home_falls_back_to_home_rather_than_the_working_folder(self):
        """Absoluteness is the platform's answer, so a relative `$XDG_CONFIG_HOME` is no folder to use.

        A leading-slash test behaves the same here and differently elsewhere: on a system where
        `C:\\research\\config` is a full path it would ignore the configured file and read the fallback,
        silently. The fallback itself is what the next assertion pins.
        """
        with tempfile.TemporaryDirectory() as home:
            home_config(home, 'openalex_api_key = "key-from-the-home-folder"')
            run = self.snowballed(without=("openalex_api_key",), home=home, xdg=False,
                                  holds={"XDG_CONFIG_HOME": "relative/config"})

            self.assertEqual(run.code, 0, run.printed)

    def test_xdg_points_at_the_file_and_home_is_neither_read_nor_written(self):
        """The file doxo reads is the one XDG_CONFIG_HOME names, not the one sitting in the home folder.

        Nothing else in this suite isolates HOME, so it is stood in for here as well: the stand-in holds a
        file of its own, and is checked to have kept its exact bytes, so a run that reached it -- or wrote to
        it -- could not pass unnoticed.
        """
        line = 'openalex_api_key = "key-from-the-home-folder"'

        with tempfile.TemporaryDirectory() as home:
            kept = home_config(home, line)
            run = self.snowballed(without=("openalex_api_key",), home=home)

            self.assertEqual(run.code, 1, run.printed)
            self.assertIn("openalex_api_key", run.printed, "the stop was not for the name it should be")
            self.assertNotIn("key-from-the-home-folder", run.printed, "the home folder's file was read out")
            self.assertEqual(kept.read_text(), line + "\n", "doxo touched the home folder's file")

    def test_with_xdg_unset_the_file_is_found_under_home(self):
        """`~/.config/doxo/credentials.toml` is the default, so a researcher with no XDG_CONFIG_HOME still has
        a file doxo reads. HOME is stood in for, because the machine's own is never opened."""
        asked = []

        with tempfile.TemporaryDirectory() as home:
            home_config(home, 'openalex_api_key = "key-from-the-home-folder"')
            run = self.snowballed(without=("openalex_api_key",), home=home, asked=asked, xdg=False)

            self.assertEqual(run.code, 0, run.printed)
            self.assertEqual(self.sent(asked), "key-from-the-home-folder")


class StoringAndReportingACredential(unittest.TestCase):
    """The file's write side and its report, asked of the module that owns them.

    No `doxo` command reaches either yet: the command surface is bautheac/doxo#159 and #160's, so these ask of
    `doxo.credentials` what a stage asks of it -- inside the faked world, with XDG_CONFIG_HOME pointed at a
    throwaway folder (credentials_home in tests/fake_network.py), and with HOME stood in for where the home
    folder itself is the question. What is checked is the bytes on disk, the names in the folder, the modes,
    and the line a refusal stopped on. Never a value: every planted value is a distinct string, and the
    assertion is that it is nowhere in what came back.
    """

    def module(self):
        """`doxo.credentials`, taken inside the faked world rather than at the top of this file.

        A doxo module imported before the first block is shared by every later one and mixes their copies of
        the modules beside it up -- which is why every other test here runs the `doxo` command instead.
        """
        return importlib.import_module("doxo.credentials")

    def stored(self, name, value, *lines, broke=None, home=None):
        """Store `name` as `value` in a file already holding `lines`.

        Returns the file's text (None where there is none), the names in its folder, its mode and the
        folder's, and the line the write stopped on (None where it went through).
        """
        said = io.StringIO()
        with credentials_home(*lines) as file:
            with mock.patch.dict(os.environ, {"HOME": home} if home else {}):
                with faked(offline):
                    with mock.patch("os.replace", side_effect=broke) if broke else contextlib.nullcontext():
                        with contextlib.redirect_stderr(said):
                            stopped = None
                            try:
                                self.module().store(name, value)
                            except SystemExit as refused:
                                stopped = str(refused.code) or said.getvalue()
            held = file.read_text(encoding="utf-8") if file.exists() else None
            # The lock sidecar a write leaves beside the file is not a part of the write: what is checked is
            # that no half-written file stayed behind, and that nothing a refusal was not supposed to make did.
            names = sorted(other.name for other in file.parent.iterdir()
                           if not other.name.endswith(".lock"))
            modes = ((oct(os.stat(file).st_mode & 0o777), oct(os.stat(file.parent).st_mode & 0o777))
                     if file.exists() else (None, None))
        return held, names, modes, stopped

    def reported(self, *lines, holds=None, without=()):
        """The report the module gives for a file of `lines`, as name to place. No value is in it."""
        with credentials_home(*lines):
            with unset(*without):
                with mock.patch.dict(ENV, holds or {}):
                    with faked(offline):
                        return dict(self.module().states())

    def test_the_report_covers_every_name_doxo_reads(self):
        """The names of the report are the names of the code, and the order the report prints them in."""
        rows = self.reported()

        self.assertEqual(list(rows), list(assigned("CREDENTIAL_NAMES", text("credentials"))))
        self.assertEqual(set(rows), set(ENV), "the report is not today's credential names")

    def test_the_report_says_which_place_answers_for_a_name(self):
        """Environment, file, neither, and a line written blank: four answers, told apart."""
        rows = self.reported('core_api_key = "key-from-the-file"', 'serpapi_key = ""',
                             without=("openalex_api_key", "serpapi_key", "core_api_key"))

        self.assertEqual(rows["openalex_api_key"], "not set")
        self.assertEqual(rows["core_api_key"], "the credentials file")
        self.assertEqual(rows["serpapi_key"], "not set, blank in the credentials file")
        self.assertEqual(self.reported(holds={"zotero_api_key": ""})["zotero_api_key"],
                         "the environment, set empty")
        self.assertEqual(self.reported()["unpaywall_email"], "the environment")

    def test_the_report_never_prints_a_value(self):
        rows = self.reported(f"openalex_api_key = {SECRET}", 'crossref_mailto = ""')

        said = " ".join(f"{name} {where}" for name, where in rows.items())
        for value in (SECRET, *ENV.values()):
            self.assertNotIn(value, said, "the report printed what a name holds")

    def test_the_stored_value_is_the_one_a_run_then_asks_with(self):
        """The write and the lookup are the same file: a key stored once is the key the next run sends.

        Both run inside one throwaway config folder with the two names unset in the environment, so what the
        stage sent can only have come off the line the write left.
        """
        asked = []
        review = throwaway_review(self, SEARCH)
        write(review.search(SEARCH) / "works.jsonl", [{"id": "W0001", "title": "Title of W0001",
                                                       "openalex": "W42"}])
        (review.root / "seeds.txt").write_text("W0001\n")

        with credentials_home():
            with unset("openalex_api_key", "core_api_key"):
                with faked(offline):
                    self.module().store("openalex_api_key", "sk-A1b2C3d4E5")
                    self.assertEqual(self.module().credential("openalex_api_key"), "sk-A1b2C3d4E5")
                run = run_doxo(["snowball", SEARCH, "1", "seeds.txt"], review.root, self.empty(asked))

        self.assertEqual(run.code, 0, run.printed)
        self.assertEqual(next(r.params.get("api_key") for r in asked if "openalex" in r.url),
                         "sk-A1b2C3d4E5", "the run did not read the key the write left")

    def empty(self, asked):
        """A serve that records each request and answers OpenAlex with no citations, so a run finishes."""
        def serve(request):
            asked.append(request)
            return Response({"results": [], "meta": {"count": 0}})
        return serve

    def test_the_file_and_folder_belong_to_the_researcher_only(self):
        held, names, modes, stopped = self.stored("openalex_api_key", "sk-A1b2C3d4E5")

        self.assertIsNone(stopped, held)
        self.assertEqual(tomllib.loads(held), {"openalex_api_key": "sk-A1b2C3d4E5"})
        self.assertEqual(names, ["credentials.toml"], "a part file was left behind")
        self.assertEqual(modes[0], "0o600", "another user can read the key file")
        self.assertEqual(modes[1], "0o700", "another user can enter the folder")

    def test_a_write_keeps_every_other_line_of_the_file(self):
        """The one line asked about is replaced; a name and a comment beside it stay where they were."""
        held, _, _, stopped = self.stored("openalex_api_key", "sk-A1b2C3d4E5",
                                          "# the key of the work machine",
                                          "",
                                          'crossref_mailto = "me@example.org"',
                                          'openalex_api_key = "sk-OLD-old-old"')

        self.assertIsNone(stopped, held)
        self.assertEqual(tomllib.loads(held), {"openalex_api_key": "sk-A1b2C3d4E5",
                                              "crossref_mailto": "me@example.org"})
        self.assertIn("# the key of the work machine", held, "a comment was dropped")
        self.assertEqual(held.count("openalex_api_key ="), 1, "the old line was left beside the new one")

    def test_writing_the_same_name_twice_leaves_one_line_and_the_last_value(self):
        held, _, _, _ = self.stored("core_api_key", "Kk-11111111", 'core_api_key = "Kk-22222222"')

        self.assertEqual(tomllib.loads(held), {"core_api_key": "Kk-11111111"})
        self.assertEqual(held.count("core_api_key ="), 1, held)

    def test_a_write_never_touches_the_home_folder(self):
        """The file written is the one XDG_CONFIG_HOME points at; the home folder keeps its bytes and its files.

        Nothing else in this suite isolates HOME, so it is stood in for here as well, with a file of its own
        under `.config/doxo`: neither that file nor the folder holding it is written by the store.
        """
        line = f'openalex_api_key = "{SECRET}"'

        with tempfile.TemporaryDirectory() as home:
            kept = home_config(home, line)
            held, _, _, stopped = self.stored("core_api_key", "Kk-12345678", home=home)

            self.assertIsNone(stopped, held)
            self.assertEqual(kept.read_text(), line + "\n", "doxo rewrote the home folder's file")
            self.assertEqual(sorted(p.name for p in kept.parent.iterdir()), ["credentials.toml"],
                             "doxo wrote a file beside the one it reads")

    def test_a_write_that_cannot_finish_keeps_the_file_that_was_there(self):
        """The new file is moved over the old one in one step, so a write that dies leaves the old bytes."""
        line = 'openalex_api_key = "sk-OLD-old-old"'
        broken = OSError(28, "No space left on device")

        held, names, _, stopped = self.stored("core_api_key", "Kk-12345678", line, broke=broken)

        self.assertEqual(held, line + "\n", "a half write reached the key file")
        self.assertEqual(names, ["credentials.toml"], "a part file was left behind")
        self.assertIn("credentials.toml", stopped)
        self.assertNotIn("sk-OLD-old-old", stopped, "the line about the failure printed a key")

    def test_the_first_store_of_the_first_name_is_parsed_before_it_is_written(self):
        """The text is validated on every write, creation included, not only on a rewrite.

        A first store into an absent file used to skip the parse, so a value that serialises into TOML the
        parser refuses came back as a success -- and every later stage then failed its preflight reading that
        file, including a stage whose own keys were exported, because the file is read whole. So: refuse the
        bad one before anything is on disk, and read the good one back through the lookup.
        """
        bad, good = "sk-A1b2C3\x7f", "sk-A1b2C3\"d4E5"  # a raw DEL, and a quote that has to survive escaping

        stopped, held, names = self.refused("openalex_api_key", bad)
        self.assertIn("control character", stopped)
        self.assertIsNone(held, "the refused first store left a file behind")

        written, _, _, stopped = self.stored("core_api_key", good)
        self.assertIsNone(stopped, written)
        self.assertIn('core_api_key = "sk-A1b2C3\\"d4E5"', written, written)
        with credentials_home(written.rstrip("\n")):
            with unset("core_api_key"):
                with faked(offline):
                    self.assertEqual(self.module().credential("core_api_key"), good, "it did not read back")

    def test_the_store_writes_utf_8_as_the_lookup_reads_it(self):
        """utf-8 is named on both text streams, because `tomllib` reads the file as utf-8.

        A writer that followed the process's locale would, under an ASCII one, call a valid file unreadable, or
        write bytes the next lookup could not parse: one file, two encodings, and no error worth the name. A
        non-ASCII comment is the smallest case that shows it, because nothing about a key has to be exotic.
        """
        comment = "# la cl\u00e9 de la machine de travail"

        held, _, _, stopped = self.stored("core_api_key", "Kk-12345678", comment)
        self.assertIsNone(stopped, held)
        self.assertIn(comment, held, "the non-ASCII comment did not survive the rewrite")

        # The locale is not what decides this: both text streams must name utf-8, however the process is
        # configured. A box in UTF-8 mode would pass a behaviour-only test whatever the code did, so the two
        # calls are wrapped to demand the keyword -- the invariant, asserted rather than assumed.
        real_read, real_fdopen = pathlib.Path.read_text, os.fdopen

        def strict_read(self_path, *args, **kw):
            assert kw.get("encoding") == "utf-8", "path.read_text() would follow the process's locale"
            return real_read(self_path, *args, **kw)

        def strict_fdopen(handle, mode="r", *args, **kw):
            assert kw.get("encoding") == "utf-8", "os.fdopen() would follow the process's locale"
            return real_fdopen(handle, mode, *args, **kw)

        with mock.patch.object(pathlib.Path, "read_text", strict_read), mock.patch("os.fdopen", strict_fdopen):
            held, _, _, stopped = self.stored("zotero_api_key", "Kk-98765432", held.rstrip("\n"))
        self.assertIsNone(stopped, held)
        self.assertIn(comment, held, "the second store dropped the comment")
        with credentials_home(held.rstrip("\n")):
            with unset("core_api_key"):
                with faked(offline):
                    self.assertEqual(self.module().credential("core_api_key"), "Kk-12345678",
                                     "the file the store wrote is not the file the lookup reads")

    def test_the_platform_wait_the_store_uses_is_the_one_it_claims(self):
        """`LOCK` is the whole answer to "can two writers wait for each other here", so say what it is.

        The byte-range branch exists for the platforms that need it and cannot be run from this one: this box
        has no `os.locking`, so only its own path is exercised, and the claim about the other stays in the
        docstring rather than in a test that would pass without touching it.
        """
        self.assertEqual(self.module().LOCK, "flock", "this platform's wait changed, and store follows it")

    def test_two_stores_of_different_names_both_survive(self):
        """One writer at a time, so the second store reads the line the first one wrote.

        Both read the same file, both build their own replacement, and both `os.replace` would succeed:
        without a lock the last one to land silently drops the other's credential and says nothing about it.
        The lock is held on a sidecar across the read, the check and the replace, so the second store waits
        instead.
        """
        with credentials_home('core_api_key = "Kk-11111111"') as file:
            with faked(offline):
                credentials = self.module()
                held = os.open(file.with_name("credentials.toml.lock"), os.O_RDWR | os.O_CREAT, 0o600)
                fcntl.flock(held, fcntl.LOCK_EX)
                started, finished = [], []
                thread = threading.Thread(
                    target=lambda: finished.append(credentials.store("zotero_api_key", "Kk-22222222")))
                started.append(thread)
                thread.start()
                time.sleep(0.3)
                self.assertEqual(finished, [], "the second store wrote while the first one held the lock")
                fcntl.flock(held, fcntl.LOCK_UN)
                thread.join(10)
                os.close(held)

            self.assertEqual(finished and "written" or "", "written", "the second store never finished")
            self.assertEqual(tomllib.loads(file.read_text()), {"core_api_key": "Kk-11111111",
                                                              "zotero_api_key": "Kk-22222222"},
                             "the second store dropped a name the first one kept")

    def test_store_refuses_a_file_it_cannot_read_and_leaves_the_bytes(self):
        """The writer reads the file as text, so the writer needs the same guarded failure as the lookup.

        A file saved in another encoding, or one this run may not open, used to raise straight through `store`:
        a traceback instead of the one line, and no promise about the bytes. Each case is checked on the file
        as much as on the line -- a refusal that had truncated the file would still print the right sentence.
        """
        broken = b'core_api_key = "\xff\xfe not text"'
        plain = b'core_api_key = "Kk-11111111"\n'
        for label, break_the_file, expected in (
                ("not UTF-8", lambda f: f.write_bytes(broken), broken),
                ("not readable", lambda f: os.chmod(f, 0o000), plain)):
            with self.subTest(file=label):
                with credentials_home('core_api_key = "Kk-11111111"') as file:
                    break_the_file(file)
                    with faked(offline):
                        with self.assertRaises(SystemExit) as refused:
                            self.module().store("openalex_api_key", "sk-A1b2C3d4E5")

                    os.chmod(file, 0o600)  # so the bytes can be read back, however the file was broken
                    stopped = str(refused.exception.code)
                    self.assertIn("credentials.toml", stopped, stopped)
                    self.assertNotIn("Traceback", stopped)
                    self.assertNotIn("Kk-11111111", stopped, "the refusal quoted a key from the file")
                    self.assertEqual(file.read_bytes(), expected, f"{label}: the file was rewritten")

    def test_store_refuses_a_folder_it_cannot_make_and_creates_nothing(self):
        """Making the folder is a filesystem call like the rest, so it answers with the same one line."""
        with credentials_home() as file:
            with faked(offline):
                with mock.patch.object(pathlib.Path, "mkdir", side_effect=OSError(13, "Permission denied")):
                    with self.assertRaises(SystemExit) as refused:
                        self.module().store("openalex_api_key", "sk-A1b2C3d4E5")

            stopped = str(refused.exception.code)
            self.assertIn("credentials.toml", stopped, stopped)
            self.assertIn("cannot use the folder", stopped, stopped)
            self.assertFalse(file.exists(), "a folder doxo cannot make still got a key file")

    def test_store_refuses_a_lock_it_cannot_open_and_writes_nothing(self):
        """The sidecar lock is a filesystem call too: no write happens without it, and no traceback."""
        real = os.open

        with credentials_home() as file:
            def refusing_lock(path, *args, **kw):
                if str(path).endswith(".lock"):
                    raise OSError(13, "Permission denied")
                return real(path, *args, **kw)

            with faked(offline):
                with mock.patch("os.open", side_effect=refusing_lock):
                    with self.assertRaises(SystemExit) as refused:
                        self.module().store("openalex_api_key", "sk-A1b2C3d4E5")

            stopped = str(refused.exception.code)
            self.assertIn("cannot open the lock", stopped, stopped)
            self.assertIn("credentials.toml", stopped)
            self.assertFalse(file.exists(), "a store that could not take the lock wrote anyway")

    def test_a_filesystem_that_refuses_the_lock_writes_nothing(self):
        """A mount that answers ENOLCK or EOPNOTSUPP is a refusal naming the file, not an OSError.

        Writing unlocked is the one thing the lock forbids -- two runs would each report success and the last
        to replace would drop the other's key -- so acquisition failure declines the write and leaves the
        bytes alone, the same shape as every other path into this file.
        """
        with credentials_home('core_api_key = "Kk-11111111"') as file:
            before = file.read_bytes()
            with faked(offline):
                with mock.patch("fcntl.flock", side_effect=OSError(37, "No locks available")):
                    with self.assertRaises(SystemExit) as refused:
                        self.module().store("zotero_api_key", "Kk-22222222")

            stopped = str(refused.exception.code)
            self.assertIn("credentials.toml", stopped, stopped)
            self.assertIn("lock", stopped.lower(), stopped)
            self.assertNotIn("Kk-11111111", stopped, "the refusal quoted a key from the file")
            self.assertEqual(file.read_bytes(), before, "a store that could not lock wrote anyway")

    def test_without_an_interprocess_lock_the_store_refuses_rather_than_risk_a_lost_key(self):
        """No `fcntl`, no write. The re-read check narrows the read-to-replace window and does not close it.

        Two writers can both pass that check before either replaces, and the last to land drops the other's
        name while reporting success. So on a platform with no interprocess lock doxo declines to store a key
        and points at the environment, instead of promising an atomicity the module cannot enforce there.
        """
        with credentials_home('core_api_key = "Kk-11111111"') as file:
            before = file.read_bytes()
            with faked(offline):
                with mock.patch.object(self.module(), "LOCK", None):  # neither flock nor a byte-range lock
                    with self.assertRaises(SystemExit) as refused:
                        self.module().store("zotero_api_key", "Kk-22222222")

            stopped = str(refused.exception.code)
            self.assertIn("cannot lock", stopped, stopped)
            self.assertIn("credentials.toml", stopped)
            self.assertIn("environment", stopped, "the line does not say where the key can go instead")
            self.assertNotIn("Kk-11111111", stopped, "the refusal printed a key from the file")
            self.assertEqual(file.read_bytes(), before, "an unlocked platform still wrote")

    def test_another_run_part_file_is_left_where_it_is(self):
        """A part file this run did not open is not this run's to delete.

        Two `keys set` runs share one folder. With a name both would claim, the loser of the exclusive create
        would unlink the winner's work in progress and turn a valid write into a failure, so the part carries
        the process that made it and only that process removes it.
        """
        with credentials_home() as file:
            with faked(offline):
                other = file.with_name(f"{file.name}.tmp.{os.getpid() + 1}")
                other.write_text("another run's work in progress")
                self.module().store("core_api_key", "Kk-12345678")

                self.assertTrue(other.exists(), "doxo deleted a part file it never made")

    def refused(self, name, value, *lines):
        """Ask for a write doxo refuses: the file's text after it, the names in its folder, and the line."""
        held, names, _, stopped = self.stored(name, value, *lines)
        return stopped, held, names

    def test_a_refusal_names_the_file_and_echoes_no_value(self):
        """Every refusal is one line that names the file it spared and says what shape it expected."""
        for label, name, value, expected in (
                ("blank", "crossref_mailto", "   ", "placeholder"),
                ("a space in it", "core_api_key", f"sk-A1b2C3 {SECRET}", "one word"),
                ("no address", "crossref_mailto", "nobody-at-all", "address"),
                ("no link", "zotero_api_url", "library.example", "link"),
                ("too short", "openalex_api_key", "sk9", "short"),
                ("the trial key", "serpapi_key", "demo", "watermark"),
                ("a control character", "openalex_api_key", f"sk-A1b2C3\x1b{SECRET}", "control character"),
                ("a link for a key", "openalex_api_key", "https://example.org/k", "colon"),
                ("an address for a key", "core_api_key", "me@example.org", "at-sign"),
                ("a path for a key", "zotero_api_key", f"/home/me/{SECRET}", "slash"),
                ("a name doxo does not read", "openalex_api_token", "Kk-12345678", "no credential")):
            with self.subTest(value=label):
                stopped, held, names = self.refused(name, value, f'zotero_user_id = "{DIGITS}"')

                self.assertIsNotNone(stopped, f"{label}: the write went through")
                self.assertNotIn("\n\n", stopped, f"one line, not a traceback: {stopped!r}")
                self.assertIn(expected, stopped.lower(), stopped)
                self.assertIn("credentials.toml", stopped, f"{label}: the line did not name the file")
                self.assertNotIn(value, stopped, f"{label}: the refusal echoed the value back")
                self.assertNotIn(SECRET, stopped, f"{label}: the refusal quoted a key from the file")
                self.assertEqual(held, f'zotero_user_id = "{DIGITS}"\n', f"{label}: the file was written")
                self.assertEqual(names, ["credentials.toml"], f"{label}: a part file was left behind")

    def test_an_address_with_more_than_one_domain_label_is_stored(self):
        """A university's polite-pool address is the shape Crossref asks for, and it has dots in the domain.

        `j.smith@cs.mit.edu` names a person, a department and a host: a rule that read the last label as the
        whole domain refused the address the service told the researcher to give, and the stage that asks for it
        stops until they find a value doxo will accept. What the rule is for is the mistake, not the domain --
        no `@` at all, nothing after it, nothing after the final dot (bautheac/doxo#154).
        """
        for label, value in (("a subdomain", "j.smith@cs.mit.edu"),
                             ("three labels", "libraryThing@dc23nxw3v37q8h.data.ecm.cdc.gov"),
                             ("one label, as before", "me@example.org")):
            with self.subTest(address=label):
                held, _, _, stopped = self.stored("crossref_mailto", value)

                self.assertIsNone(stopped, held)
                self.assertEqual(tomllib.loads(held), {"crossref_mailto": value})

    def test_a_value_that_is_no_address_is_still_refused(self):
        """Widening the domain did not widen what counts as an address: the three mistakes still stop."""
        for label, value in (("no at-sign at all", "nobody-at-all"),
                             ("nothing after the at-sign", "me@"),
                             ("a domain with no dot", "me@localhost"),
                             ("nothing after the last dot", "me@example.")):
            with self.subTest(value=label):
                stopped, held, names = self.refused("unpaywall_email", value, f'zotero_user_id = "{DIGITS}"')

                self.assertIsNotNone(stopped, f"{value}: the write went through")
                self.assertIn("address", stopped.lower(), stopped)
                self.assertEqual(held, f'zotero_user_id = "{DIGITS}"\n', f"{value}: the file was written")
                self.assertEqual(names, ["credentials.toml"], f"{value}: a part file was left behind")

    def test_an_empty_value_is_refused_because_the_lookup_would_ignore_it(self):
        """C17 at the door: a blank is never written, so it can never be silently ignored later."""
        stopped, held, names = self.refused("core_api_key", "  ")

        self.assertIn("placeholder", stopped)
        self.assertIsNone(held, "a refused write made the file appear")
        self.assertEqual(names, [])


if __name__ == "__main__":
    unittest.main()
