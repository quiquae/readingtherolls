"""`etl.twindate`, slice 3: a writ dated `ut supra`, carried down its chain.

A Latin writ whose own clause reads "Teste ut supra" takes the date of the
writ above it, and the parser carries that date at ingest only where the
writ above is dated. On 2026-12-06 (run 46), 90 canonical rows took this
path; in 23 every link of the canonical chain, up to the first dated writ,
is one writ read twice (its twin sharing 0.8 of the longer text), the second
reading holds the same writs in the same order with nothing printed between
them on its own cached scan, and the first dated writ, printing a clause of
its own, holds the twin's date, as its second reading does by a clause of
its own. Each guard is pinned by a corpus that passes every other; the
guards an independent review's mutations found unpinned (18 of 35) have a
test each below the first.
"""
from __future__ import annotations

import sqlite3

from etl import latinday, refile, twindate
from etl.aalt import parse_latin

ROOT = "close-ia_closerollsreign00britgoog-00175"
C1 = "close-ia_closerollsreign00britgoog-00176"
C2 = "close-ia_closerollsreign00britgoog-00177"
T_ROOT = "close-ia_closerollsofreig03grea-00156"
T1 = "close-ia_closerollsofreig03grea-00157"
T2 = "close-ia_closerollsofreig03grea-00158"

ROOT_BODY = ("Pro quadam conversa. Rex dilectis et fidelibus suis Josceo"
             " filio Petri et Stephano de la Strand salutem. Mittimus ad vos"
             " Matildem presentium latricem conversam ad fidem Christianam."
             " Vobis mandamus quod ipsam inter alios conversos domus nostre"
             " Londonie admittatis.")
BODY1 = ("Mandatum est vicecomiti Wiltesire quod habere faciat Willelmo"
         " de Cantilupo sex damas in foresta de Chipeham de dono regis ad"
         " parcum suum de Eston instaurandum sicut rex ei concessit.")
BODY2 = ("Rex constabulario castri Wintonie salutem. Precipimus tibi quod"
         " liberes Johanni le Fleming duo dolia vini de vinis nostris que"
         " sunt in custodia tua in castro predicto ad opus regine.")
ROOT_CLAUSE = "Teste rege apud Clarendonam, xy. die Decembris."
T_ROOT_CLAUSE = "Teste rege apud Clarendonam, xv. die Decembris."
UT = "Teste ut supra."


def _corpus(path, root_date="1234-12-15", root_raw="xy. die Decembris",
            t_root_raw="xv. die Decembris", t_root_date="1234-12-15",
            body1_twin=BODY1, between_twin=None, extra_link=False,
            near_below="1234-12-20", head="19 HENRY III. 29 1234."):
    """The canonical chain ROOT (99), C1 (100), C2 (101) in volume 1, its
    twin chain in volume 2, a head at 50 and writs dated by their own
    clauses at 90 and 110 in volume 1. `between_twin` puts another row
    between T_ROOT and T1 in the twin's volume."""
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
    rd = root_date
    td = t_root_date
    rows = [
        # id, slug, vol, text, date, year, month, raw, conf, canonical, order
        (1, ROOT, 1, ROOT_BODY + " " + ROOT_CLAUSE, rd,
         int(rd[:4]) if rd else None, int(rd[5:7]) if rd else None,
         root_raw, "inferred" if rd else "uncertain", 1, 99),
        (2, C1, 1, BODY1 + " " + UT, None, None, None, None, "uncertain", 1,
         100),
        (3, C2, 1, BODY2 + " " + UT, None, None, None, None, "uncertain", 1,
         101),
        (4, T_ROOT, 2, ROOT_BODY + " " + T_ROOT_CLAUSE, td, int(td[:4]),
         int(td[5:7]), t_root_raw, "inferred", 0, 99),
        (5, T1, 2, body1_twin + " " + UT, "1234-12-15", 1234, 12, None,
         "inferred", 0, 100),
        (6, T2, 2, BODY2 + " " + UT, "1234-12-15", 1234, 12, None,
         "inferred", 0, 101),
        (7, "close-ia_closerollsreign00britgoog-00170", 1, head, None, None,
         None, "", "uncertain", 1, 50),
        (8, "close-ia_closerollsreign00britgoog-00160", 1,
         "Teste rege apud Clarendonam.", "1234-12-10", 1234, 12,
         "x. die Decembris", "inferred", 1, 90)]
    if near_below:
        rows.append((9, "close-ia_closerollsreign00britgoog-00190", 1,
                     "Teste rege apud Clarendonam.", near_below,
                     int(near_below[:4]), int(near_below[5:7]),
                     "xx. die Decembris", "inferred", 1, 110))
    if between_twin:
        rows.append((10, "close-ia_closerollsofreig03grea-001565", 2,
                     between_twin, "1234-12-15", 1234, 12, None, "inferred",
                     0, 99.5))
    for r in rows:
        conn.execute("INSERT INTO entries (id, slug, volume_id, entry_text,"
                     " entry_date, year, month, raw_date_text,"
                     " date_confidence, is_canonical, entry_order,"
                     " monarch_id, regnal_year, source_url) VALUES"
                     " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 2, 19,"
                     " 'https://archive.org/details/x')", r)
    conn.executemany("INSERT INTO entry_identity VALUES (?, ?, ?)",
                     [(1, "a", 1), (4, "a", 0), (2, "b", 1), (5, "b", 0),
                      (3, "c", 1), (6, "c", 0)])
    conn.executemany("INSERT INTO entry_rereadings VALUES (?, ?)",
                     [(1, 4), (2, 5), (3, 6)])
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _stream(between=None, extra=None):
    """The twin's scan read again: its three writs in order."""
    texts = [ROOT_BODY + " " + T_ROOT_CLAUSE]
    if between:
        texts.append(between)
    texts += [BODY1 + " " + UT, BODY2 + " " + UT]
    return latinday.stream_of([(1, " ".join(texts).split())])


def _survey(conn, tmp_path, stream=None, no_stream=False):
    aalt = tmp_path / "aalt"
    aalt.mkdir(exist_ok=True)
    got_stream = None if no_stream else (stream or _stream())

    def no_page(*a, **k):
        raise AssertionError("a Latin writ asks no page or day reader")
    return twindate.survey(conn, cache=str(tmp_path), aalt=str(aalt),
                           pages_for=no_page, days_for=no_page,
                           seen_days={}, seen_pages={},
                           stream_for=lambda ident: got_stream)


def _cells(got, slug):
    return {(c["column"], c["old"], c["new"]) for c in got["cells"]
            if c["slug"] == slug}


def test_a_chain_of_carries_is_dated_from_its_root(tmp_path):
    got = _survey(_corpus(tmp_path / "r.db"), tmp_path)
    assert sorted(got["slugs"]) == [C1, C2], got["classes"]
    assert got["carried"] == {C1: T1, C2: T2}
    assert got["classes"] == {twindate.CHAIN_CARRIED: 2}
    for slug in (C1, C2):
        assert _cells(got, slug) == {
            ("entry_date", "", "1234-12-15"), ("year", "", "1234"),
            ("month", "", "12"), ("date_confidence", "uncertain",
                                  "inferred")}


def test_apply_and_revert_through_the_ledger(tmp_path):
    conn = _corpus(tmp_path / "r.db")
    ledger = str(tmp_path / "twin_dates.csv")
    assert twindate.apply(conn, _survey(conn, tmp_path), ledger) == 8
    for slug in (C1, C2):
        row = conn.execute("SELECT entry_date, raw_date_text,"
                           " date_confidence FROM entries WHERE slug = ?",
                           (slug,)).fetchone()
        assert tuple(row) == ("1234-12-15", None, "inferred")
    assert _survey(conn, tmp_path)["cells"] == []
    n, left = twindate.revert(conn, ledger)
    assert n == 8 and not left
    assert conn.execute("SELECT count(*) FROM entries WHERE entry_date IS"
                        " NULL AND id IN (2, 3)").fetchone()[0] == 2


def _classes(tmp_path, stream=None, no_stream=False, **kw):
    got = _survey(_corpus(tmp_path / "r.db", **kw), tmp_path, stream=stream,
                  no_stream=no_stream)
    assert got["slugs"] == [] and got["cells"] == [], got["classes"]
    return got


def test_a_root_holding_another_date_is_refused(tmp_path):
    got = _classes(tmp_path, root_date="1234-12-11")
    assert got["classes"] == {twindate.C_ROOT_OTHER: 2}


def test_a_root_that_is_itself_a_carry_is_refused(tmp_path):
    got = _classes(tmp_path, root_raw=None)
    assert got["classes"] == {twindate.C_ROOT_CARRY: 2}


def test_an_undated_writ_saying_no_ut_supra_above_is_refused(tmp_path):
    """The writ above is undated and says no 'ut supra': the chain has no
    dated root to carry from (the writ itself is slice 2's to judge)."""
    got = _survey(_corpus(tmp_path / "r.db", root_date=None), tmp_path)
    assert C1 not in got["slugs"] and C2 not in got["slugs"]
    assert got["classes"][twindate.C_NO_ROOT] == 2


def test_a_link_its_twin_shares_little_with_is_refused(tmp_path):
    """C1's twin holds a second writ beside it: not one writ read twice.
    C1 is refused by guard 1 on its own pair, C2 as a link of its chain."""
    got = _classes(tmp_path, body1_twin=BODY1 + " " + BODY2 + " " + ROOT_BODY)
    assert got["classes"] == {twindate.ONE_WRIT: 1, twindate.C_LINK: 1}


def test_the_twin_reading_holding_another_writ_between_is_refused(tmp_path):
    """The second reading holds a writ between the root's twin and C1's:
    the two readings do not hold the chain's writs in one order."""
    other = ("Rex vicecomiti Sumersete salutem. Precipimus tibi quod facias"
             " habere Ricardo de Wrotham decem quercus. Teste ut supra.")
    got = _classes(tmp_path, between_twin=other,
                   stream=_stream(between=other))
    assert got["classes"] == {twindate.C_ORDER: 2}


def test_a_root_whose_twin_is_dated_otherwise_is_refused(tmp_path):
    got = _classes(tmp_path, t_root_date="1234-12-16")
    assert got["classes"] == {twindate.C_ROOT_TWIN: 2}


def test_a_root_whose_twin_prints_no_clause_is_refused(tmp_path):
    got = _classes(tmp_path, t_root_raw=None)
    assert got["classes"] == {twindate.C_ROOT_TWIN: 2}


def test_a_clause_printed_between_on_the_twins_scan_is_refused(tmp_path):
    """The stored rows mirror, but the twin's scan read again prints a
    dated writ between the root's twin and C1's: the date is that writ's."""
    lost = ("Rex vicecomiti Sumersete salutem. Precipimus tibi quod facias"
            " habere Ricardo de Wrotham decem quercus. Teste rege apud"
            " Wintoniam, xx. die Decembris.")
    got = _classes(tmp_path, stream=_stream(between=lost))
    (why, n), = got["classes"].items()
    assert why.startswith(twindate.C_BETWEEN) and n == 2


def test_no_cached_scan_of_the_twin_keeps_the_rows_unread(tmp_path):
    got = _classes(tmp_path, no_stream=True)
    assert got["classes"] == {twindate.C_UNSEEN: 2}
    assert sorted(got["unread"]) == [C1, C2]


def test_neighbours_that_do_not_frame_the_day_are_refused(tmp_path):
    got = _classes(tmp_path, near_below="1235-03-01")
    assert got["classes"] == {twindate.C_FAR: 2}


def test_heads_naming_another_year_are_refused(tmp_path):
    got = _classes(tmp_path, head="20 HENRY III. 1235.")
    assert got["classes"] == {twindate.C_HEADS: 2}


def test_a_chain_deeper_than_the_parsers_own_carry_is_refused(tmp_path):
    """The parser carries `inferred` to MAX_INHERIT_DEPTH writs below a
    writ dated by its own clause, and `uncertain` beyond: so does this."""
    conn = _corpus(tmp_path / "r.db")
    deep = parse_latin.MAX_INHERIT_DEPTH
    # deep undated ut supra writs between the root (99) and C1 (100), each
    # with no second reading, so the depth refuses before any twin is asked
    for i in range(deep):
        conn.execute("INSERT INTO entries (slug, volume_id, entry_text,"
                     " date_confidence, is_canonical, entry_order,"
                     " monarch_id, regnal_year) VALUES (?, 1, ?, 'uncertain',"
                     " 1, ?, 2, 19)", (f"close-ia_x-{i}", f"Rex {i} habere"
                                       " faciat. " + UT, 99.1 + i / 10))
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [] and got["classes"] == {twindate.C_DEEP: 2}


def test_a_row_whose_twin_prints_a_clause_takes_the_latin_path(tmp_path):
    """A `ut supra` row whose twin's date text is a clause is slice 2's to
    judge, not this path's."""
    conn = _corpus(tmp_path / "r.db")
    conn.execute("UPDATE entries SET raw_date_text = 'xv. die Decembris'"
                 " WHERE id = 5")
    got = _survey(conn, tmp_path)
    assert C1 not in got["slugs"]
    assert twindate.L_NO_CLAUSE in got["classes"]


# The review of slice 3 (2026-12-06): each guard below lived under a mutation
# until a corpus passing every other guard asked it alone.

def _conn(tmp_path, **kw):
    return _corpus(tmp_path / "r.db", **kw)


def _got(conn, tmp_path, **kw):
    return _survey(conn, tmp_path, **kw)


def test_a_chain_exactly_as_deep_as_the_parsers_carry_is_judged(tmp_path):
    """MAX_INHERIT_DEPTH links is the parser's own depth: C1 at that depth
    is judged on (its inserted links have no second reading, so C_LINK), and
    only C2, one deeper, is refused for its depth."""
    conn = _conn(tmp_path)
    for i in range(parse_latin.MAX_INHERIT_DEPTH - 1):
        conn.execute("INSERT INTO entries (slug, volume_id, entry_text,"
                     " date_confidence, is_canonical, entry_order,"
                     " monarch_id, regnal_year) VALUES (?, 1, ?, 'uncertain',"
                     " 1, ?, 2, 19)", (f"close-ia_x-{i}", f"Rex {i} habere"
                                       " faciat. " + UT, 99.1 + i / 10))
    got = _got(conn, tmp_path)
    assert got["classes"] == {twindate.C_LINK: 1, twindate.C_DEEP: 1}


def test_an_undated_writ_above_printing_a_date_text_stops_the_walk(tmp_path):
    """It says 'ut supra' but prints a date text of its own: no link."""
    conn = _conn(tmp_path)
    conn.execute("INSERT INTO entries (slug, volume_id, entry_text,"
                 " raw_date_text, date_confidence, is_canonical, entry_order,"
                 " monarch_id, regnal_year) VALUES ('close-ia_y-1', 1, ?,"
                 " 'x. die Decembris', 'uncertain', 1, 99.5, 2, 19)",
                 ("Rex habere faciat. " + UT,))
    got = _got(conn, tmp_path)
    assert got["classes"] == {twindate.C_NO_ROOT: 2}


def test_an_undated_writ_above_saying_no_ut_supra_stops_the_walk(tmp_path):
    """No date text, and its clause names no 'ut supra': no link."""
    conn = _conn(tmp_path)
    conn.execute("INSERT INTO entries (slug, volume_id, entry_text,"
                 " date_confidence, is_canonical, entry_order, monarch_id,"
                 " regnal_year) VALUES ('close-ia_y-1', 1, ?, 'uncertain', 1,"
                 " 99.5, 2, 19)", ("Rex habere faciat. Teste rege.",))
    got = _got(conn, tmp_path)
    assert got["classes"] == {twindate.C_NO_ROOT: 2}


def test_a_root_whose_date_is_not_inferred_is_refused(tmp_path):
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET date_confidence = 'uncertain' WHERE"
                 " id = 1")
    assert _got(conn, tmp_path)["classes"] == {twindate.C_ROOT_CARRY: 2}


def test_a_link_with_a_second_other_reading_is_refused(tmp_path):
    """C1 read three times (the third undated): its chain's link is no
    single writ read twice, for C1 and for C2 below it."""
    conn = _conn(tmp_path)
    conn.execute("INSERT INTO entries (id, slug, volume_id, entry_text,"
                 " date_confidence, is_canonical, entry_order, monarch_id,"
                 " regnal_year) VALUES (20, 'close-ia_z-1', 2, ?, 'uncertain',"
                 " 0, 500, 2, 19)", (BODY1 + " " + UT,))
    conn.execute("INSERT INTO entry_identity VALUES (20, 'b', 0)")
    assert _got(conn, tmp_path)["classes"] == {twindate.C_LINK: 2}


def test_a_link_and_its_twin_not_paired_is_refused(tmp_path):
    conn = _conn(tmp_path)
    conn.execute("DELETE FROM entry_rereadings WHERE entry_id = 2")
    assert _got(conn, tmp_path)["classes"] == {twindate.NOT_PAIRED: 1,
                                               twindate.C_LINK: 1}


def test_a_link_whose_twin_holds_another_date_is_refused(tmp_path):
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET entry_date = '1234-12-16' WHERE id = 5")
    assert _got(conn, tmp_path)["classes"] == {twindate.C_ROOT_OTHER: 1,
                                               twindate.C_LINK: 1}


def test_a_link_whose_twin_is_uncertain_is_refused(tmp_path):
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET date_confidence = 'uncertain' WHERE"
                 " id = 5")
    assert _got(conn, tmp_path)["classes"] == {twindate.TWIN_UNSURE: 1,
                                               twindate.C_LINK: 1}


def test_a_link_a_ledger_put_back_is_refused(tmp_path):
    """Guard 2 asks the row; the chain asks every writ of it: C1's date put
    back refuses C1 by guard 2 and C2, below it, by its chain."""
    conn = _conn(tmp_path)
    aalt = tmp_path / "aalt"
    aalt.mkdir(exist_ok=True)
    (aalt / "other_dates.csv").write_text(
        "slug,column,status,old,new\n" + C1 + ",entry_date,withdrawn,,"
        "1234-12-15\n", encoding="utf-8")
    assert _got(conn, tmp_path)["classes"] == {twindate.PUT_BACK: 1,
                                               twindate.C_LINK_PUT: 1}


def test_a_root_read_three_times_is_refused(tmp_path):
    """The root's third reading is undated: every other reading counts."""
    conn = _conn(tmp_path)
    conn.execute("INSERT INTO entries (id, slug, volume_id, entry_text,"
                 " date_confidence, is_canonical, entry_order, monarch_id,"
                 " regnal_year) VALUES (20, 'close-ia_z-1', 2, ?, 'uncertain',"
                 " 0, 500, 2, 19)", (ROOT_BODY + " " + T_ROOT_CLAUSE,))
    conn.execute("INSERT INTO entry_identity VALUES (20, 'a', 0)")
    assert _got(conn, tmp_path)["classes"] == {twindate.C_ROOT_TWIN: 2}


def test_a_root_and_its_twin_not_paired_is_refused(tmp_path):
    conn = _conn(tmp_path)
    conn.execute("DELETE FROM entry_rereadings WHERE entry_id = 1")
    assert _got(conn, tmp_path)["classes"] == {twindate.C_ROOT_TWIN: 2}


def test_a_root_whose_twin_is_uncertain_is_refused(tmp_path):
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET date_confidence = 'uncertain' WHERE"
                 " id = 4")
    assert _got(conn, tmp_path)["classes"] == {twindate.C_ROOT_TWIN: 2}


def test_a_root_whose_twin_shares_little_is_refused(tmp_path):
    """The root's twin holds a second writ beside it: not one writ."""
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET entry_text = ? WHERE id = 4",
                 (ROOT_BODY + " " + BODY1 + " " + BODY2 + " "
                  + T_ROOT_CLAUSE,))
    assert _got(conn, tmp_path)["classes"] == {twindate.C_ROOT_TWIN: 2}


def test_a_regnal_year_not_the_twins_is_refused(tmp_path):
    """Guard 5, asked of the row: C1 states 21 where its twin states 19."""
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET regnal_year = 21 WHERE id = 2")
    got = _got(conn, tmp_path)
    assert got["classes"][twindate.REGNAL_OTHER] == 1
    assert C1 not in got["slugs"]


def test_a_clause_stating_another_regnal_year_is_refused(tmp_path):
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET entry_text = ? WHERE id = 2",
                 (BODY1 + " Teste ut supra, anno regni nostri vicesimo.",))
    got = _got(conn, tmp_path)
    assert got["classes"][twindate.C_REGNAL] == 1
    assert C1 not in got["slugs"]


def test_no_writ_dated_by_its_clause_below_is_refused(tmp_path):
    got = _classes(tmp_path, near_below=None)
    assert got["classes"] == {twindate.C_ALONE: 2}


def test_a_twin_printing_a_margin_date_takes_no_chain(tmp_path):
    """Neither row may print a date text: a twin whose date text is a margin
    date, not a clause, leaves the row to guard 4 (no margin day)."""
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET raw_date_text = 'Dec. 15.' WHERE id = 5")
    got = _got(conn, tmp_path)
    assert C1 not in got["slugs"]
    assert got["classes"][twindate.NO_DAY] == 1


def test_a_row_whose_clause_is_no_ut_supra_takes_no_chain(tmp_path):
    """`at supra` is no 'ut supra' where its second reading's clause is
    none either: slice 4 (run 48) reads it as the scan's 'ut supra' only
    where the twin's reads 'ut supra' exactly
    (`test_the_ut_supra_the_scan_misread.py`)."""
    conn = _conn(tmp_path)
    conn.execute("UPDATE entries SET entry_text = ? WHERE id IN (2, 5)",
                 (BODY1 + " Teste at supra.",))
    got = _got(conn, tmp_path)
    assert got["classes"] == {twindate.NO_DAY: 1, twindate.C_NO_ROOT: 1}


def test_ut_supra_is_asked_of_the_last_clause_only():
    assert twindate.says_ut_supra(BODY1 + " " + UT)
    assert twindate.says_ut_supra(BODY1 + " Teste rege ut supra.")
    assert not twindate.says_ut_supra(
        BODY1 + " Teste ut supra. Mandatum est eidem. Teste rege apud"
        " Clarendonam, x. die Decembris.")
    assert not twindate.says_ut_supra(BODY1 + " Teste rege ut- supra.")
