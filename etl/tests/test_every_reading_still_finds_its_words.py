"""Every sum read on its scan still finds, in its entry's words, the reading it puts right.

`as_printed` replaces what the OCR read with what the scan prints, and says nothing where the OCR's words are not in the
entry: if an entry's text changes (a re-OCR fold, a re-ingest), its reading stops applying and the misread price comes
back (Hugh de Pateshull's 8,300 marks for 300). Measured on 25 November 2026 on the served corpus: 2,177 confirmed
readings of 2,170 entries, every one found in the ledger's order, none given twice; 15 record a sum the scan prints as
read (the dearest, read and found right). The corpus half reads `ROLLS_DB`, else data/rolls_current.db, read-only, and
is skipped where neither is linked (a worktree)."""
import collections
import csv
import os

import pytest

from etl.db import connect
from scripts import ward_marriage_prices as wmp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB = os.environ.get("ROLLS_DB") or os.path.join(ROOT, "data", "rolls_current.db")
STATUSES = {"proposed", "confirmed", "rejected", "withdrawn"}


def ledger():
    with open(wmp.SEEN, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_each_reading_is_given_once_and_says_who_read_it():
    rows = ledger()
    assert rows and {r["status"] for r in rows} <= STATUSES
    confirmed = [r for r in rows if r["status"] == "confirmed"]
    assert all(r["decided_by"].strip() and r["read"].strip() for r in confirmed)
    twice = [k for k, n in collections.Counter((r["slug"], r["read"]) for r in confirmed).items() if n > 1]
    assert not twice, twice
    assert all(not r["marks"] or float(r["marks"]) > 0 for r in rows)


@pytest.mark.skipif(not os.path.exists(DB), reason="no corpus linked here")
def test_every_confirmed_reading_finds_its_words_in_its_entry():
    by = collections.defaultdict(list)
    for r in ledger():
        if r["status"] == "confirmed":
            by[r["slug"]].append(r)
    conn = connect(DB, readonly=True)
    slugs, text = list(by), {}
    for k in range(0, len(slugs), 900):
        part = slugs[k:k + 900]
        text.update(conn.execute(f"SELECT slug, entry_text FROM entries WHERE slug IN ({','.join('?' * len(part))})",
                                 part).fetchall())
    gone = sorted(set(by) - set(text))
    assert not gone, f"entries no longer in the corpus: {gone[:10]}"
    lost = []
    for slug, rs in by.items():
        t = " ".join((text[slug] or "").split())
        for r in rs:                                   # in the ledger's order, as as_printed puts them
            if r["read"] not in t:
                lost.append((slug, r["read"]))
            t = t.replace(r["read"], r["printed"], 1)
    assert not lost, f"{len(lost)} readings no longer find their words: {lost[:10]}"
