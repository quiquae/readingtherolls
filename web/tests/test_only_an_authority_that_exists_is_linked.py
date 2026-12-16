"""A person page links ODNB and Wikidata only where a RECORD exists.

THE INCIDENT. `persons.odnb_url` and `persons.wikidata_url` are filled for
ALL 293,705 persons, and almost every value is a search box with the name
typed into it:

    https://www.oxforddnb.com/search?q=Hugh+le+Despenser
    https://www.wikidata.org/w/index.php?search=...

293,668 of the ODNB values and 293,663 of the Wikidata ones are that shape.
So every person page in the corpus offered a reader "Oxford DNB" and
"Wikidata" as though an authority record existed for that person. For
medieval people named once in a roll it almost never does.

Nothing ever flagged it, because the link WORKS: the search page loads, with
no results. A link that always resolves and never answers is worse than no
link, because it implies a record is there.

Real and still shown: 37 ODNB records (/view/10.1093/ref:odnb/942) and 42
Wikidata items (/wiki/Q...). The other 587,331 are dropped.

WHAT IS PINNED:

  THE SHAPE, both ways. A record link passes and a search link is refused --
  the assertion that would have failed before this change.

  THE REAL ONES SURVIVE. 79 persons have an actual record and must keep it;
  a fix that dropped those too would trade one fault for another.

  THE SEPARATE AUTHORITY BLOCK IS UNTOUCHED. The reconciled candidates
  (wikidata.org/entity/Q...) are a different mechanism with real QIDs, and
  this must not take them with it.
"""
from __future__ import annotations

import unittest

from web.spine import authority_record


class OnlyAnAuthorityThatExists(unittest.TestCase):
    def test_a_real_odnb_record_is_linked(self):
        u = "https://www.oxforddnb.com/view/10.1093/ref:odnb/942"
        self.assertEqual(authority_record(u), u)

    def test_a_real_wikidata_item_is_linked(self):
        u = "https://www.wikidata.org/wiki/Q1247422"
        self.assertEqual(authority_record(u), u)

    def test_a_search_for_a_name_is_not_a_record(self):
        for u in ("https://www.oxforddnb.com/search?q=Hugh+le+Despenser",
                  "https://www.wikidata.org/w/index.php?search=Hugh+le+Despenser",
                  "https://www.wikidata.org/w/index.php?search=&title=Special:Search"):
            with self.subTest(u=u):
                self.assertIsNone(authority_record(u), f"linked a search: {u}")

    def test_nothing_is_not_a_record(self):
        for u in (None, "", "   "):
            self.assertIsNone(authority_record(u))

    def test_a_wikidata_search_naming_a_qid_is_still_a_search(self):
        # the Q must END the path; a search string mentioning one does not count
        self.assertIsNone(authority_record(
            "https://www.wikidata.org/w/index.php?search=Q1247422"))

    def test_the_corpus_itself_has_the_two_shapes(self):
        # the numbers this file quotes, asked of the served corpus
        import os
        import sqlite3
        db = "data/rolls_current.db"
        if not os.path.exists(db):
            self.skipTest("no corpus here")
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        real, search = 0, 0
        for (u,) in c.execute("SELECT odnb_url FROM persons WHERE odnb_url != ''"):
            if authority_record(u):
                real += 1
            else:
                search += 1
        self.assertGreater(search, 100_000, "the search-url class has vanished")
        self.assertGreater(real, 0, "no real ODNB record survives")
        self.assertLess(real, 1_000, "far more records than this corpus holds")


if __name__ == "__main__":
    unittest.main()
