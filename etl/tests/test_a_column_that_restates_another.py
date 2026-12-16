"""A column that merely restates another carries nothing of its own.

THE INCIDENT. `persons.odnb_url` and `persons.wikidata_url` were filled for
all 293,705 persons and almost every value was a search box with the name
typed in: `oxforddnb.com/search?q=Hugh+le+Despenser`. Every person page
offered "Oxford DNB" as though a record existed. The link always resolved
and never answered, so nothing flagged it for months.

WHY NO OTHER CHECK IN THIS FAMILY COULD SEE IT, which is the whole reason
this one exists:

  A DATA CONTRACT CANNOT. Great Expectations, pandera, Soda, dbt and deequ
  express completeness, validity and uniqueness per column; a 2024 survey of
  six such tools against ISO/IEC 25012 finds accuracy enters only where a
  reference dataset plays gold standard. That column was 100% complete and
  100% valid URLs.

  A DRIFT TEST CANNOT. A wrong-but-consistent column has a perfectly stable
  distribution, and a baseline captured while the bug was live certifies the
  bug on every run.

  FUNCTIONAL DEPENDENCY CANNOT, and was tried first: id, slug and
  canonical_name all determine each other and all carry real identity, which
  gave 117 meaningless "dependencies" in one table.

What works is asking whether the value is RECONSTRUCTIBLE from a neighbour
by a simple transform. Measured: odnb_url restates canonical_name in 98.8%
of rows, wikidata_url in 98.7%, and the rows that do NOT restate it are
exactly the 37 real ODNB records and 42 real Wikidata items -- so one pass
separates the fabricated values from the genuine.

WHAT IS PINNED:

  IT FINDS THE INCIDENT. Run over the served corpus it must still name
  odnb_url. A check that stopped finding the bug it was written for would
  pass silently.

  IT REPORTS RATHER THAN DECIDES. `canonical_name` restating forename and
  surname is a real restatement and entirely correct -- a name IS built from
  its parts. The check surfaces candidates for a human (decision 5); a
  version that tried to judge would have to be wrong about that one.

  IT SAYS HOW MUCH IT SAW, and a quoted column name cannot break it: one
  table here has a column called `from`.
"""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "says_nothing", os.path.join(ROOT, "scripts", "a_column_that_says_nothing.py"))
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)
DB = os.path.join(ROOT, "data", "rolls_current.db")


class AColumnThatRestatesAnother(unittest.TestCase):
    def test_a_url_built_from_a_name_is_a_restatement(self):
        self.assertIn("Hugh+le+Despenser",
                      {e for e in S.encodings("Hugh le Despenser")})

    def test_a_record_identifier_is_not(self):
        enc = S.encodings("Hugh le Despenser")
        url = "https://www.oxforddnb.com/view/10.1093/ref:odnb/7553"
        self.assertFalse(any(e and e in url for e in enc),
                         "a real record would be dropped as a restatement")

    def test_an_identifier_column_is_skipped_by_design(self):
        self.assertIn("slug", S.SKIP)
        self.assertIn("id", S.SKIP)

    def test_a_reserved_column_name_does_not_break_it(self):
        conn = sqlite3.connect(":memory:")
        conn.execute('CREATE TABLE t ("from" TEXT, name TEXT)')
        conn.executemany("INSERT INTO t VALUES (?,?)",
                         [(f"x{i}", f"x{i}") for i in range(300)])
        S.restatements(conn, "t")          # must not raise

    def test_it_still_finds_the_incident(self):
        if not os.path.exists(DB):
            self.skipTest("no corpus here")
        conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        hits = S.restatements(conn, "persons", limit=1500)
        named = {a for a, _, _, _ in hits}
        self.assertIn("odnb_url", named,
                      "the check no longer finds the fabricated authority link")

    def test_it_reports_rather_than_decides(self):
        # canonical_name restating its own parts is correct, and must still
        # be reported: the check offers candidates, it does not judge.
        if not os.path.exists(DB):
            self.skipTest("no corpus here")
        conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        hits = S.restatements(conn, "persons", limit=1500)
        self.assertTrue(any(a == "canonical_name" for a, _, _, _ in hits),
                        "the check has started judging which restatements count")


if __name__ == "__main__":
    unittest.main()
