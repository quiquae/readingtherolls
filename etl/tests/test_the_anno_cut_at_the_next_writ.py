"""An "anno" clause the reader read on into the next writ: cut where that
writ opens ("Rex", as the scan reads it), the clause reads the year the
entry's day gives (`etl.regnalfromdate`, 2026-12-06: 53 writs of Rotuli
Litterarum Clausarum I and II, 6 read on their scans)."""
import sqlite3

import pytest

from etl import regnalfromdate as rfd
from etl.aalt.parse_diplomatic import regnal_in


def _judge(king, date, clause, raw="xix. die Sept"):
    text = f"Teste me ipso apud Hentoñ, {raw}, {clause}"
    return rfd.judge("close", king, date, "inferred", text, raw)


# --- the class ---------------------------------------------------------------

def test_the_clause_cut_where_the_next_writ_opens_reads_the_days_year():
    # close-ia_rotuli-litterarum-clausarum-vol-1-02174, leaf 154: "anno r. ñ.
    # ix°." then "REX Vic Warewic." The reader read 6 from the sheriff
    clause = "anno t. fi. ix^. Rzx Vi&."
    assert regnal_in(clause[4:]) == (6, False)
    assert rfd.anno_names(f"x {clause}", None, "john") is None
    assert _judge("john", "1207-09-19", clause) == (rfd.ANNO_TO_NEXT, 9)


@pytest.mark.parametrize("opens", ["Rex", "Rzx", "Rrx", "Rrzx", "Rxx", "REx",
                                   "Rx", "Rrex", "RrEx", "Kex", "Rz"])
def test_every_form_the_scan_gives_rex_opens_the_next_writ(opens):
    assert _judge("john", "1207-09-19", f"anno f. fi. ix*. {opens} Vié."
                  ) == (rfd.ANNO_TO_NEXT, 9)


def test_the_words_of_the_next_writ_are_what_the_cut_takes_away():
    # "X" for its "et" (10), "J." an addressee's initial (1), "V." (5)
    for clause in ("anno «46, ix?. Rzx W. Thaufo & G. X R. Cam.",
                   "anno f. fi. ix^. Rzx J. Archido Wig",
                   "anno f. fi. ix. Rex V."):
        assert _judge("john", "1208-04-30", clause, "xxx. die Ap't"
                      ) == (rfd.ANNO_TO_NEXT, 9), clause


def test_a_misread_n_before_the_clerks_number_reads_as_the_reader_reads_it():
    # -01991, leaf 146: "anno r. ñ. viij°." scanned "f. ii, viij?."; 30 May
    # 1207 is the last day of 8 John (9 John began at Ascension, 31 May)
    clause = "anno f. ii, viij?. Rzx Vié."
    assert rfd.clause_names(clause[4:], "john") is None
    assert _judge("john", "1207-05-30", clause, "xxx. die Maij"
                  ) == (rfd.ANNO_TO_NEXT, 8)
    assert _judge("john", "1207-05-31", clause, "xxxj. die Maij"
                  ) == (rfd.ANNO, None)


def test_a_writ_dated_as_the_one_above_holding_its_clause_counts_too():
    # 4 of the 53 open with the writ above's clause (no date words of their
    # own), as the "ut supra" writs of 2026-11-10 do
    text = ", anno 't&. q?rto. 9b. Rex Vi& Kan salt. Precipimus tibi quod"
    assert rfd.judge("close", "hen3", "1220-04-25", "inferred", text,
                     None) == (rfd.ANNO_TO_NEXT, 4)


# --- what stays left ---------------------------------------------------------

def test_a_cut_that_leaves_another_year_is_left():
    assert _judge("john", "1207-09-19", "anno r. fi. viij?. Rzx Vié."
                  ) == (rfd.ANNO, None)


def test_a_cut_that_leaves_no_number_is_left():
    # the clerk's number lost: only the next writ's "Vié" (6) is left to read
    assert _judge("john", "1207-09-19", "anno Rzx Vié.") == (rfd.ANNO, None)


def test_with_no_next_writ_a_possible_year_is_still_left():
    # Excerpta e Rotulis Finium, -01388: "xxvj. et x. marc. ad Pascha"
    assert _judge("hen3", "1242-05-04", "anno xxvj. t x. maré ad Pas",
                  "iiij. die Maii") == (rfd.ANNO, None)


def test_eodem_is_left():
    assert _judge("john", "1207-09-19", "anno eodem. Rzx Vié.") == (rfd.ANNO,
                                                                   None)


def test_every_clause_must_read_the_count():
    text = ("anno f. fi. ix*. Rzx Vié. Precipimus tibi, quod debuit anno r."
            " n. x. Rex Vic. Linc.")              # 9 and 10: two years
    assert rfd.judge("close", "john", "1207-09-19", "inferred", text,
                     None) == (rfd.ANNO, None)


def test_every_clause_must_read_the_count_whichever_reads_more():
    # the review of 2026-12-06: with the day's year the LARGER reading, a
    # rule taking the larger would write 8 held rows of the corpus
    text = ("anno f. fi. viij. Rzx Vié. Precipimus tibi, quod debuit anno r."
            " n. ix. Rex Vic. Linc.")             # 8 and 9 on a day of 9
    assert rfd.judge("close", "john", "1207-09-19", "inferred", text,
                     None) == (rfd.ANNO, None)


def test_a_clause_the_cut_leaves_with_no_number_holds_the_row():
    # the review of 2026-12-06: skipped instead of refusing, it would write
    # 6 held rows of the corpus (Excerpta 90772-00940 among them)
    text = ("anno r. n. ix. Rex Vic. Warewic. salutem. Et anno r. n. Rex"
            " Vic. Ebor. salutem.")
    assert rfd.anno_reads_to_the_next_writ(text, None) is None
    assert rfd.judge("close", "john", "1207-09-19", "inferred", text,
                     None) == (rfd.ANNO, None)


def test_the_clauses_own_abbreviations_never_open_a_writ():
    # "r. n." is regni nostri; "Regis" and a word that only begins "Rex" are
    # no opening
    for words in (" r. n. ix.", " Regis ix.", " Rexham ix.", " rex ix."):
        assert rfd.NEXT_WRIT_RE.search(words) is None, words


def test_a_clause_another_rule_reads_keeps_its_class():
    assert _judge("john", "1207-09-19", "anno r. n. ix.") == (
        rfd.ANNO_AGREES, 9)
    # read past to a number the reign never had: `anno_names` first
    assert _judge("john", "1207-09-19", "anno r. fi, ix?. REx Dat d.") == (
        rfd.ANNO_NAMES, 9)


# --- the corpus ---------------------------------------------------------------

def _corpus(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          volume_id INTEGER, monarch_id INTEGER, roll_type_id INTEGER,
          entry_order INTEGER, entry_date TEXT, year INTEGER, month INTEGER,
          date_confidence TEXT, raw_date_text TEXT, entry_text TEXT,
          regnal_year INTEGER);
        INSERT INTO monarchs VALUES (1, 'john');
        INSERT INTO roll_types VALUES (1, 'close');
    """)
    conn.executemany(
        "INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(1, "cut", 1, 1, 1, 1, "1207-09-19", 1207, 9, "inferred",
          "xix. die Sept",
          "Rex vicecomiti. T. me ipo apd Hentoñ, xix. die Sept, anno t. fi."
          " ix^. Rzx Vi&.", None),
         (2, "another", 1, 1, 1, 2, "1207-09-20", 1207, 9, "inferred",
          "xx. die Sept",
          "Rex vicecomiti. T. me ipo xx. die Sept, anno r. fi. viij?. Rzx Vié.",
          None)])
    conn.commit()
    conn.close()


def test_apply_writes_the_class_counted_and_revert_puts_it_back(tmp_path):
    path, ledger = str(tmp_path / "c.db"), str(tmp_path / "ledger.csv")
    _corpus(path)
    assert rfd.main([path, "--apply", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        got = c.execute("SELECT slug, regnal_year, regnal_year_from_date"
                        " FROM entries ORDER BY id").fetchall()
    assert got == [("cut", 9, 1), ("another", None, None)]
    with open(ledger, encoding="utf-8") as f:
        assert "next writ opens" in f.read()
    conn = rfd.connect(path)
    assert rfd.survey(conn)["cells"] == []         # again: nothing to write
    assert rfd.stale(conn) == []
    conn.close()
    assert rfd.main([path, "--revert", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT regnal_year, regnal_year_from_date FROM"
                         " entries WHERE slug = 'cut'").fetchone() == (None,
                                                                        None)
