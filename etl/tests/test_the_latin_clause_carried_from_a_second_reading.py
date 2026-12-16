"""`etl.twindate`, slice 2: a Latin writ dated from its second reading.

A Latin writ prints its date in its own witness clause, not in the margin,
so slice 1's guard 4 refuses it. Run 45 measured 51 such pairs, 22 of them
framed by their neighbours and vouched for by the running heads, 11 of those
holding a clause one glyph from the twin's, all 11 twins printing on their
scans the date they hold. The canonical's own clause must be the twin's
within ONE glyph, and that glyph a misreading; the year's witnesses are
`etl.latinday`'s: the writs either side dated by their own clauses, and the
running heads. Each guard is pinned by a corpus that passes every other.
"""
from __future__ import annotations

import sqlite3

from etl import refile, twindate

CANON = "close-ia_closerollsreign00britgoog-00175"
TWIN = "close-ia_closerollsofreig03grea-00156"
BODY = ("Pro quadam conversa.-Rex dilectis et fidelibus suis Josceo filio"
        " Petri et Stephano de la Strand' salutem. Mittimus ad vos Matildem"
        " presentium latricem, conversam ad fidem Christianam. Vobis mandamus"
        " quod ipsam inter alios conversos domus nostre Lond' admittatis.")


def _corpus(path, clause="Teste rege apud Clarend', xy. die Decembris.",
            near=("1234-12-10", "1234-12-20"), head="19 HENRY III. 29 1234.",
            twin_clause="Teste rege apud Clarend', xv. die Decembris."):
    """The canonical undated Latin writ (order 100), its dated twin, a head
    at order 50 and two writs dated by their own clauses at 90 and 110."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER, language TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, volume_id INTEGER,
          monarch_id INTEGER, entry_text TEXT, entry_date TEXT, year INTEGER,
          month INTEGER, regnal_year INTEGER, raw_date_text TEXT,
          date_confidence TEXT, source_url TEXT, leaf INTEGER,
          is_canonical INTEGER, regnal_year_from_date INTEGER,
          entry_order INTEGER);
        CREATE TABLE entry_identity (entry_id INTEGER, stable_id TEXT,
                                     is_primary INTEGER);
        CREATE TABLE entry_rereadings (entry_id INTEGER, other_id INTEGER);
        INSERT INTO monarchs VALUES (2, 'hen3');
        INSERT INTO volumes VALUES
          (1, 'close/ia_closerollsreign00britgoog', 2, 'latin'),
          (2, 'close/ia_closerollsofreig03grea', 2, 'latin');
    """)
    rows = [
        (1, CANON, 1, BODY + " " + clause, None, None, None, 19, None,
         "uncertain", 1, 100),
        (2, TWIN, 2, BODY + " " + twin_clause, "1234-12-15", 1234, 12, 19,
         "xv. die Decembris", "inferred", 0, 100),
        (3, "close-ia_closerollsreign00britgoog-00170", 1, head, None, None,
         None, 19, "", "uncertain", 1, 50)]
    for i, (iso, order) in enumerate(zip(near, (90, 110)), start=4):
        if iso:
            rows.append((i, f"close-ia_closerollsreign00britgoog-0{i}", 1,
                         "Teste rege apud Clarend'.", iso, int(iso[:4]),
                         int(iso[5:7]), 19, "x. die Decembris", "inferred", 1,
                         order))
    for r in rows:
        conn.execute("INSERT INTO entries (id, slug, volume_id, entry_text,"
                     " entry_date, year, month, regnal_year, raw_date_text,"
                     " date_confidence, is_canonical, entry_order,"
                     " monarch_id, source_url) VALUES"
                     " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 2,"
                     " 'https://archive.org/details/x')", r)
    conn.executemany("INSERT INTO entry_identity VALUES (?, 'ccr3.1.1', ?)",
                     [(1, 1), (2, 0)])
    conn.execute("INSERT INTO entry_rereadings VALUES (1, 2)")
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


READ = {CANON: 15}      # `xv. die Decembris`, read on the twin's scan


def _survey(conn, tmp_path, seen_days=READ):
    aalt = tmp_path / "aalt"
    aalt.mkdir(exist_ok=True)

    def no_page(*a, **k):
        raise AssertionError("a Latin writ asks no page or day reader")
    return twindate.survey(conn, cache=str(tmp_path), aalt=str(aalt),
                           pages_for=no_page, days_for=no_page,
                           seen_days=seen_days, seen_pages={})


def _cells(got):
    return {(c["column"], c["old"], c["new"]) for c in got["cells"]}


def test_a_clause_one_misread_glyph_from_the_twins_is_dated(tmp_path):
    got = _survey(_corpus(tmp_path / "r.db"), tmp_path)
    assert got["slugs"] == [CANON] and got["carried"] == {CANON: TWIN}
    assert got["classes"] == {twindate.LATIN_CARRIED: 1}
    assert _cells(got) == {("entry_date", "", "1234-12-15"),
                           ("year", "", "1234"), ("month", "", "12"),
                           ("date_confidence", "uncertain", "inferred"),
                           ("raw_date_text", "", "xy. die Decembris")}


def test_apply_and_revert_through_the_ledger(tmp_path):
    conn = _corpus(tmp_path / "r.db")
    ledger = str(tmp_path / "twin_dates.csv")
    assert twindate.apply(conn, _survey(conn, tmp_path), ledger) == 5
    row = conn.execute("SELECT entry_date, raw_date_text, date_confidence"
                       " FROM entries WHERE slug = ?", (CANON,)).fetchone()
    assert tuple(row) == ("1234-12-15", "xy. die Decembris", "inferred")
    assert _survey(conn, tmp_path)["cells"] == []
    assert refile.entries_held(conn, ledger, later=())["written"] == [CANON]
    n, left = twindate.revert(conn, ledger)
    assert n == 5 and not left
    row = conn.execute("SELECT entry_date, raw_date_text, date_confidence"
                       " FROM entries WHERE slug = ?", (CANON,)).fetchone()
    assert tuple(row) == (None, None, "uncertain")


def _refused(tmp_path, **kw):
    got = _survey(_corpus(tmp_path / "r.db", **kw), tmp_path)
    assert got["slugs"] == [] and got["cells"] == []
    (why, n), = got["classes"].items()
    assert n == 1
    return why


def test_three_glyphs_from_the_twins_clause_are_refused(tmp_path):
    """Two are read only with the print read on a scan (run 47,
    `test_the_latin_clause_two_glyphs_from_its_second_reading.py`)."""
    assert _refused(tmp_path, clause="Teste rege apud Clarend', xyyy. die"
                    " Decembris.") == twindate.L_GLYPHS


def test_the_twins_very_words_left_undated_are_refused(tmp_path):
    assert _refused(tmp_path, clause="Teste rege apud Clarend', xv. die"
                    " Decembris.") == twindate.L_SAME


def test_a_glyph_that_reads_as_another_day_is_refused(tmp_path):
    """`xvj` is one glyph from `xv`, and a day of its own: two readings."""
    assert _refused(tmp_path, clause="Teste rege apud Clarend', xvj. die"
                    " Decembris.") == twindate.L_OWN_READING


def test_a_month_misread_as_another_month_is_refused_and_as_its_own_is_not(
        tmp_path):
    """`Mail` is `MONTHS`' own reading of Maii: one glyph, the same month."""
    twin = "Teste rege apud Clarend', xv. die Maii."
    assert twindate.latin_judge  # the path is the module's
    conn = _corpus(tmp_path / "a.db", clause="Teste rege apud Clarend', xv."
                   " die Mail.", twin_clause=twin)
    conn.execute("UPDATE entries SET entry_date = '1235-05-15', year = 1235,"
                 " month = 5, raw_date_text = 'xv. die Maii' WHERE id = 2")
    conn.execute("UPDATE entries SET entry_date = '1235-05-10' WHERE id = 4")
    conn.execute("UPDATE entries SET entry_date = '1235-05-20' WHERE id = 5")
    conn.execute("UPDATE entries SET entry_text = '19 HENRY III. 1235.'"
                 " WHERE id = 3")
    assert _survey(conn, tmp_path)["slugs"] == [CANON]
    conn2 = _corpus(tmp_path / "b.db", clause="Teste rege apud Clarend', xv."
                    " die Junii.", twin_clause=twin)
    conn2.execute("UPDATE entries SET entry_date = '1235-05-15', year = 1235,"
                  " month = 5, raw_date_text = 'xv. die Julii' WHERE id = 2")
    got = _survey(conn2, tmp_path)
    assert got["classes"] == {twindate.L_OWN_READING: 1}


def test_a_row_with_no_witness_clause_is_refused(tmp_path):
    assert _refused(tmp_path, clause="Et mandatum est vicecomiti.") \
        == twindate.L_NO_CLAUSE


def test_an_editors_sic_in_the_clause_is_refused(tmp_path):
    assert _refused(tmp_path, clause="Teste rege apud Clarend', xy. die"
                    " Decembris (sic).") == twindate.L_SIC


def test_a_clause_stating_another_regnal_year_is_refused(tmp_path):
    assert _refused(tmp_path, clause="Teste rege apud Clarend', xy. die"
                    " Decembris, anno regni nostri xx.") == twindate.L_REGNAL


def test_no_writ_dated_by_its_clause_on_one_side_is_refused(tmp_path):
    assert _refused(tmp_path, near=("1234-12-10", None)) == twindate.L_ALONE


def test_neighbours_that_do_not_frame_the_day_are_refused(tmp_path):
    assert _refused(tmp_path, near=("1234-08-01", "1234-08-20")) \
        == twindate.L_FAR


def test_heads_naming_another_year_are_refused(tmp_path):
    assert _refused(tmp_path, head="20 HENRY III. 1235.") == twindate.L_HEADS


def test_the_clause_read_is_the_last_one_in_the_row(tmp_path):
    """A clause inside the row is another writ's (run 42's 19): the row's
    own, after its last opener, decides."""
    clause = ("Teste rege apud Clarend', xy. die Decembris. Mandatum est"
              " eidem. Teste rege apud Clarend', xxyy. die Decembris.")
    twin = clause.replace("xy.", "xv.").replace("xxyy.", "xxvv.")
    assert _refused(tmp_path, clause=clause, twin_clause=twin) \
        == twindate.L_GLYPHS


def test_a_regnal_year_not_the_twins_is_refused(tmp_path):
    conn = _corpus(tmp_path / "r.db")
    conn.execute("UPDATE entries SET regnal_year = 20 WHERE id = 1")
    got = _survey(conn, tmp_path)
    assert got["classes"] == {twindate.REGNAL_OTHER: 1}


def test_a_row_whose_own_clause_is_ut_supra_takes_no_earlier_clause(tmp_path):
    """Its own clause names no day: the day in the clause before it is the
    writ above's, carried by `ut supra`, which is slice 3's to judge."""
    clause = ("Teste rege apud Clarend', xy. die Decembris. Mandatum est"
              " eidem. Teste ut supra.")
    assert _refused(tmp_path, clause=clause,
                    twin_clause=clause.replace("xy.", "xv.")) \
        == twindate.L_NO_CLAUSE


# The review of slice 2 (2026-12-06): `xy.` is one glyph from 10, 11, 15 and
# 20, and the neighbours admit any day within a week, so the twin's OCR was
# the day's only witness until the print was read and recorded.

def test_a_misread_day_one_glyph_from_several_waits_for_its_reading(tmp_path):
    assert twindate.days_one_glyph_from("xy.") == {10, 11, 15, 20}
    for seen in ({}, {CANON: 20}):
        got = _survey(_corpus(tmp_path / f"r{len(seen)}.db"), tmp_path,
                      seen_days=seen)
        assert got["classes"] == {twindate.L_UNREAD: 1}, seen


def test_a_misread_day_one_glyph_from_one_day_needs_no_reading(tmp_path):
    """`prime` is one glyph from `primo` alone."""
    assert twindate.days_one_glyph_from("prime") == {1}
    conn = _corpus(tmp_path / "r.db", clause="Teste rege apud Clarend',"
                   " prime die Decembris.", twin_clause="Teste rege apud"
                   " Clarend', primo die Decembris.",
                   near=("1234-11-28", "1234-12-06"))
    conn.execute("UPDATE entries SET entry_date = '1234-12-01',"
                 " raw_date_text = 'primo die Decembris' WHERE id = 2")
    got = _survey(conn, tmp_path, seen_days={})
    assert got["slugs"] == [CANON], got["classes"]


def test_the_same_day_spelled_otherwise_is_no_reading_of_its_own(tmp_path):
    """`xviii` is the twin's `xviij`, 18 both: no other day, so only the
    reading of the print is asked."""
    conn = _corpus(tmp_path / "r.db", clause="Teste rege apud Clarend',"
                   " xviii. die Decembris.", twin_clause="Teste rege apud"
                   " Clarend', xviij. die Decembris.")
    conn.execute("UPDATE entries SET entry_date = '1234-12-18',"
                 " raw_date_text = 'xviij. die Decembris' WHERE id = 2")
    assert _survey(conn, tmp_path, seen_days={})["classes"] \
        == {twindate.L_UNREAD: 1}
    assert _survey(conn, tmp_path, seen_days={CANON: 18})["slugs"] == [CANON]
