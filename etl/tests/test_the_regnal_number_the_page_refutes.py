"""A regnal number no part of the reign ever had, beside a date that stands.

`etl.regnalturnover` left 6,704 entries where `settle_regnal_years` says
`refused`: the regnal number belongs to no part of the reign, so the ingest
rule's only move is to withdraw the date. `TODO.md` called that "decision 3
territory" and asked for a scan.

No scan is needed, because the two numbers have different provenance.
`etl.aalt.parse_djvu` derives the year from the regnal figure on the running
head, and when that figure is out of the reign's span `reign_year` returns
None and the year falls back to *the AD year printed in the margin of the
entry's own page*. So the date the corpus holds was read off four printed
digits and the regnal number off two, and only the two-digit one is provably
impossible. These are the properties that make correcting it safe:

  * the correction is the number the entry's OWN DATE implies, and there is
    exactly one such number, so it is never a choice between candidates;
  * it is accepted only when it differs from the recorded number by exactly
    ONE character -- the least an OCR fault can be. Two digits is vacuous for
    a two-digit number, where every pair is within Hamming 2, and the date
    would then constrain nothing;
  * the corrected row must satisfy the very check that flagged it;
  * only `regnal_year` moves: the date is the evidence here, the mirror of
    `etl.regnalturnover`, where the regnal number was;
  * an original is captured before the write and the write refuses if the
    ledger and the corpus disagree;
  * a full apply/revert cycle returns the corpus to the bytes it started with;
  * a corpus that offers the walk no rows at all is a REFUSAL, not
    "nothing to do".
"""
from __future__ import annotations

import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.aalt import reigns                                     # noqa: E402


# Henry III acceded 28 October 1216, so regnal 32 runs 28 Oct 1247 - 27 Oct
# 1248 and an April 1248 date sits inside it. "32" printed on the head was
# read as "82" -- a 3 taken for an 8, 3,731 times in this corpus -- and 82
# Henry III is a year that king never had.
HEN3, EDW1, EDW3, RIC2 = 1, 2, 4, 5


def _corpus(tmp_path, rows, vol_reign=HEN3, volume_code="patent/test_vol",
            extra=None):
    """The smallest corpus this pass can read: monarchs, volumes, entries.

    `rows` are (slug, monarch_id, entry_date, year, month, regnal_year,
    date_confidence), optionally followed by the scan leaf the entry was read
    from -- the margin-year repair cites it, because the page is where a
    human checks it. `extra` maps a slug to the columns only the undated
    repair reads -- the margin text, the source URL and the reading -- which
    the rest of the pass never needs."""
    os.makedirs(tmp_path, exist_ok=True)
    db = str(tmp_path / "c.db")
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " monarch_id INTEGER, title TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, monarch_id INTEGER, entry_order INTEGER,"
        " entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,"
        " date_confidence TEXT, leaf INTEGER, page_number INTEGER,"
        " raw_date_text TEXT, source_url TEXT, entry_text TEXT);")
    for mid, code in ((HEN3, "hen3"), (EDW1, "edw1"), (EDW3, "edw3"),
                      (RIC2, "ric2")):
        conn.execute("INSERT INTO monarchs VALUES (?,?)", (mid, code))
    conn.execute("INSERT INTO volumes VALUES (1, ?, ?, 'Test volume')",
                 (volume_code, vol_reign))
    for i, r in enumerate(rows, start=1):
        slug, mon, date, yr, mo, regnal, conf, *leaf = r
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, monarch_id,"
            " entry_order, entry_date, year, month, regnal_year,"
            " date_confidence, leaf) VALUES (?,?,1,?,?,?,?,?,?,?,?)",
            (i, slug, mon, i, date, yr, mo, regnal, conf,
             leaf[0] if leaf else None))
    for slug, cols in (extra or {}).items():
        conn.execute(f"UPDATE entries SET {', '.join(f'{c}=?' for c in cols)}"
                     " WHERE slug=?", [*cols.values(), slug])
    conn.commit()
    conn.close()
    return db


def _open(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn


def _state(conn):
    return {r["slug"]: (r["entry_date"], r["year"], r["regnal_year"],
                        r["date_confidence"])
            for r in conn.execute("SELECT slug, entry_date, year, regnal_year,"
                                  " date_confidence FROM entries")}


# ------------------------------------------------- the arithmetic, both ways

def test_regnal_of_date_is_the_exact_inverse_of_reign_year_exact():
    """Every regnal year of every reign, back through the other direction.

    `regnal_of_date` is the only new arithmetic in this repair, so it is
    checked against the function it inverts rather than against a table: for
    any date inside regnal year N, asking which regnal year holds it must
    answer N. Swept over every reign the project knows and every regnal year
    it has, which is what makes this a proof and not a spot check."""
    per = {}
    for reign in reigns.KING_NAMES:
        per[reign] = 0
        for n in range(1, 60):
            start = reigns.regnal_start(reign, n)
            nxt = reigns.regnal_start(reign, n + 1)
            if start is None or nxt is None:
                break
            y, mo, d = start
            if reigns.reign_year_exact(reign, n, mo, d) != y:
                continue            # past the reign's end: not a real year
            assert reigns.regnal_of_date(reign, y, mo, d) == n, (reign, n)
            per[reign] += 1
    # Measured 2026-09-29: 346 reign-years over 13 reigns, hen3 58 down to
    # edw5 2. The floor and the per-reign test are both here because a sweep
    # that silently stopped covering a reign would otherwise pass.
    silent = [r for r, n in per.items() if not n]
    assert not silent, f"these reigns contributed no year at all: {silent}"
    assert sum(per.values()) >= 340, f"only {per} swept; 346 was measured"


def test_regnal_of_date_refuses_a_date_before_the_reign_began():
    assert reigns.regnal_of_date("hen3", 1200, 5, 1) is None


def test_one_digit_misread_is_exactly_one_substitution():
    ok = regnalmisread._one_digit_misread
    assert ok(82, 32)                 # the corpus's commonest: a 3 read as 8
    assert ok(98, 28)
    assert not ok(88, 33)             # two digits: vacuous for a 2-digit number
    assert not ok(38, 3)              # a digit GAINED, a different fault
    assert not ok(5, 56)              # a digit LOST
    assert not ok(32, 32)             # nothing to correct


# ---------------------------------------------------------------- the survey

def test_an_impossible_number_one_digit_from_the_date_is_corrected(tmp_path):
    """82 Henry III beside 28 April 1248, which is 32 Henry III."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
    ])
    rows = regnalmisread.proposals(_open(db))
    assert len(rows) == 1
    assert (int(rows[0]["old_regnal_year"]), int(rows[0]["new_regnal_year"])) \
        == (82, 32)


def test_a_two_digit_difference_is_refused(tmp_path):
    """88 -> 33 is two substitutions, and the date then constrains nothing."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1249-04-28", 1249, 4, 88, "inferred"),
    ])
    got = regnalmisread.survey(_open(db))
    assert got["act"] == []
    assert any("one character" in why for why in got["left"]), got["left"]


def test_a_number_the_reign_really_has_is_not_touched(tmp_path):
    """The repair only ever looks at numbers no part of the reign ever had."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 32, "inferred"),
    ])
    assert regnalmisread.survey(_open(db))["act"] == []


def test_an_entry_whose_reign_is_not_its_volumes_is_refused(tmp_path):
    """etl.verify says the REIGN is the doubtful part there, so the regnal
    number implied by the date is computed under a reign in question."""
    db = _corpus(tmp_path, [
        ("a", EDW1, "1297-07-15", 1297, 7, 95, "inferred"),
    ], vol_reign=HEN3)
    got = regnalmisread.survey(_open(db))
    assert got["act"] == []
    assert any("calendar of" in why for why in got["left"]), got["left"]


def test_the_correction_satisfies_the_check_that_flagged_it(tmp_path):
    """Self-verification, and it is the whole warrant: after the correction
    the entry's own date falls inside the regnal year it now records."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
        ("b", EDW1, "1297-07-15", 1297, 7, 95, "inferred"),
    ], vol_reign=None)
    rows = regnalmisread.proposals(_open(db))
    assert len(rows) == 2
    for r in rows:
        iso = r["entry_date"]
        y, mo, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        assert reigns.reign_year_exact(r["reign"], int(r["new_regnal_year"]),
                                       mo, d) == y


# --------------------------------------------------- the run, not the entry

def test_an_entry_whose_date_disagrees_with_its_run_is_refused(tmp_path):
    """A head is ONE figure, so one number is right for the whole run. The
    margin AD year each entry's date came from is OCR too, and where one was
    misread by a decade its date implies a number ten years from its
    neighbours'. Moving that entry alone would give one head two readings.

    The shape is `patent-ia_patentrollsreig00offigoog-04366`, which
    etl.verify's phantom-year check caught: dated 1265 in a run whose
    majority is dated 1255. It was first written up as the same four digits
    transposed from a neighbour's 1256. It is not -- the scan of its page,
    leaf 445, prints `1255.`, and Tesseract read `1265.`: a 5 read as a 6,
    the same glyph in all 17 pages of this class. The date is repaired by
    `test_the_margin_year_its_run_refutes.py`; this test is only about not
    moving the number."""
    run = [(f"n{i}", HEN3, "1251-01-09", 1251, 1, 85, "inferred")
           for i in range(6)]
    run.append(("odd", HEN3, "1261-01-09", 1261, 1, 85, "inferred"))
    db = _corpus(tmp_path, run)
    got = regnalmisread.survey(_open(db))
    assert {p["slug"] for p in got["act"]} == {f"n{i}" for i in range(6)}
    assert any("disagrees with" in why and "odd" in slugs
               for why, slugs in got["left"].items()), got["left"]
    # and the majority really is the majority's number, not the outlier's
    assert {int(p["new_regnal_year"]) for p in got["act"]} == {35}


def test_a_run_evenly_split_is_refused_whole(tmp_path):
    """No single most common answer means the run cannot say what its head
    read, and neither half may be preferred."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1251-01-09", 1251, 1, 85, "inferred"),
        ("b", HEN3, "1261-01-09", 1261, 1, 85, "inferred"),
    ])
    got = regnalmisread.survey(_open(db))
    assert got["act"] == []
    assert any("evenly split" in why for why in got["left"]), got["left"]


def test_applying_twice_corrects_nothing_the_second_time(tmp_path):
    """The guard's own trap, and the correctness gate found it.

    A run is keyed on the figure, so once the majority has been corrected
    from 85 to 35 the refused rows are the only 85s left, form a run of their
    own, agree with themselves and get corrected on the next run -- which is
    precisely the rows the guard exists to refuse. `_same_head` groups an
    impossible figure with the possible one a character away from it, so the
    run survives its own repair."""
    run = [(f"n{i}", HEN3, "1251-01-09", 1251, 1, 85, "inferred")
           for i in range(6)]
    run += [(f"odd{i}", HEN3, "1261-01-09", 1261, 1, 85, "inferred")
            for i in range(2)]
    db = _corpus(tmp_path, run)
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.proposals(conn), path)
    assert regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path), path) == 6
    # the two outliers still read 85, and must not now agree with themselves
    assert regnalmisread.survey(_open(db))["act"] == []
    assert _state(_open(db))["odd0"][2] == 85


def test_a_run_ends_where_the_recorded_figure_changes(tmp_path):
    """Two different misread figures are two heads, and each settles itself.
    Without this they would be pooled and the smaller one outvoted."""
    rows = [(f"p{i}", HEN3, "1251-01-09", 1251, 1, 85, "inferred")
            for i in range(4)]
    rows += [(f"q{i}", HEN3, "1248-04-28", 1248, 4, 82, "inferred")
             for i in range(2)]
    db = _corpus(tmp_path, rows)
    got = regnalmisread.survey(_open(db))
    assert len(got["act"]) == 6
    assert {int(p["new_regnal_year"]) for p in got["act"]} == {35, 32}


# ------------------------------------------------------- reporting and caps

def test_a_corpus_that_offers_no_rows_is_a_refusal(tmp_path):
    """The failure CLAUDE.md names: a check that matched nothing, read as a
    pass. An empty proposal list must mean "nothing is wrong", never "the
    query has stopped matching"."""
    db = _corpus(tmp_path, [])
    with pytest.raises(RuntimeError, match="stopped matching"):
        regnalmisread.proposals(_open(db))


def test_the_cap_is_an_error_and_not_a_shorter_list(tmp_path, monkeypatch):
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
    ])
    monkeypatch.setattr(regnalmisread, "MAX_CORRECTED", 0)
    with pytest.raises(regnalmisread.TooManyToCorrect):
        regnalmisread.proposals(_open(db))


def test_the_report_says_how_much_it_saw(tmp_path, capsys):
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
        ("b", HEN3, "1248-05-01", 1248, 5, 32, "inferred"),
    ])
    conn = _open(db)
    got = regnalmisread.survey(conn)
    regnalmisread._report(got, regnalmisread.proposals(conn, got))
    out = capsys.readouterr().out
    assert "rows walked" in out
    assert "2" in out


# ------------------------------------------------- the write, and the way out

def _ledger(tmp_path):
    return str(tmp_path / "ledger.csv")


def test_apply_moves_only_the_regnal_number(tmp_path):
    """The date is the evidence this repair stands on. It must not move, and
    neither must `year` or `date_confidence`."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
    ])
    path = _ledger(tmp_path)
    conn = _open(db)
    before = _state(conn)
    regnalmisread.write_ledger(regnalmisread.proposals(conn), path)
    regnalmisread.apply_correction(conn, regnalmisread.read_ledger(path), path)
    after = _state(_open(db))
    assert after["a"][0] == before["a"][0]        # entry_date
    assert after["a"][1] == before["a"][1]        # year
    assert after["a"][3] == before["a"][3]        # date_confidence
    assert after["a"][2] == 32                    # regnal_year, corrected


def test_apply_then_revert_returns_the_corpus_to_its_bytes(tmp_path):
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
        ("b", HEN3, "1251-01-09", 1251, 1, 85, "inferred"),
        ("c", HEN3, "1248-05-01", 1248, 5, 32, "inferred"),
    ])
    path = _ledger(tmp_path)
    conn = _open(db)
    before = _state(conn)
    regnalmisread.write_ledger(regnalmisread.proposals(conn), path)
    n = regnalmisread.apply_correction(conn, regnalmisread.read_ledger(path), path)
    assert n == 2
    assert _state(_open(db))["a"][2] == 32
    back = regnalmisread.revert(_open(db), regnalmisread.read_ledger(path), path)
    assert back == 2
    assert _state(_open(db)) == before


def test_revert_leaves_the_ledger_saying_proposed(tmp_path):
    """The bug etl/headrefusal.py found: a revert that goes through the
    merging writer keeps the `acted` row it finds on disk and throws the
    reverted status away, so the NEXT revert reverts rows that are already
    their originals. Asserted on the ledger, not only on the corpus."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
    ])
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.proposals(conn), path)
    regnalmisread.apply_correction(conn, regnalmisread.read_ledger(path), path)
    regnalmisread.revert(_open(db), regnalmisread.read_ledger(path), path)
    assert [r["status"] for r in regnalmisread.read_ledger(path)] == ["proposed"]
    # and a second revert does nothing, because nothing is `acted`
    assert regnalmisread.revert(_open(db), regnalmisread.read_ledger(path), path) == 0


def test_the_write_refuses_when_the_ledger_and_the_corpus_disagree(tmp_path):
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
    ])
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.proposals(conn), path)
    conn.execute("UPDATE entries SET regnal_year=81 WHERE slug='a'")
    conn.commit()
    with pytest.raises(RuntimeError, match="could not be undone"):
        regnalmisread.apply_correction(conn, regnalmisread.read_ledger(path), path)


def test_a_row_nothing_proposes_any_more_is_withdrawn_not_dropped(tmp_path):
    """Decision 6 in the annotation layer: a ledger that only ever adds
    cannot notice that its own verdict has changed."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
    ])
    path = _ledger(tmp_path)
    regnalmisread.write_ledger(regnalmisread.proposals(_open(db)), path)
    regnalmisread.write_ledger([], path)
    held = regnalmisread.read_ledger(path)
    assert [r["status"] for r in held] == ["withdrawn"]


def test_an_acted_row_keeps_its_original_when_the_ledger_is_rewritten(tmp_path):
    """After an apply the corpus holds the NEW number; re-deriving the
    original from it would record the new one as the old and make the revert
    a no-op."""
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
    ])
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.proposals(conn), path)
    regnalmisread.apply_correction(conn, regnalmisread.read_ledger(path), path)
    regnalmisread.write_ledger([], path)          # nothing is proposed now
    held = regnalmisread.read_ledger(path)
    assert [r["status"] for r in held] == ["acted"]
    assert int(held[0]["old_regnal_year"]) == 82


def test_apply_never_re_acts_an_already_acted_row(tmp_path):
    db = _corpus(tmp_path, [
        ("a", HEN3, "1248-04-28", 1248, 4, 82, "inferred"),
    ])
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.proposals(conn), path)
    assert regnalmisread.apply_correction(conn, regnalmisread.read_ledger(path),
                                          path) == 1
    assert regnalmisread.apply_correction(conn, regnalmisread.read_ledger(path),
                                          path) == 0
