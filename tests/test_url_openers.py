"""Every request in the package goes through an opener built with a redirect handler.

`urllib.request.urlopen` is the module-level function, and it uses the default opener: the stock
`HTTPRedirectHandler`, which follows a 302 to whatever host the `Location` names and takes the request's
headers with it. `urllib` strips a few well-known headers on that hop (`Authorization` among them) and
nothing else, so a project's own header name crosses the host boundary intact.

That is how #4 leaked the library. `doxo sync` sets `Zotero-API-Key`, and its two requests were the only
ones in the package still calling `urlopen`: a redirect off the library sent the key to `storage.example`,
and sent it over plain HTTP to the same host's `http:` URL. `doxo source_fetch` has refused since #19 by
installing `Redirects`, and the sync stage -- which talks to the library with its own requests on purpose --
was simply never wired to it.

So the rule is the one `doxo source_fetch` and `doxo versions` already follow: build an opener with a
redirect handler and call `.open` on it. `urllib.request.urlopen` then has no legitimate use left in
`src/doxo`, and a third stage written the way these two were fails here rather in a library someone has to
clean by hand. `test_library_sync.Redirected` covers the behaviour; this covers the shape, so the next
request cannot reach the leaking function by default.
"""
import ast, unittest

from fake_network import ROOT

PACKAGE = ROOT / "src" / "doxo"


def default_opener_calls(source):
    """Lines asking the default opener for a connection: `urllib.request.urlopen(...)`, and the bare
    `urlopen(...)` that `from urllib.request import urlopen` allows."""
    tree = ast.parse(source)
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "urllib.request"
                for a in n.names}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr == "urlopen" or isinstance(f, ast.Name) and f.id == "urlopen":
            if isinstance(f, ast.Name) and f.id not in imported:
                continue  # some other module's urlopen, reached another way
            yield node.lineno


class NoDefaultOpener(unittest.TestCase):
    def test_no_module_in_the_package_calls_urlopen(self):
        for path in sorted(PACKAGE.glob("*.py")):
            with self.subTest(module=path.name):
                self.assertEqual(list(default_opener_calls(path.read_text())), [],
                                 f"{path.name} asks the default opener, which forwards headers across hosts")


if __name__ == "__main__":
    unittest.main()
