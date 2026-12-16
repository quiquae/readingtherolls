"""A dated Iowa row carrying the act above's day, given the day its page prints.

The Iowa reader gives an act whose margin date it did not take (the text
layer lost `[Aug. 7.`, or read `Dec, 8.` and `March 13,`, which its pattern
refuses, or the margin prints a feast) the last date it did take above it.
Five such acts were read on 150 dpi crops of their page PDFs on 2026-11-27
(`docs/review/2026-11-27-the-iowa-day-above.md`), and four of the five
carry a wrong year too, because the year pass cannot place them.
`etl.regnalturnover --iowa-day` gives such a row the day and the year its
page prints, and only where:

  * a confirmed reading in `iowa_rows_seen.csv` gives the day printed beside
    the act's first line (for a feast, the day the Julian computus gives,
    its printed words written as the margin), and it is not the day the row
    carries;
  * the reading records where the day the row carries is printed: above the
    act's first line, on its page or the page before (the fault's
    signature);
  * the page is read on its PDF (`iowa_heads_seen.csv`) and prints the
    reading's year;
  * the day exists that year, and exactly one number the head prints gives
    it that year;
  * no hold names it (`iowa_day_held.csv`).

`raw_date_text`, `entry_date`, `month`, `year` and `regnal_year` move, each
only where it changes; a by-name mark against exactly the date moved is
lifted; apply and revert return the bytes, a second run finds nothing, and
the class has a ceiling. `-00952`, whose margin prints a feast that is the
day above's own day, proposes nothing.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile, regnalturnover as rt                     # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    HEN3, _corpus, _open)

VOL = "patent/ia_iowa_h3v5"
COLS = ["volume_code", "page", "pdf", "slug", "day", "line_y", "year_marks",
        "year", "status", "decided_by", "note", "above", "printed"]


def _db(tmp_path, date="1261-08-03", year=1261, regnal=45, raw="Aug. 3.",
        slug="row", conf="inferred", name="c", volume_code=VOL):
    return _corpus(tmp_path / name, [
        (slug, HEN3, date, year, int(date[5:7]), regnal, conf)],
        vol_reign=HEN3, volume_code=volume_code,
        extra={slug: {"raw_date_text": raw,
                      "entry_text": "Appointment of William de Wilton."}})


def _seen(tmp_path, page=187, head="45", reads=45, years="1261",
          status="confirmed"):
    path = str(tmp_path / "seen.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "volume_code", "page", "pdf", "pdf_text_overlap", "head_page",
            "head", "text_reads", "years", "status", "decided_by", "note"])
        w.writeheader()
        w.writerow(dict(volume_code=VOL, page=page, pdf=f"p{page:04d}.pdf",
                        pdf_text_overlap=1.0, head_page=page, head=head,
                        text_reads=reads, years=years, status=status,
                        decided_by="test", note=""))
    return path


def _readings(tmp_path, slug="row", page=187, day="Aug. 7.", year="1261",
              line_y="1101.9", above="Aug. 3.@187:753.7", printed="[Aug. 7.",
              status="confirmed", code=VOL, again=None, pdf=None,
              year_marks=None):
    year_marks = f"{year}.@196.6" if year_marks is None else year_marks
    path = str(tmp_path / "rows.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for d in [day] + ([again] if again else []):
            w.writerow(dict(volume_code=code, page=page,
                            pdf=f"p{page:04d}.pdf" if pdf is None else pdf,
                            slug=slug, day=d,
                            line_y=line_y, year_marks=year_marks,
                            year=year, status=status, decided_by="test",
                            note="", above=above, printed=printed))
    return path


def _day(db, seen, rows, held=frozenset(), marks=None):
    return rt.iowa_day_proposals(
        _open(db), seen=rt.read_iowa_heads(seen), held=held,
        readings=rt.read_iowa_day_readings(rows), marks=marks or {})


def _moves(cells):
    return {(c["column"], str(c["old"]), str(c["new"])) for c in cells}


def _named(left, words, slug="row"):
    return any(slug in slugs and words in why for why, slugs in left.items())


# ------------------------------------------------------------- what it moves

def test_the_day_printed_beside_the_act_replaces_the_day_above(tmp_path):
    """`-00881`: p.187 prints `[Aug. 7.` beside the act, which carries the
    act above's `Aug. 3.`; the year and regnal year already agree."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path), _readings(tmp_path))
    assert _moves(cells) == {("raw_date_text", "Aug. 3.", "[Aug. 7."),
                             ("entry_date", "1261-08-03", "1261-08-07")}
    assert "iowa_rows_seen.csv" in cells[0]["why"]
    assert all(c["proposed_by"] == rt.IOWA_DAY_PROPOSER for c in cells)


def test_the_day_and_the_year_move_together(tmp_path):
    """`-00988`: p.206 prints `March 13.` under `46-47 HENRY III.` and
    `1262.`; the row carries March 15 1263, regnal 47, the foot of p.205's
    day under the text's 47. Only 46 gives 13 March the year 1262."""
    db = _db(tmp_path, date="1263-03-15", year=1263, regnal=47,
             raw="March 15.")
    cells, _ = _day(db, _seen(tmp_path, page=206, head="46-47", reads=47,
                              years="1262"),
                    _readings(tmp_path, page=206, day="March 13.",
                              year="1262", line_y="673.9",
                              above="March 15.@205:1528.1",
                              printed="March 13."))
    assert _moves(cells) == {("raw_date_text", "March 15.", "March 13."),
                             ("entry_date", "1263-03-15", "1262-03-13"),
                             ("year", "1263", "1262"),
                             ("regnal_year", "47", "46")}


def test_a_feast_writes_its_words_and_the_day_it_gives(tmp_path):
    """`-00894`: p.190 prints `Saturday the morrow of SS. Simon and Jude`,
    29 October 1261 (a Saturday, Julian), the second day of 46 Henry III;
    the row carries Nov. 3. 1262, regnal 47, the foot of p.189's day."""
    db = _db(tmp_path, date="1262-11-03", year=1262, regnal=47,
             raw="Nov. 3.")
    feast = "Saturday the morrow of SS. Simon and Jude"
    cells, _ = _day(db, _seen(tmp_path, page=190, head="46-47", reads=47,
                              years="1261"),
                    _readings(tmp_path, page=190, day="Oct. 29.", year="1261",
                              line_y="225.1", above="Nov. 3.@189:1118.6",
                              printed=feast))
    assert _moves(cells) == {("raw_date_text", "Nov. 3.", feast),
                             ("entry_date", "1262-11-03", "1261-10-29"),
                             ("month", "11", "10"),
                             ("year", "1262", "1261"),
                             ("regnal_year", "47", "46")}


def test_a_feast_that_is_the_day_above_proposes_nothing(tmp_path):
    """`-00952`: the margin prints `Saturday after the Purification`, which in
    1262 is 4 February, the day the act above prints and the row carries.
    Read from the tracked ledger, it is named as agreeing, and nothing is
    proposed."""
    slug = "patent-ia_iowa_h3v5-00952"
    db = _db(tmp_path, date="1262-02-04", year=1262, regnal=46,
             raw="Feb. 4.", slug=slug)
    cells, left = rt.iowa_day_proposals(
        _open(db), seen=rt.read_iowa_heads(),
        held=frozenset(), readings=rt.read_iowa_day_readings(), marks={})
    assert cells == []
    assert _named(left, "is the day it carries", slug)


def test_the_mark_against_the_date_moved_is_lifted(tmp_path):
    """`-00988` was marked uncertain by name against 1263-03-15, the date
    this pass moves: the mark is lifted in this pass's own ledger."""
    db = _db(tmp_path, date="1263-03-15", year=1263, regnal=47,
             raw="March 15.", conf="uncertain")
    mark = dict(slug="row", new="uncertain", old="inferred",
                why="out of sequence: 1263-03-15 between 1262-03-15 and"
                    " 1262-03-20")
    cells, _ = _day(db, _seen(tmp_path, page=206, head="46-47", reads=47,
                              years="1262"),
                    _readings(tmp_path, page=206, day="March 13.",
                              year="1262", line_y="673.9",
                              above="March 15.@205:1528.1",
                              printed="March 13."), marks={"row": mark})
    assert ("date_confidence", "uncertain", "inferred") in _moves(cells)
    lift = [c for c in cells if c["column"] == "date_confidence"][0]
    assert lift["proposed_by"] == rt.IOWA_DAY_PROPOSER


# ---------------------------------------------------------- what it refuses

def test_a_reading_with_no_signature_is_refused(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, above=""))
    assert cells == [] and _named(left, "printed above")


def test_a_signature_naming_another_day_is_refused(tmp_path):
    """The day recorded above is not the one the row carries: its day is not
    shown to be another act's."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, above="Aug. 2.@187:753.7"))
    assert cells == [] and _named(left, "printed above")


def test_a_signature_two_pages_back_is_refused(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, above="Aug. 3.@185:753.7"))
    assert cells == [] and _named(left, "printed above")


def test_a_signature_below_the_acts_line_is_refused(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, above="Aug. 3.@187:1201.9"))
    assert cells == [] and _named(left, "printed above")


def test_a_signature_on_the_page_before_may_stand_low(tmp_path):
    """On the page before, the day above may stand anywhere on it: the foot
    of p.205 (y 1528.1) is above p.206's first line."""
    cells, _ = _day(_db(tmp_path), _seen(tmp_path),
                    _readings(tmp_path, above="Aug. 3.@186:1528.1"))
    assert ("entry_date", "1261-08-03", "1261-08-07") in _moves(cells)


def test_a_signature_on_its_page_with_no_line_read_is_refused(tmp_path):
    """Above the act's line can only be judged where the line was read."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, line_y=""))
    assert cells == [] and _named(left, "printed above")


def test_a_counted_regnal_year_is_refused(tmp_path):
    """A regnal year counted from the date (`regnal_year_from_date`) is no
    statement of the record's, and this pass would leave its mark on a
    number the head prints."""
    from etl import regnalfromdate
    db = _db(tmp_path)
    conn = sqlite3.connect(db)
    conn.execute(f"ALTER TABLE entries ADD COLUMN {regnalfromdate.FLAG}"
                 " INTEGER")
    conn.execute(f"UPDATE entries SET {regnalfromdate.FLAG} ="
                 f" {regnalfromdate.COUNTED}")
    conn.commit()
    conn.close()
    cells, left = _day(db, _seen(tmp_path), _readings(tmp_path))
    assert cells == [] and _named(left, "counted from its date")


def test_a_reading_naming_no_pdf_is_not_read(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, pdf=""))
    assert cells == [] and not any(left.values())


def test_a_held_row_is_refused(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path), _readings(tmp_path),
                       held=frozenset({"row"}))
    assert cells == [] and _named(left, "held by name")


def test_a_page_not_read_on_its_pdf_is_refused(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path, status="proposed"),
                       _readings(tmp_path))
    assert cells == [] and _named(left, "not been read on its PDF")


def test_a_year_its_page_does_not_print_is_refused(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path, years="1262"),
                       _readings(tmp_path))
    assert cells == [] and _named(left, "not a year its page prints")


def test_a_year_its_own_marks_do_not_give_at_its_line_is_refused(tmp_path):
    """A two-year page: the margin prints 1261. at the head and 1262. at y
    900, and the act's line, at y 1101.9, stands below both, so the year in
    force at it is 1262. A reading recording 1261 there contradicts its own
    marks, and 1261 is a year the page prints, so only the marks show it."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path, years="1261 1262"),
                       _readings(tmp_path,
                                 year_marks="1261.@196.6 1262.@900.0"))
    assert cells == [] and _named(left, "its own year marks")


def test_the_year_its_own_marks_give_at_its_line_is_taken(tmp_path):
    """The same page, the act's line above the 1262. mark: 1261 is the year
    in force at the line, so the reading stands."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path, years="1261 1262"),
                       _readings(tmp_path, line_y="500.0",
                                 above="Aug. 3.@187:300.0",
                                 year_marks="1261.@196.6 1262.@900.0"))
    assert ("entry_date", "1261-08-03", "1261-08-07") in _moves(cells)


def test_a_year_mark_level_with_the_line_is_in_force_at_it(tmp_path):
    """`at or above`: a mark at the line's own height is in force there."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path, years="1260 1261"),
                       _readings(tmp_path,
                                 year_marks="1260.@196.6 1261.@1101.9"))
    assert ("entry_date", "1261-08-03", "1261-08-07") in _moves(cells)


def test_the_marks_are_taken_in_the_order_the_page_prints_them(tmp_path):
    """The ledger lists 1262. before 1261.: the mark in force at the line is
    the one printed lowest above it, 1262. at y 900, not the last listed."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path, years="1261 1262"),
                       _readings(tmp_path,
                                 year_marks="1262.@900.0 1261.@196.6"))
    assert cells == [] and _named(left, "its own year marks")


def test_a_mark_of_more_than_four_digits_is_not_read(tmp_path):
    """`12611.` is no year: the text layer reads a stop as a digit (the
    journal's `14438` for `1443.`), so its first four digits are no
    witness."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, year_marks="12611.@196.6"))
    assert cells == [] and _named(left, "its own year marks")


def test_a_reading_with_no_year_mark_at_or_above_its_line_is_refused(
        tmp_path):
    """The only mark stands below the act's line: the year in force at the
    line is the page before's, which this reading does not record."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, year_marks="1261.@1200.0"))
    assert cells == [] and _named(left, "its own year marks")


def test_a_reading_whose_year_marks_cannot_be_read_is_refused(tmp_path):
    """A second mark whose place was not read: whether it stands above the
    line, and so which year is in force there, cannot be told."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path, years="1261 1262"),
                       _readings(tmp_path, year_marks="1261.@196.6 1262.@x"))
    assert cells == [] and _named(left, "its own year marks")


def test_no_number_the_head_prints_meeting_the_day_is_refused(tmp_path):
    """A head printing 44 gives 7 August the year 1260, not 1261."""
    cells, left = _day(_db(tmp_path), _seen(tmp_path, head="44", reads=44),
                       _readings(tmp_path))
    assert cells == [] and _named(left, "no number the head prints")


def test_a_head_printing_no_number_is_refused(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path, head="", reads=""),
                       _readings(tmp_path))
    assert cells == [] and _named(left, "prints no regnal number")


def test_a_day_the_year_lacks_is_refused(tmp_path):
    """29 February 1261: not a leap year (Julian)."""
    db = _db(tmp_path, date="1261-02-24", year=1261, regnal=45,
             raw="Feb. 24.")
    cells, left = _day(db, _seen(tmp_path),
                       _readings(tmp_path, day="Feb. 29.",
                                 above="Feb. 24.@187:753.7",
                                 printed="Feb. 29."))
    assert cells == [] and _named(left, "no date the calendar holds")


def test_a_row_of_another_volume_is_refused(tmp_path):
    """The reading names this volume; the row is filed in another."""
    db = _db(tmp_path, volume_code="patent/ia_iowa_e3v4")
    cells, left = _day(db, _seen(tmp_path), _readings(tmp_path))
    assert cells == [] and _named(left, "no dated row")


def test_an_undated_row_is_refused(tmp_path):
    db = _db(tmp_path, date="1261-08", year=1261)
    cells, left = _day(db, _seen(tmp_path), _readings(tmp_path))
    assert cells == [] and _named(left, "no dated row")


def test_a_reading_not_confirmed_is_not_read(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, status="proposed"))
    assert cells == [] and not any(left.values())


def test_a_row_read_twice_two_ways_is_not_read(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, again="Aug. 8."))
    assert cells == [] and not any(left.values())


def test_a_reading_whose_day_is_no_date_is_refused(tmp_path):
    cells, left = _day(_db(tmp_path), _seen(tmp_path),
                       _readings(tmp_path, day="the same day"))
    assert cells == [] and _named(left, "no month and day")


def test_more_rows_than_the_class_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "MAX_IOWA_DAY", 0)
    with pytest.raises(rt.TooManyIowaDays):
        _day(_db(tmp_path), _seen(tmp_path), _readings(tmp_path))


def test_no_page_read_on_its_pdf_refuses_to_judge(tmp_path):
    with pytest.raises(rt.IowaHeadsUnreadable):
        rt.iowa_day_proposals(_open(_db(tmp_path)), seen={},
                              readings={}, held=frozenset(), marks={})


# ------------------------------------------------------- apply and revert

def _snapshot(db):
    return [tuple(r) for r in sqlite3.connect(db).execute(
        "SELECT slug, raw_date_text, entry_date, month, year, regnal_year,"
        " date_confidence FROM entries ORDER BY id")]


def test_apply_again_and_revert(tmp_path):
    db = _db(tmp_path, date="1263-03-15", year=1263, regnal=47,
             raw="March 15.")
    seen = _seen(tmp_path, page=206, head="46-47", reads=47, years="1262")
    rows = _readings(tmp_path, page=206, day="March 13.", year="1262",
                     line_y="673.9", above="March 15.@205:1528.1",
                     printed="March 13.")
    ledger = str(tmp_path / "days.csv")
    before = _snapshot(db)
    cells, left = _day(db, seen, rows)
    conn = _open(db)
    assert rt.apply_iowa_day(conn, cells, ledger) == 4
    assert _snapshot(db)[0][1:6] == ("March 13.", "1262-03-13", 3, 1262, 46)
    again, left = _day(db, seen, rows)
    assert again == [] and _named(left, "is the day it carries")
    held = rt.iowa_day_held(_open(db), ledger)
    assert held["entries"] == 1 and len(held["written"]) == 1
    n, skipped = rt.revert_iowa_day(_open(db), ledger)
    assert n == 4 and skipped == []
    assert _snapshot(db) == before


def test_the_ledger_writes_over_other_passes_cells():
    """It writes over cells the year pass and the by-name marks hold, so the
    ledgers of both read its write as written over, not undone."""
    assert rt.IOWA_DAY_LEDGER in refile.LATER_LEDGERS


# ------------------------------------------------------ the tracked reading

def test_the_five_readings_are_recorded_with_their_signature():
    """The five acts read on their crops on 2026-11-27, recorded 2026-11-28:
    each confirmed, with the day printed beside it, the year in force at
    its line, where the day it carries is printed, and the margin's words."""
    got = rt.read_iowa_day_readings()
    want = {"h3v5-00881": ((8, 7), 1261, (8, 3, 187), "[Aug. 7."),
            "h3v5-02139": ((12, 8), 1264, (12, 15, 475), "Dec. 8."),
            "h3v5-00988": ((3, 13), 1262, (3, 15, 205), "March 13."),
            "h3v5-00894": ((10, 29), 1261, (11, 3, 189),
                           "Saturday the morrow of SS. Simon and Jude"),
            "h3v5-01009": ((5, 7), 1262, (3, 6, 210),
                           "Sunday after St. John before the Latin Gate")}
    for short, (day, year, above, printed) in want.items():
        r = got["patent-ia_iowa_" + short]
        assert (r["day"], r["year"], r["above"][:3], r["printed"]) == (
            day, year, above, printed), short


def test_every_tracked_reading_gives_its_year_by_its_own_marks():
    """The 230 confirmed readings of the ledger before the check, the 33 of
    the day pass's second slice (2026-11-28), the 35 rows before their
    volume's first head found by a name in their act (GAP 1's twenty-seventh
    run, that afternoon), the 20 rows the year pass refused on the five
    two-year pages of the second slice (that evening), and the 51 dated rows
    whose own margin day the text layer misread (2026-11-30), each record
    the year the last of its own marks gives at its line."""
    readings = rt.read_iowa_day_readings()
    assert len(readings) == 369
    assert [s for s, r in readings.items() if r["marked"] != r["year"]] == []


def test_the_cli_refuses_a_volume_it_would_not_ask(tmp_path, capsys):
    """`--iowa-day` reads no page, so a `--volume` would ask nothing and say
    nothing: it is refused before anything is read."""
    with pytest.raises(SystemExit) as exc:
        rt.main([_db(tmp_path), "--iowa-day", "--volume", VOL])
    assert exc.value.code == 2
    assert "--volume" in capsys.readouterr().err


# ----------------------------------------------------------------- the gate

def test_the_gate_fails_while_a_reading_waits_and_after_a_revert(
        tmp_path, monkeypatch):
    """Red while a confirmed reading settles a row the corpus has not been
    given, green once applied, red again after a revert."""
    from etl import verify
    db = _db(tmp_path, date="1263-03-15", year=1263, regnal=47,
             raw="March 15.")
    monkeypatch.setattr(rt, "IOWA_HEADS_SEEN", _seen(
        tmp_path, page=206, head="46-47", reads=47, years="1262"))
    monkeypatch.setattr(rt, "IOWA_ROWS_SEEN", _readings(
        tmp_path, page=206, day="March 13.", year="1262", line_y="673.9",
        above="March 15.@205:1528.1", printed="March 13."))
    ledger = str(tmp_path / "days.csv")
    monkeypatch.setattr(rt, "IOWA_DAY_LEDGER", ledger)

    def gate():
        ck = verify.Checks()
        verify.check_no_iowa_row_carries_the_day_above_its_reading_settles(
            _open(db), ck)
        return ck.results[-1]
    status, _, detail = gate()
    assert status == verify.FAIL and "--iowa-day --apply" in detail
    cells, _ = rt.iowa_day_proposals(_open(db))
    rt.apply_iowa_day(_open(db), cells, ledger)
    status, _, detail = gate()
    assert status == verify.PASS and "1 reading" in detail
    rt.revert_iowa_day(_open(db), ledger)
    assert gate()[0] == verify.FAIL


def test_the_gate_is_run_by_verify():
    """A gate nothing calls is no gate: `etl.verify`'s run asks it."""
    import inspect
    from etl import verify
    assert ("check_no_iowa_row_carries_the_day_above_its_reading_settles(db,"
            " ck)" in inspect.getsource(verify.main))


def test_the_gate_fails_when_it_reads_no_reading(tmp_path, monkeypatch):
    """A reading ledger that yields nothing (missing, or a header renamed)
    is no pass: the gate says it read nothing (the review of 2026-11-28)."""
    from etl import verify
    db = _db(tmp_path)
    monkeypatch.setattr(rt, "IOWA_HEADS_SEEN", _seen(tmp_path))
    monkeypatch.setattr(rt, "IOWA_ROWS_SEEN", str(tmp_path / "none.csv"))
    monkeypatch.setattr(rt, "IOWA_DAY_LEDGER", str(tmp_path / "days.csv"))
    ck = verify.Checks()
    verify.check_no_iowa_row_carries_the_day_above_its_reading_settles(
        _open(db), ck)
    status, _, detail = ck.results[-1]
    assert status == verify.FAIL and "no confirmed reading" in detail
