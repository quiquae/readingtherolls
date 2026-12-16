"""The first part of a year printed in two takes the year of its second part.

Volume II of the Calendarium prints a heavy year in two parts, each headed:
"Prima pars efcaet' de anno tricesimo quinto Edw. III." and then "Secunda
pars ...". In the scan `india.history.resource.74663` the first heading reads
"Prima pars efcaet! de anno triccfinio quintó": its unit reads 5 and its ten
nothing, so `parse_escheat` left its 69 rows with no year, filed under Edward
I, and `etl.escheatyears --between` refused them, guessing 33 from the row
before (32) and finding 35 after (2026-11-21). The run after it is "Secunda
pars" dated 35, and the book's other scan (`10623131bsb`) dates its own
"Prima pars" 35, so the run is the first part of 35. Rows on either
heading's page are held, as the between rule holds them, unless the run was
read whole on its scan (`escheat_headings_seen.csv`).
"""
from __future__ import annotations

import sqlite3

from etl import escheatyears

PAGE = " Calendarium Inquis' post Mortem. 380."     # the running head
H32 = "Efcaet\" de anno tricefimo fecundo Edw. Wl."
FIRST = "Prima pars efcaet! de anno triccfinio quintó Edw. VIL,"
SECOND = "| Secunda pars ef de anno tricefitio quitio Edw, n"
OTHER_FIRST = "Prima pars efcaet' de anno tricefimo quinto Eda."


def _corpus(path, rows, other=None):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, volume_id INTEGER,
          roll_type_id INTEGER, monarch_id INTEGER, entry_order INTEGER,
          source_ref TEXT, entry_text TEXT, entry_date TEXT, year INTEGER,
          regnal_year INTEGER, raw_date_text TEXT, date_confidence TEXT,
          is_canonical INTEGER DEFAULT 1, regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (2, 'edw1'), (3, 'edw2'), (4, 'edw3');
        INSERT INTO roll_types VALUES (1, 'ipm');
        INSERT INTO volumes VALUES (1, 'ipm/ia_testvol'), (2, 'ipm/ia_othervol');
    """)
    sql = ("INSERT INTO entries (id, slug, volume_id, roll_type_id, entry_order,"
           " entry_text, raw_date_text, regnal_year, monarch_id, year,"
           " date_confidence, source_ref)"
           " VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)")
    conn.executemany(sql, [(i, f"ipm-{i}", 1, i, *rest) for i, *rest in rows])
    conn.executemany(sql, [(100 + i, f"ipm-o{i}", 2, i, *rest)
                           for i, *rest in (other or [])])
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _dated(n, head, king=4):
    return (head, n, king, 1326 + n, "inferred", f"testvol Esc. {n} Edward III")


LEFT = (None, 2, None, "uncertain", "testvol Esc. 5, n. 7")


def _book(head=FIRST, after=(35, SECOND)):
    """Row 1 dated 32; rows 2-5 under `head`, unread: row 2 on the heading's
    page, rows 3 and 4 on a page with none, row 5 on the next heading's;
    row 6 dated under `after`."""
    return [
        (1, "ROBERTUS DE A. Kent'.", *_dated(32, H32)),
        (2, "JOH'ES DE B. Essex'." + PAGE, head, *LEFT),
        (3, "WILL'US C. Kent'.", head, *LEFT),
        (4, "THOMAS D. Ebor'.", head, *LEFT),
        (5, "RICARDUS E. Suff'." + PAGE, head, *LEFT),
        (6, "ALICIA F. Norf'.", *_dated(*after)),
    ]


def _other(head=OTHER_FIRST, n=35, king=4):
    """The book's other scan: 34 dated, then its own first part dated `n`."""
    return [(1, "A.", *_dated(34, "Efcaet' de anno trieefima quarto Edw. Il.")),
            (2, "B.", *_dated(n, head, king)),
            (3, "C.", *_dated(37, "Efe' de anno tricefima feptimo Edw. tl."))]


def _scans(monkeypatch):
    monkeypatch.setattr(escheatyears, "OTHER_SCAN",
                        {"ipm/ia_testvol": "ipm/ia_othervol",
                         "ipm/ia_othervol": "ipm/ia_testvol"})


def _row(conn, n):
    return conn.execute("SELECT * FROM entries WHERE id = ?", (n,)).fetchone()


def test_the_first_part_takes_the_year_its_second_part_is_dated(tmp_path, monkeypatch):
    _scans(monkeypatch)
    conn = _corpus(tmp_path / "c.db", _book(), _other())
    got = escheatyears.survey_between(conn)
    assert got["rows"] == 2 and got["on_a_heading_page"] == 2
    ledger = tmp_path / "between.csv"
    assert escheatyears.apply(conn, got["cells"], str(ledger), between=True)
    for n in (3, 4):
        r = _row(conn, n)
        assert (r["regnal_year"], r["monarch_id"], r["year"],
                r["date_confidence"]) == (35, 4, 1361, "inferred")
        assert r["source_ref"] == "testvol Esc. 35 Edward III, n. 7"
    # either heading's page may print another year in its other column
    for n in (2, 5):
        assert _row(conn, n)["regnal_year"] is None
    assert escheatyears.survey_between(conn)["cells"] == []
    escheatyears.revert(conn, str(ledger), between=True)
    assert _row(conn, 3)["regnal_year"] is None
    assert _row(conn, 3)["monarch_id"] == 2


def test_its_reason_names_all_three_witnesses(tmp_path, monkeypatch):
    _scans(monkeypatch)
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", _book(), _other()))
    why = {c["why"] for c in got["cells"]}
    assert len(why) == 1
    why = why.pop()
    assert "first part" in why and "unit reads 5" in why
    assert "second part" in why and "other scan" in why


def test_no_first_part_in_the_other_scan_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    for other in (None, _other(head="Efcaet' de anno tricefimo quinto Eda.")):
        got = escheatyears.survey_between(_corpus(
            tmp_path / f"c{bool(other)}.db", _book(), other))
        assert got["cells"] == []
        assert "other scan" in got["refused"][0][3]


def test_the_other_scans_first_part_of_another_year_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    got = escheatyears.survey_between(_corpus(
        tmp_path / "c.db", _book(), _other(n=36)))
    assert got["cells"] == []
    assert "other scan" in got["refused"][0][3]


def test_a_unit_that_reads_another_year_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    got = escheatyears.survey_between(_corpus(
        tmp_path / "c.db",
        _book(head="Prima pars efcaet! de anno triccfinio quarto Edw."),
        _other()))
    assert got["cells"] == []
    assert "does not read 35" in got["refused"][0][3]


def test_a_ten_that_reads_another_year_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    got = escheatyears.survey_between(_corpus(
        tmp_path / "c.db",
        _book(head="Prima pars efcaet! de anno vicefimo quinto Edw."),
        _other()))
    assert got["cells"] == []
    assert "does not read 35" in got["refused"][0][3]


def test_a_first_part_not_followed_by_a_second_part_is_refused(tmp_path, monkeypatch):
    _scans(monkeypatch)
    got = escheatyears.survey_between(_corpus(
        tmp_path / "c.db",
        _book(after=(35, "Efcaet' de anno tricefimo quinto Edw. III.")),
        _other()))
    assert got["cells"] == []
    assert "second part" in got["refused"][0][3]


def test_a_first_part_after_a_later_year_is_refused(tmp_path, monkeypatch):
    # the book runs forward: a year before the first part is earlier than it
    _scans(monkeypatch)
    rows = _book()
    rows[0] = (1, "ROBERTUS DE A. Kent'.",
               *_dated(36, "Efcaet' de anno tricefimo sexto Edw. III."))
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", rows, _other()))
    assert got["cells"] == []
    assert "runs forward" in got["refused"][0][3]


def test_a_row_that_prints_a_heading_of_its_own_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    rows = _book()
    rows[2] = (3, "WILL'US C. Efcaet' de anno tricefimo fexto Edw. III. Kent'.",
               FIRST, *LEFT)
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", rows, _other()))
    assert got["cells"] == []
    assert "heading of its own" in got["refused"][0][3]


SEEN_COLS = ("slug,identifier,leaf,page,stored,printed,regnal_year,reign,"
             "status,decided_by,note,last_slug,pages_read")


def _seen(tmp_path, *, year="35", status="confirmed", last="ipm-5",
          pages="228, 238"):
    """A reading of the run's heading page on its scan, `escheat_headings_seen.csv`."""
    import csv
    path = tmp_path / "seen.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(SEEN_COLS.split(","))
        w.writerow(["ipm-2", "testvol", "235", "228", FIRST,
                    "Prima pars escaet' de anno tricesimo quinto Edw. III.",
                    year, "edw3", status, "a reader, crop read", "a note",
                    last, pages])
    return str(path)


def test_a_reading_of_the_run_read_whole_releases_its_own_page(tmp_path, monkeypatch):
    _scans(monkeypatch)
    conn = _corpus(tmp_path / "c.db", _book(), _other())
    got = escheatyears.survey_between(conn, seen_path=_seen(tmp_path))
    assert got["rows"] == 4 and got["on_a_heading_page"] == 0
    why = {c["why"] for c in got["cells"]}
    assert len(why) == 1 and "its scan prints 35" in why.pop()


def test_a_reading_that_stops_short_of_the_run_releases_nothing(tmp_path, monkeypatch):
    _scans(monkeypatch)
    for kw in ({"last": "ipm-4"}, {"pages": ""}):
        got = escheatyears.survey_between(
            _corpus(tmp_path / f"c{len(kw['last'] if 'last' in kw else '')}.db",
                    _book(), _other()),
            seen_path=_seen(tmp_path, **kw))
        assert got["rows"] == 2 and got["on_a_heading_page"] == 2


def test_a_reading_of_another_year_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    got = escheatyears.survey_between(
        _corpus(tmp_path / "c.db", _book(), _other()),
        seen_path=_seen(tmp_path, year="36"))
    assert got["cells"] == []
    assert "its scan prints 36" in got["refused"][0][3]


def test_a_refused_reading_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    got = escheatyears.survey_between(
        _corpus(tmp_path / "c.db", _book(), _other()),
        seen_path=_seen(tmp_path, status="rejected"))
    assert got["cells"] == []
    assert "refused on its scan" in got["refused"][0][3]


def test_a_run_the_parser_dated_in_part_is_not_this_rules(tmp_path, monkeypatch):
    _scans(monkeypatch)
    rows = _book()
    rows[2] = (3, "WILL'US C. Kent'.", *_dated(35, FIRST))
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", rows, _other()))
    assert got["cells"] == [] and got["refused"] == []


def test_neighbours_under_two_kings_refuse_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    rows = _book()
    rows[0] = (1, "ROBERTUS DE A. Kent'.", *_dated(18, H32, king=3))
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", rows, _other()))
    assert got["cells"] == []
    assert "under one king" in got["refused"][0][3]


def test_a_first_part_after_the_same_year_is_refused(tmp_path, monkeypatch):
    _scans(monkeypatch)
    rows = _book()
    rows[0] = (1, "ROBERTUS DE A. Kent'.",
               *_dated(35, "Efcaet' de anno tricefimo quinto Edw. III."))
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", rows, _other()))
    assert got["cells"] == []
    assert "runs forward" in got["refused"][0][3]


def test_a_unit_alone_more_than_ten_years_on_is_refused(tmp_path, monkeypatch):
    # "quintó" fits 25 as well as 35: the row before must be within ten years
    _scans(monkeypatch)
    rows = _book()
    rows[0] = (1, "ROBERTUS DE A. Kent'.",
               *_dated(24, "Efcaet' de anno vicefimo quarto Edw. III."))
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", rows, _other()))
    assert got["cells"] == []
    assert "more than ten years" in got["refused"][0][3]


def test_a_second_part_whose_words_read_another_year_is_refused(tmp_path, monkeypatch):
    _scans(monkeypatch)
    for i, head in enumerate(("Secunda pars efcaet' de anno tricefimo fexto Edw.",
                              "Secunda pars efcaet' de anno vicefimo quinto Edw.")):
        got = escheatyears.survey_between(_corpus(
            tmp_path / f"c{i}.db", _book(after=(35, head)), _other()))
        assert got["cells"] == []
        assert "second part's heading" in got["refused"][0][3]


def test_the_other_scans_first_part_under_another_king_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    got = escheatyears.survey_between(_corpus(
        tmp_path / "c.db", _book(), _other(king=3)))
    assert got["cells"] == []
    assert "other scan" in got["refused"][0][3]


def test_a_reading_under_another_king_refuses_it(tmp_path, monkeypatch):
    _scans(monkeypatch)
    path = _seen(tmp_path)
    text = open(path, encoding="utf-8").read().replace(",edw3,", ",edw2,")
    open(path, "w", encoding="utf-8").write(text)
    got = escheatyears.survey_between(
        _corpus(tmp_path / "c.db", _book(), _other()), seen_path=path)
    assert got["cells"] == []
    assert "its scan prints 35 edw2" in got["refused"][0][3]


def test_a_reading_of_other_stored_words_is_not_asked(tmp_path, monkeypatch):
    # a re-parse that moves the heading's words voids the reading
    _scans(monkeypatch)
    path = _seen(tmp_path)
    text = open(path, encoding="utf-8").read().replace("triccfinio", "triccfimo")
    open(path, "w", encoding="utf-8").write(text)
    got = escheatyears.survey_between(
        _corpus(tmp_path / "c.db", _book(), _other()), seen_path=path)
    assert got["rows"] == 2 and got["on_a_heading_page"] == 2
    assert not any("its scan prints" in c["why"] for c in got["cells"])
