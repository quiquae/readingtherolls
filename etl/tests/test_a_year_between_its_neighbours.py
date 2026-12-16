"""A Calendarium section the parser could not read, between two years it did.

Volume II of the Record Commission's Calendarium prints "Efe' de anno
triesfime odfavo Edw. III." between 37 and 39 Edward III. `parse_escheat.fold`
turned f into s before its ct rule, so "odfavo" became "odsavo", the heading
read 30, the order test refused it, and its 63 rows were left with no year,
filed under Edward I (2026-11-19). The book runs forward, so a section that
stands ALONE between p and p+2 of one king is p+1, where its own legible
words read p+1 and nothing says it is the year before's second half.
`etl.escheatyears --between` writes it, holding every row on a page that
prints a heading (two columns read as one).
"""
from __future__ import annotations

import csv
import sqlite3

from etl import escheatyears
from etl.aalt import parse_escheat

PAGE = " Calendarium Inquis' post Mortem. 380."     # the running head
H37 = "Efe' de anno tricefima feptimo Edw. tl."
H38 = "Efe' de anno triesfime odfavo Edw. Hi."
H39 = "Efe de anno tricefima nono Edw. III."


def _corpus(path, rows):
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
        INSERT INTO monarchs VALUES (2, 'edw1'), (4, 'edw3');
        INSERT INTO roll_types VALUES (1, 'ipm');
        INSERT INTO volumes VALUES (1, 'ipm/ia_testvol');
    """)
    conn.executemany(
        "INSERT INTO entries (id, slug, volume_id, roll_type_id, entry_order,"
        " entry_text, raw_date_text, regnal_year, monarch_id, year,"
        " date_confidence, source_ref)"
        " VALUES (?, 'ipm-' || ?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(i, i, i, *rest) for i, *rest in rows])
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _dated(n, head):
    return (head, n, 4, 1326 + n, "inferred", f"testvol Esc. {n} Edward III")


LEFT = (None, 2, None, "uncertain", "testvol Esc. 30, n. 5")


def _book(head=H38, before=H37, after=(39, H39), middle=None):
    """Row 1 dated 37; rows 2-5 under `head`, unread: row 2 on the heading's
    page, rows 3 and 4 on a page with none, row 5 on the next heading's;
    row 6 dated 39."""
    return [
        (1, "ROBERTUS DE A. Kent'.", *_dated(37, before)),
        (2, "JOH'ES DE B. Essex'." + PAGE, head, *LEFT),
        (3, middle or "WILL'US C. Kent'.", head, *LEFT),
        (4, "THOMAS D. Ebor'.", head, *LEFT),
        (5, "RICARDUS E. Suff'." + PAGE, head, *LEFT),
        (6, "ALICIA F. Norf'.", *_dated(*after)),
    ]


def _row(conn, n):
    return conn.execute("SELECT * FROM entries WHERE id = ?", (n,)).fetchone()


def test_the_ct_of_octavo_is_folded_before_the_long_s():
    # "odfavo" folded f to s first became "odsavo", which no ct pair matches
    assert parse_escheat.ordinal_value(["triesfime", "odfavo"]) == 38
    assert parse_escheat.ordinal_value(["vicefino", "odtave"]) == 28
    assert parse_escheat.ordinal_value(["oftavo"]) == 8
    assert parse_escheat.ordinal_value(["tricefimo", "Jecundo"]) == 32


def test_a_section_alone_between_two_dated_years_takes_the_year_between(tmp_path):
    conn = _corpus(tmp_path / "c.db", _book())
    got = escheatyears.survey_between(conn)
    assert got["rows"] == 2 and got["on_a_heading_page"] == 2
    ledger = tmp_path / "between.csv"
    assert escheatyears.apply(conn, got["cells"], str(ledger), between=True)
    for n in (3, 4):
        r = _row(conn, n)
        assert (r["regnal_year"], r["monarch_id"], r["year"],
                r["date_confidence"]) == (38, 4, 1364, "inferred")
        assert r["source_ref"] == "testvol Esc. 38 Edward III, n. 5"
    for n in (2, 5):                    # a heading's page: held
        assert _row(conn, n)["regnal_year"] is None
    assert escheatyears.survey_between(conn)["cells"] == []
    escheatyears.revert(conn, str(ledger), between=True)
    assert _row(conn, 3)["regnal_year"] is None
    assert _row(conn, 3)["monarch_id"] == 2
    rows = list(csv.DictReader(open(ledger)))
    assert {r["column"] for r in rows} == {"regnal_year", "monarch_id",
                                           "year", "date_confidence",
                                           "source_ref"}


def test_a_unit_that_reads_another_year_refuses_the_run(tmp_path):
    # "quadragefina pri" is 41: read as 40 alone it would fit 42
    rows = [(1, "A.", *_dated(41, "Efcaet de anno quadragefimo primo Edw, Ill.")),
            (2, "B.", "Efcaet? de anno quadragefina pri", *LEFT),
            (3, "C.", *_dated(43, "Efcaet de anno quadragefimo tertio Edw. III."))]
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", rows))
    assert got["cells"] == []
    assert "does not read 42" in got["refused"][0][3]


def test_more_than_one_year_between_refuses_the_run(tmp_path):
    got = escheatyears.survey_between(
        _corpus(tmp_path / "c.db", _book(after=(40, "Efe de anno quadragefimo Edw. III."))))
    assert got["cells"] == []
    assert "more than one year" in got["refused"][0][3]


def test_a_heading_that_names_a_part_may_be_the_year_befores(tmp_path):
    got = escheatyears.survey_between(_corpus(
        tmp_path / "c.db", _book(head="Secunda pars efcaet' de anno triesfime odfavo Edw.")))
    assert got["cells"] == []
    assert "names a part" in got["refused"][0][3]
    got = escheatyears.survey_between(_corpus(
        tmp_path / "d.db", _book(before="Prima pars efe' de anno tricefima feptimo Edw.")))
    assert got["cells"] == []
    assert "printed in parts" in got["refused"][0][3]


def test_a_row_that_prints_a_heading_of_its_own_refuses_the_run(tmp_path):
    got = escheatyears.survey_between(_corpus(
        tmp_path / "c.db",
        _book(middle="WILL'US C. Kent'. Efcaet' de anno tricefimo feptimo Edw. III.")))
    assert got["cells"] == []
    assert "prints a heading of its own" in got["refused"][0][3]


def test_an_obiit_recital_is_no_heading_of_the_run(tmp_path):
    middle = "WILL'US C. qui obiit Efcaet' de anno tricefimo Edw. III. Kent'."
    assert escheatyears.parse_escheat.HEAD_RE.search(middle)["esc"]
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db",
                                              _book(middle=middle)))
    assert got["rows"] == 2


def test_neighbours_under_two_kings_bracket_nothing(tmp_path):
    rows = _book()
    rows[-1] = (6, "ALICIA F. Norf'.", H39, 39, 5, 1415, "inferred",
                "testvol Esc. 39 Richard II")
    conn = _corpus(tmp_path / "c.db", rows)
    conn.execute("INSERT INTO monarchs VALUES (5, 'ric2')")
    got = escheatyears.survey_between(conn)
    assert got["cells"] == []
    assert "under one king" in got["refused"][0][3]


def test_a_row_wholly_on_a_headings_page_is_held(tmp_path):
    # rows 1.5 and 5.5 break no page: wholly on the run's own heading page
    # and on the next heading's page, so both are held
    rows = _book()
    rows[1:1] = [(7, "JOHANNA G. Kent'.", H38, *LEFT)]
    rows.insert(-1, (8, "MARGARETA H. Kent'.", H38, *LEFT))
    rows = [(i + 1, *r[1:]) for i, r in enumerate(rows)]
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", rows))
    written = {c["slug"] for c in got["cells"]}
    assert written == {"ipm-4", "ipm-5"}
    assert got["on_a_heading_page"] == 4


def test_a_heading_whose_ten_reads_lower_is_refused(tmp_path):
    # "quadra" reads 4 (quarto); between 46 and 48 it is no witness to 47
    rows = [(1, "A.", 46, 4, 1372, "inferred", "testvol Esc. 46 Edward III"),
            (2, "B.", 47, 4, 1373, "inferred", "testvol Esc. 47 Edward III")]
    book = _book(head="Efcaet' de anno quadra: eft Bretynghurft m ,",
                 before="Efcaet' de anno quadragefimo fexto Edw. Ul",
                 after=(48, "Efcae? de anno quadragefimo octave Ediw. Il."))
    book[0] = (1, "A.", "Efcaet' de anno quadragefimo fexto Edw. Ul", *rows[0][2:])
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", book))
    assert got["cells"] == []
    assert "does not read 47" in got["refused"][0][3]


def test_the_year_after_printed_in_parts_refuses_the_run(tmp_path):
    # a "Prima pars ... 39" the scan garbled may stand inside the run
    got = escheatyears.survey_between(_corpus(tmp_path / "c.db", _book(
        after=(39, "Secunda pars efe de anno tricefima nono Edw. III."))))
    assert got["cells"] == []
    assert "year after is printed in parts" in got["refused"][0][3]


R12 = "scaet? de. anno Düodecimo Ricardi Secungi."
R13 = "Escaef de anno Decimo Agriió Ricardi TER"
R14 = "Aiscaet! de anno decimo quarto Ricardi Secund"


def _ric(head_texts):
    """12 Richard II, a run headed by its ten alone, then 14; the run's
    middle rows carry the given texts."""
    dated = lambda n, h: (h, n, 5, 1376 + n, "inferred", f"testvol Esc. {n} Richard II")
    return [(1, "A. Kent'.", *dated(12, R12)),
            (2, "B. Essex'." + PAGE, R13, *LEFT),
            (3, head_texts[0], R13, *LEFT),
            (4, head_texts[1], R13, *LEFT),
            (5, "E. Suff'." + PAGE, R13, *LEFT),
            (6, "F. Norf'.", *dated(14, R14))]


def _ric_corpus(path, rows):
    conn = _corpus(path, rows)
    conn.execute("INSERT INTO monarchs VALUES (5, 'ric2')")
    return conn


def test_a_heading_that_reads_only_its_ten_needs_the_running_head(tmp_path):
    ok = escheatyears.survey_between(_ric_corpus(
        tmp_path / "a.db", _ric(["C. Kent'. 13 Ric. II. Calendarium Inquis'",
                                 "D. Ebor'."])))
    assert {c["new"] for c in ok["cells"] if c["column"] == "regnal_year"} == {"13"}
    none = escheatyears.survey_between(_ric_corpus(
        tmp_path / "b.db", _ric(["C. Kent'.", "D. Ebor'."])))
    assert none["cells"] == []
    assert "reads only its ten" in none["refused"][0][3]
    other = escheatyears.survey_between(_ric_corpus(
        tmp_path / "c.db", _ric(["C. Kent'. 13 Ric. II.", "D. Ebor'. 14 Ric. II."])))
    assert other["cells"] == []
    # a recital is no running head
    recital = escheatyears.survey_between(_ric_corpus(
        tmp_path / "d.db", _ric(["C. qui obiit a° 18 Ric. II. 13 Ric. II.",
                                 "D. Ebor'."])))
    assert {c["new"] for c in recital["cells"] if c["column"] == "regnal_year"} == {"13"}


def test_another_kings_running_head_is_no_witness(tmp_path):
    got = escheatyears.survey_between(_ric_corpus(
        tmp_path / "c.db", _ric(["C. Kent'. 13 Edw. III.", "D. Ebor'."])))
    assert got["cells"] == []
    assert "reads only its ten" in got["refused"][0][3]


# 47 Edward III in `74663`: "Eftaer! de anno quadragefimo fapiimo" reads its
# ten and no unit, and volume II's running heads print the king alone, so the
# bracket alone was refused. Page 327 of the scan prints "Escaet' de anno
# quadragesimo septimo Edw. III." over the run's first records.
H46 = "Efcaet? de anno quadragefimo fexto Edw. Wl. Stratton mener? -q :"
H47 = "Eftaer! de anno quadragefimo fapiimo Édio, WI:"
H48 = "Efcae? de anno quadragefimo octave Ediw. Il."
SEEN = ("slug,identifier,leaf,page,stored,printed,regnal_year,reign,status,"
        "decided_by,note,last_slug,pages_read\n")


def _forty_seven(head=H47):
    return _book(head=head, before=H46, after=(48, H48))


def _seen(tmp_path, *rows):
    path = tmp_path / "seen.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(SEEN)
        csv.writer(f).writerows(rows)
    return str(path)


def _forty_seven_corpus(path, head=H47):
    rows = _forty_seven(head)
    rows[0] = (1, "ROBERTUS DE A. Kent'.", H46, 46, 4, 1372, "inferred",
               "testvol Esc. 46 Edward III")
    return _corpus(path, rows)


def _seen_row(stored=H47, printed=47, reign="edw3", status="confirmed",
              slug="ipm-2", last="", pages=""):
    return (slug, "testvol", 334, 327, stored,
            "Escaet' de anno quadragesimo septimo Edw. III.", printed, reign,
            status, "a reader, crop read", "the head of the left column",
            last, pages)


def test_a_ten_alone_with_no_running_year_is_still_refused(tmp_path):
    conn = _forty_seven_corpus(tmp_path / "c.db")
    got = escheatyears.survey_between(conn, _seen(tmp_path))
    assert got["cells"] == []
    assert "reads only its ten" in got["refused"][0][3]


def test_a_heading_read_on_its_scan_witnesses_the_year_between(tmp_path):
    conn = _forty_seven_corpus(tmp_path / "c.db")
    got = escheatyears.survey_between(conn, _seen(tmp_path, _seen_row()))
    assert got["rows"] == 2 and got["on_a_heading_page"] == 2
    assert {c["slug"] for c in got["cells"]} == {"ipm-3", "ipm-4"}
    assert all("its scan prints 47" in c["why"] for c in got["cells"])
    ledger = tmp_path / "between.csv"
    assert escheatyears.apply(conn, got["cells"], str(ledger), between=True)
    r = _row(conn, 3)
    assert (r["regnal_year"], r["monarch_id"], r["year"],
            r["source_ref"]) == (47, 4, 1373, "testvol Esc. 47 Edward III, n. 5")
    assert _row(conn, 2)["regnal_year"] is None          # the heading's page
    assert escheatyears.survey_between(
        conn, _seen(tmp_path, _seen_row()))["cells"] == []


def test_a_first_word_misread_is_read_on_the_scan_too(tmp_path):
    # the other scan's "quadra: eft" reads 4; its scan prints 47 all the same
    head = "Efcaet’ de anno quadra: eft Bretynghurft m ,"
    conn = _forty_seven_corpus(tmp_path / "c.db", head)
    assert escheatyears.survey_between(conn, _seen(tmp_path))["cells"] == []
    got = escheatyears.survey_between(
        conn, _seen(tmp_path, _seen_row(stored=head)))
    assert {c["slug"] for c in got["cells"]} == {"ipm-3", "ipm-4"}


def test_a_scan_that_prints_another_year_refuses_the_run(tmp_path):
    conn = _forty_seven_corpus(tmp_path / "c.db")
    got = escheatyears.survey_between(
        conn, _seen(tmp_path, _seen_row(printed=46)))
    assert got["cells"] == []
    assert "its scan prints 46, not 47" in got["refused"][0][3]
    got = escheatyears.survey_between(
        conn, _seen(tmp_path, _seen_row(reign="ric2")))
    assert got["cells"] == []
    assert "its scan prints 47 ric2" in got["refused"][0][3]


def test_a_heading_refused_on_its_scan_refuses_the_run(tmp_path):
    # a reader who found the heading wrong refuses it, though its words read
    conn = _corpus(tmp_path / "c.db", _book())
    assert escheatyears.survey_between(conn, _seen(tmp_path))["rows"] == 2
    got = escheatyears.survey_between(
        conn, _seen(tmp_path, _seen_row(stored=H38, printed=38,
                                        status="rejected")))
    assert got["cells"] == []
    assert "refused on its scan" in got["refused"][0][3]


def test_a_reading_of_another_heading_witnesses_nothing(tmp_path):
    # keyed by the run's first row AND the words stored for its heading: a
    # re-parse that moves the heading leaves the reading unasked
    conn = _forty_seven_corpus(tmp_path / "c.db")
    for row in (_seen_row(stored=H46), _seen_row(slug="ipm-3")):
        got = escheatyears.survey_between(conn, _seen(tmp_path, row))
        assert got["cells"] == [], row
        assert "reads only its ten" in got["refused"][0][3]


def test_no_reading_file_reads_as_no_reading(tmp_path):
    assert escheatyears.read_headings_seen(str(tmp_path / "none.csv")) == {}
    conn = _forty_seven_corpus(tmp_path / "c.db")
    got = escheatyears.survey_between(conn, str(tmp_path / "none.csv"))
    assert got["cells"] == []


def test_the_tracked_readings_are_well_formed():
    seen = escheatyears.read_headings_seen()
    assert seen, "escheat_headings_seen.csv holds no reading"
    for slug, r in seen.items():
        assert r["status"] in ("confirmed", "rejected"), slug
        assert r["stored"] and r["printed"] and r["decided_by"], slug
        assert r["reign"] in escheatyears.reigns.KING_NAMES, slug


def test_both_heading_pages_read_whole_hold_no_row(tmp_path):
    conn = _forty_seven_corpus(tmp_path / "c.db")
    got = escheatyears.survey_between(conn, _seen(
        tmp_path, _seen_row(last="ipm-5", pages="327-332")))
    assert got["rows"] == 4 and got["on_a_heading_page"] == 0
    # a reading that ends at another row, or names no page, lifts nothing
    for row in (_seen_row(last="ipm-4", pages="327-332"),
                _seen_row(last="ipm-5", pages="")):
        got = escheatyears.survey_between(conn, _seen(tmp_path, row))
        assert got["rows"] == 2 and got["on_a_heading_page"] == 2, row


def test_a_refused_reading_need_name_no_year(tmp_path):
    # a reader who refuses a heading may leave its year blank: no crash
    conn = _corpus(tmp_path / "c.db", _book())
    got = escheatyears.survey_between(
        conn, _seen(tmp_path, _seen_row(stored=H38, printed="",
                                        status="rejected")))
    assert got["cells"] == []
    assert "refused on its scan" in got["refused"][0][3]
    got = escheatyears.survey_between(
        conn, _seen(tmp_path, _seen_row(stored=H38, printed="")))
    assert got["cells"] == []
    assert "names no year" in got["refused"][0][3]


def test_a_run_read_twice_is_refused_loudly(tmp_path):
    import pytest
    with pytest.raises(ValueError, match="twice"):
        escheatyears.read_headings_seen(
            _seen(tmp_path, _seen_row(), _seen_row(printed=46)))
