"""The README's table of **Sources**, checked against what the stages really ask with.

The table is the one place a researcher sees every service doxo contacts before signing up for a key, so
each cell is a fact the code can disagree with: which variable a stage reads, whether it stops without it or
only sends it when it happens to be set, and which stages ask that service at all. `tests/test_docs.py`
binds the per-stage lines to each stage's own help; nothing there checks a table read the other way round,
per service, and a credential the code never reads is invisible to it. The same goes for the credential list
in `docs/protocol.md`, which once promised an OpenCitations token and an SSRN email no stage ever asked for.
"""
import ast, pathlib, re, unittest

from doxo.cli import STAGES
from fake_network import ENV, Response, run_doxo, throwaway_review

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
PROTOCOL = ROOT / "docs" / "protocol.md"
PACKAGE = ROOT / "src" / "doxo"

# Every service the table owes a row to, by the name a researcher signs up under. The library is Zotero, whose
# own server is what `doxo sync` asks by default; Altero is the same API self-hosted, reached by setting
# `zotero_api_url`, so it is a value in that row rather than a ninth row.
SOURCES = ("OpenAlex", "Semantic Scholar", "CORE", "arXiv", "Crossref", "Unpaywall", "SerpAPI", "Zotero")
STAGE_NAMES = tuple(stage for stage, _, _ in STAGES)
ARXIV_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'


def table_after(path, needle):
    """The rows of the first markdown table under a heading holding `needle`, header and separator left out."""
    lines = path.read_text().splitlines()
    at = next((n for n, line in enumerate(lines) if line.startswith("#") and needle in line), None)
    assert at is not None, f"{path.name} has no heading with {needle!r} in it"
    body = lines[at + 1:]
    stop = next((n for n, line in enumerate(body) if line.startswith("## ")), len(body))
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in body[:stop] if line.startswith("|")]
    assert len(rows) > 2, f"{path.name} holds no table under its {needle!r} heading"
    return rows[2:]


def cells():
    """The README's Sources rows as (source, credential, required, where to get it, stages)."""
    return table_after(README, "Source")


def quoted(cell):
    """The variable and stage names a cell writes in backticks."""
    return re.findall(r"`([^`]+)`", cell)


def help_credentials(stage):
    """The credential variables `doxo <stage> --help` names, which is every one it sends or stops without."""
    printed, code = run_doxo([stage, "--help"])
    assert code == 0, printed
    return {name for name in ENV if name in printed}


def stops_without(module):
    """The variables a stage stops without: its `ASKS_WITH`, read out of the file so the stage is not
    imported, which is what `tests/test_credentials.py` does for the same reason.

    A stage that gives up one Source over a missing key rather than stopping declares none, the way `doxo
    dedupe` already declares none for the key it sends only where set: `doxo search` asks OpenAlex and CORE
    with their keys, skips the Source whose key is absent, and stops for no key at all.
    """
    for node in ast.parse((PACKAGE / f"{module}.py").read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "ASKS_WITH" for t in node.targets):
            return set(ast.literal_eval(node.value))
    return set()


class SourcesTable(unittest.TestCase):
    """One row per **Source**, with the credential, its requiredness, where to get it, and the stages."""

    @classmethod
    def setUpClass(cls):
        cls.credentials = {stage: help_credentials(stage) for stage in STAGE_NAMES}
        cls.required = {stage: stops_without(module) for stage, module, _ in STAGES}

    def row(self, source):
        found = [row for row in cells() if source in row[0]]
        self.assertEqual(len(found), 1, f"the README table has {len(found)} rows mentioning {source}")
        return found[0]

    def test_the_table_has_one_row_for_every_source(self):
        rows = cells()
        self.assertEqual(len(rows), len(SOURCES), f"the table has {len(rows)} rows, not one per Source")
        for source in SOURCES:
            with self.subTest(source=source):
                self.row(source)

    def test_every_credential_the_table_names_is_one_the_code_reads(self):
        for row in cells():
            for name in quoted(row[1]):
                with self.subTest(credential=name):
                    self.assertIn(name, ENV, f"the table names {name}, which no stage reads")

    def test_every_credential_the_code_reads_has_a_row(self):
        listed = {name for row in cells() for name in quoted(row[1])}
        self.assertEqual(sorted(listed), sorted(ENV), "the table is not the list of variables doxo reads")

    def test_each_row_lists_the_stages_that_ask_that_source(self):
        for row in cells():
            named = quoted(row[1])
            if not named:
                continue  # arXiv asks for nothing, so no stage help names it by a variable
            with self.subTest(source=row[0]):
                asked = {stage for stage in STAGE_NAMES if set(named) & self.credentials[stage]}
                self.assertEqual(quoted(row[4]), sorted(asked, key=STAGE_NAMES.index),
                                 f"the {row[0]} row does not list the stages whose help names "
                                 f"{', '.join(sorted(named))}")

    def test_each_row_says_required_only_where_a_stage_stops_without_it(self):
        """The Required? cell is a verdict, not prose: **Yes** where every stage it lists stops without the
        variable, No where none of them do, and both halves named when only some of them do."""
        for row in cells():
            stages, verdict = quoted(row[4]), row[2]
            must = {stage for stage in stages if set(quoted(row[1])) & self.required[stage]}
            optional = set(stages) - must
            with self.subTest(source=row[0]):
                if not must or not optional:
                    self.assertEqual(verdict, "**Yes**" if must else "No",
                                     f"the {row[0]} row is not the verdict its stages give: "
                                     f"{sorted(must, key=STAGE_NAMES.index)} stop without "
                                     f"{row[1]}, {sorted(optional, key=STAGE_NAMES.index)} do not")
                    continue
                named = re.fullmatch(r"\*\*Yes\*\* for (.+); optional for (.+)", verdict)
                self.assertTrue(named, f"the {row[0]} row mixes two answers without naming both: {verdict!r}")
                self.assertEqual(set(quoted(named.group(1))), must, f"the {row[0]} row names the wrong stages "
                                                                    "as the ones that stop without it")
                self.assertEqual(set(quoted(named.group(2))), optional,
                                 f"the {row[0]} row calls {sorted(optional & set(quoted(named.group(1))))} "
                                 "more demanding than it is")

    def test_the_library_row_says_which_variable_is_the_way_off_the_default(self):
        """`zotero_api_url` is the one credential doxo reads with a default, and the row has to say so.

        The Required? column is a verdict about the row, and `doxo sync` stops for two of these three, so the
        row reads as though the address were needed too unless it is marked where it stands and the server it
        stands for is named (bautheac/doxo#164).
        """
        row = self.row("Zotero")
        credentials, where = row[1], row[3]
        self.assertIn("`zotero_api_url` (optional)", credentials,
                      f"the row does not mark the address optional: {credentials}")
        for other in ("zotero_api_key", "zotero_user_id"):
            self.assertNotIn(f"{other}` (optional)", credentials, f"the row calls {other} optional, which it is not")
        self.assertIn("Altero", where, "the row never says how a server of the researcher's own is reached")
        self.assertIn("`zotero_api_url`", where, "the row does not name the variable that reaches it")

    def test_every_row_says_where_to_get_the_credential(self):
        for row in cells():
            with self.subTest(source=row[0]):
                self.assertTrue("http" in row[3] or "No signup" in row[3],
                                f"the {row[0]} row names no place to get a credential")

    def test_crossref_wants_an_email_that_no_stage_will_run_without(self):
        """`doxo.sources.crossref` raises without it and both stages that ask it declare it, so the row
        cannot call it optional the way the protocol used to."""
        self.assertIn("crossref_mailto", quoted(self.row("Crossref")[1]))
        self.assertEqual({stage for stage in STAGE_NAMES if "crossref_mailto" in self.credentials[stage]},
                         {"expand", "bibliography"})
        self.assertEqual({stage for stage in STAGE_NAMES if "crossref_mailto" in self.required[stage]},
                         {"expand", "bibliography"})
        self.assertEqual(self.row("Crossref")[2], "**Yes**", "the Crossref row is not marked required")

    def test_the_readme_reaches_the_table_from_what_you_need(self):
        """The section a researcher reads first points at the table rather than repeating it."""
        lines = README.read_text().splitlines()
        at = next(n for n, line in enumerate(lines) if line.startswith("## What you need"))
        until = next(n for n, line in enumerate(lines) if n > at and line.startswith("## "))
        self.assertIn("the-sources-table", "\n".join(lines[at:until]),
                      "the 'What you need' section does not link the Sources table")

    def test_arxiv_is_asked_by_the_seed_search_without_any_credential(self):
        """The one row with no variable: `doxo search` still asks arXiv, and asks it for nothing."""
        asked = []

        def serve(request):
            asked.append(request)
            return Response(ARXIV_FEED)

        review = throwaway_review(self, "search-2026-12-14")
        printed, code = run_doxo(["search", "search-2026-12-14", "arxiv:Q1_llm_analyst_report"],
                                 review.root, serve)
        self.assertEqual(code, 0, printed)
        self.assertEqual([request.url.split("/")[2] for request in asked], ["export.arxiv.org"])
        for request in asked:
            self.assertFalse({"api_key", "email", "mailto"} & set(request.params), request.params)
            self.assertEqual([name for name in request.headers
                              if name.lower() in ("x-api-key", "authorization")], [])
            for secret in ENV.values():
                self.assertNotIn(secret, request.url)
        self.assertIn("search", quoted(self.row("arXiv")[4]))


class ProtocolListsOnlyCredentialsTheCodeReads(unittest.TestCase):
    """`docs/protocol.md` is the long form of the same list, and carries the same two facts."""

    def rows(self):
        return table_after(PROTOCOL, "Credential")

    def test_no_row_names_a_variable_no_stage_reads(self):
        for row in self.rows():
            for name in quoted(row[-1]):
                with self.subTest(credential=name):
                    self.assertIn(name, ENV, f"docs/protocol.md lists {name}, which no stage reads")

    def test_the_two_credentials_that_were_never_implemented_are_gone(self):
        text = PROTOCOL.read_text()
        for gone in ("opencitations_token", "ssrn_email"):
            self.assertNotIn(gone, text, f"docs/protocol.md still lists {gone}, which no code ever read")

    def test_the_library_row_says_what_doxo_asks_when_no_address_is_set(self):
        """The protocol is the long form of the same fact: with no `zotero_api_url`, the default is Zotero's own
        server, and a self-hosted one is the reason the variable exists at all (bautheac/doxo#164)."""
        row = next(row for row in self.rows() if "zotero_api_url" in quoted(row[-1]))
        self.assertIn("https://api.zotero.org", " ".join(row), "the row never names the server doxo asks by default")
        self.assertIn("Altero", row[3], "the row does not say what the address is for")

    def test_crossref_is_listed_as_required(self):
        """The protocol called it optional while `doxo.sources.crossref` raises without it."""
        row = next(row for row in self.rows() if "crossref_mailto" in quoted(row[-1]))
        self.assertTrue(row[2].startswith("**Yes"), f"docs/protocol.md calls Crossref {row[2]!r}")
        self.assertNotIn("Optional", row[2], f"docs/protocol.md still hedges: {row[2]!r}")


if __name__ == "__main__":
    unittest.main()
