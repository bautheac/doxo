"""`doxo.sources.semantic_scholar`: the base URL and the key of Semantic Scholar, in one place.

It is a module the stages share, so these tests call it as a stage does, over the faked network.
"""
import importlib, os, unittest

from fake_network import Response, faked

sources = importlib.import_module("doxo.sources")
source_fetch = importlib.import_module("doxo.source_fetch")


def ask(*args, key=None, **kwargs):
    """The request the call made, and what it returned. key=None leaves the variable unset."""
    seen = []

    def serve(request):
        seen.append(request)
        return Response({"paperId": "p1"})

    with faked(serve):
        os.environ.pop("semantic_scholar_api_key", None)
        if key is not None:
            os.environ["semantic_scholar_api_key"] = key
        answer = sources.semantic_scholar(*args, **kwargs)
    return seen[0], answer


def header(request, name):
    return {k.lower(): v for k, v in request.headers.items()}.get(name)


class SemanticScholar(unittest.TestCase):
    def test_the_request_goes_to_the_host_with_the_path_and_params(self):
        request, answer = ask("graph/v1/paper/DOI:10.1/x", params={"fields": "externalIds"})

        self.assertEqual(request.url, "https://api.semanticscholar.org/graph/v1/paper/DOI:10.1/x")
        self.assertEqual(request.params, {"fields": "externalIds"})
        self.assertEqual(answer.json(), {"paperId": "p1"})

    def test_a_key_that_is_set_goes_in_the_header(self):
        request, _ = ask("graph/v1/paper/x", key="K")

        self.assertEqual(header(request, "x-api-key"), "K")

    def test_a_key_that_is_unset_or_empty_sends_no_header(self):
        for key in (None, ""):
            with self.subTest(key=key):
                request, _ = ask("graph/v1/paper/x", key=key)
                self.assertIsNone(header(request, "x-api-key"))

    def test_the_body_and_other_headers_pass_through(self):
        request, _ = ask("graph/v1/paper/batch", headers={"X-Other": "1"}, body={"ids": ["a"]})

        self.assertEqual(request.method, "POST")
        self.assertEqual(request.body, b'{"ids": ["a"]}')
        self.assertEqual(header(request, "x-other"), "1")

    def test_require_turns_a_404_into_failed(self):
        with faked(lambda r: Response("", status=404)), self.assertRaises(source_fetch.Failed):
            sources.semantic_scholar("graph/v1/paper/x", request=source_fetch.require)

    def test_fetch_answers_a_404_with_none(self):
        with faked(lambda r: Response("", status=404)):
            self.assertIsNone(sources.semantic_scholar("graph/v1/paper/x"))


class Crossref(unittest.TestCase):
    def test_the_host_and_the_mailto_beside_the_callers_params(self):
        seen = []
        with faked(lambda r: seen.append(r) or Response({"message": {}})):
            os.environ["crossref_mailto"] = "me@example.org"
            sources.crossref("works", params={"filter": "prefix:10.2139"})

        self.assertEqual(seen[0].url, "https://api.crossref.org/works")
        self.assertEqual(seen[0].params, {"filter": "prefix:10.2139", "mailto": "me@example.org"})

    def test_the_mailto_is_read_when_the_request_is_made(self):
        seen = []
        with faked(lambda r: seen.append(r) or Response("")):
            os.environ["crossref_mailto"] = "first@example.org"
            sources.crossref("works/10.1%2Fx/transform/application/x-bibtex")
            os.environ["crossref_mailto"] = "second@example.org"
            sources.crossref("works")

        self.assertEqual([r.params["mailto"] for r in seen], ["first@example.org", "second@example.org"])

    def test_an_unset_mailto_is_a_key_error_before_any_request(self):
        seen = []
        with faked(lambda r: seen.append(r) or Response("")), self.assertRaises(KeyError):
            os.environ.pop("crossref_mailto", None)
            sources.crossref("works")

        self.assertEqual(seen, [])


def ask_with(call, variable, value, path, **kwargs):
    seen = []

    def serve(request):
        seen.append(request)
        return Response({"results": []})

    with faked(serve):
        os.environ[variable] = value
        call(path, **kwargs)
    return seen[0]


class Core(unittest.TestCase):
    def test_the_request_goes_to_the_host_with_the_key_as_a_bearer_header(self):
        request = ask_with(sources.core, "core_api_key", "K", "v3/search/works/", params={"q": "x"})

        self.assertEqual(request.url, "https://api.core.ac.uk/v3/search/works/")
        self.assertEqual(request.params, {"q": "x"})
        self.assertEqual(header(request, "authorization"), "Bearer K")
        self.assertNotIn("K", request.url)

    def test_require_turns_a_404_into_failed(self):
        os.environ["core_api_key"] = "K"
        with faked(lambda r: Response("", status=404)), self.assertRaises(source_fetch.Failed):
            sources.core("v3/search/works/", request=source_fetch.require)


class Unpaywall(unittest.TestCase):
    def test_the_request_goes_to_the_host_with_the_email_as_a_parameter(self):
        request = ask_with(sources.unpaywall, "unpaywall_email", "me@x.org", "v2/10.1%2Fx")

        self.assertEqual(request.url, "https://api.unpaywall.org/v2/10.1%2Fx")
        self.assertEqual(request.params, {"email": "me@x.org"})
        self.assertIsNone(header(request, "authorization"))

    def test_fetch_answers_a_404_with_none(self):
        os.environ["unpaywall_email"] = "me@x.org"
        with faked(lambda r: Response("", status=404)):
            self.assertIsNone(sources.unpaywall("v2/x"))


class OpenAlex(unittest.TestCase):
    def ask(self, *args, **kwargs):
        seen = []

        def serve(request):
            seen.append(request)
            return Response({"results": []})

        with faked(serve):
            os.environ["openalex_api_key"] = "k1"
            answer = sources.openalex(*args, **kwargs)
        return seen[0], answer

    def test_the_key_goes_as_api_key_beside_the_callers_params_on_the_openalex_host(self):
        request, answer = self.ask("works", params={"select": "id"})

        self.assertEqual(request.url, "https://api.openalex.org/works")
        self.assertEqual(request.params, {"select": "id", "api_key": "k1"})
        self.assertEqual(answer.json(), {"results": []})

    def test_no_params_still_sends_the_key(self):
        request, _ = self.ask("works/W1")

        self.assertEqual(request.params, {"api_key": "k1"})

    def test_require_turns_a_404_into_failed(self):
        os.environ["openalex_api_key"] = "k1"
        with faked(lambda r: Response("", status=404)), self.assertRaises(source_fetch.Failed):
            sources.openalex("works/W1", request=source_fetch.require)


if __name__ == "__main__":
    unittest.main()
