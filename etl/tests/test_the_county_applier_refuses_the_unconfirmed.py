"""`--apply` acts on nothing but the rows a human set to confirmed.

Written BEFORE running it, against the docstring's claim rather than the
code's behaviour, because `etl/countyaudit.py` writes to the corpus and was
named by exactly one test. Decision 5 is the rule it must keep: the machine
proposes, a human disposes, and a `proposed` row is not an instruction.

The four refusals the module promises, each its own test, so a failure names
which promise broke:

  a row that is not `confirmed` does nothing;
  a `review` row does nothing even when confirmed;
  a county that has changed since the row was written refuses, because the
    row was answering a question nobody is asking now;
  a proposed county the vocabulary does not know refuses, so a typo in a
    spreadsheet cannot invent a shire.

And the one positive, without which the four above would pass on a function
that does nothing at all.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import tempfile
import unittest

from etl.countyaudit import apply_decisions

FIELDS = ["slug", "recorded", "proposed", "verdict", "status", "basis"]


def corpus():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT,"
              " canonical_name TEXT, county TEXT, county_source TEXT,"
              " latitude REAL, longitude REAL, geocoding_source TEXT,"
              " geocoding_confidence REAL)")
    c.execute("INSERT INTO locations VALUES (1,'saham','Saham','Suffolk',"
              "'guess',52.6,0.8,'gazetteer',0.4)")
    c.commit()
    return c


def ledger(rows):
    fh = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in FIELDS})
    fh.close()
    return fh.name


def county_of(conn):
    return conn.execute("SELECT county FROM locations WHERE id=1").fetchone()[0]


class TheCountyApplierRefusesTheUnconfirmed(unittest.TestCase):
    def setUp(self):
        self.conn = corpus()
        self.paths = []

    def tearDown(self):
        for p in self.paths:
            os.unlink(p)

    def _apply(self, rows, write=True):
        p = ledger(rows)
        self.paths.append(p)
        return apply_decisions(self.conn, p, write=write)

    def test_a_proposed_row_changes_nothing(self):
        self._apply([dict(slug="saham", recorded="Suffolk", proposed="Norfolk",
                          verdict="set-county", status="proposed")])
        self.assertEqual(county_of(self.conn), "Suffolk",
                         "a machine proposal was carried out without a human")

    def test_a_review_row_changes_nothing_even_when_confirmed(self):
        self._apply([dict(slug="saham", recorded="Suffolk", proposed="Norfolk",
                          verdict="review", status="confirmed")])
        self.assertEqual(county_of(self.conn), "Suffolk",
                         "a row marked for review was treated as an instruction")

    def test_a_row_whose_county_has_since_changed_refuses(self):
        self._apply([dict(slug="saham", recorded="Norfolk", proposed="Devon",
                          verdict="set-county", status="confirmed")])
        self.assertEqual(county_of(self.conn), "Suffolk",
                         "a stale row was carried out against a moved world")

    def test_a_county_the_vocabulary_does_not_know_refuses(self):
        self._apply([dict(slug="saham", recorded="Suffolk", proposed="Noorfolk",
                          verdict="set-county", status="confirmed")])
        self.assertEqual(county_of(self.conn), "Suffolk",
                         "a typo in a spreadsheet invented a shire")

    def test_a_confirmed_row_is_carried_out(self):
        # without this the four refusals above would pass on a function that
        # does nothing at all
        self._apply([dict(slug="saham", recorded="Suffolk", proposed="Norfolk",
                          verdict="set-county", status="confirmed",
                          basis="the printed index")])
        self.assertEqual(county_of(self.conn), "Norfolk",
                         "a confirmed decision was not carried out")

    def test_write_off_changes_nothing(self):
        self._apply([dict(slug="saham", recorded="Suffolk", proposed="Norfolk",
                          verdict="set-county", status="confirmed")],
                    write=False)
        self.assertEqual(county_of(self.conn), "Suffolk",
                         "the plan was carried out although write was off")


if __name__ == "__main__":
    unittest.main()
