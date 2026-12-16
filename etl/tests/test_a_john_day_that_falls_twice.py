"""A day of John's that falls twice in one regnal year, or in none.

John's regnal years ran from one Ascension Day to the next, so they are not
365 days long. 16 John ran from 8 May 1214 to 27 May 1215 and holds every day
from 8 to 27 May TWICE; `reigns.reign_year_exact` answers with the first and
says nothing of the second. On the served corpus of 2026-12-14 the last
membrane of 16 John's close roll, 33 writs of 8 to 24 May 1215 (the weeks the
barons rose), stood in May 1214 beside writs of 6 May 1215, and John's charter
of 9 May 1215 offering the barons arbitration stood in 1214 too.

`etl.regnalturnover --ascension` asks the roll's own order which of the two a
row is, and dates by name the days the text misread into a date their regnal
year never had. `docs/review/2026-12-14-a-john-day-that-falls-twice.md`.
"""
from __future__ import annotations

import csv
import os
import sqlite3

import pytest

from etl import jdate, regnalturnover as rt
from etl.aalt import parse_diplomatic as pd
from etl.aalt import reigns

VOL = "close/ia_rotuli-litterarum-clausarum-vol-1"


def _db(tmp_path, rows, name="j.db", mark=True):
    """`rows`: (slug, date, regnal, {column: value})."""
    path = str(tmp_path / name)
    conn = sqlite3.connect(path)
    flag = ", regnal_year_from_date INTEGER" if mark else ""
    conn.executescript(f"""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER, title TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE, volume_id INTEGER,
          monarch_id INTEGER, entry_order INTEGER, entry_date TEXT,
          year INTEGER, month INTEGER, regnal_year INTEGER,
          date_confidence TEXT, raw_date_text TEXT, entry_text TEXT{flag});
        INSERT INTO monarchs VALUES (1, 'john'), (2, 'hen3');
        INSERT INTO volumes VALUES (1, '{VOL}', 1, 'Close Rolls');
    """)
    for i, (slug, date, regnal, *more) in enumerate(rows, start=1):
        e = dict(raw_date_text="viij. die Maii.", entry_text=f"Rex {slug}.",
                 date_confidence="inferred" if date else "uncertain",
                 monarch_id=1, volume_id=1, entry_order=i)
        e.update(more[0] if more else {})
        if not mark:
            e.pop("regnal_year_from_date", None)
        y, m = (int(date[:4]), int(date[5:7])) if date else (None, None)
        cols = dict(id=i, slug=slug, entry_date=date, year=y, month=m,
                    regnal_year=regnal, **e)
        conn.execute(f"INSERT INTO entries ({', '.join(cols)}) VALUES"
                     f" ({', '.join('?' * len(cols))})", list(cols.values()))
    conn.commit()
    conn.close()
    return path


def _open(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _ask(path, seen=None):
    return rt.ascension_proposals(_open(path), seen=seen or {})


def _moves(cells, slug):
    return {c["column"]: (c["old"], c["new"]) for c in cells
            if c["slug"] == slug}


def _named(left, slug):
    return [why for why, slugs in left.items() if slug in slugs]


# 16 John's roll: its opening in May 1214, its end in May 1215
OPENING = [("head", "1214-05-08", 16,
            {"entry_text": "ROTULUS Litterarum Clausarum sexto decimo. Rex."}),
           ("may14", "1214-05-26", 16), ("july14", "1214-07-31", 16)]
END = [("apr15", "1215-04-23", 16), ("six", "1215-05-06", 16)]


# ---------------------------------------------------------- the arithmetic

def test_a_long_year_holds_a_day_twice_and_a_short_one_never():
    assert reigns.years_of_day("john", 16, 5, 8) == [1214, 1215]
    assert reigns.years_of_day("john", 16, 5, 27) == [1214, 1215]
    assert reigns.years_of_day("john", 16, 5, 7) == [1215]
    assert reigns.years_of_day("john", 16, 5, 28) == [1214]
    assert reigns.years_of_day("john", 7, 5, 15) == []     # ended 10 May 1206
    assert reigns.years_of_day("john", 7, 5, 30) == [1205]
    assert reigns.years_of_day("john", None, 5, 8) == []
    assert reigns.years_of_day("john", 16, 2, 30) == []
    assert reigns.years_of_day("john", 20, 1, 2) == []     # there was no 20 John


def test_every_other_king_has_each_day_once():
    """And none in a year he never had: Edward V reigned eleven weeks."""
    asked = never = 0
    for reign in reigns.KING_NAMES:
        if reign == "john":
            continue
        for n in (1, 2, 9):
            for month in range(1, 13):
                for day in range(1, 29):
                    got = reigns.years_of_day(reign, n, month, day)
                    y = reigns.reign_year_exact(reign, n, month, day)
                    assert got == ([] if y is None else [y]), (
                        reign, n, month, day)
                    asked += 1
                    never += y is None
    assert asked - never > 3000 and never


# ------------------------------------------------- the parser, on a new reading

def test_the_parser_takes_the_year_the_page_heads_allow():
    """Rotuli Chartarum `-01014`: "xviij. die Maii", 5 John, between two heads
    of 1204. The first of its two years refused the number with it."""
    assert pd._year_of("john", 5, 5, 18, 1204, 1204, None) == 1204
    assert pd._year_of("john", 5, 5, 18, 1203, 1204, None) == 1203


def test_of_two_it_takes_the_one_the_writ_before_stands_by():
    six = ("john", 16, (1215, 5, 6))
    assert pd._year_of("john", 16, 5, 8, 1214, 1215, six) == 1215
    # RLC I `-04119`: the writ before is the last of another roll
    assert pd._year_of("john", 16, 5, 23, 1214, 1214, six) == 1214
    for last in (None, ("john", 15, (1215, 5, 6)), ("hen3", 16, (1215, 5, 6)),
                 ("john", 16, (1214, 12, 20))):
        assert pd._year_of("john", 16, 5, 8, 1214, 1215, last) == 1214


def test_a_day_past_the_years_end_is_still_dated_by_the_parser():
    """20 May, 6 John: the day is right and the carried number stale, which
    the counted pass repairs (2026-12-12). Refused here, 25 rows lose a date."""
    assert pd._year_of("john", 6, 5, 20, 1205, 1205, None) == 1205
    assert pd._year_of("john", 20, 1, 2, 1219, 1219, None) is None


def test_the_parser_dates_the_end_of_the_roll_by_its_order():
    def writ(day, month):
        return ("Rex Wiltes salutem. Mandamus quod habere faciatis priori de"
                " Ambresbir quercus in foresta nostra. T. me ipo apud Westm."
                f" {day}. die {month}, anno r. n. xvj. Per ipsum regem.\n\n")
    text = ("ROTULI LITTERARUM CLAUSARUM. AB ANNO MCCXIV. AD ANNUM MCCXVI."
            "\n\nA.D. 1214.]\n\n"
            + writ("viij", "Maii") + writ("x", "Junii")
            + writ("xx", "Decembris") + writ("vj", "Maii")
            + writ("viij", "Maii") + writ("xv", "Maii")
            + "A.D. 1215.]\n\n" + writ("xx", "Aprilis") + "A.D. 1216.]\n\n")
    rows = pd.parse_text(text, identifier="t")
    assert [r["entry_date"] for r in rows] == [
        "1214-05-08", "1214-06-10", "1214-12-20", "1215-05-06", "1215-05-08",
        "1215-05-15", "1215-04-20"]
    assert {r["regnal_year"] for r in rows} == {16}


# ------------------------------------------------------- the roll's order

def test_a_writ_below_one_of_6_may_1215_is_of_1215(tmp_path):
    """RLC I `-04063`: "T. me ipso apud Novum Templum London', viij. die
    Maii", on a page headed A.D. 1215, below a writ of 6 May 1215."""
    db = _db(tmp_path, OPENING + END + [("twice", "1214-05-08", 16)])
    cells, left = _ask(db)
    assert _moves(cells, "twice") == {"entry_date": ("1214-05-08",
                                                     "1215-05-08"),
                                      "year": ("1214", "1215")}
    assert {c["slug"] for c in cells} == {"twice"}
    assert "six" in cells[0]["why"] and "1215-05-06" in cells[0]["why"]
    assert all(c["proposed_by"] == rt.ASCENSION_PROPOSER for c in cells)


def test_the_rolls_opening_keeps_its_year(tmp_path):
    """The same days at the head of the roll are 1214's: the order is the
    witness, not the second year."""
    cells, left = _ask(_db(tmp_path, OPENING + END))
    assert cells == []
    assert _named(left, "head") == _named(left, "may14") == [rt._ASC_AGREES]


def test_the_writs_that_carry_its_date_move_with_it(tmp_path):
    """"T. ut supra" holds no day of its own: it is the writ above's."""
    ut = {"raw_date_text": None, "entry_text": "Rex. T. ut supra."}
    db = _db(tmp_path, OPENING + END + [
        ("twice", "1214-05-13", 16), ("ut1", "1214-05-13", 16, ut),
        ("ut2", "1214-05-13", 16, dict(ut, date_confidence="uncertain")),
        ("own", "1215-02-10", 16), ("ut3", "1215-02-10", 16, ut)])
    cells, _ = _ask(db)
    assert {c["slug"] for c in cells} == {"twice", "ut1", "ut2"}
    assert _moves(cells, "ut2")["entry_date"] == ("1214-05-13", "1215-05-13")
    assert "date_confidence" not in _moves(cells, "ut2")


def test_a_carried_date_is_not_judged_by_itself(tmp_path):
    """A carried row whose writ above stands where it is stays with it."""
    cells, left = _ask(_db(tmp_path, OPENING[:2] + [
        ("ut", "1214-05-26", 16, {"raw_date_text": ""})] + OPENING[2:]))
    assert cells == [] and not _named(left, "ut")


def test_a_new_rolls_heading_cuts_the_row_above(tmp_path):
    """RLC I `-04119`: the justiciar's own roll of 1214 is printed after the
    writs of May 1215, so the row above it is no neighbour."""
    db = _db(tmp_path, OPENING + END + [
        ("new roll", "1214-05-23", 16,
         {"entry_text": "ROTULUS ... sexto decimo, pars tertia. P. Dei gra"}),
        ("july", "1214-07-18", 16)])
    cells, left = _ask(db)
    assert cells == [] and _named(left, "new roll") == [rt._ASC_AGREES]


def test_a_row_no_dated_row_stands_by_is_left_by_name(tmp_path):
    far = [("far", "1214-12-01", 16), ("lone", "1214-05-20", 16),
           ("farther", "1214-12-20", 16)]
    cells, left = _ask(_db(tmp_path, far))
    assert cells == [] and _named(left, "lone") == [rt._ASC_UNDECIDED]


def test_two_rows_that_fall_twice_do_not_vouch_for_each_other(tmp_path):
    """Both stand in 1214, and 1214 is what is doubted: the row of 6 May
    1215 settles the second as it settles the first."""
    db = _db(tmp_path, OPENING + END + [("a", "1214-05-14", 16),
                                        ("b", "1214-05-15", 16)])
    assert {c["slug"] for c in _ask(db)[0]} == {"a", "b"}


def test_a_day_both_years_are_vouched_for_is_left_by_name(tmp_path):
    """A writ of 6 May 1215 above it and one of 2 June 1214 below: the order
    says nothing, and nothing moves."""
    cells, left = _ask(_db(tmp_path, [("six", "1215-05-06", 16),
                                      ("both", "1214-05-20", 16),
                                      ("june", "1214-06-02", 16)]))
    assert cells == [] and _named(left, "both") == [rt._ASC_UNDECIDED]


@pytest.mark.parametrize("n, text", [
    (16, "ROTULUS quarto. T. ut supra."), (15, "Rex. T. ut supra.")])
def test_a_carried_date_of_another_roll_or_number_stays(tmp_path, n, text):
    db = _db(tmp_path, OPENING + END + [
        ("twice", "1214-05-13", 16),
        ("not its", "1214-05-13", n, {"raw_date_text": None,
                                      "entry_text": text})])
    assert {c["slug"] for c in _ask(db)[0]} == {"twice"}


def test_an_act_graded_uncertain_is_not_asked(tmp_path):
    db = _db(tmp_path, OPENING + END + [
        ("graded", "1214-05-08", 16, {"date_confidence": "uncertain"})])
    cells, left = _ask(db)
    assert cells == [] and not _named(left, "graded")


def test_an_uncertain_neighbour_is_no_witness(tmp_path):
    db = _db(tmp_path, [("far", "1214-12-01", 16),
                        ("unsure", "1215-05-06", 16,
                         {"date_confidence": "uncertain"}),
                        ("twice", "1214-05-08", 16)])
    cells, left = _ask(db)
    assert cells == [] and _named(left, "twice") == [rt._ASC_UNDECIDED]


def test_one_row_out_of_order_does_not_move_a_rolls_opening(tmp_path):
    """A writ of April 1215 enrolled second on 16 John's roll is the nearest
    row to its opening; the row after it says 1214."""
    db = _db(tmp_path, [
        ("head", "1214-05-10", 16, {"entry_text": "ROTULUS sexto decimo."}),
        ("astray", "1215-04-20", 16), ("may", "1214-05-28", 16),
        ("june", "1214-06-03", 16)])
    cells, left = _ask(db)
    assert cells == [] and _named(left, "head") == [rt._ASC_UNDECIDED]


def test_the_dorse_below_or_the_next_roll_does_not_keep_it(tmp_path):
    """RLC I `-04080`, 24 May 1215: the dorse of 16 John's roll opens below it
    with writs of 29 and 20 August 1214, the second 88 days from the date it
    held. And `-04118`, the roll's last writ: below it is another roll."""
    for name, below in (
            ("d.db", [("dorse", "1214-08-29", 16),
                      ("dorse2", "1214-08-20", 16)]),
            ("n.db", [("next", "1214-06-12", 16,
                       {"entry_text": "ROTULUS ... pars tertia. Rex."})])):
        cells, _ = _ask(_db(tmp_path, OPENING + END + [
            ("twice", "1214-05-24", 16)] + below, name=name))
        assert {c["slug"] for c in cells} == {"twice"}, name


def test_a_row_eighty_days_off_still_vouches_for_the_year_it_holds(tmp_path):
    cells, left = _ask(_db(tmp_path, [
        ("six", "1215-05-06", 16), ("both", "1214-05-20", 16),
        ("august", "1214-08-10", 16)]))
    assert cells == [] and _named(left, "both") == [rt._ASC_UNDECIDED]


def test_a_roll_whose_heading_was_not_read_keeps_its_opening(tmp_path):
    """"CARTE dni J. Reg anno xv" is no ROTULUS. Nothing of 7 John is dated
    near its first act but the last act of 6 John, which keeps it in 1205."""
    cells, _ = _ask(_db(tmp_path, [
        ("six", "1205-05-10", 6), ("first of seven", "1205-05-25", 7),
        ("seven", "1205-12-01", 7), ("eight", "1206-06-01", 8)]))
    assert cells == []


def test_a_row_that_carries_its_date_is_no_witness(tmp_path):
    cells, left = _ask(_db(tmp_path, [
        ("ut", "1215-05-06", 16, {"raw_date_text": None}),
        ("twice", "1214-05-08", 16)]))
    assert cells == [] and _named(left, "twice") == [rt._ASC_UNDECIDED]


def test_a_counted_year_is_not_asked(tmp_path):
    """Its date was settled before its number was counted from it."""
    db = _db(tmp_path, OPENING + END + [
        ("counted", "1214-05-08", 16, {"regnal_year_from_date": 1})])
    cells, left = _ask(db)
    assert cells == [] and not _named(left, "counted")


def test_another_king_is_not_asked(tmp_path):
    db = _db(tmp_path, OPENING + END + [
        ("henry", "1231-05-08", 15, {"monarch_id": 2})])
    cells, left = _ask(db)
    assert cells == [] and not _named(left, "henry")


# ----------------------------------------------- the stale carry, a year early

def test_a_carry_past_ascension_dated_a_year_early(tmp_path):
    """RLC I `-02678`: 13 John carried past 3 May 1212, so "xv. die Maii"
    came out 1211, 13 John's own opening, among writs of May 1212."""
    rows = [("above", "1212-04-12", 13), ("stale", "1211-05-15", 13),
            ("below", "1212-05-25", 14)]
    cells, _ = _ask(_db(tmp_path, rows))
    assert _moves(cells, "stale") == {
        "entry_date": ("1211-05-15", "1212-05-15"), "year": ("1211", "1212"),
        "regnal_year": ("13", "14"), "regnal_year_from_date": ("", "1")}
    # a corpus with no mark column is not written one
    cells, _ = _ask(_db(tmp_path, rows, name="k.db", mark=False))
    assert "regnal_year_from_date" not in _moves(cells, "stale")


def test_only_the_weeks_after_both_ascensions_can_be_a_stale_carry():
    assert rt._other_year(14, (1212, 6, 10)) == (1213, 15)
    assert rt._other_year(14, (1212, 7, 1)) is None
    assert rt._other_year(18, (1216, 5, 25)) is None     # he died that October


def test_a_day_months_into_its_year_is_no_stale_carry(tmp_path):
    """Rotuli Chartarum `-00919`, 22 March 1203 among rows of 1204, is right:
    only a day in the weeks after both Ascensions is asked."""
    rows = [("above", "1204-03-20", 5), ("right", "1203-03-22", 4),
            ("below", "1204-03-25", 5)]
    cells, left = _ask(_db(tmp_path, rows))
    assert cells == [] and not _named(left, "right")


def test_a_rolls_opening_is_not_moved_by_one_misread_row(tmp_path):
    """The charter roll of 7 John, `-01130` to `-01139`: charters of 19 to 29
    May 1205 and, among them, a `viij. die Marcii`. It holds 7 John too, so
    it is no witness that 8 John had begun."""
    cells, left = _ask(_db(tmp_path, [
        ("a", "1205-05-19", 7, {"entry_text": "ROTULUS anno septimo."}),
        ("b", "1205-05-27", 7), ("march", "1206-03-08", 7),
        ("c", "1205-05-29", 7)]))
    assert cells == []
    assert not any(_named(left, s) == [rt._ASC_UNDECIDED] for s in "abc")


def test_a_row_of_another_regnal_year_is_no_witness(tmp_path):
    """A row dated beside it under another number says nothing of 16 John."""
    db = _db(tmp_path, [("fifteen", "1214-05-02", 15),
                        ("twice", "1214-05-08", 16)])
    cells, left = _ask(db)
    assert cells == [] and _named(left, "twice") == [rt._ASC_UNDECIDED]


# --------------------------------------------------- days read on their scans

SEEN_COLS = ["slug", "held", "leaf", "prints", "tesseract", "day", "month",
             "regnal_year", "status", "decided_by", "note"]


def _seen(tmp_path, *rows, cols=None):
    path = str(tmp_path / "seen.csv")
    cols = cols or SEEN_COLS
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(dict(dict(leaf=203, prints="xxx. die Maii",
                                 tesseract="", status="confirmed",
                                 decided_by="test", note=""), **r))
    return path


WALTHAM = dict(slug="xxx", held="1206-05-15", day=30, month=5, regnal_year=7)


def _waltham(tmp_path, held="1206-05-15"):
    """Rotuli Chartarum `-01143`: `vxx.` read for the printed `xxx.`"""
    return _db(tmp_path, [("a", "1205-05-29", 7), ("xxx", held, 7),
                          ("b", "1205-06-01", 7)])


def test_a_day_its_year_never_had_is_named_then_read(tmp_path):
    db = _waltham(tmp_path)
    cells, left = _ask(db)
    assert cells == [] and _named(left, "xxx") == [rt._ASC_NOWHERE]
    cells, left = _ask(db, rt.read_john_days(_seen(tmp_path, WALTHAM)))
    assert _moves(cells, "xxx") == {"entry_date": ("1206-05-15", "1205-05-30"),
                                    "year": ("1206", "1205")}
    assert "xxx. die Maii" in cells[0]["why"] and "leaf 203" in cells[0]["why"]


def test_a_reading_moves_the_month_and_the_grade(tmp_path):
    """`-01089`: `xxj. die Marc'` read as May; `-00804` had been graded."""
    db = _db(tmp_path, [("a", "1205-03-12", 6),
                        ("marc", "1205-05-21", 6,
                         {"date_confidence": "uncertain"}),
                        ("b", "1205-03-23", 6)])
    seen = rt.read_john_days(_seen(tmp_path, dict(
        slug="marc", held="1205-05-21", day=21, month=3, regnal_year=6)))
    assert _moves(_ask(db, seen)[0], "marc") == {
        "entry_date": ("1205-05-21", "1205-03-21"), "month": ("5", "3"),
        "date_confidence": ("uncertain", "inferred")}


def test_a_reading_is_for_the_date_it_was_read_against(tmp_path):
    db = _waltham(tmp_path, held="1207-05-20")
    cells, left = _ask(db, rt.read_john_days(_seen(tmp_path, WALTHAM)))
    assert cells == [] and _named(left, "xxx") == [rt._ASC_SEEN_MOVED]


def test_a_reading_already_written_agrees(tmp_path):
    db = _waltham(tmp_path, held="1205-05-30")
    cells, left = _ask(db, rt.read_john_days(_seen(tmp_path, WALTHAM)))
    assert cells == [] and _named(left, "xxx") == [rt._ASC_SEEN_AGREES]


def test_a_reading_whose_day_falls_twice_asks_the_order(tmp_path):
    """`-00804`: 17 May in 5 John is 1203 or 1204, the first charter of the
    roll whose next dated rows are of June and July 1203."""
    db = _db(tmp_path, [
        ("first", "1201-05-17", 2, {"entry_text": "ROTULUS quinto. Johannes"}),
        ("july", "1203-07-01", 5)])
    seen = rt.read_john_days(_seen(tmp_path, dict(
        slug="first", held="1201-05-17", day=17, month=5, regnal_year=5)))
    assert _moves(_ask(db, seen)[0], "first") == {
        "entry_date": ("1201-05-17", "1203-05-17"), "year": ("1201", "1203"),
        "regnal_year": ("2", "5")}


def test_a_reading_takes_the_second_year_where_the_order_gives_it(tmp_path):
    db = _db(tmp_path, OPENING + END + [("misread", "1214-06-08", 16)])
    seen = rt.read_john_days(_seen(tmp_path, dict(
        slug="misread", held="1214-06-08", day=8, month=5, regnal_year=16)))
    cells, _ = _ask(db, seen)
    assert _moves(cells, "misread")["entry_date"][1] == "1215-05-08"
    assert "six is dated 1215-05-06" in cells[0]["why"]


def test_a_carried_row_keeps_its_grade_and_its_own_reading(tmp_path):
    """The charter above is graded by its scan; the rows below it carry its
    date, not its grade, and one read for itself keeps its own day."""
    ut = {"raw_date_text": None, "date_confidence": "uncertain"}
    db = _db(tmp_path, [
        ("a", "1205-03-12", 6), ("read", "1205-05-21", 6,
                                 {"date_confidence": "uncertain"}),
        ("ut", "1205-05-21", 6, ut), ("own", "1205-05-21", 6, ut)])
    seen = rt.read_john_days(_seen(
        tmp_path, dict(slug="read", held="1205-05-21", day=21, month=3,
                       regnal_year=6),
        dict(slug="own", held="1205-05-21", day=22, month=3, regnal_year=6)))
    cells, _ = _ask(db, seen)
    assert _moves(cells, "ut") == {"entry_date": ("1205-05-21", "1205-03-21"),
                                   "month": ("5", "3")}
    assert _moves(cells, "own")["entry_date"][1] == "1205-03-22"


def test_a_carried_row_keeps_its_mark(tmp_path):
    """Only a year the row's own clause prints is nobody's count: the row
    below carries the date, so its year is still its neighbours'."""
    db = _db(tmp_path, [
        ("a", "1205-03-12", 6), ("read", "1205-05-21", 6,
                                 {"regnal_year_from_date": 2}),
        ("ut", "1205-05-21", 6, {"raw_date_text": None,
                                 "regnal_year_from_date": 2})])
    cells, _ = _ask(db, rt.read_john_days(_seen(tmp_path, dict(
        slug="read", held="1205-05-21", day=21, month=3, regnal_year=6))))
    assert _moves(cells, "read")["regnal_year_from_date"] == ("2", "")
    assert _moves(cells, "ut") == {"entry_date": ("1205-05-21", "1205-03-21"),
                                   "month": ("5", "3")}


def test_a_dated_act_whose_two_years_none_stands_by_is_named(tmp_path):
    """It keeps its date, and is not called undated."""
    seen = rt.read_john_days(_seen(tmp_path, dict(
        slug="x", held="1203-07-20", day=20, month=5, regnal_year=5)))
    cells, left = _ask(_db(tmp_path, [("x", "1203-07-20", 5)]), seen)
    assert cells == [] and _named(left, "x") == [rt._ASC_SEEN_NO_YEAR]


def test_a_reading_no_year_holds_is_refused(tmp_path):
    db = _waltham(tmp_path)
    bad = dict(WALTHAM, day=15)                     # 7 John holds no 15 May
    cells, left = _ask(db, rt.read_john_days(_seen(tmp_path, bad)))
    assert cells == [] and _named(left, "xxx") == [rt._ASC_SEEN_NO_YEAR]


def test_only_a_confirmed_reading_read_one_way_is_a_reading(tmp_path):
    assert rt.read_john_days(_seen(tmp_path, dict(WALTHAM,
                                                  status="proposed"))) == {}
    assert rt.read_john_days(_seen(tmp_path, WALTHAM,
                                   dict(WALTHAM, day=29))) == {}
    assert rt.read_john_days(str(tmp_path / "none.csv")) == {}
    with pytest.raises(rt.JohnDaysUnreadable):
        rt.read_john_days(_seen(tmp_path, WALTHAM, cols=["slug", "day"]))


# ------------------------------------ an undated charter, read on its scan

# Rotuli Chartarum page 104, under "ROTULUS Cartarum anno regni Dni Regis
# Johannis quinto": five charters of May 1203 stood undated because their
# number is cut into the next row and 5 John holds their day twice.
QUINTO = [("head", "1203-05-17", 5, {"entry_text": "ROTULUS quinto. Joh's"}),
          ("templi", None, 5, {"raw_date_text": "XX. die Maii"}),
          ("june", "1203-06-11", 5)]
TEMPLI = dict(slug="templi", held="", leaf=156, day=20, month=5, regnal_year=5,
              prints="ap' Molinell', xx. die Maii, anno regni nri q'nto.")


def test_an_undated_charter_takes_the_date_its_scan_prints(tmp_path):
    db = _db(tmp_path, QUINTO)
    cells, left = _ask(db)
    assert cells == [] and _named(left, "templi") == []    # unread, not asked
    cells, _ = _ask(db, rt.read_john_days(_seen(tmp_path, TEMPLI)))
    assert _moves(cells, "templi") == {
        "entry_date": ("", "1203-05-20"), "year": ("", "1203"),
        "month": ("", "5"), "date_confidence": ("uncertain", "inferred")}
    why = cells[0]["why"]
    assert "leaf 156" in why and "xx. die Maii, anno regni nri q'nto" in why
    # not by the charter of 17 May above it, whose own day falls twice
    assert "no date" in why and "june is dated 1203-06-11" in why


def test_an_undated_charter_of_a_day_held_once_needs_its_roll_too(tmp_path):
    """`-00187`, 28 December of 1 John. Nothing but the roll's order would
    catch a slip of the eye in the day, the month or the number."""
    read = dict(slug="buistard", held="", leaf=85, day=28, month=12,
                regnal_year=1, prints="xxviij. die Decembr', anno ... p'mo.")
    seen = rt.read_john_days(_seen(tmp_path, read))
    rows = [("a", "1200-01-07", 1),
            ("buistard", None, 1, {"raw_date_text": "xxviij. die Decembr"}),
            ("b", "1200-01-11", 1)]
    cells, _ = _ask(_db(tmp_path, rows), seen)
    assert _moves(cells, "buistard")["entry_date"] == ("", "1199-12-28")
    assert "a is dated 1200-01-07" in cells[0]["why"]
    far = [("a", "1199-06-07", 1), rows[1], ("b", "1199-07-11", 1)]
    cells, left = _ask(_db(tmp_path, far, name="far.db"), seen)
    assert cells == [] and _named(left, "buistard") == [rt._ASC_SEEN_ALONE]


def test_an_undated_charter_both_years_are_vouched_for_is_left(tmp_path):
    db = _db(tmp_path, [QUINTO[0], QUINTO[2], QUINTO[1],
                        ("next", "1204-05-10", 5)])
    cells, left = _ask(db, rt.read_john_days(_seen(tmp_path, TEMPLI)))
    assert cells == [] and _named(left, "templi") == [rt._ASC_SEEN_NO_YEAR]


def test_the_number_its_clause_prints_replaces_the_carried_one(tmp_path):
    """`-01370`: "anno r. n. quarto decio" was read as 4; and a number from
    the rows either side (mark 2) is the clause's own once it is read."""
    rows = [("head", "1212-05-04", 14, {"entry_text": "ROTULUS quarto decimo"}),
            ("carrio", None, 4, {"raw_date_text": "XXV. die Maii"}),
            ("beside", None, 14, {"raw_date_text": "xvj. die Maii",
                                  "regnal_year_from_date": 2}),
            ("bare", None, None, {"raw_date_text": "iij. die Juu"}),
            ("july", "1212-07-08", 14)]
    seen = rt.read_john_days(_seen(
        tmp_path,
        dict(slug="carrio", held="", day=25, month=5, regnal_year=14),
        dict(slug="beside", held="", day=16, month=5, regnal_year=14),
        dict(slug="bare", held="", day=3, month=6, regnal_year=14)))
    cells, _ = _ask(_db(tmp_path, rows), seen)
    assert _moves(cells, "carrio")["regnal_year"] == ("4", "14")
    assert _moves(cells, "carrio")["entry_date"][1] == "1212-05-25"
    assert _moves(cells, "beside") == {
        "entry_date": ("", "1212-05-16"), "year": ("", "1212"),
        "month": ("", "5"), "regnal_year_from_date": ("2", ""),
        "date_confidence": ("uncertain", "inferred")}
    assert _moves(cells, "bare")["regnal_year"] == ("", "14")


def test_no_other_undated_row_takes_the_date_it_is_given(tmp_path):
    """A row below with no date of its own carried none from it."""
    db = _db(tmp_path, QUINTO[:2] + [
        ("ut", None, 5, {"raw_date_text": None}), QUINTO[2]])
    cells, _ = _ask(db, rt.read_john_days(_seen(tmp_path, TEMPLI)))
    assert {c["slug"] for c in cells} == {"templi"}


def test_a_reading_of_an_undated_row_is_for_no_other_date(tmp_path):
    """Once something else has dated it, the reading is no longer asked; and
    dated as the reading says, it agrees."""
    seen = rt.read_john_days(_seen(tmp_path, TEMPLI))
    for date, why in (("1204-05-21", rt._ASC_SEEN_MOVED),
                      ("1203-05-20", rt._ASC_SEEN_AGREES)):
        db = _db(tmp_path, [QUINTO[0], ("templi", date, 5), QUINTO[2]],
                 name=f"{date}.db")
        cells, left = _ask(db, seen)
        assert cells == [] and _named(left, "templi") == [why]


def test_an_undated_row_put_back_is_undated_again(tmp_path, monkeypatch):
    db = _db(tmp_path, QUINTO)
    monkeypatch.setattr(rt, "JOHN_DAYS_SEEN", _seen(tmp_path, TEMPLI))
    ledger = str(tmp_path / "l.csv")
    before = _state(db)
    run = [db, "--ascension", "--ledger", ledger]
    assert rt.main(run + ["--apply"]) == 0
    got = _open(db).execute("SELECT entry_date, year, date_confidence FROM"
                            " entries WHERE slug = 'templi'").fetchone()
    assert tuple(got) == ("1203-05-20", 1203, "inferred")
    assert rt.main(run + ["--revert"]) == 0
    assert _state(db) == before


def _two(i, date, raw, day, month, **more):
    """An undated letter of 2 John's roll and the reading of its scan."""
    return (i, None, 2, {"raw_date_text": raw}), dict(
        dict(slug=i, held="", day=day, month=month, regnal_year=2,
             prints=f"T. me ipo, {raw}.", number="roll"), **more)


def test_charters_read_one_below_another_stand_by_each_other(tmp_path):
    """Rotuli Chartarum `-00703` to `-00721`, letters patent of May to October
    1200: the whole stretch was undated, so nothing within 90 days of its
    first stood dated. The last stands by the one above it, and so on up."""
    got = [_two("may", None, "xxiij. die Maii", 23, 5),
           _two("july", None, "x. die Julii", 10, 7),
           _two("sept", None, "vij. die Sept'", 7, 9)]
    rows = [r for r, _ in got] + [("nov", "1200-11-20", 2)]
    seen = rt.read_john_days(_seen(tmp_path, *[s for _, s in got]))
    cells, _ = _ask(_db(tmp_path, rows), seen)
    assert {s: _moves(cells, s)["entry_date"][1]
            for s in ("may", "july", "sept")} == {
        "may": "1200-05-23", "july": "1200-07-10", "sept": "1200-09-07"}
    assert ("july, read the same way, is dated 1200-07-10"
            in _moves_why(cells, "may"))
    assert "on its roll nov is dated 1200-11-20" in _moves_why(cells, "sept")
    # and with no dated row to begin from, none of them is dated
    cells, left = _ask(_db(tmp_path, rows[:3], name="none.db"), seen)
    assert cells == []
    assert left[rt._ASC_SEEN_ALONE] == ["may", "july", "sept"]


def _moves_why(cells, slug):
    return next(c["why"] for c in cells if c["slug"] == slug)


def test_a_row_the_corpus_settles_is_asked_before_one_so_read(tmp_path):
    """Two readings side by side: each stands by the row the corpus dated,
    not by the other, which was read by the same eye."""
    got = [_two("a", None, "x. die Julii", 10, 7),
           _two("b", None, "xj. die Julii", 11, 7)]
    rows = [r for r, _ in got] + [("aug", "1200-08-15", 2)]
    cells, _ = _ask(_db(tmp_path, rows),
                    rt.read_john_days(_seen(tmp_path, *[s for _, s in got])))
    for slug in ("a", "b"):
        assert "on its roll aug is dated 1200-08-15" in _moves_why(cells, slug)


def test_a_row_read_otherwise_than_it_is_held_stands_by_none(tmp_path):
    """Held 10 June by the text's misreading and read 10 December: its June
    date is no witness to the charter above it."""
    above, read = _two("above", None, "xij. die Junii", 12, 6)
    seen = rt.read_john_days(_seen(tmp_path, read, dict(
        slug="wrong", held="1200-06-10", day=10, month=12, regnal_year=2)))
    cells, left = _ask(_db(tmp_path, [above, ("wrong", "1200-06-10", 2)]),
                       seen)
    assert _moves(cells, "wrong")["entry_date"] == ("1200-06-10", "1200-12-10")
    assert _named(left, "above") == [rt._ASC_SEEN_ALONE]


def test_a_row_moved_by_its_reading_alone_stands_by_none(tmp_path,
                                                          monkeypatch):
    """Two readings on a roll with nothing else on it: the first had a date to
    correct, so it moves, but no settled row stands by it, so it stands by no
    other, now or once it is written."""
    und, read = _two("und", None, "xij. die Dec'", 12, 12)
    db = _db(tmp_path, [("held", "1200-06-10", 2), und])
    monkeypatch.setattr(rt, "JOHN_DAYS_SEEN", _seen(tmp_path, read, dict(
        slug="held", held="1200-06-10", day=10, month=12, regnal_year=2)))
    cells, left = rt.ascension_proposals(_open(db))
    assert {c["slug"] for c in cells} == {"held"}
    assert _named(left, "und") == [rt._ASC_SEEN_ALONE]
    assert rt.main([db, "--ascension", "--apply", "--ledger",
                    str(tmp_path / "l.csv")]) == 0
    cells, left = rt.ascension_proposals(_open(db))
    assert cells == [] and _named(left, "und") == [rt._ASC_SEEN_ALONE]


def test_a_row_moved_since_its_reading_stands_by_none(tmp_path):
    """Read against 10 June as 10 December, and holding 1 July now: the
    December date is nobody's, so it is no witness to one of January."""
    und, read = _two("und", None, "v. die Jan'", 5, 1)
    cells, left = _ask(
        _db(tmp_path, [("sept", "1200-09-20", 2), ("x", "1200-07-01", 2), und]),
        rt.read_john_days(_seen(tmp_path, read, dict(
            slug="x", held="1200-06-10", day=10, month=12, regnal_year=2))))
    assert cells == []
    assert _named(left, "x") == [rt._ASC_SEEN_MOVED]
    assert _named(left, "und") == [rt._ASC_SEEN_ALONE]


def test_the_right_day_under_the_wrong_number_still_moves(tmp_path):
    """`domino` read as duodecimo: the date is its scan's, the number is not."""
    seen = rt.read_john_days(_seen(tmp_path, dict(
        slug="x", held="1200-07-10", day=10, month=7, regnal_year=2)))
    cells, _ = _ask(_db(tmp_path, [("x", "1200-07-10", 12)]), seen)
    assert _moves(cells, "x") == {"regnal_year": ("12", "2")}


def test_a_reading_judges_a_dated_row_before_the_write_as_after(tmp_path,
                                                                monkeypatch):
    """9 May of 16 John was dated 1214. Nothing but the charter just read, of
    23 April 1215, stands near enough to say 1215; once written it is a row
    like any other, so it must say so in the same run."""
    apr = dict(slug="apr", held="", day=23, month=4, regnal_year=16)
    db = _db(tmp_path, OPENING + [
        ("jan", "1215-01-28", 16),
        ("apr", None, 16, {"raw_date_text": "xxiij. die Ap'l"}),
        ("nine", "1214-05-09", 16)])
    monkeypatch.setattr(rt, "JOHN_DAYS_SEEN", _seen(tmp_path, apr))
    cells, _ = rt.ascension_proposals(_open(db))
    assert _moves(cells, "nine")["entry_date"] == ("1214-05-09", "1215-05-09")
    assert rt.main([db, "--ascension", "--apply", "--ledger",
                    str(tmp_path / "l.csv")]) == 0
    assert rt.ascension_proposals(_open(db))[0] == []


def test_a_reading_keeps_a_dated_row_beside_it_where_it_is(tmp_path):
    """The other way: a charter read as 1 May 1214 stands eleven days from the
    row below it, so the row of April 1215 does not move that one."""
    near = dict(slug="near", held="", day=1, month=5, regnal_year=15)
    db = _db(tmp_path, [
        ("mar", "1214-03-20", 15),
        ("near", None, 15, {"raw_date_text": "j. die Maii"}),
        ("nine", "1214-05-12", 16)] + END)
    cells, left = _ask(db, rt.read_john_days(_seen(tmp_path, near)))
    assert _moves(cells, "near")["entry_date"] == ("", "1214-05-01")
    assert _named(left, "nine") == [rt._ASC_UNDECIDED]


def test_a_day_that_falls_twice_stands_by_no_other(tmp_path):
    """20 May of 5 John could be of two years, so once read it still says
    nothing of the year of the charter beside it."""
    db = _db(tmp_path, [
        ("head", "1203-07-30", 5, {"entry_text": "ROTULUS quinto. Joh's"}),
        ("templi", None, 5, {"raw_date_text": "XX. die Maii"}),
        ("far", None, 5, {"raw_date_text": "xiiij. die Ap'l"})])
    seen = rt.read_john_days(_seen(tmp_path, TEMPLI, dict(
        slug="far", held="", day=14, month=4, regnal_year=5)))
    cells, left = _ask(db, seen)
    assert _moves(cells, "templi")["entry_date"][1] == "1203-05-20"
    assert _named(left, "far") == [rt._ASC_SEEN_ALONE]


def test_a_clause_that_names_no_year_says_so(tmp_path):
    """`-00810`: "T. me ipo ap' Ponte Arch', xxxj. die Maii.", and no more. Its
    year is its roll's, and the ledger does not claim the clause printed it."""
    row, read = _two("sept", None, "vij. die Sept'", 7, 9)
    db = _db(tmp_path, [row, ("nov", "1200-11-20", 2)])
    cells, _ = _ask(db, rt.read_john_days(_seen(
        tmp_path, read, cols=SEEN_COLS + ["number"])))
    why = _moves_why(cells, "sept")
    assert "names no year" in why and "2 John's roll" in why
    cells, _ = _ask(db, rt.read_john_days(_seen(
        tmp_path, dict(read, number="clause"), cols=SEEN_COLS + ["number"])))
    assert "names no year" not in _moves_why(cells, "sept")


def test_again_after_the_write_proposes_nothing(tmp_path, monkeypatch):
    """The charters just dated are witnesses to the next run: it must find
    nothing they change."""
    got = [_two("may", None, "xxiij. die Maii", 23, 5),
           _two("july", None, "x. die Julii", 10, 7),
           _two("sept", None, "vij. die Sept'", 7, 9)]
    db = _db(tmp_path, [r for r, _ in got] + [("nov", "1200-11-20", 2)])
    monkeypatch.setattr(rt, "JOHN_DAYS_SEEN",
                        _seen(tmp_path, *[s for _, s in got]))
    run = [db, "--ascension", "--ledger", str(tmp_path / "l.csv")]
    assert rt.main(run + ["--apply"]) == 0
    after = _state(db)
    cells, left = rt.ascension_proposals(_open(db))
    assert cells == [] and len(left[rt._ASC_SEEN_AGREES]) == 3
    assert rt.main(run + ["--apply"]) == 0
    assert _state(db) == after


# ------------------------------------------------------- the misfiled fragment

NOTE = ("Desunt Rotuli. Fragmentum Rotuli Litterarum Clausarum de anno regni"
        " Regis Johannis duodecimo. [Hoc Fragmentum erronice ad annum"
        " duodecimum ascribitur, portio esse exemplaris Rotuli anni sextidecimi"
        " evidenter apparet.] ")
WRIT = ("Rex Johanni de Erlegh salutem. Sciatis quod commisimus fideli nostro"
        " Henrico de la Pomeraye et vobis comitatum nostrum Devonie cum castro"
        " nostro Exonie custodiendum quamdiu nobis placuerit.")
OTHER = ("Rex vicecomiti Dorsete salutem. Precipimus tibi quod sine dilatione"
         " plenam saisinam habere facias Radulfo de Raleg de manerio de Gussich.")


def _fragment(tmp_path, twin_text=WRIT, twin_date="1214-05-13", **frag):
    return _db(tmp_path, [
        ("frag", "1209-05-13", 10, dict({"entry_text": NOTE + WRIT}, **frag)),
        ("next", "1212-05-25", 14, {"entry_text": "ROTULUS quarto decimo."}),
    ] + [(s, d, n, *(m or [{"entry_text": "ROTULUS sexto decimo. Rex."}]))
         for s, d, n, *m in OPENING[:1]] + OPENING[1:] + END + [
        ("twin", twin_date, 16, {"entry_text": twin_text}),
        ("other", "1214-05-14", 16, {"entry_text": OTHER})])


def test_the_fragment_takes_the_year_of_its_twin(tmp_path):
    """RLC I `-02659` to `-02673`, "portio ... Rotuli anni sextidecimi": the
    same writs stand on the 16 John roll, and the twin's year is the one the
    order gave it in this same run."""
    cells, _ = _ask(_fragment(tmp_path))
    assert _moves(cells, "frag") == {"entry_date": ("1209-05-13", "1215-05-13"),
                                     "year": ("1209", "1215"),
                                     "regnal_year": ("10", "16")}
    assert _moves(cells, "twin")["entry_date"] == ("1214-05-13", "1215-05-13")
    assert "twin" in [c for c in cells if c["slug"] == "frag"][0]["why"]


def test_a_fragments_writ_with_no_twin_is_left_by_name(tmp_path):
    cells, left = _ask(_fragment(tmp_path, twin_text=OTHER))
    assert not _moves(cells, "frag")
    assert _named(left, "frag") == [rt._ASC_NO_TWIN]


def test_a_twin_may_stand_a_day_away_and_lack_most_letters(tmp_path):
    """RLC I `-02672` and `-04090`: 37% of its letters and the next day. The
    writ of the fragment keeps its own."""
    def share(k):
        mine = rt._runs(WRIT)
        return len(mine & rt._runs(WRIT[:k])) / len(mine)
    k = next(k for k in range(len(WRIT)) if 0.36 < share(k) < 0.39)
    db = _fragment(tmp_path, twin_text=WRIT[:k], twin_date="1214-05-14")
    assert _moves(_ask(db)[0], "frag")["entry_date"][1] == "1215-05-13"


def test_the_editors_note_is_none_of_the_writs_letters(tmp_path):
    cells, _ = _ask(_fragment(tmp_path))
    assert "100% of its letters" in [c for c in cells
                                     if c["slug"] == "frag"][0]["why"]


def test_a_row_whose_year_was_counted_is_no_twin(tmp_path):
    """A number counted from the twin's date names no roll."""
    db = _fragment(tmp_path)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET regnal_year_from_date = 1"
                 " WHERE slug = 'twin'")
    conn.commit()
    conn.close()
    assert _named(_ask(db)[1], "frag") == [rt._ASC_NO_TWIN]


def test_a_twin_of_another_day_is_no_twin(tmp_path):
    cells, left = _ask(_fragment(tmp_path, twin_date="1214-05-20"))
    assert not _moves(cells, "frag")
    assert _named(left, "frag") == [rt._ASC_NO_TWIN]


def test_a_twin_in_a_may_that_never_held_the_day_is_no_twin(tmp_path):
    """16 John ended on 27 May 1215, so his 28 May is 1214's alone."""
    db = _fragment(tmp_path, twin_date="1214-05-27")
    seen = rt.read_john_days(_seen(tmp_path, dict(
        slug="frag", held="1209-05-13", day=28, month=5, regnal_year=16)))
    cells, left = _ask(db, seen)
    assert _moves(cells, "twin")["entry_date"][1] == "1215-05-27"
    assert _named(left, "frag") == [rt._ASC_NO_TWIN]


def test_the_fragments_own_day_read_on_its_scan(tmp_path):
    """`-02660`: the text has `xiij.`, the page `xiiij.`, as its twin has."""
    db = _fragment(tmp_path, twin_date="1214-05-14")
    seen = rt.read_john_days(_seen(tmp_path, dict(
        slug="frag", held="1209-05-13", day=14, month=5, regnal_year=16)))
    assert _moves(_ask(db, seen)[0], "frag")["entry_date"] == (
        "1209-05-13", "1215-05-14")


# ------------------------------------------------------- the write and its gate

def _state(path):
    return [tuple(r) for r in _open(path).execute(
        "SELECT * FROM entries ORDER BY id")]


def test_apply_again_and_revert(tmp_path):
    db = _db(tmp_path, OPENING + END + [("twice", "1214-05-08", 16)])
    ledger = str(tmp_path / "l.csv")
    before = _state(db)
    run = [db, "--ascension", "--ledger", ledger]
    assert rt.main(run + ["--apply"]) == 0
    after, said = _state(db), open(ledger, encoding="utf-8").read()
    assert after != before
    assert rt.main(run + ["--apply"]) == 0
    assert _state(db) == after
    assert open(ledger, encoding="utf-8").read() == said
    assert rt.main(run + ["--revert"]) == 0
    assert _state(db) == before


def test_a_report_writes_nothing(tmp_path, capsys):
    db = _db(tmp_path, OPENING + END + [("twice", "1214-05-08", 16)])
    before = _state(db)
    assert rt.main([db, "--ascension"]) == 0
    assert _state(db) == before
    said = capsys.readouterr().out
    assert "twice" in said and "1215-05-08" in said


def test_more_than_the_class_measured_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "MAX_ASCENSION", 0)
    with pytest.raises(rt.TooManyAscension):
        _ask(_db(tmp_path, OPENING + END + [("twice", "1214-05-08", 16)]))


def test_the_pass_runs_alone_and_reads_no_page():
    for more in (["--reach"], ["--volume", VOL], ["--texts", "x"]):
        with pytest.raises(SystemExit) as e:
            rt.main(["x.db", "--ascension", *more])
        assert e.value.code == 2


def _gate(path, monkeypatch, ledger, seen=None):
    from etl import verify
    monkeypatch.setattr(rt, "ASCENSION_LEDGER", str(ledger))
    monkeypatch.setattr(rt, "JOHN_DAYS_SEEN", str(seen or ledger) + ".none")
    ck = verify.Checks()
    verify.check_no_john_row_stands_in_the_wrong_of_two_years(_open(path), ck)
    return ck.results[0]


def test_the_gate_fails_before_the_write_and_passes_after(tmp_path,
                                                          monkeypatch):
    from etl import verify
    db = _db(tmp_path, OPENING + END + [("twice", "1214-05-08", 16)])
    ledger = tmp_path / "l.csv"
    status, name, detail = _gate(db, monkeypatch, ledger)
    assert status == verify.FAIL and "twice" in detail
    assert "--ascension --apply" in detail
    assert rt.main([db, "--ascension", "--apply"]) == 0
    status, _, detail = _gate(db, monkeypatch, ledger)
    assert status == verify.PASS, detail


def test_the_gate_passes_where_no_year_of_johns_is_stated(tmp_path,
                                                          monkeypatch):
    from etl import verify
    db = _db(tmp_path, [("h", "1231-05-08", 15, {"monarch_id": 2})])
    assert _gate(db, monkeypatch, tmp_path / "l.csv")[0] == verify.PASS


# ------------------------------------------------------------ the tracked files

def _recorded():
    with open(rt.JOHN_DAYS_SEEN, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_the_recorded_readings_each_give_one_day():
    rows = _recorded()
    assert len(rows) == len({r["slug"] for r in rows}) == 332
    for r in rows:
        years = reigns.years_of_day("john", int(r["regnal_year"]),
                                    int(r["month"]), int(r["day"]))
        assert years, r["slug"]
        assert jdate.is_valid(years[0], int(r["month"]), int(r["day"]))
        assert r["number"] in ("", "clause", "roll"), r["slug"]
        assert r["status"] in ("proposed", "confirmed", "rejected"), r["slug"]
        held = r["held"]
        assert not held or (int(held[5:7]), int(held[8:])) != (
            int(r["month"]), int(r["day"])) or int(held[:4]) not in years or (
            len(years) == 2), r["slug"]


def test_a_reading_no_date_is_taken_from_says_why():
    refused = [r for r in _recorded() if r["status"] == "rejected"]
    assert {r["slug"].rsplit("-", 1)[1] for r in refused} == {
        "00045", "00200", "00499", "01103", "01250", "01308", "01399",
        "01400"}
    for r in refused:
        assert "date" in r["note"] or "1213" in r["note"], r["slug"]
    asked = rt.read_john_days()
    assert not set(asked) & {r["slug"] for r in refused}


def test_the_readings_made_before_the_undated_ones_still_stand():
    got = rt.read_john_days()
    assert {"00778", "00804", "01089", "01134", "01143", "02660"} <= {
        s.rsplit("-", 1)[1] for s in got}


def test_its_ledger_is_one_a_later_pass_writes():
    from etl import refile
    assert rt.ASCENSION_LEDGER in refile.LATER_LEDGERS
    assert os.path.basename(rt.ASCENSION_LEDGER) == "john_ascension_dates.csv"
