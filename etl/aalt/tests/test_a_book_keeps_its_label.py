"""A book in `data/aalt/scan_duplicates.csv` is named by the scan kept for it.

Found 2026-11-10: `rows_for` numbered a roll's books in span order over the
run's population (`patent 23`), so a book joining another, or a population
growing, renumbered every later book of its roll. Between main's per-source
runs and the one population 30 `patent` labels moved, and a whole restatement
of the served corpus on 2026-11-11 moved 84 labels whose row's verdict had not
moved. The curation page keyed a row by that label, so a row decided under one
number was looked up under another.

The label is now the identifier of the scan kept for the book: it moves only
when the keeper does, and then the row's own verdict (`over`) moves with it.
"""
from __future__ import annotations

import csv
import os

from etl.aalt import pickscan as ps

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
LEDGER = os.path.join(ROOT, "data", "aalt", "scan_duplicates.csv")

# What a row says about its book: the verdict and the figures. A row whose
# columns here are unchanged must come back from a restatement unchanged.
VERDICT = ("chosen", "over")
FIGURES = ("entries", "dated", "words", "year_first", "year_last", "margin",
           "shared", "unmatched")


def _scan(ident, words, first, last, book=None):
    return {"identifier": ident, "roll": ident.split("/")[0],
            "entries": words // 10, "dated": words // 10, "words": words,
            "years": [], "span": (first, last), "at": ident,
            "book": book or ident, "note": ""}


def _judge(scans):
    """The real grouping, choosing and labelling, over scans whose text is
    empty: `same` reads the book a test assigns, and every cost is 0."""
    rows = ps.judge([dict(s) for s in scans], lambda at: {},
                    lambda a, b: a["book"] == b["book"], quiet=True)
    return {r["identifier"]: r for r in rows}


def _moved(before, after):
    return {i for i in before if i in after and before[i] != after[i]}


def test_a_book_is_named_by_the_scan_kept_for_it():
    rows = _judge([_scan("patent/ia_a", 1000, 1232, 1247, "x"),
                   _scan("patent/ia_b", 900, 1232, 1247, "x"),
                   _scan("patent/ia_c", 500, 1250, 1260)])
    assert rows["patent/ia_a"]["chosen"] == "yes"
    assert rows["patent/ia_a"]["volume"] == "patent/ia_a"
    assert rows["patent/ia_b"]["over"] == "patent/ia_a"
    assert rows["patent/ia_b"]["volume"] == "patent/ia_a"
    assert rows["patent/ia_c"]["volume"] == "patent/ia_c"
    # One rule names a book in a fresh survey and in a row already written.
    assert all(r["volume"] == ps.book_label(r) for r in rows.values())


def test_a_book_joining_the_population_moves_no_other_row():
    """A new book filed before every other moved every later label of its
    roll when books were numbered; now it moves nothing it is not."""
    old = [_scan("patent/ia_a", 1000, 1232, 1247, "x"),
           _scan("patent/ia_b", 900, 1232, 1247, "x"),
           _scan("patent/ia_c", 800, 1250, 1260),
           _scan("patent/ia_d", 700, 1270, 1280)]
    before = _judge(old)
    after = _judge([_scan("patent/ia_new", 600, 1216, 1225)] + old)
    assert set(after) - set(before) == {"patent/ia_new"}
    assert _moved(before, after) == set()


def test_a_book_joining_another_moves_only_rows_whose_verdict_moved():
    """`patent/ia_iowa_h3v3` found to be a second scan of the Archive's CPR
    1232-1247 renumbered 30 later patent books. Here the book that joins and
    the book it joins move, the first in its verdict and the second in its
    margin, and the book after them does not move at all."""
    apart = _judge([_scan("patent/ia_a", 1000, 1232, 1247, "x"),
                    _scan("patent/ia_b", 900, 1235, 1250, "y"),
                    _scan("patent/ia_c", 800, 1260, 1270, "z")])
    joined = _judge([_scan("patent/ia_a", 1000, 1232, 1247, "x"),
                     _scan("patent/ia_b", 900, 1235, 1250, "x"),
                     _scan("patent/ia_c", 800, 1260, 1270, "z")])
    assert _moved(apart, joined) == {"patent/ia_a", "patent/ia_b"}
    assert joined["patent/ia_b"]["volume"] == "patent/ia_a"
    for ident in ("patent/ia_a", "patent/ia_b"):
        was, now = apart[ident], joined[ident]
        assert any(was[c] != now[c] for c in VERDICT + FIGURES), ident


def test_a_label_moves_only_with_the_verdict():
    """The label is the keeper's identifier, so a row cannot change its
    label without changing whether it is kept or what it loses to."""
    row = {"identifier": "close/ia_b", "chosen": "", "over": "close/ia_a"}
    assert ps.book_label(row) == "close/ia_a"
    assert ps.book_label({"identifier": "close/ia_a", "chosen": "yes",
                          "over": ""}) == "close/ia_a"
    # A hand-written row naming no keeper is its own book.
    assert ps.book_label({"identifier": "close/ia_c"}) == "close/ia_c"


def test_the_ledger_names_every_book_by_its_kept_scan():
    """The tracked file, decided rows too: the label is the machine's name
    for the book, a function of the row's own verdict, and never a human's
    word, so it is restated with the rest."""
    with open(LEDGER, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows, LEDGER
    wrong = [r["identifier"] for r in rows
             if r["volume"] != ps.book_label(r)]
    assert wrong == [], f"{len(wrong)} of {len(rows)}: {wrong[:5]}"


# ------------------------------------------- a note written on a proposed row

def test_a_note_written_on_a_proposed_row_rides_over_its_restatement(
        tmp_path):
    """A proposed row is restated whole, so the notes sessions wrote on 67
    of them (`added 2026-10-11: ...`, and the evidence for 6 nominations
    still waiting for the owner, `nominated 2026-11-10: ...`) went with
    each restatement. The machine's own sentence is restated; a note it did
    not write is kept after it, as `web.curate.decide` keeps a curator's."""
    path = str(tmp_path / "scan_duplicates.csv")
    ps.write_decisions(path, [
        {"identifier": "close/ia_b", "over": "close/ia_a", "status":
         "proposed", "decided_by": "etl.aalt.pickscan",
         "note": "nominated 2026-11-10: read against the printed book"},
        {"identifier": "close/ia_a", "chosen": "yes", "status": "proposed",
         "decided_by": "etl.aalt.pickscan",
         "note": "near tie, 0.9% ahead of close/ia_b on words; checked"},
        {"identifier": "close/ia_c", "chosen": "yes", "status": "proposed",
         "decided_by": "etl.aalt.pickscan",
         "note": "near tie, 1.1% ahead of close/ia_d on words"},
        # --dir mode puts what its parser said first in a note; said again,
        # it is this pass's word, not a second one
        {"identifier": "close/ia_e", "chosen": "yes", "status": "proposed",
         "decided_by": "etl.aalt.pickscan", "note": "no such page: 3"}])
    fresh = [{"identifier": "close/ia_a", "chosen": "yes", "note":
              "near tie, 0.5% ahead of close/ia_b on words"},
             {"identifier": "close/ia_b", "over": "close/ia_a", "note": ""},
             {"identifier": "close/ia_c", "chosen": "yes", "note": ""},
             {"identifier": "close/ia_e", "chosen": "yes",
              "note": "no such page: 3"}]
    merged, _ = ps.merge_decisions(path, [dict(r) for r in fresh])
    notes = {r["identifier"]: r["note"] for r in merged}
    assert notes == {
        "close/ia_a": "near tie, 0.5% ahead of close/ia_b on words; checked",
        "close/ia_b": "nominated 2026-11-10: read against the printed book",
        # its own sentence, no longer true, is not carried
        "close/ia_c": "",
        "close/ia_e": "no such page: 3"}
    # And a second restatement over that file says the same, not more.
    ps.write_decisions(path, merged)
    again, _ = ps.merge_decisions(path, [dict(r) for r in fresh])
    assert again == merged


def _writs(n, book, century="13"):
    return [(f"{century}{20 + i // 30:02d}-03-{1 + i % 28:02d}",
             f"To the sheriff of {book}shire. Order touching"
             f" Bradewell{book}{i}, Cotesbach{book}{i}, Wolstanton{book}{i},"
             f" Ashwell{book}{i}, Bicester{book}{i} and Kilsby{book}{i}.")
            for i in range(n)]


def _corpus(path, books):
    import sqlite3
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY,"
                 " volume_code TEXT)")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " volume_id INTEGER, source TEXT, entry_date TEXT,"
                 " entry_text TEXT)")
    for vid, (code, entries) in enumerate(books, start=1):
        conn.execute("INSERT INTO volumes VALUES (?,?)", (vid, code))
        conn.executemany("INSERT INTO entries (volume_id, source, entry_date,"
                         " entry_text) VALUES (?,'ia',?,?)",
                         [(vid, d, t) for d, t in entries])
    conn.commit()
    conn.close()


def test_a_whole_restatement_moves_only_what_moved(tmp_path):
    """The item's own test, end to end through the CLI: a ledger written,
    a note written on a proposed row by hand, then a book added to the
    corpus that files before every other. The second whole restatement adds
    the new book's row and changes no other row by a byte."""
    wine = _writs(60, "wine")
    again = [(d, t.replace("Bradewell", "Bradewetl")) for d, t in wine[:52]]
    books = [("patent/ia_a", wine), ("patent/ia_b", again),
             ("patent/ia_c", _writs(60, "wool"))]
    db, path = str(tmp_path / "one.db"), str(tmp_path / "ledger.csv")
    _corpus(db, books)
    assert ps.main(["--db", db, "--out", path, "--quiet"]) == 0
    rows, extra = ps.read_decisions(path)
    for r in rows:
        if r["identifier"] == "patent/ia_b":
            r["note"] = "nominated by hand: read against the printed book"
    ps.write_decisions(path, rows, extra)
    before = {r["identifier"]: r for r in ps.read_decisions(path)[0]}
    assert before["patent/ia_b"]["over"] == "patent/ia_a"

    db2 = str(tmp_path / "two.db")
    _corpus(db2, [("patent/ia_salt", _writs(60, "salt", "12"))] + books)
    assert ps.main(["--db", db2, "--out", path, "--quiet"]) == 0
    after = {r["identifier"]: r for r in ps.read_decisions(path)[0]}
    assert set(after) - set(before) == {"patent/ia_salt"}
    assert {i for i in before if after[i] != before[i]} == set()
