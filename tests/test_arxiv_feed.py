"""What `doxo search` and `doxo dedupe` record from an arXiv Atom feed with a new-style entry and an
old-style one, pinned before both took their entries from `doxo.sources.arxiv_entries`."""
import json, unittest

from fake_network import Response, run_doxo, throwaway_review, write
import test_search

FEED = '''<feed xmlns="http://www.w3.org/2005/Atom"
 xmlns:o="http://a9.com/-/spec/opensearch/1.1/" xmlns:a="http://arxiv.org/schemas/atom">
<o:totalResults>2</o:totalResults>
<entry><id>http://arxiv.org/abs/2401.01234v2</id><title>New Style</title>
<published>2024-01-02T00:00:00Z</published><summary>new abstract</summary>
<author><name>Ada Lovelace</name></author></entry>
<entry><id>http://arxiv.org/abs/hep-th/9901001v1</id><title>Old Style</title>
<published>2019-01-02T00:00:00Z</published><summary>old abstract</summary>
<author><name>Grace Hopper</name></author></entry>
</feed>'''

NEW_ONLY = FEED[:FEED.index("<entry><id>http://arxiv.org/abs/hep")] + "</feed>"


class SearchRecords(unittest.TestCase):
    def test_the_arxiv_ids_search_records(self):
        review = test_search.golden(self)
        run_doxo(["search", test_search.NAME], review.root,
                 test_search.served(arxiv=lambda request: Response(FEED)))
        rows = [json.loads(l) for l in (review.search(test_search.NAME) / "records.jsonl").read_text().splitlines()]
        got = [(r["title"], r["arxiv"]) for r in rows if r["source"] == "arxiv"]
        self.assertEqual(got, [("New Style", "2401.01234"), ("Old Style", None)])


class DedupeFills(unittest.TestCase):
    def run_dedupe(self, ids, feed=FEED):
        review = throwaway_review(self, "search-a")
        write(review.search("search-a") / "records.jsonl",
              [{"source": "web", "query": "Q", "arxiv": a, "title": None} for a in ids])
        run_doxo(["dedupe", "search-a"], review.root, lambda request: Response(feed))
        lines = (review.search("search-a") / "works.jsonl").read_text().splitlines()
        return [(w["arxiv"], w["title"], w["year"]) for w in map(json.loads, lines)]

    def test_a_new_style_entry_fills_its_work(self):
        self.assertEqual(self.run_dedupe(["2401.01234"], NEW_ONLY), [("2401.01234", "New Style", 2024)])

    def test_an_old_style_entry_in_the_feed_stops_the_stage(self):
        """The regex finds no ID in `hep-th/9901001v1`, and the stage fails with an AttributeError."""
        with self.assertRaises(AttributeError):
            self.run_dedupe(["2401.01234", "hep-th/9901001"])
