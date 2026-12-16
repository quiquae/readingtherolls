"""`etl.latinturnover`'s rows read by name (2026-12-10): writs of the
1216-1225 Patent Rolls read on their scans beside the turnover of 1 to 2
Henry III and decided one by one in `data/aalt/latin_turnover_seen.csv`
(§35 of the twin-dates evidence). A `confirmed` reading dates its row as the
reading gives it, in any month, where the corpus still holds the date the row
was read with; a `proposed` one is the owner's and writes nothing. The
fixture is `test_the_latin_turnover`'s tiny book of both scans."""
import csv

import pytest

from etl import latinturnover as lt
from etl.tests.test_the_latin_turnover import (
    CLAUSE_1, CLAUSE_2, HEN3, SIR, _cache, _cells, _db, _framed, _page, _row)

COLS = ["slug", "held", "page_year", "date", "regnal_year", "grade",
        "status"]
CLAUSE_SEPT = ("Teste ipso comite, apud Westmonasterium, xxij die"
               " Septembris.")


def _seen(tmp_path, readings: list[dict]) -> str:
    path = tmp_path / "seen.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for r in readings:
            w.writerow({"status": "confirmed", "grade": "inferred",
                        "page_year": "1217", "regnal_year": "1", **r})
    return str(path)


def _survey(tmp_path, rows, leaves, readings):
    import sqlite3
    db = _db(tmp_path, rows)
    cache = _cache(tmp_path, leaves)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn, lt.survey(conn, cache, seen=_seen(tmp_path, readings))


def _sept(slug="s", order=50, date="1218-09-22", **kw) -> dict:
    """A conduct of 22 September held a year late under year 2, its own
    clause stating no year (§35's St Omer conduct)."""
    kw.setdefault("conf", "inferred")
    kw.setdefault("regnal", 2)
    kw.setdefault("monarch", HEN3)
    r = _row(slug, order, 7, date, CLAUSE_SEPT, "xxij", **kw)
    r["raw"] = "xxij die Septembris"
    return r


def test_a_confirmed_reading_dates_its_row_by_name_in_any_month(tmp_path):
    s = _sept()
    rows = _framed() + [s]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "s", "held": "1218-09-22",
                          "date": "1217-09-22"}])
    assert _cells(got, "s") == {"entry_date": "1217-09-22", "year": "1217",
                                "regnal_year": "1"}
    assert got["classes"][lt.READ_WHY] == 1
    assert "s" in got["slugs"]
    assert {c["why"] for c in got["cells"] if c["slug"] == "s"} == {
        lt.READ_WHY}


def test_a_reading_by_name_writes_the_king_and_the_grade_it_gives(tmp_path):
    """An October writ held in 1216 under John, its clause stating the
    second year (the Dunstanvile conduct): `judge` leaves it, the reading
    dates it, the grade the reading's."""
    d = _row("d", 5, 2, "1216-10-02", CLAUSE_2, "ij")
    rows = _framed() + [d]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "d", "held": "1216-10-02",
                          "date": "1217-10-02", "grade": "uncertain"}])
    assert _cells(got, "d") == {"entry_date": "1217-10-02", "year": "1217",
                                "monarch_id": str(HEN3)}
    (tmp_path / "b").mkdir()
    conn2, got2 = _survey(tmp_path / "b", rows, {(SIR, 10): _page(rows)},
                          [{"slug": "d", "held": "1216-10-02",
                            "date": "1217-10-02", "grade": "inferred"}])
    assert _cells(got2, "d")["date_confidence"] == "inferred"


def test_a_proposed_reading_writes_nothing_and_is_named(tmp_path):
    s = _sept()
    rows = _framed() + [s]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "s", "held": "1218-09-22",
                          "date": "1217-09-22", "status": "proposed"}])
    assert _cells(got, "s") == {}
    assert got["left"]["s"] == lt.READ_PROPOSED


@pytest.mark.parametrize("status", ["rejected", "withdrawn"])
def test_a_refused_reading_is_no_reading(tmp_path, status):
    s = _sept()
    rows = _framed() + [s]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "s", "held": "1218-09-22",
                          "date": "1217-09-22", "status": status}])
    assert _cells(got, "s") == {}
    assert "s" not in got["left"]


def test_a_row_moved_since_it_was_read_is_left_by_name(tmp_path):
    s = _sept(date="1218-09-23")
    rows = _framed() + [s]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "s", "held": "1218-09-22",
                          "date": "1217-09-22"}])
    assert _cells(got, "s") == {}
    assert got["left"]["s"] == lt.READ_MOVED


def test_a_row_already_holding_its_reading_agrees(tmp_path):
    s = _sept(date="1217-09-22", regnal=1)
    rows = _framed() + [s]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "s", "held": "1218-09-22",
                          "date": "1217-09-22"}])
    assert _cells(got, "s") == {}
    assert "s" not in got["left"]
    assert got["classes"][lt.READ_AGREES] == 1
    assert got["classes"][lt.AGREES] == 0   # the page judged nothing here


def test_a_reading_its_page_or_the_reign_refutes_is_refused(tmp_path):
    a, b = _sept("a", 40), _sept("b", 41)
    rows = _framed() + [a, b]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "a", "held": "1218-09-22",
                          "date": "1217-09-22", "page_year": "1216"},
                         {"slug": "b", "held": "1218-09-22",
                          "date": "1216-09-22", "page_year": "1216"}])
    assert _cells(got, "a") == {} and _cells(got, "b") == {}
    assert got["left"]["a"] == got["left"]["b"] == lt.READ_OTHER


def test_a_row_read_by_name_frames_its_neighbour_at_its_new_date(tmp_path):
    """§35's dorse: the Blyth tournament (4 October 1216, its clause the
    first year) was refused by the bracket only because the dated row above
    it, the St Omer conduct, was held a year late. Read by name, the conduct
    frames it at its new date, 22 September 1217."""
    lo = _row("lo", 1, 900, "1217-07-24", CLAUSE_1, "xxiiij",
              conf="inferred", monarch=HEN3)
    lo["raw"] = "xxiiij die Julii"   # the dorse's 24 July: too far alone
    s = _sept("s", 50)
    y = _row("y", 60, 3, "1216-10-04", CLAUSE_1, "iiij")
    hi = _row("hi", 99, 901, "1217-10-30", CLAUSE_1, "xxx", conf="inferred",
              monarch=HEN3)
    rows = [lo, s, y, hi]
    leaves = {(SIR, 10): _page(rows)}
    conn, without = _survey(tmp_path, rows, leaves, [])
    assert without["left"]["y"] == lt.BRACKET
    (tmp_path / "b").mkdir()
    conn, got = _survey(tmp_path / "b", rows, leaves,
                        [{"slug": "s", "held": "1218-09-22",
                          "date": "1217-09-22"}])
    assert _cells(got, "y")["entry_date"] == "1217-10-04"
    assert "y" not in got["left"]


def test_a_row_read_by_name_is_never_refused_by_the_bracket(tmp_path):
    """The reading looked at the writs either side; its row is not asked
    again (§35's London barons' protection, printed out of order)."""
    lo = _row("lo", 1, 900, "1217-10-12", CLAUSE_1, "xij", conf="inferred",
              monarch=HEN3)
    p = _row("p", 50, 4, "1216-10-04", "Teste comite, apud"
             " Westmonasterium, {d} die Octobris.", "iiij")
    hi = _row("hi", 99, 901, "1217-10-14", CLAUSE_1, "xiiij",
              conf="inferred", monarch=HEN3)
    rows = [lo, p, hi]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "p", "held": "1216-10-04",
                          "date": "1217-10-04", "grade": "uncertain"}])
    assert _cells(got, "p") == {"entry_date": "1217-10-04", "year": "1217",
                                "monarch_id": str(HEN3)}


def test_no_reading_ledger_is_no_reading(tmp_path):
    import sqlite3
    s = _sept()
    rows = _framed() + [s]
    db = _db(tmp_path, rows)
    cache = _cache(tmp_path, {(SIR, 10): _page(rows)})
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    got = lt.survey(conn, cache, seen=str(tmp_path / "absent.csv"))
    assert _cells(got, "s") == {} and "s" not in got["left"]


def test_a_reading_ledger_it_cannot_read_is_refused(tmp_path):
    path = tmp_path / "seen.csv"
    path.write_text("slug,date\ns,1217-09-22\n")
    with pytest.raises(RuntimeError):
        lt.read_seen(str(path))


def test_the_tracked_readings_are_rows_of_the_book_in_their_page_year():
    rows = lt.read_seen(lt.SEEN)
    assert rows, "the tracked readings ledger is empty"
    assert all(any(s.startswith(f"patent-ia_{i}-") for i in lt.BOOK)
               for s in rows)
    for s, r in rows.items():
        assert r["date"][:4] == r["page_year"], s
        assert r["grade"] in ("inferred", "uncertain"), s


def test_the_command_reads_the_ledger_it_is_given(tmp_path, capsys):
    s = _sept()
    rows = _framed() + [s]
    db = _db(tmp_path, rows)
    cache = _cache(tmp_path, {(SIR, 10): _page(rows)})
    seen = _seen(tmp_path, [{"slug": "s", "held": "1218-09-22",
                             "date": "1217-09-22"}])
    assert lt.main([db, "--cache", cache, "--seen", seen]) == 0
    out = capsys.readouterr().out
    assert "rows read by name: 1" in out
    assert lt.READ_WHY in out
    bad = tmp_path / "bad.csv"
    bad.write_text("slug,date\ns,1217-09-22\n")
    assert lt.main([db, "--cache", cache, "--seen", str(bad)]) == 2


def _seen_raw(tmp_path, readings: list[dict], name: str = "seen_raw") -> str:
    path = tmp_path / f"{name}.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS + ["raw"])
        w.writeheader()
        for r in readings:
            w.writerow({"status": "confirmed", "grade": "inferred",
                        "page_year": "1217", "regnal_year": "2", "raw": "",
                        **r})
    return str(path)


def test_a_reading_clears_a_date_text_that_is_not_the_rows_own(tmp_path):
    """§35's Nevill fine: 'Teste ut supra', its stored date text the
    editors' footnote of a struck reading. Dated as the writ above, its
    date text is cleared (`raw` "-"), as the parser's carries hold none, so
    the page does not print a date the calendar gives only as struck; and a
    carry is no neighbour dated by its own clause."""
    import sqlite3
    f = _sept("f", 50, date="1218-10-21")
    f["raw"] = "xxi die Octobris"
    rows = _framed() + [f]
    db = _db(tmp_path, rows)
    cache = _cache(tmp_path, {(SIR, 10): _page(rows)})
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    seen = _seen_raw(tmp_path, [{"slug": "f", "held": "1218-10-21",
                                 "date": "1217-11-03", "raw": "-"}])
    got = lt.survey(conn, cache, seen=seen)
    assert _cells(got, "f") == {"entry_date": "1217-11-03", "year": "1217",
                                "raw_date_text": ""}
    seen2 = _seen_raw(tmp_path, [{"slug": "f", "held": "1218-10-21",
                                  "date": "1217-11-03"}], name="seen_blank")
    assert "raw_date_text" not in _cells(lt.survey(conn, cache, seen=seen2),
                                         "f")
    conn.execute("UPDATE entries SET raw_date_text = NULL WHERE slug = 'f'")
    assert "raw_date_text" not in _cells(lt.survey(conn, cache, seen=seen),
                                         "f")


def test_a_cleared_date_text_leaves_no_bracket_neighbour(tmp_path):
    """A row read by name whose date text is cleared is a carry: it frames
    no October row (here a writ held a year early that only it framed)."""
    lo = _row("lo", 1, 900, "1217-07-24", CLAUSE_1, "xxiiij",
              conf="inferred", monarch=HEN3)
    lo["raw"] = "xxiiij die Julii"
    s = _sept("s", 50)
    y = _row("y", 60, 3, "1216-10-04", CLAUSE_1, "iiij")
    hi = _row("hi", 99, 901, "1217-10-30", CLAUSE_1, "xxx", conf="inferred",
              monarch=HEN3)
    rows = [lo, s, y, hi]
    import sqlite3
    db = _db(tmp_path, rows)
    cache = _cache(tmp_path, {(SIR, 10): _page(rows)})
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    seen = _seen_raw(tmp_path, [{"slug": "s", "held": "1218-09-22",
                                 "date": "1217-09-22", "regnal_year": "1",
                                 "raw": "-"}])
    got = lt.survey(conn, cache, seen=seen)
    assert got["left"]["y"] == lt.BRACKET


def test_a_reading_whose_regnal_year_does_not_hold_its_date_is_refused(
        tmp_path):
    """The review of 2026-12-10: 3 October 1217 under regnal year 2 (the
    Brian de Insula order as recorded, proposed) would be written, and
    `etl.regnalturnover`'s rule would then put it back to 1218. A reading's
    regnal year must hold its date; 3 November 1217 is year 2's."""
    a, b = _sept("a", 40, date="1218-10-03"), _sept("b", 41, date="1218-10-03")
    rows = _framed() + [a, b]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "a", "held": "1218-10-03",
                          "date": "1217-10-03", "regnal_year": "2"},
                         {"slug": "b", "held": "1218-10-03",
                          "date": "1217-11-03", "regnal_year": "2"}])
    assert _cells(got, "a") == {} and got["left"]["a"] == lt.READ_OTHER
    assert _cells(got, "b") == {"entry_date": "1217-11-03", "year": "1217"}


def test_a_row_read_by_name_is_proposed_once(tmp_path):
    """An October row read by name is not judged by the page as well: its
    cells are proposed once (the review: without the `continue`, `-00764`
    was proposed twice, and `write_cells` checks proposals only against the
    ledger)."""
    d = _row("d", 5, 2, "1216-10-02", CLAUSE_1, "ij")
    rows = _framed() + [d]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "d", "held": "1216-10-02",
                          "date": "1217-10-02"}])
    cols = [c["column"] for c in got["cells"] if c["slug"] == "d"]
    assert sorted(cols) == sorted(set(cols)) and len(cols) == 4
    assert {c["why"] for c in got["cells"] if c["slug"] == "d"} == {
        lt.READ_WHY}


@pytest.mark.parametrize("bad", [{"grade": "infered"},
                                 {"date": "1217-02-30"},
                                 {"regnal_year": ""},
                                 {"date": "1217-9-22"}])
def test_a_malformed_reading_is_refused_not_raised(tmp_path, bad):
    s = _sept()
    rows = _framed() + [s]
    reading = {"slug": "s", "held": "1218-09-22", "date": "1217-09-22",
               **bad}
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)}, [reading])
    assert _cells(got, "s") == {} and got["left"]["s"] == lt.READ_OTHER


def test_a_reading_of_no_dated_row_is_counted(tmp_path):
    s = _sept()
    rows = _framed() + [s]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)},
                        [{"slug": "s", "held": "1218-09-22",
                          "date": "1217-09-22"},
                         {"slug": "nowhere", "held": "1218-09-22",
                          "date": "1217-09-22"}])
    assert got["read"] == 1 and got["unread"] == ["nowhere"]
