"""The parser's refusal, applied to the rows that already exist.

`etl.aalt.parse_calendar` learned on 2026-09-29 to drop a running head whose
own two printed numbers contradict each other, and that change reaches no row
of the corpus until a volume is read again. `TODO.md` asked for a re-parse;
measured, a re-parse of `patent/ia_iowa_r2v2` yields 4,267 entries against the
corpus's 3,974 with only 3,268 sharing a text hash, so it would delete 706
citable readings. `etl.headrefusal` reaches the same dates without touching a
row's identity, and these are the properties that make that safe:

  * only three columns move, and `entry_text`, `raw_date_text`, `slug`,
    `source_url` and `date_confidence` do not;
  * an original is captured before the write and the write refuses if the
    ledger and the corpus disagree, because a ledger that cannot undo the
    corpus is the whole warrant for writing;
  * a full apply/revert cycle returns the corpus to the bytes it started with;
  * a corpus with no running head in it is a REFUSAL, not "nothing to do".
"""
from __future__ import annotations

import csv
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import headrefusal                                     # noqa: E402


# A running head as the scanner leaves it in the entry stream: the regnal
# number and the calendar year of the page, printed side by side. 36 Edward
# III runs 25 Jan 1362 to 24 Jan 1363, so a head reading 36 that prints 1361
# contradicts itself; a head reading 35 and printing 1361 does not.
REFUTING = "36 EDWARD III.— PART 1. 1361. MEMBRANE 37."
SOUND = "35 EDWARD III.— PART 1. 1361. MEMBRANE 40."


def _rows(conn, sql):
    """`survey` sets `row_factory = sqlite3.Row` on the connection it is given
    -- the report script reads the walk by column name -- so a tuple fetched
    before it and a Row fetched after it will not compare equal even when the
    bytes are identical. Compare tuples, both sides."""
    return [tuple(r) for r in conn.execute(sql)]


def _corpus(tmp_path, rows, span_code="patent/test_vol"):
    """The smallest corpus this pass can read: monarchs, volumes, entries."""
    os.makedirs(tmp_path, exist_ok=True)
    db = str(tmp_path / "c.db")
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " title TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, monarch_id INTEGER, entry_order INTEGER,"
        " entry_text TEXT, raw_date_text TEXT, entry_date TEXT, year INTEGER,"
        " month INTEGER, regnal_year INTEGER, date_confidence TEXT);")
    conn.execute("INSERT INTO monarchs VALUES (3, 'edw3')")
    conn.execute("INSERT INTO volumes VALUES (1, ?, 'Patent Rolls, Edward III')",
                 (span_code,))
    for i, r in enumerate(rows, start=1):
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, monarch_id, entry_order,"
            " entry_text, raw_date_text, entry_date, year, month, regnal_year,"
            " date_confidence) VALUES (?,?,1,3,?,?,?,?,?,?,?,?)",
            (i, f"e-{i:05d}", i, r.get("text", "Grant to John de Cobham."),
             r.get("raw", "Apr. 12."), r.get("date"), r.get("year"),
             r.get("month"), r.get("regnal"), r.get("conf", "inferred")))
    conn.commit()
    return conn, db


def _run(tmp_path, monkeypatch, span=None):
    """One refuted head governing one entry, with the span under our control."""
    monkeypatch.setattr(headrefusal, "spans_by_volume_code",
                        lambda codes: {"patent/test_vol": span} if span else {})
    return _corpus(tmp_path, [
        # a sound head first, so there is something to inherit
        {"text": f"Grant of a market. {SOUND}", "date": "1361-04-12",
         "year": 1361, "month": 4, "regnal": 35},
        # the refuting head, printed above the entry that follows it
        {"text": f"Licence to crenellate. {REFUTING}", "date": "1361-05-02",
         "year": 1361, "month": 5, "regnal": 35},
        # the entry it governs, which took its number
        {"text": "Pardon to Robert atte Wode.", "date": "1362-06-01",
         "year": 1362, "month": 6, "regnal": 36},
    ])


def test_the_governed_entry_inherits_the_head_one_page_earlier(tmp_path,
                                                               monkeypatch):
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    rows = headrefusal.proposals(conn)
    assert len(rows) == 1, rows
    p = rows[0]
    assert (p["old_regnal_year"], p["new_regnal_year"]) == (36, 35)
    assert p["old_entry_date"] == "1362-06-01"
    assert p["new_entry_date"] == "1361-06-01"
    assert p["status"] == "proposed"
    # the head's own words travel with the proposal, so a reader of the ledger
    # can see what was refused without opening the scan
    assert "1361" in p["note"] and "36" in p["note"]


def test_only_three_columns_move(tmp_path, monkeypatch):
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    cols = ("SELECT slug, entry_text, raw_date_text, date_confidence FROM"
            " entries ORDER BY id")
    before = _rows(conn, cols)
    rows = headrefusal.proposals(conn)
    led = str(tmp_path / "led.csv")
    headrefusal.write_ledger(rows, led)
    assert headrefusal.apply_refusal(conn, headrefusal.read_ledger(led), led) == 1
    assert _rows(conn, cols) == before
    assert _rows(conn, "SELECT entry_date, year, regnal_year FROM entries"
                       " WHERE id=3") == [("1361-06-01", 1361, 35)]


def test_apply_then_revert_returns_every_original(tmp_path, monkeypatch):
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    dates = "SELECT id, entry_date, year, regnal_year FROM entries ORDER BY id"
    was = _rows(conn, dates)
    led = str(tmp_path / "led.csv")
    headrefusal.write_ledger(headrefusal.proposals(conn), led)
    headrefusal.apply_refusal(conn, headrefusal.read_ledger(led), led)
    assert _rows(conn, dates) != was
    assert headrefusal.revert(conn, headrefusal.read_ledger(led), led) == 1
    assert _rows(conn, dates) == was
    # and the row is proposed again, so a second --apply is possible
    assert [r["status"] for r in headrefusal.read_ledger(led)] == ["proposed"]


def test_an_acted_row_is_never_applied_twice(tmp_path, monkeypatch):
    """`acted` means live. Re-applying would write the new date over itself and
    -- worse, if the ledger were ever re-derived -- record it as the old one."""
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    led = str(tmp_path / "led.csv")
    headrefusal.write_ledger(headrefusal.proposals(conn), led)
    headrefusal.apply_refusal(conn, headrefusal.read_ledger(led), led)
    assert headrefusal.apply_refusal(conn, headrefusal.read_ledger(led), led) == 0
    assert conn.execute("SELECT entry_date FROM entries WHERE id=3"
                        ).fetchone()[0] == "1361-06-01"


def test_a_ledger_that_cannot_undo_the_corpus_refuses_to_write(tmp_path,
                                                               monkeypatch):
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    led = str(tmp_path / "led.csv")
    headrefusal.write_ledger(headrefusal.proposals(conn), led)
    conn.execute("UPDATE entries SET entry_date='1399-01-01' WHERE id=3")
    conn.commit()
    with pytest.raises(RuntimeError, match="could not be undone"):
        headrefusal.apply_refusal(conn, headrefusal.read_ledger(led), led)
    assert conn.execute("SELECT entry_date FROM entries WHERE id=3"
                        ).fetchone()[0] == "1399-01-01"


def test_a_corpus_with_no_running_head_is_a_refusal_not_an_empty_list(tmp_path,
                                                                      monkeypatch):
    """`_REGNAL_RE` is the only thing that finds a head here. If it stops
    matching, every entry looks unheaded and an unattended run would print
    '0 entries would be re-dated' and exit 0 -- a check that matched nothing
    and read as a pass, which this project has shipped before."""
    monkeypatch.setattr(headrefusal, "spans_by_volume_code", lambda codes: {})
    conn, _db = _corpus(tmp_path, [
        {"text": "Grant to John de Cobham, with no page furniture at all.",
         "date": "1362-06-01", "year": 1362, "month": 6, "regnal": 36}])
    with pytest.raises(RuntimeError, match="stopped"):
        headrefusal.proposals(conn)


def test_exceeding_the_ceiling_is_an_error_and_not_a_shorter_list(tmp_path,
                                                                  monkeypatch):
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    monkeypatch.setattr(headrefusal, "MAX_REDATED", 0)
    with pytest.raises(headrefusal.TooManyToRedate, match="ceiling"):
        headrefusal.proposals(conn)


def test_an_entry_whose_inherited_regnal_yields_no_year_is_left_alone(
        tmp_path, monkeypatch):
    """`reign_year` returns None for a regnal the reign does not contain, and
    decision 3 is that no date is better than a fabricated one."""
    monkeypatch.setattr(headrefusal, "spans_by_volume_code", lambda codes: {})
    conn, _db = _corpus(tmp_path, [
        # a "sound" head at regnal 99, outside Edward III's 51 years
        {"text": "Grant of a market. 99 EDWARD III.— PART 1. 1361.",
         "date": "1361-04-12", "year": 1361, "month": 4, "regnal": 99},
        {"text": f"Licence to crenellate. {REFUTING}", "date": "1361-05-02",
         "year": 1361, "month": 5, "regnal": 99},
        {"text": "Pardon to Robert atte Wode.", "date": "1362-06-01",
         "year": 1362, "month": 6, "regnal": 36}])
    # the head reading 99 prints a year outside the reign, so it is the YEAR
    # that is misread there and the head is not refuted; nothing to inherit
    # from means nothing proposed
    assert headrefusal.proposals(conn) == []
    assert conn.execute("SELECT entry_date FROM entries WHERE id=3"
                        ).fetchone()[0] == "1362-06-01"


def test_the_span_verdict_names_which_way_the_entry_moved(tmp_path, monkeypatch):
    """The only independent evidence is the volume's printed span, and it must
    say which of its three answers it gave rather than being read off a count."""
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    assert headrefusal.proposals(conn)[0]["span_verdict"] == (
        "inside the printed years either way")
    conn2, _ = _run(tmp_path / "b", monkeypatch, span=(1355, 1361))
    assert headrefusal.proposals(conn2)[0]["span_verdict"] == (
        "moves inside the volume's printed years")
    conn3, _ = _run(tmp_path / "c", monkeypatch, span=None)
    assert headrefusal.proposals(conn3)[0]["span_verdict"] == (
        "no span read off the book for this volume")


def test_a_row_nothing_proposes_any_more_is_withdrawn_not_dropped(tmp_path,
                                                                  monkeypatch):
    """`write_ledger` only ever added, once, in the tool this one copies; a row
    whose head is no longer refused would sit at `proposed` for ever with
    nothing saying it had stopped being proposed."""
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    led = str(tmp_path / "led.csv")
    headrefusal.write_ledger(headrefusal.proposals(conn), led)
    headrefusal.write_ledger([], led)
    rows = headrefusal.read_ledger(led)
    assert [r["status"] for r in rows] == ["withdrawn"]
    assert "no longer proposed" in rows[0]["note"]


def test_an_acted_rows_original_survives_a_re_derivation(tmp_path, monkeypatch):
    """After an apply, the corpus holds the NEW date. Re-deriving the ledger
    from it would record the new date as the original and make the revert a
    no-op, which is the failure that would only show up when somebody needed
    to undo."""
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    led = str(tmp_path / "led.csv")
    headrefusal.write_ledger(headrefusal.proposals(conn), led)
    headrefusal.apply_refusal(conn, headrefusal.read_ledger(led), led)
    # a second survey of the changed corpus proposes nothing for that entry
    headrefusal.write_ledger(headrefusal.proposals(conn), led)
    kept = headrefusal.read_ledger(led)
    assert len(kept) == 1 and kept[0]["status"] == "acted"
    assert kept[0]["old_entry_date"] == "1362-06-01"
    assert headrefusal.revert(conn, kept, led) == 1
    assert conn.execute("SELECT entry_date FROM entries WHERE id=3"
                        ).fetchone()[0] == "1362-06-01"


def test_the_report_script_and_the_repair_share_one_walk():
    """Two copies of "which head governs which entry" is how the report and
    the repair would come to disagree. There is one, and it is here."""
    path = os.path.join(os.path.dirname(headrefusal.__file__), "..", "scripts",
                        "the_head_disagrees_with_itself.py")
    src = open(os.path.abspath(path), encoding="utf-8").read()
    assert "from etl.headrefusal import" in src
    assert "def survey(" not in src, (
        "the report script has grown its own copy of the corpus walk again")


def test_every_field_the_ledger_promises_is_written(tmp_path, monkeypatch):
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    led = str(tmp_path / "led.csv")
    headrefusal.write_ledger(headrefusal.proposals(conn), led)
    with open(led, newline="", encoding="utf-8-sig") as fh:
        r = csv.DictReader(fh)
        assert r.fieldnames == headrefusal.FIELDS
        row = next(r)
    assert all(row[k] != "" for k in
               ("entry_id", "slug", "volume_code", "head", "read_as",
                "old_entry_date", "new_entry_date", "status", "proposed_by"))
    assert "status" in headrefusal.FIELDS, (
        "web/tests/test_curate.py reads this column to decide whether a human"
        " can dispose of the file")


def test_the_ledger_carries_the_check_the_repair_could_not_have_learnt_from(
        tmp_path, monkeypatch):
    """The refused head prints a calendar year. The repair never reads it --
    it inherits the previous head's regnal figure -- so the two agreeing is
    two derivations meeting, and it is the only check that reaches a row in a
    volume with no printed span. It belongs in the file, not only in a review.
    """
    conn, _db = _run(tmp_path, monkeypatch, span=None)
    p = headrefusal.proposals(conn)[0]
    assert p["head_prints"] == 1361
    assert p["agrees_with_head"] == "exact"      # 1362 -> 1361, head says 1361
    assert p["span_verdict"] == "no span read off the book for this volume"


def test_within_one_year_of_the_printed_year_is_agreement(tmp_path):
    """A regnal year runs from the accession anniversary and straddles two
    calendar years, so a page printing 1361 legitimately carries entries of
    1361 and 1362. Counting the second as a miss would understate the check."""
    assert headrefusal.agrees_with_head(1361, 1361) == "exact"
    assert headrefusal.agrees_with_head(1362, 1361) == "within 1"
    assert headrefusal.agrees_with_head(1360, 1361) == "within 1"
    assert headrefusal.agrees_with_head(1365, 1361) == "no"
    # silent rather than passing, where there is nothing to compare
    assert headrefusal.agrees_with_head(1361, None) == ""
    assert headrefusal.agrees_with_head(None, 1361) == ""


def test_a_corpus_already_repaired_reports_it_instead_of_dividing_by_zero(
        tmp_path, monkeypatch, capsys):
    """The empty case is the GOAL, and it was a crash: with the refusal
    applied, a second run legitimately proposes nothing and `_report` divided
    the agreement percentage by a denominator of zero. It must say which of
    the two empties it is, because "0 proposals" and "the regex stopped
    matching" look identical from outside."""
    conn, _db = _run(tmp_path, monkeypatch, span=(1361, 1364))
    led = str(tmp_path / "led.csv")
    headrefusal.write_ledger(headrefusal.proposals(conn), led)
    headrefusal.apply_refusal(conn, headrefusal.read_ledger(led), led)
    assert headrefusal.proposals(conn) == []
    headrefusal._report([], heads=7333)
    out = capsys.readouterr().out
    assert "NOTHING TO RE-DATE" in out
    assert "7,333 running heads read" in out, (
        "a check must report how much it saw, or a selector that has stopped"
        " matching reads as a pass")
