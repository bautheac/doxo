"""Only `doxo.sources` names a source's API host.

A host written in a stage drifts from the one `doxo.sources` and `doxo.source_fetch` know (pacing, keys,
redirect rules). A stage that needs a source's API adds a function to `doxo.sources` and calls it.
Landing-page links (`https://arxiv.org/abs/`, `https://doi.org/`) and `serpapi.com` are not listed on purpose.
This reads the source, as `test_url_openers` does.
"""
import ast, unittest

from fake_network import ROOT

PACKAGE = ROOT / "src" / "doxo"
OWNERS = {"sources.py", "source_fetch.py"}
HOSTS = ("api.semanticscholar.org", "api.openalex.org", "api.core.ac.uk", "api.unpaywall.org",
         "api.crossref.org", "export.arxiv.org")


def hosts_named(source):
    """(line, host) for every string, f-string pieces included, that contains a source's API host."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for host in HOSTS:
                if host in node.value:
                    yield node.lineno, host


class OnlySourcesNamesHosts(unittest.TestCase):
    def test_no_other_module_names_an_api_host(self):
        for path in sorted(PACKAGE.glob("*.py")):
            if path.name in OWNERS:
                continue
            with self.subTest(module=path.name):
                self.assertEqual(list(hosts_named(path.read_text())), [],
                                 f"{path.name} names a source's API host: add a function to doxo.sources instead")


if __name__ == "__main__":
    unittest.main()
