"""A charter the parser cut in two at a false day, dated by its other half.

`parse_diplomatic` closes a charter at any day it reads, so a charter of the
Rotuli Chartarum granting a weekly market ("per j. diem", "scilicet die
Lune") was cut at that false day in its body, and the row below, the same
charter's other half, holds its one dating clause: 45 rows stood undated on
2026-12-15. `etl.regnalturnover --cut` gives each its other half's date.
§9 and §10 of docs/review/2026-12-14-johns-undated-charters-read.md.
"""
from __future__ import annotations

import os
import sqlite3

import pytest

from etl import regnalturnover as rt
from etl import verify

VOL = rt.CUT_VOLUMES[0]
P = "charter-ia_rotulichartarumi00grea-"


def _db(tmp_path, rows, name="c.db"):
    """`rows`: (slug, date, {column: value}). An undated row is a cut of a
    weekly market by default, a dated one its other half."""
    path = str(tmp_path / name)
    conn = sqlite3.connect(path)
    conn.executescript(f"""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER, title TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE, volume_id INTEGER,
          roll_type_id INTEGER, monarch_id INTEGER, entry_order INTEGER,
          membrane TEXT, entry_date TEXT, year INTEGER, month INTEGER,
          regnal_year INTEGER, date_confidence TEXT, raw_date_text TEXT,
          entry_text TEXT, is_canonical INTEGER,
          regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (1, 'john');
        INSERT INTO roll_types VALUES (1, 'charter');
        INSERT INTO volumes VALUES (1, '{VOL}', 1, 'Charter Rolls');
    """)
    for i, (slug, date, *more) in enumerate(rows, start=1):
        if date:
            e = dict(raw_date_text="xvj. die Julii",
                     entry_text="in crastino. Qr volumus. T. me apud"
                                " Rothomag, xvj. die Julii, anno r. n."
                                " primo.",
                     date_confidence="inferred", regnal_year=1,
                     regnal_year_from_date=None)
        else:
            e = dict(raw_date_text="j. die scit",
                     entry_text="Sciatis nos concessisse unum mercatum"
                                " singlis ebdom p j. die scit.",
                     date_confidence="uncertain", regnal_year=1,
                     regnal_year_from_date=2)
        e.update(monarch_id=1, volume_id=1, roll_type_id=1, entry_order=i,
                 is_canonical=1, membrane="5")
        e.update(more[0] if more else {})
        y, m = (int(date[:4]), int(date[5:7])) if date else (None, None)
        cols = dict(id=i, slug=P + slug, entry_date=date, year=y, month=m, **e)
        conn.execute(f"INSERT INTO entries ({', '.join(cols)}) VALUES"
                     f" ({', '.join('?' * len(cols))})", list(cols.values()))
    conn.commit()
    conn.close()
    return path


def _open(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


OPENS = {"entry_text": "J. Dei gra &c. Sciatis nos concessisse. T. xx. die"
                       " Julii.", "raw_date_text": "xx. die Julii"}


def test_a_cut_takes_its_other_halfs_date_and_stated_year(tmp_path):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    got = {c["column"]: (c["old"], c["new"]) for c in cells}
    # the ledger holds every cell as text, as refile._row writes it
    assert got == {"entry_date": ("", "1199-07-16"), "year": ("", "1199"),
                   "month": ("", "7"),
                   "date_confidence": ("uncertain", "inferred"),
                   "raw_date_text": ("j. die scit", "xvj. die Julii"),
                   "regnal_year_from_date": ("2", "")}
    assert {c["slug"] for c in cells} == {P + "a"} and not left


def test_a_cut_opening_its_charter_is_a_cut(tmp_path):
    # the first half of a charter opens it: only the ROW BELOW may not
    path = _db(tmp_path, [("a", None, {"entry_text": "J. Dei gratia &c."
                                      " Sciatis nos concessisse unum mercatum"
                                      " p j. die scit."}),
                          ("b", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert {c["slug"] for c in cells} == {P + "a"} and not left


def test_its_other_halfs_year_replaces_the_year_its_neighbours_gave(tmp_path):
    path = _db(tmp_path, [("a", None, {"regnal_year": None,
                                      "regnal_year_from_date": None}),
                          ("b", "1203-03-22", {"regnal_year": 4})])
    cells, _ = rt.cut_proposals(_open(path), held={})
    got = {c["column"]: c["new"] for c in cells}
    assert got["regnal_year"] == "4" and "regnal_year_from_date" not in got


def test_a_charter_cut_twice_takes_the_date_two_rows_below(tmp_path):
    path = _db(tmp_path, [("a", None), ("b", None,
                                        {"raw_date_text": "i die T.",
                                         "entry_text": "in vigilia ej. i die T."}),
                          ("c", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    dated = {c["slug"]: c["new"] for c in cells if c["column"] == "entry_date"}
    assert dated == {P + "a": "1199-07-16", P + "b": "1199-07-16"}
    assert not left


def test_a_row_below_opening_a_new_charter_is_no_other_half(tmp_path):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-20", OPENS)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_NEXT_OPENS] == [P + "a"]


def test_two_cuts_below_and_no_date_is_left(tmp_path):
    path = _db(tmp_path, [("a", None), ("b", None), ("c", None),
                          ("d", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert not any(c["slug"] == P + "a" for c in cells)
    assert left[rt._CUT_TWO_CUTS] == [P + "a"]


def test_an_undated_row_below_that_is_no_cut_is_no_other_half(tmp_path):
    path = _db(tmp_path, [("a", None), ("b", None,
                                        {"raw_date_text": "",
                                         "entry_text": "Et ideo volumus."}),
                          ("c", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_NO_OTHER] == [P + "a"]


def test_an_other_half_graded_uncertain_dates_nothing(tmp_path):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16",
                                        {"date_confidence": "uncertain"})])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_OTHER_UNSURE] == [P + "a"]


@pytest.mark.parametrize("more", [{"regnal_year": None},
                                  {"regnal_year_from_date": 1},
                                  {"regnal_year_from_date": 2}])
def test_an_other_half_stating_no_year_of_its_own_dates_nothing(tmp_path, more):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16", more)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_OTHER_NO_YEAR] == [P + "a"]


def test_the_last_row_of_its_volume_is_left(tmp_path):
    path = _db(tmp_path, [("z", "1199-07-01"), ("a", None)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_END] == [P + "a"]


@pytest.mark.parametrize("raw", ["xvj. die Sept.", "ij. die Febf",
                                 "x. die Jut", "x. die Juu", "v. die Martis",
                                 "ix. die Ap't", "j. die Ma"])
def test_a_date_text_naming_a_month_is_no_cut(tmp_path, raw):
    path = _db(tmp_path, [("a", None, {"raw_date_text": raw,
                                      "entry_text": f"Sciatis. T. {raw}."}),
                          ("b", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and not left


@pytest.mark.parametrize("raw", ["l die secjnt", "m die festi",
                                 "i die sequenti", "j. die festo"])
def test_the_next_day_and_the_feast_day_are_no_month(tmp_path, raw):
    path = _db(tmp_path, [("a", None, {"raw_date_text": raw,
                                      "entry_text": f"una feria p {raw}."}),
                          ("b", "1199-07-16")])
    cells, _ = rt.cut_proposals(_open(path), held={})
    assert {c["slug"] for c in cells} == {P + "a"}


def test_a_date_text_not_at_the_rows_end_is_no_cut(tmp_path):
    path = _db(tmp_path, [("a", None, {"entry_text": "p j. die scit. Et"
                                                     " ideo volumus."}),
                          ("b", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and not left


def test_a_dated_row_and_a_second_reading_are_never_asked(tmp_path):
    path = _db(tmp_path, [("a", "1199-07-10", {"raw_date_text": "j. die scit",
                                              "entry_text": "p j. die scit."}),
                          ("b", None, {"is_canonical": 0}),
                          ("c", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and not left


def test_the_writs_guards_are_not_asked_of_a_charter(tmp_path):
    # a charter's other half holding ". Rex ..." keeps the charter rule's
    # verdict: the writs' guards ask CUT_WRIT_VOLUMES alone
    rex = {"entry_text": "in crastino. Rex Vic Ebor salutem. Qr volumus. T. me"
                         " apud Rothomag, xvj. die Julii, anno r. n. primo."}
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16", rex)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert {c["slug"] for c in cells} == {P + "a"} and not left


def test_a_row_held_by_name_is_left_and_named(tmp_path):
    path = _db(tmp_path, [("01020", None), ("b", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path))
    assert cells == [] and left[rt._CUT_HELD] == [P + "01020"]


def test_a_volume_not_named_is_never_asked(tmp_path, monkeypatch):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16")])
    monkeypatch.setattr(rt, "CUT_VOLUMES", ("charter/ia_another",))
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and not left


def test_more_than_the_class_measured_refuses(tmp_path, monkeypatch):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16")])
    monkeypatch.setattr(rt, "MAX_CUT", 0)
    with pytest.raises(rt.TooManyCut):
        rt.cut_proposals(_open(path), held={})


def test_the_write_is_put_back_whole(tmp_path):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16")])
    led = str(tmp_path / "cut.csv")
    conn = _open(path)
    before = [tuple(r) for r in conn.execute("SELECT * FROM entries")]
    cells, _ = rt.cut_proposals(conn, held={})
    assert rt.apply_cut(conn, cells, led) == 6
    assert conn.execute("SELECT entry_date, regnal_year_from_date FROM entries"
                        " WHERE slug = ?", (P + "a",)).fetchone()[:] == (
        "1199-07-16", None)
    again, left = rt.cut_proposals(conn, held={})
    assert again == [] and not left
    assert rt.revert_cut(conn, led)[0] == 6
    assert [tuple(r) for r in conn.execute("SELECT * FROM entries")] == before


def test_the_gate_fails_on_a_cut_it_would_date_and_passes_after(tmp_path,
                                                                monkeypatch):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16")])
    led = str(tmp_path / "cut.csv")
    monkeypatch.setattr(rt, "CUT_LEDGER", led)
    conn = _open(path)
    gate = verify.check_no_charter_cut_in_two_stands_undated_beside_its_other_half
    ck = verify.Checks()
    gate(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    cells, _ = rt.cut_proposals(conn)
    rt.apply_cut(conn, cells, led)
    ck = verify.Checks()
    gate(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    conn.execute("UPDATE entries SET entry_date = NULL WHERE slug = ?",
                 (P + "a",))
    ck = verify.Checks()
    gate(conn, ck)
    assert ck.results[-1][0] == verify.FAIL


def test_the_ledger_is_a_later_one_for_the_passes_it_writes_over():
    from etl import refile
    assert rt.CUT_LEDGER in refile.LATER_LEDGERS
    assert os.path.basename(rt.CUT_LEDGER) == "cut_charter_dates.csv"


def test_the_command_takes_the_flag_alone(tmp_path):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16")])
    with pytest.raises(SystemExit):
        rt.main([path, "--cut", "--dorse"])
    with pytest.raises(SystemExit):
        rt.main([path, "--cut", "--volume", "x"])


def test_the_command_reports_and_writes_nothing_unless_told(tmp_path, capsys):
    path = _db(tmp_path, [("a", None), ("b", "1199-07-16")])
    assert rt.main([path, "--cut"]) == 0
    assert "given their other half's date: 1" in capsys.readouterr().out
    conn = _open(path)
    assert conn.execute("SELECT entry_date FROM entries WHERE slug = ?",
                        (P + "a",)).fetchone()[0] is None


BUISTARD = {"entry_text": "fuit vivus. Dat' p man S. archid, ap Suwic, xxx."
                          " die April, anno r. n. primo. Carta Walteri"
                          " Buistard. Joh's Di gra Rex &c. Sciatis nos"
                          " concessisse. T. xxvj. die Aprit",
            "raw_date_text": "xxvj. die Aprit"}


def test_a_row_below_holding_another_charters_opening_dates_nothing(tmp_path):
    # -00349 (2026-12-15): its own clause, in the row below, prints 30 April
    # 1200; the row below's date is the next charter's, 26 April
    path = _db(tmp_path, [("a", None), ("b", "1200-04-26", BUISTARD)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_TWO_CHARTERS] == [P + "a"]


def test_a_middle_piece_holding_another_charters_opening_dates_nothing(tmp_path):
    path = _db(tmp_path, [("a", None),
                          ("b", None, {"entry_text": "in vigilia. Joh's Di gfa"
                                                     " Rex &c. Sciatis i die T.",
                                       "raw_date_text": "i die T."}),
                          ("c", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert not any(c["slug"] == P + "a" for c in cells)
    assert left[rt._CUT_TWO_CHARTERS] == [P + "a"]


def test_a_row_below_opening_with_a_scrap_then_a_charter_is_no_other_half(tmp_path):
    # -01021 opens "v'". Joifs Di gfa": a scrap of -01020's clause, then the
    # next charter, which the 30-character opening test does not see
    path = _db(tmp_path, [("a", None),
                          ("b", "1204-05-22", {"entry_text": "v'\u201c. Joifs Di gfa Rex"
                                                             " &c. Sciatis. T. xxij."
                                                             " die Maii.",
                                               "raw_date_text": "xxij. die Maii"})])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_TWO_CHARTERS] + left[
        rt._CUT_NEXT_OPENS] == [P + "a"]


@pytest.mark.parametrize("text", [
    # -01032: a whole charter, its day lost on the roll, then the one cut
    "J. Di gfa Rex &c. Sciatis. Dat p man H. de Well, apd Witon, [ ] ano"
    " regni nfi sexto. J. Di gfa Rex &c. Sciatis nos retinuisse i die Sabbi.",
    # its one opening after another charter's words
    "Sciatis nos concessisse Willo omnia sicut carta testatur. T. dno H."
    " Burdegal. Dat p man. Joh's Di gfa Rex &c. Sciatis i die Sabbi."])
def test_a_cut_holding_another_charter_before_its_own_is_left(tmp_path, text):
    path = _db(tmp_path, [("a", None, {"entry_text": text,
                                      "raw_date_text": "i die Sabbi"}),
                          ("b", "1204-06-20")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_HOLDS_TWO] == [P + "a"]


def test_the_clause_before_left_at_a_cuts_head_is_no_second_charter(tmp_path):
    # the parser leaves the tail of the clause before at a row's head
    path = _db(tmp_path, [("a", None, {"entry_text": "primo. Joh's Di gfa 'Ic."
                                                     " Sciatis nos concessisse"
                                                     " p j. die scit."}),
                          ("b", "1199-07-16")])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert {c["slug"] for c in cells} == {P + "a"} and not left
