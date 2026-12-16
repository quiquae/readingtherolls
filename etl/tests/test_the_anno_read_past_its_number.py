"""An "anno" clause the reader read past its number: the clause's first
number is the year the entry's day gives, and the reader's own reading, its
last numeral, is a number the reign never had (`etl.regnalfromdate`,
2026-12-05: 27 entries of the Record Commission's Latin rolls)."""
import sqlite3

from etl import regnalfromdate as rfd
from etl.aalt.parse_diplomatic import regnal_in


def _judge(king, date, clause, raw="xxviij. die Oct."):
    text = f"Teste me ipso apud Wint. {raw} {clause}"
    return rfd.judge("close", king, date, "inferred", text, raw)


# --- the class ---------------------------------------------------------------

def test_a_clause_read_past_its_number_names_the_days_year():
    # close-ia_rotuli-litterarum-clausarum-vol-1-02234: 28 October 1207 is in
    # 9 John; the reader ran on into the next writ and read "D" as 500
    clause = "anno r. fi, ix?. REx Dat d."
    assert regnal_in(clause[4:]) == (500, False)
    assert _judge("john", "1207-10-28", clause) == (rfd.ANNO_NAMES, 9)


def test_the_abbreviations_the_scan_reads_as_numerals_are_passed_over():
    # "'Ic." (99) and "D" (500) stand where "r. n." is printed: no year of
    # John's, so no number, and the clause's first number is the next
    assert _judge("john", "1204-05-18", "anno 'Ic. v'”. Joh’s Di."
                  ) == (rfd.ANNO_NAMES, 5)
    assert _judge("john", "1207-05-28", "anno ic. viij*. RzEx \"1C. Custodi."
                  ) == (rfd.ANNO_NAMES, 8)
    assert _judge("hen3", "1221-04-28", "anno r. D. v^. p eunde. D' coput"
                  ) == (rfd.ANNO_NAMES, 5)


def test_an_ordinal_word_is_a_number_too():
    # Rotuli Chartarum, 29 May 1200, 2 John: "sedo" is secundo
    assert _judge("john", "1200-05-29", "anno sedo. MmL 34. JOH’"
                  ) == (rfd.ANNO_NAMES, 2)


# --- what stays left ---------------------------------------------------------

def test_a_first_number_naming_another_year_is_left():
    assert _judge("john", "1207-10-28", "anno r. fi. viij?. REx Dat d."
                  ) == (rfd.ANNO, None)


def test_a_last_number_the_reign_had_is_not_this_pass_s():
    # the reader's 6 ("Vi") is a year John had: two readings of one clause
    # disagree, so `anno_names` leaves it. The scan said which is the
    # clerk's (2026-12-06): the 6 is the next writ's "Vic.", and the clause
    # cut where that writ opens reads 9 (`ANNO_TO_NEXT`); with no next writ
    # in it, the clause stays left.
    clause = "anno r. n. ix. Rex Vi."
    assert regnal_in(clause[4:]) == (6, False)
    assert rfd.clause_names(clause[4:], "john") == 9
    assert rfd.anno_names("x " + clause, None, "john") is None
    assert _judge("john", "1207-10-28", clause) == (rfd.ANNO_TO_NEXT, 9)
    assert _judge("john", "1207-10-28", "anno r. n. ix. et x. ad Pascha"
                  ) == (rfd.ANNO, None)
    # a numeral that counts money is no year (2026-12-07,
    # `anno_reads_past_its_number`): the "x." before "marc." is a sum
    assert rfd.anno_names("x anno r. n. ix. et x. marc.", None, "john") is None
    assert _judge("john", "1207-10-28", "anno r. n. ix. et x. marc."
                  ) == (rfd.ANNO_PAST, 9)


def test_two_numbers_among_the_first_tokens_is_left():
    # "ii" for a misread "n." is a year Henry III had, beside the clerk's vij
    clause = "anno r£. ii vij. Rex Dat d."
    assert rfd.clause_names(clause[4:], "hen3") is None
    # cut where the next writ opens, the reader's last numeral is that vij
    assert _judge("hen3", "1223-02-11", clause) == (rfd.ANNO_TO_NEXT, 7)
    assert _judge("hen3", "1223-02-11", "anno r£. ii vij. Dat d."
                  ) == (rfd.ANNO, None)
    apart = "anno vij r. ix. D'"            # two numbers, not side by side
    assert rfd.clause_names(apart[4:], "hen3") is None
    assert _judge("hen3", "1223-02-11", apart) == (rfd.ANNO, None)


def test_eodem_names_no_year():
    assert rfd.clause_names(" eodem. Dat d.", "hen3") is None
    assert rfd.clause_names(" eodem vij. Dat d.", "hen3") is None
    assert _judge("hen3", "1223-02-11", "anno eodem. Dat d.") == (rfd.ANNO,
                                                                 None)


def test_the_number_must_stand_among_the_first_three_tokens():
    clause = "anno regni domini regis ix. Dat d."
    assert rfd.clause_names(clause[4:], "john") is None
    assert _judge("john", "1207-10-28", clause) == (rfd.ANNO, None)


def test_a_numeral_split_at_its_superscript_is_left():
    # "x° vj°" is 16, which the scan can split: read as its first part it
    # names 10, so a number of the reign right after it refuses the clause
    clause = "anno r. n. x\u00b0 vj\u00b0. D' coput"
    assert regnal_in(clause[4:])[0] == 500
    assert rfd.clause_names(clause[4:], "hen3") is None
    assert _judge("hen3", "1226-03-01", clause) == (rfd.ANNO, None)


def test_predicto_is_no_ordinal():
    # "anno pdco." is the aforesaid year: `_ordinal` fits it inside
    # septimodecimo by its last letter, but a contraction keeps its first
    clause = "anno pdco. D'"
    assert rfd.clause_names(clause[4:], "hen3") is None
    assert _judge("hen3", "1233-03-01", clause) == (rfd.ANNO, None)
    assert rfd.clause_names(" sedo. MmL 34.", "john") == 2


def test_every_clause_must_name_the_count():
    # no date words, so every "anno" in the text is asked
    text = ("anno r. fi, ix?. REx Dat d. Rex vicecomiti, quod debuit anno"
            " r. n. x. Dat d. T. ut s.")         # 9 and 10: two years
    assert rfd.judge("close", "john", "1207-10-28", "inferred", text,
                     None) == (rfd.ANNO, None)
    blind = ("anno r. fi, ix?. REx Dat d. Rex vicecomiti. anno r. n. D."
             " Dat d. T. ut s.")      # the second reads 500, and names none
    assert rfd.judge("close", "john", "1207-10-28", "inferred", blind,
                     None) == (rfd.ANNO, None)
    both = ("anno r. fi, ix?. REx Dat d. Rex vicecomiti. anno r. n. ix. Dat"
            " d. T. ut s.")
    assert rfd.judge("close", "john", "1207-10-28", "inferred", both,
                     None) == (rfd.ANNO_NAMES, 9)


def test_an_uncertain_day_is_still_left():
    text = "Teste me ipso apud Wint. xxviij. die Oct. anno r. fi, ix?. Dat d."
    assert rfd.judge("close", "john", "1207-10-28", "uncertain", text,
                     "xxviij. die Oct.") == (rfd.UNCERTAIN, None)


def test_an_anno_the_reader_stood_behind_keeps_its_class():
    assert _judge("john", "1207-10-28", "anno r. n. ix.") == (
        rfd.ANNO_AGREES, 9)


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
        [(1, "past", 1, 1, 1, 1, "1207-10-28", 1207, 10, "inferred",
          "xxviij. die Oct.",
          "Rex vicecomiti. T. me ipso xxviij. die Oct. anno r. fi, ix?. REx"
          " Dat d.", None),
         (2, "other", 1, 1, 1, 2, "1207-10-29", 1207, 10, "inferred",
          "xxix. die Oct.",
          "Rex vicecomiti. T. me ipso xxix. die Oct. anno r. n. ix. Rex Vi.",
          None),
         (3, "left", 1, 1, 1, 3, "1207-10-30", 1207, 10, "inferred",
          "xxx. die Oct.",
          "Rex vicecomiti. T. me ipso xxx. die Oct. anno r. n. ix. t x. ad Pas",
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
    assert got == [("past", 9, 1), ("other", 9, 1), ("left", None, None)]
    with open(ledger, encoding="utf-8") as f:
        text = f.read()
    assert "first number" in text and "next writ opens" in text
    conn = rfd.connect(path)
    assert rfd.survey(conn)["cells"] == []
    assert rfd.stale(conn) == []
    conn.close()
    assert rfd.main([path, "--revert", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT regnal_year, regnal_year_from_date FROM"
                         " entries WHERE slug = 'past'").fetchone() == (None,
                                                                         None)
