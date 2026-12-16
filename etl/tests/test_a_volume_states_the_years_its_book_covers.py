"""A volume title must state the years the printed book covers.

Six of the fifteen Iowa volumes did not, and Richard II vol. VI was out by
seventeen years: the site called it "Patent Rolls, Richard II (1379 to 1399)"
where the Public Record Office printed "A.D. 1396-1399" on its title page. The
years appear to have been taken from the machine-read entry dates, whose outer
bounds include misreadings -- that volume's entries run 1378 to 1399 -- so the
noise became the title.

It mattered more than a wrong caption, because `web/routes/dimensions.py` makes
the title THE AUTHORITY: where a volume's stated years disagree with the years
read from its entries, the page shows the disagreement and believes the title.
A wrong title was therefore being trusted over the data, and published to
machines as `temporalCoverage` as well.

What is tested here:

  * `retitle` rewrites only the year pair and leaves the editor's wording
    alone, and declines a title it cannot read two years out of;
  * `disagreements` finds the six and nothing else, against the spans
    `etl.aalt.discover` read off the page PDFs' own metadata;
  * a human veto in the decisions file is honoured;
  * `web.seo.volume_span` prefers the title, so the page and the structured
    data cannot say different things.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import tempfile
import unittest

from etl import printed_spans as ps

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# The six as they stood in the served corpus on 22 September 2026, with the
# spans printed on their title pages.
KNOWN_BAD = [
    ("patent/ia_iowa_e3v7", "Patent Rolls, Edward III (1345–1357)", 1345, 1348),
    ("patent/ia_iowa_e3v11", "Patent Rolls, Edward III (1358–1364)", 1358, 1361),
    ("patent/ia_iowa_e3v13", "Patent Rolls, Edward III (1356–1372)", 1364, 1367),
    ("patent/ia_iowa_e3v15", "Patent Rolls, Edward III (1366–1375)", 1370, 1374),
    ("patent/ia_iowa_r2v2", "Patent Rolls, Richard II (1380–1385)", 1381, 1385),
    ("patent/ia_iowa_r2v6", "Patent Rolls, Richard II (1379–1399)", 1396, 1399),
]


def _corpus(rows) -> str:
    """A throwaway db with just the volumes table these tests need."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE volumes (volume_code TEXT PRIMARY KEY,"
                 " title TEXT, date_range_start TEXT, date_range_end TEXT)")
    conn.executemany("INSERT INTO volumes (volume_code, title) VALUES (?,?)",
                     rows)
    conn.commit()
    conn.close()
    return path


class Retitle(unittest.TestCase):

    def test_only_the_years_change(self):
        self.assertEqual(
            ps.retitle("Patent Rolls, Richard II (1379–1399)", 1396, 1399),
            "Patent Rolls, Richard II (1396–1399)")

    def test_the_editors_wording_is_untouched(self):
        got = ps.retitle("Calendar of the Patent Rolls, Edward III, vol. VII,"
                         " A.D. 1345-1357 (Record Commission)", 1345, 1348)
        self.assertEqual(got, "Calendar of the Patent Rolls, Edward III,"
                              " vol. VII, A.D. 1345-1348 (Record Commission)")

    def test_a_title_with_one_year_is_not_guessed_at(self):
        for title in ("Patent Rolls, Henry V", "Charter Rolls (1226)", "", None):
            self.assertEqual(ps.retitle(title, 1413, 1416), title)

    def test_a_correct_title_survives_a_rewrite_unchanged(self):
        t = "Patent Rolls, Henry V (1413–1416)"
        self.assertEqual(ps.retitle(t, 1413, 1416), t)


class Disagreements(unittest.TestCase):

    def test_it_finds_the_six_and_only_the_six(self):
        rows = [(c, t) for c, t, _, _ in KNOWN_BAD] + [
            ("patent/ia_iowa_h5v1", "Patent Rolls, Henry V (1413–1416)"),
            ("patent/ia_iowa_h3v3", "Patent Rolls, Henry III (1232–1247)"),
        ]
        spans = {c.rsplit("iowa_", 1)[-1]: (a, b) for c, _, a, b in KNOWN_BAD}
        spans["h5v1"] = (1413, 1416)
        spans["h3v3"] = (1232, 1247)
        path = _corpus(rows)
        try:
            conn = sqlite3.connect(path)
            got = ps.disagreements(conn, spans)
            conn.close()
        finally:
            os.unlink(path)
        self.assertEqual(sorted(r["volume_code"] for r in got),
                         sorted(c for c, _, _, _ in KNOWN_BAD))
        by = {r["volume_code"]: r for r in got}
        self.assertEqual(by["patent/ia_iowa_r2v6"]["title_now"],
                         "Patent Rolls, Richard II (1396–1399)")
        self.assertEqual(by["patent/ia_iowa_r2v6"]["status"], "proposed")

    def test_a_volume_with_no_printed_span_is_left_alone(self):
        path = _corpus([("patent/ia_iowa_e3v10",
                         "Patent Rolls, Edward III (1331–1358)")])
        try:
            conn = sqlite3.connect(path)
            self.assertEqual(ps.disagreements(conn, {}), [])
            conn.close()
        finally:
            os.unlink(path)


class AHumanVeto(unittest.TestCase):

    def test_rejected_keeps_the_curators_title(self):
        path = _corpus([("patent/ia_iowa_r2v6",
                         "Patent Rolls, Richard II (1379–1399)")])
        dtmp = tempfile.mkdtemp()
        decisions = os.path.join(dtmp, "printed_span_decisions.csv")
        with open(decisions, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=ps.FIELDS)
            w.writeheader()
            w.writerow({"volume_code": "patent/ia_iowa_r2v6",
                        "printed_first": "1396", "printed_last": "1399",
                        "title_was": "Patent Rolls, Richard II (1379–1399)",
                        "title_now": "Patent Rolls, Richard II (1396–1399)",
                        "status": "rejected", "decided_by": "a curator",
                        "proposed_by": ps.PROPOSER, "note": "on purpose"})
        old_dec, old_cand = ps.DECISIONS, ps.CANDIDATES
        cand = os.path.join(dtmp, "wayback_candidates.csv")
        with open(cand, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["volume", "year_first",
                                               "year_last"])
            w.writeheader()
            w.writerow({"volume": "r2v6", "year_first": "1396",
                        "year_last": "1399"})
        ps.DECISIONS, ps.CANDIDATES = decisions, cand
        try:
            done = ps.correct(path, quiet=True)
            self.assertEqual(done["vetoed"], 1)
            self.assertEqual(done["changed"], 0)
            conn = sqlite3.connect(path)
            title = conn.execute("SELECT title FROM volumes").fetchone()[0]
            conn.close()
            self.assertEqual(title, "Patent Rolls, Richard II (1379–1399)")
        finally:
            ps.DECISIONS, ps.CANDIDATES = old_dec, old_cand
            os.unlink(path)


class ThePageAndTheStructuredDataAgree(unittest.TestCase):

    def test_volume_span_prefers_the_title(self):
        from web.seo import volume_span

        class Row(dict):
            def keys(self):
                return list(super().keys())

        # the title states years: they win, even against a wider reading
        self.assertEqual(volume_span(Row(title="Patent Rolls, Richard II"
                                               " (1396 to 1399)",
                                         date_range_start="1378-10-03",
                                         date_range_end="1399-09-29")),
                         "1396 to 1399")
        # no years in the title: the reading is what there is
        self.assertEqual(volume_span(Row(title="Close Rolls, Henry III",
                                         date_range_start="1204-01-01",
                                         date_range_end="1224-12-31")),
                         "1204 to 1224")
        # one year only is not a span
        self.assertEqual(volume_span(Row(title="Charter Rolls (1226)",
                                         date_range_start="1226-01-01",
                                         date_range_end="1226-12-31")),
                         "1226")


if __name__ == "__main__":
    unittest.main()
