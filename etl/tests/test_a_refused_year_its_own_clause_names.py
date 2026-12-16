"""A refused regnal year whose row's own clause names the right one.

`etl.regnalrefused` (2026-12-14). 31 of Rotuli Litterarum Clausarum I's 366
refused rows state a number in their own clause that the reader took from the
next writ ("anno &c. viij°. Rex Vic." read 6, from the sheriff). Where two of
three readings of the clause name one year the row's own page heads allow for
its own day, that year is written and the row dated; else the refused number
is cleared as a carried one is.
"""
from __future__ import annotations

import csv
import hashlib
import sqlite3

import pytest

from etl import regnalrefused as rr

TEXT = "the volume's text, as measured"
CODE = "close/ia_test"
VOLS = {CODE: ("test", "sub", hashlib.sha256(TEXT.encode()).hexdigest())}

# `-01788` of RLC I, the king's name of its place kept short
CLAUSE = ("Mandatum est tibi. T. dño Wintoñ Epo ap Rading xij. die Jan"
          " anno r. n. viij. p eunde. Rex t. Vic")
RAW = "xij. die Jan"


@pytest.fixture(autouse=True)
def _no_real_ledgers(tmp_path, monkeypatch):
    d = tmp_path / "aalt"
    d.mkdir()
    monkeypatch.setattr(rr, "AALT", str(d))


def _corpus(tmp_path, rows, king="john", catmus=()):
    conn = sqlite3.connect(tmp_path / "c.db")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
      CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
      CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
      CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
      CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,
        volume_id INTEGER, entry_order INTEGER, entry_text TEXT,
        entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,
        regnal_year_from_date INTEGER, date_confidence TEXT,
        raw_date_text TEXT, roll_type_id INTEGER, monarch_id INTEGER);
      CREATE TABLE catmus_pages (volume_id INTEGER, leaf INTEGER, text TEXT);
      CREATE TABLE entry_catmus_pages (entry_id INTEGER, volume_id INTEGER,
        leaf INTEGER);
      INSERT INTO volumes VALUES (1, 'close/ia_test');
      INSERT INTO roll_types VALUES (1, 'close');
    """)
    conn.execute("INSERT INTO monarchs VALUES (1, ?)", (king,))
    for i, r in enumerate(rows, 1):
        date = r.get("date")
        conn.execute(
            "INSERT INTO entries VALUES (?,?,1,?,?,?,?,?,?,?,?,?,1,1)",
            (i, r["slug"], i, r.get("text", "writ %d" % i), date,
             int(date[:4]) if date else None, r.get("month"),
             r.get("regnal"), r.get("mark"),
             "inferred" if date else "uncertain", r.get("raw")))
    for slug, page in catmus:
        i = conn.execute("SELECT id FROM entries WHERE slug = ?",
                         (slug,)).fetchone()[0]
        conn.execute("INSERT INTO catmus_pages VALUES (1, ?, ?)", (i, page))
        conn.execute("INSERT INTO entry_catmus_pages VALUES (?, 1, ?)",
                     (i, i))
    conn.commit()
    return conn


def _rows(text=CLAUSE, raw=RAW, month=1, regnal=6, before="1207-01-10",
          after="1207-01-18"):
    return [dict(slug="before", date=before, regnal=8),
            dict(slug="it", text=text, raw=raw, month=month, regnal=regnal),
            dict(slug="after", date=after, regnal=8)]


def _survey(tmp_path, conn, window="1206-1207", stated=True):
    d = tmp_path / "texts"
    d.mkdir(exist_ok=True)
    (d / "test_djvu.txt").write_text(TEXT, encoding="utf-8")
    rows = conn.execute("SELECT * FROM entries ORDER BY entry_order"
                        ).fetchall()

    def parse(text, identifier=None):
        out = []
        for r in rows:
            it = r["slug"] == "it"
            out.append({"entry_text": r["entry_text"], "month": r["month"],
                        "regnal_year": refused if it else None,
                        "date_source": rr.REFUSED if it else "page heads",
                        "head_window": window if it else None,
                        "entry_date": None,
                        "regnal_stated": it and stated})
        return out
    refused = 6
    return rr.survey(conn, str(d), VOLS, parse=parse)


def _cells(got):
    return {c["column"]: c["new"] for c in got["cells"]}


def _it(conn):
    return tuple(conn.execute(
        "SELECT regnal_year, entry_date, year, month, date_confidence,"
        " regnal_year_from_date FROM entries WHERE slug = 'it'").fetchone())


def test_two_readings_give_the_year_and_the_day_its_date(tmp_path):
    conn = _corpus(tmp_path, _rows())
    got = _survey(tmp_path, conn)
    assert _cells(got) == {"regnal_year": "8", "entry_date": "1207-01-12",
                           "year": "1207", "date_confidence": "inferred"}
    assert got["classes"] == {rr.CLAUSE_DATED: 1} and got["slugs"] == ["it"]
    ledger = str(tmp_path / "l.csv")
    assert rr.apply(conn, got, ledger) == 4
    assert _it(conn) == (8, "1207-01-12", 1207, 1, "inferred", None)
    # asked again it writes nothing, withdraws nothing, and says it is done
    again = _survey(tmp_path, conn)
    assert again["cells"] == [] and again["slugs"] == ["it"]
    assert again["classes"] == {rr.CLAUSE_DATED: 1}
    assert rr.apply(conn, again, ledger) == 0
    with open(ledger, newline="", encoding="utf-8") as f:
        assert {r["status"] for r in csv.DictReader(f)} == {"acted"}
    n, left = rr.revert(conn, ledger)
    assert n == 4 and left == []
    assert _it(conn) == (6, None, None, 1, "uncertain", None)


def test_one_reading_alone_is_cleared(tmp_path):
    """`-07983`'s "anno &c. v.": the lenient reader takes no lone letter, and
    with no CATMuS page the strict reader's 5 stands alone."""
    text = CLAUSE.replace("viij.", "v.")
    conn = _corpus(tmp_path, _rows(text=text, before="1220-11-09",
                                   after="1220-11-21", month=11,
                                   raw=RAW), king="hen3")
    conn.execute("UPDATE entries SET entry_text = replace(entry_text, 'Jan',"
                 " 'Nov'), raw_date_text = 'xij. die Nov' WHERE slug = 'it'")
    got = _survey(tmp_path, conn, window="1219-1220")
    assert _cells(got) == {"regnal_year": ""}
    assert got["classes"] == {rr.CLEARED: 1}


def test_catmus_is_a_reading_of_its_own(tmp_path):
    """The same clause with CATMuS's page beside it ("v°."): two readings."""
    text = ("Scias. T. H. tc. ap Westm, xiij. die Nov anno tc. v. p eunde."
            " Rex Vic")
    page = "Scias. T. H. tc. ap Westm, xiij. die Nov anno tc. v°. p eunde."
    conn = _corpus(tmp_path,
                   _rows(text=text, raw="xiij. die Nov", month=11,
                         before="1220-11-09", after="1220-11-21"),
                   king="hen3", catmus=[("it", page)])
    got = _survey(tmp_path, conn, window="1219-1220")
    assert _cells(got)["regnal_year"] == "5"
    assert _cells(got)["entry_date"] == "1220-11-13"


def test_a_year_its_own_heads_refuse_is_never_written(tmp_path):
    """`-07921`: "iiij" read "iiijj" by two readers, 5 under heads that allow
    3 or 4. Agreement is no witness against the page."""
    conn = _corpus(tmp_path, _rows())
    got = _survey(tmp_path, conn, window="1208-1209")
    assert _cells(got) == {"regnal_year": ""}


def test_readings_that_name_two_allowed_years_give_none(tmp_path):
    page = CLAUSE.replace("viij.", "vij.")          # CATMuS: 7, 1206
    conn = _corpus(tmp_path, _rows(), catmus=[("it", page)])
    got = _survey(tmp_path, conn)
    assert _cells(got) == {"regnal_year": ""}


def test_a_day_the_rows_either_side_do_not_frame_takes_the_year_alone(
        tmp_path):
    """`-02356`: "vj. die Aug. anno &c. ix" between writs of January 1208.
    CATMuS's page names the year too, so it stands without the frame."""
    conn = _corpus(tmp_path, _rows(before="1207-08-10", after="1207-08-20"),
                   catmus=[("it", CLAUSE)])
    got = _survey(tmp_path, conn)
    assert _cells(got) == {"regnal_year": "8"}
    assert got["classes"] == {rr.CLAUSE: 1}
    rr.apply(conn, got, str(tmp_path / "l.csv"))
    again = _survey(tmp_path, conn)
    assert again["cells"] == [] and again["classes"] == {rr.CLAUSE: 1}


def test_a_day_that_falls_twice_in_its_year_takes_the_year_alone(tmp_path):
    """John's 14th year ran 3 May 1212 to 22 May 1213: 11 May twice."""
    text = CLAUSE.replace("xij. die Jan", "xj. die Maii").replace(
        "viij.", "xiiij.")
    rows = _rows(text=text, raw="xj. die Maii", month=5, before="1212-05-10",
                 after="1212-05-20")
    conn = _corpus(tmp_path, rows, catmus=[("it", text)])
    got = _survey(tmp_path, conn, window="1212-1213")
    assert _cells(got) == {"regnal_year": "14"}
    # and once where the heads allow one of the two
    got = _survey(tmp_path, conn, window="1211-1212")
    assert _cells(got)["entry_date"] == "1212-05-11"


def test_a_row_with_no_window_or_no_day_is_cleared(tmp_path):
    conn = _corpus(tmp_path, _rows())
    assert _cells(_survey(tmp_path, conn, window=None)) == {"regnal_year": ""}
    conn.execute("UPDATE entries SET month = NULL WHERE slug = 'it'")
    assert _cells(_survey(tmp_path, conn)) == {"regnal_year": ""}


def test_a_carried_number_is_never_read_for_its_clause(tmp_path):
    """A number carried from an earlier clause is cleared as before: the mode
    is for a row whose own clause states one."""
    conn = _corpus(tmp_path, _rows())
    assert _cells(_survey(tmp_path, conn, stated=False)) == {"regnal_year": ""}


def test_a_row_another_pass_dated_is_left(tmp_path):
    rows = _rows()
    rows[1]["date"] = "1207-02-12"
    conn = _corpus(tmp_path, rows)
    got = _survey(tmp_path, conn)
    assert got["cells"] == [] and got["left"] == [(rr.DATED, "it")]


def test_two_readings_of_one_text_need_the_frame(tmp_path):
    """The lenient and strict readers read the same djvu text, so where
    CATMuS names nothing their agreement is one witness: the year is written
    only where the dated rows either side also frame its day (the review of
    2026-12-15). Unframed, the refused number is cleared."""
    conn = _corpus(tmp_path, _rows(before="1207-08-10", after="1207-08-20"))
    got = _survey(tmp_path, conn)
    assert _cells(got) == {"regnal_year": ""}
    assert got["classes"] == {rr.CLEARED: 1}


def test_a_cleared_stated_number_says_the_parser_read_it(tmp_path):
    """A stated refusal cleared: the parser read the number in the row's own
    clause, which need not print it (`-08082`'s 10 is the printer's signature
    "5 X" at the foot of its page)."""
    text = CLAUSE.replace("viij.", "v.")
    conn = _corpus(tmp_path, _rows(text=text))
    got = _survey(tmp_path, conn)
    why = got["cells"][0]["why"]
    assert "the parser read it in its own clause" in why
    assert "its own clause states it" not in why


def test_a_lenient_reading_of_two_years_is_no_reading(tmp_path, monkeypatch):
    """The lenient reader names its numbers as a set; two of them name no one
    year, so it counts for neither (`min` of them would make one)."""
    real = rr.rhy.clause_numbers

    def two(text, following, raw=None):
        out = real(text, following, raw)
        out["numbers"] = {8, 30}
        return out
    monkeypatch.setattr(rr.rhy, "clause_numbers", two)
    conn = _corpus(tmp_path, _rows())
    got = _survey(tmp_path, conn)
    assert _cells(got) == {"regnal_year": ""}


def test_the_clause_cut_into_the_next_row_is_read_with_it(tmp_path):
    """The row ends at its "anno r. n." and the next row opens with the
    number: the lenient reader reads the two as one clause, the strict reader
    (the row's own text) reads none, and CATMuS's page holds it whole."""
    own = CLAUSE.split(" viij.")[0]
    rows = _rows(text=own)
    rows[2]["text"] = "viij. p eunde. Rex t. Vic. Nott salutem"
    conn = _corpus(tmp_path, rows, catmus=[("it", CLAUSE)])
    got = _survey(tmp_path, conn)
    assert _cells(got)["regnal_year"] == "8"
    assert _cells(got)["entry_date"] == "1207-01-12"
