"""The number BEFORE a single Iowa head, taken only for a day read on the scan.

`_head_numbers` lends a single head n the number before it for a day of n's
accession month before its anniversary (`reader._in_turnover`): CPR 1338-40
p.415 prints `14 EDWARD III.` over `1340.` beside `Jan 23. Kennington.`, and
14 Edward III began on 25 January 1340, so 14 gives the day 1341 and 13 gives
it 1340, the year the page prints. The number then rests on the day's digits
alone: a printed `Jan. 28.` read `Jan. 23.` would meet 13 where the act is
14's. The review of 2026-11-23 found the same of the number after (a printed
`Oct. 23.` read `Oct. 28.` across Henry III's 28 October) and took it only
for a day read beside the act on the scan (`_IOWA_NEXT_UNREAD`).

Measured 2026-11-27 on the served corpus: of the 614 entries
`iowa_heads_redated.csv` re-dated, 2 took the number before a single head
(`e3v4-02860` p.415 `Jan 23.`, `e3v4-03507` p.485 `Jan. 4.`, both 1341 to
1340, regnal 14 to 13) and 2 the number after (`h3v5-02132`, `-00887`, read
2026-11-23). Read on their page PDFs at 400 dpi, both print the day they
carry: p.415's 3 opens on the left where the same page's `Jan. 28.` closes
both bowls of its 8. So a lent number, either side, is written only for a
day `iowa_rows_seen.csv` reads beside the act, and the two readings are
recorded there.
"""
from __future__ import annotations

import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalturnover                                  # noqa: E402
from etl.aalt import reigns                                     # noqa: E402
from etl.tests.test_the_iowa_head_read_on_its_pdf import (       # noqa: E402
    OTHER, _db, _moves, _named, _page, _seen, _text)
from etl.tests.test_the_iowa_range_leftovers import (            # noqa: E402
    _anniv, _iowa, _rows)
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    EDW3)


def _before(tmp_path, date="1341-01-23", raw="Jan. 23", regnal=14,
            day="Jan. 23."):
    """p.415: `14 EDWARD III.` over `1340.` beside the day, held as the
    year 14 gives it."""
    db = _db(tmp_path, date=date, year=int(date[:4]), regnal=regnal,
             king=EDW3, raw=raw)
    text = _text(_page("13 EDWARD III.", "1339.", day=day, body=OTHER),
                 _page("14 EDWARD III.", "1340.", day=day))
    return db, text, _seen(tmp_path, head="14", reads=regnal, years="1340")


def test_the_number_before_needs_its_day_read_on_the_scan(tmp_path):
    """Unread, the day's digits alone carry the act back across 25
    January: refused, and named as the number before."""
    db, text, seen = _before(tmp_path)
    cells, left = _iowa(db, text, seen)
    assert cells == [] and _named(left, "only the number before its head's")


def test_a_reading_of_another_day_does_not_lend_the_number_before(tmp_path):
    """The scan reads `Jan. 28.` beside the act: the day the row carries is
    not the one printed, so 13 is not its number."""
    db, text, seen = _before(tmp_path)
    cells, left = _iowa(db, text, seen,
                        rows=_rows(tmp_path, day="Jan. 28.", year="1340"))
    assert cells == [] and _named(left, "only the number before its head's")


def test_the_number_before_is_taken_for_a_day_read_beside_the_act(tmp_path):
    db, text, seen = _before(tmp_path)
    cells, left = _iowa(db, text, seen,
                        rows=_rows(tmp_path, day="Jan. 23.", year="1340"))
    assert _moves(cells) == {("entry_date", "1341-01-23", "1340-01-23"),
                             ("year", "1341", "1340"),
                             ("regnal_year", "14", "13")}


def test_each_lent_number_is_refused_under_its_own_name(tmp_path):
    db, text, seen = _before(tmp_path)
    _, left = _iowa(db, text, seen)
    assert left[regnalturnover._IOWA_PREV_UNREAD] == ["row"]
    assert regnalturnover._IOWA_NEXT_UNREAD not in left
    (tmp_path / "after").mkdir()
    db, text, seen = _anniv(tmp_path / "after")
    _, left = _iowa(db, text, seen)
    assert left[regnalturnover._IOWA_NEXT_UNREAD] == ["row"]
    assert regnalturnover._IOWA_PREV_UNREAD not in left


def test_the_heads_own_number_needs_no_read_day(tmp_path):
    """`Jan. 28.` under `14 EDWARD III.` over `1340.`, the text having read
    13: 14 itself gives the day 1340, so nothing is lent and nothing is
    asked of the scan, though the day is in the accession month."""
    db, text, seen = _before(tmp_path, date="1339-01-28", raw="Jan. 28",
                             regnal=13, day="Jan. 28.")
    cells, left = _iowa(db, text, seen)
    assert _moves(cells) == {("entry_date", "1339-01-28", "1340-01-28"),
                             ("year", "1339", "1340"),
                             ("regnal_year", "13", "14")}


def test_the_tracked_readings_of_the_two_dated_by_the_number_before():
    p = "patent-ia_iowa_"
    days = regnalturnover.read_iowa_row_days()
    rows = regnalturnover.read_iowa_rows()
    assert days[p + "e3v4-02860"] == (1, 23)
    assert days[p + "e3v4-03507"] == (1, 4)
    assert rows[p + "e3v4-02860"] == ("confirmed", "patent/ia_iowa_e3v4",
                                      415, 1340)
    assert rows[p + "e3v4-03507"] == ("confirmed", "patent/ia_iowa_e3v4",
                                      485, 1340)


_WHY = re.compile(r"under a head printing (\S+) (\w+), read on its PDF.*?"
                  r"regnal (\d+) gives (\d\d)-(\d\d) the year (\d+)\.")


def test_every_lent_number_the_ledger_wrote_has_its_day_read_on_the_scan():
    """Over the tracked ledger: each entry dated by a number its single
    head does not print (the one before or after) is read beside its own
    day in iowa_rows_seen.csv, so the guard re-proposes every one."""
    days = regnalturnover.read_iowa_row_days()
    path = regnalturnover.IOWA_LEDGER
    with open(path, newline="", encoding="utf-8") as f:
        ledger = [r for r in csv.DictReader(f)
                  if r["column"] == "entry_date" and r["status"] == "acted"]
    lent = {}
    for r in ledger:
        head, reign, regnal, mo, d, _ = _WHY.search(r["why"]).groups()
        if head.isdigit() and int(regnal) != int(head):
            lent[r["slug"]] = (int(regnal) - int(head), (int(mo), int(d)))
            assert reigns.regnal_start(reign, max(int(regnal), int(head)))
    assert sorted(lent) == ["patent-ia_iowa_e3v4-02860",
                            "patent-ia_iowa_e3v4-03507",
                            "patent-ia_iowa_h3v5-00887",
                            "patent-ia_iowa_h3v5-02132"]
    for slug, (side, day) in lent.items():
        assert side in (-1, 1) and days.get(slug) == day, slug
