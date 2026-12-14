"""Credentials: name the variable, never a store.

doxo asks its sources with credentials it finds in two places: the environment first, then one file of the
researcher's own, outside every project (bautheac/doxo#158, ADR 0007). Not a field of doxo.toml, which is
committed with the search, and not a word on the command line. Four rules, each proved through the command
with the network faked, on a throwaway **Review**.

A stage missing a credential it needs stops before it opens or asks anything, and names it and says where to
set it: so a key never set costs one line rather than half a run and a traceback. No run ever prints or
writes a value: the fake values are distinct strings, and none of them may appear anywhere a researcher would
paste a log. Every subcommand's --help says which credentials that stage asks with, and nothing about where
they came from: no store, no tool. The file is read only for a name the environment does not hold, and an
empty value written in the file is a placeholder rather than a credential while an empty one in the
environment is a value -- said apart, so neither is silently ignored. And nothing a test runs reaches the
config folder this machine really uses: `faked` points XDG_CONFIG_HOME at a throwaway one.

The stages that ask with a key are the eight that reach a source. dedupe asks arXiv, and Semantic Scholar with a key only where set, and inbox,
agreement and check ask nothing, so they declare none and their help must name none. Each stage names
its variables in ASKS_WITH, read here out of the file rather than by importing it, and what it declares
is checked against what its code actually reads: a preflight cannot quietly fall behind a new lookup.
"""
import ast, contextlib, os, pathlib, re, tempfile, unittest
from unittest import mock

from fake_network import (ENV, Response, assert_stopped, credentials_home, offline, run_doxo,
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
    """With one required variable unset, the stage stops before any ask, names it, writes nothing."""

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

    def test_search_stops_for_the_openalex_and_core_keys(self):
        # search asks OpenAlex and CORE with these. Semantic Scholar is asked with its key only when
        # one is set, so a run goes on without it: see test_it_goes_on_without_a_semantic_scholar_key.
        self.stops(["search", SEARCH], "openalex_api_key", "core_api_key")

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

    def test_sync_stops_for_the_three_library_variables(self):
        self.shortlist("W0001", status="unres")
        self.stops(["sync", "--dry-run"], "altero_api_url", "altero_api_key", "altero_user_id")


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
                         'os.getenv("altero_api_key")', 'environ["openalex_api_key"]',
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

    `search` asks OpenAlex with openalex_api_key as an `api_key` parameter and CORE with core_api_key as a
    bearer token, so which value doxo used is read back off the ask rather than off anything it prints.
    """

    def setUp(self):
        self.review = throwaway_review(self, SEARCH)

    def answers(self, asked):
        """A serve that records each request and answers it with nothing, so a run goes on to the end."""
        def serve(request):
            asked.append(request)
            if "arxiv" in request.url:
                return Response(EMPTY_FEED)
            return Response({"results": [], "meta": {"count": 0}, "total": 0, "data": [], "totalHits": 0})
        return serve

    def searched(self, *lines, without=(), holds=None, home=None, asked=None, xdg=True):
        """Run `doxo search` against a credentials file of `lines`, standing in HOME where one is given.

        A name in `without` is set nowhere at all, so the file is the only place it can come from; `holds`
        goes into the overlay rather than the shell, because the faked world is what a run reads. `xdg=False`
        leaves the config variable empty, which is the unset case: doxo then reads the file under HOME.
        """
        seen = asked if asked is not None else []

        with credentials_home(*lines, xdg=xdg):
            with unset(*without):
                with mock.patch.dict(ENV, holds or {}):
                    with mock.patch.dict(os.environ, {"HOME": home} if home else {}):
                        return run_doxo(["search", SEARCH], self.review.root, self.answers(seen))

    def sent(self, asked, name):
        """The `api_key` parameter of the ask that went to OpenAlex, or None where there was none."""
        return next((r.params.get("api_key") for r in asked if "openalex" in r.url), None)

    def test_a_value_from_the_file_is_the_one_sent(self):
        asked = []
        run = self.searched('openalex_api_key = "key-from-the-file"',
                            'core_api_key = "core-from-the-file"',
                            without=("openalex_api_key", "core_api_key"), asked=asked)

        self.assertEqual(run.code, 0, run.printed)
        self.assertEqual(self.sent(asked, "openalex"), "key-from-the-file")
        bearer = next(({k.lower(): v for k, v in r.headers.items()}.get("authorization")
                       for r in asked if "core" in r.url), None)
        self.assertEqual(bearer, "Bearer core-from-the-file")

    def test_the_environment_wins_over_the_file(self):
        """Both places hold the name: the environment's value is what goes out, and the file is not read
        for it -- which is what a researcher's launcher and CI depend on (ADR 0007)."""
        asked = []
        run = self.searched('openalex_api_key = "key-from-the-file"', asked=asked)

        self.assertEqual(run.code, 0, run.printed)
        self.assertEqual(self.sent(asked, "openalex"), ENV["openalex_api_key"])

    def test_an_empty_environment_value_is_still_the_environments(self):
        """Set-but-empty in the environment means set to nothing: the file is not reached for it.

        That is what a shell that exports a name and forgets the value has always meant, and adding a second
        source does not change it. The other empty -- a blank value in the file -- is the test after this one
        and the opposite answer, on purpose: a file is edited by hand, and a blank line means "to fill in".
        """
        asked = []
        run = self.searched('openalex_api_key = "key-from-the-file"', holds={"openalex_api_key": ""},
                            asked=asked)

        self.assertEqual(run.code, 0, f"an empty variable stopped a run it used to let through: {run.printed}")
        self.assertIn("openalex", "".join(r.url for r in asked), "the stage skipped OpenAlex altogether")
        self.assertNotEqual(self.sent(asked, "openalex"), "key-from-the-file",
                            "the file's value was sent beside an environment that already holds the name")

    def test_an_empty_value_in_the_file_leaves_the_name_unset(self):
        """A blank line in the file is a placeholder, so the stage stops and names what to set."""
        asked = []
        run = self.searched('openalex_api_key = ""', 'core_api_key = "core-from-the-file"',
                            without=("openalex_api_key",), asked=asked)

        self.assertEqual(run.code, 1, run.printed)
        self.assertIn("openalex_api_key", run.printed)
        self.assertIn("environment", run.printed, "the line says the other place it could be set")
        self.assertIn("doxo keys set openalex_api_key", run.printed, "the line does not name the fix")
        self.assertEqual(run.printed.count("\n"), 1, f"a stop is one line, not a traceback: {run.printed!r}")
        self.assertEqual(asked, [], "the stage asked a source on a credential the file left blank")

    def test_no_credentials_file_means_not_set_and_is_not_an_error(self):
        """The folder is there and the file is not: the run stops for the key it lacks, not for the file."""
        run = self.searched(without=("openalex_api_key", "core_api_key"))

        self.assertEqual(run.code, 1, run.printed)
        self.assertIn("openalex_api_key", run.printed)
        self.assertNotIn("TOML", run.printed, "a file that is simply not there is not an unreadable file")

    def test_a_file_that_is_not_toml_stops_the_run_and_keeps_its_values(self):
        self.unreadable_file(f"openalex_api_key = {SECRET}", SECRET, "not TOML")

    def test_a_name_held_as_a_number_stops_the_run_naming_the_file(self):
        """doxo would send `471147114711` where a key belongs, so it stops instead -- and does not print it."""
        self.unreadable_file(f"openalex_api_key = {DIGITS}", DIGITS, "other than text")

    def unreadable_file(self, line, planted, *named):
        """One search run against a file holding `line`, which doxo cannot use: one line naming the file.

        `assert_stopped` is the shape a stopped run leaves -- exit 1, that file as it was, one line naming it
        and saying nothing was written, and no key printed -- with the file's own text planted as one of the
        overlay's values, so the loop it was written for holds the file to that rule too. The run must also
        ask no source and write nothing into the **Review** with a credential it could not read.
        """
        asked = []
        with mock.patch.dict(ENV, {"planted-in-the-file": planted}):
            with credentials_home(line) as file:
                with unset("openalex_api_key", "core_api_key"):
                    before = tree(self.review.root)

                    assert_stopped(self, ["search", SEARCH], self.review.root, file, refused(asked), *named)

                    self.assertEqual(tree(self.review.root), before, "doxo wrote with an unreadable file")
                    run = run_doxo(["search", SEARCH], self.review.root, refused([]))
                    self.assertEqual(run.printed.count("\n"), 1, f"one line, not a traceback: {run.printed!r}")
                    self.assertEqual(asked, [], "a source was asked on a file doxo cannot read")

    def test_xdg_points_at_the_file_and_home_is_neither_read_nor_written(self):
        """The file doxo reads is the one XDG_CONFIG_HOME names, not the one sitting in the home folder.

        Nothing else in this suite isolates HOME, so it is stood in for here as well: the stand-in holds a
        file of its own, and is checked to have kept its exact bytes, so a run that reached it -- or wrote to
        it -- could not pass unnoticed.
        """
        line = 'openalex_api_key = "key-from-the-home-folder"'

        with tempfile.TemporaryDirectory() as home:
            kept = home_config(home, line)
            run = self.searched(without=("openalex_api_key", "core_api_key"), home=home)

            self.assertEqual(run.code, 1, run.printed)
            self.assertIn("openalex_api_key", run.printed, "the stop was not for the name it should be")
            self.assertNotIn("key-from-the-home-folder", run.printed, "the home folder's file was read out")
            self.assertEqual(kept.read_text(), line + "\n", "doxo touched the home folder's file")

    def test_with_xdg_unset_the_file_is_found_under_home(self):
        """`~/.config/doxo/credentials.toml` is the default, so a researcher with no XDG_CONFIG_HOME still has
        a file doxo reads. HOME is stood in for, because the machine's own is never opened."""
        line = 'openalex_api_key = "key-from-the-home-folder"'
        asked = []

        with tempfile.TemporaryDirectory() as home:
            home_config(home, line + "\ncore_api_key = \"core-from-the-home-folder\"")
            run = self.searched(without=("openalex_api_key", "core_api_key"), home=home, asked=asked,
                                xdg=False)

            self.assertEqual(run.code, 0, run.printed)
            self.assertEqual(self.sent(asked, "openalex"), "key-from-the-home-folder")

if __name__ == "__main__":
    unittest.main()
