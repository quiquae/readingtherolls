"""An "anno" clause read from the front: the clerk's number first, and every
numeral the reader found after it something that is no year: a sum ("vij.
lib."), a day ("ij. die"), a lone "i" or "j" a word away (the scan's "i" for
"⁊" or "ī", a brace), a number the reign never had, or a running head cut off
(`etl.regnalfromdate.anno_reads_past_its_number`, 2026-12-07: 12 writs of the
Record Commission's Latin rolls held for an "anno" since 2026-11-09)."""
import pytest

from etl import regnalfromdate as rfd
from etl.aalt.parse_diplomatic import regnal_in


def _judge(king, date, clause, raw="xix. die Sept", series="close"):
    text = f"Teste me ipso apud Westm, {raw}, {clause}"
    return rfd.judge(series, king, date, "inferred", text, raw)


# --- the class: the twelve, each as the corpus holds its clause -------------

@pytest.mark.parametrize("series,king,date,clause,year", [
    # a lone "i" or "j" after the number, a word or more away
    ("close", "hen3", "1220-11-22", "anno 3€. v. peundeé i Epm Wintoi.", 5),
    ("close", "hen3", "1221-04-23", "anno t. f. v^. p eunde. | 4j Rzx.", 5),
    ("close", "hen3", "1221-10-15", "anno f. fi. v^. D' libaz. i Rzx Ba.", 5),
    ("close", "hen3", "1223-10-12", 'anno "tc. vij. p eunde. | f j Rz.', 7),
    ("close", "hen3", "1225-10-13", "anno té. nono » i pte solüis xx.", 9),
    ("charter", "john", "1204-09-11", "anno Tic. vj“. Curta (i.", 6),
    ("fine", "hen3", "1218-08-13", "anno Té. sédo. ] gz ài acq.", 2),
    # a sum: a numeral before a unit of money
    ("close", "hen3", "1220-04-25", "anno T. fi. q?rto. D' vij. lib? redd.", 4),
    ("fine", "hen3", "1242-05-04", "anno té. xxvj. t x. maré ad Pasch", 26),
    # a day: a numeral before "die"
    ("fine", "hen3", "1236-01-11", 'anno Té xx* T. R. ap Wint ij". die Febg.', 20),
    # a warrant's initial, a number the reign never had (M, 1000)
    ("close", "john", "1207-05-27", "anno 1€, viij^. p Magtm M. Belet. Rex Vié.", 8),
    # a running head the clause ran into, its page number and its title
    ("close", "hen3", "1225-10-29", "anno x?. 84 ROTULI LITTERARUM CLAUSARUM.", 10),
])
def test_the_clerks_number_is_read_past_what_follows_it(series, king, date,
                                                         clause, year):
    raw = "xij. die Oct"
    text = f"Teste me ipso apud Westm, {raw}, {clause}"
    assert rfd.anno_reads_past_its_number(text, raw, king) == year
    assert rfd.judge(series, king, date, "inferred", text, raw) == (
        rfd.ANNO_PAST, year)


@pytest.mark.parametrize("clause,first,reader", [
    ("anno 3€. v. peundeé i Epm Wintoi.", 5, 1),           # "i", for "⁊"
    ("anno T. fi. q?rto. D' vij. lib? redd.", 4, 7),        # the sum
    ("anno x?. 84 ROTULI LITTERARUM CLAUSARUM.", 10, 50),  # "L" of ROTULI
])
def test_the_reader_read_another_year_of_the_reign_in_each(clause, first,
                                                           reader):
    # why they were held: `regnal_in` reads the LAST numeral of the clause as
    # ANNO_RE's window holds it, a year the reign had, so neither
    # `anno_names` nor the cut at "Rex" takes them
    tail = rfd._annos(clause, None)[0].group(1)
    assert regnal_in(tail) == (reader, False)
    assert rfd.anno_names(clause, None, "hen3") is None
    assert rfd.anno_reads_to_the_next_writ(clause, None) == reader
    assert rfd.anno_reads_past_its_number(clause, None, "hen3") == first


# --- the order: no counted entry moves class ---------------------------------

def test_a_clause_the_cut_at_the_next_writ_reads_keeps_its_class():
    assert _judge("john", "1207-09-19", "anno t. fi. ix^. Rzx Vi&."
                  ) == (rfd.ANNO_TO_NEXT, 9)


def test_a_clause_the_reader_reads_whole_keeps_its_class():
    assert _judge("hen3", "1220-11-22", "anno r. n. v. Teste") == (
        rfd.ANNO_AGREES, 5)


# --- what stays left ---------------------------------------------------------

def test_a_later_year_of_the_reign_nothing_accounts_for_is_left():
    # -06510's second clause: "Huc Malet v[enit]", the window's end on "v"
    assert rfd.anno_reads_past_its_number(
        "x, anno f. fi, sédo. cont?. Huc Malet v", None, "hen3") is None
    assert _judge("hen3", "1217-11-03", "anno f. fi, sédo. cont?. Huc Malet v"
                  ) == (rfd.ANNO, None)


def test_a_lone_letter_beside_the_number_may_be_its_own_part():
    # "xx. j." may be xxj (21) split at its stop, so a lone "j" next to the
    # number is no stray: the reader's 1 is not accounted for
    assert rfd.anno_reads_past_its_number(
        "x, anno r. n. xx. j. per W.", None, "hen3") is None
    assert rfd.anno_reads_past_its_number(
        "x, anno r. n. xx. per j. W.", None, "hen3") == 20


def test_a_lone_letter_is_no_first_number_either():
    # -08846: "anno r. ñ. vj." scanned "f, i. vp.": the "i" is the scan's
    # "ñ.", and read first it would name 1 where the clerk wrote 6
    assert rfd.clause_names(" f, i. vp. p eunde. ", "hen3") == 1
    assert rfd.anno_reads_past_its_number(
        "x, anno f, i. vp. p eunde. Rzx Vi&.", None, "hen3") is None
    # and a clerk's "j." (primo) read first is refused the same way
    assert rfd.anno_reads_past_its_number(
        "x, anno r. n. j. per eundem", None, "hen3") is None


def test_a_numeral_before_a_word_that_is_no_unit_is_left():
    # "x. ad" with no "marc." after it is a number the reign had, read
    assert rfd.anno_reads_past_its_number(
        "x, anno té. xxvj. t x. ad Pasch", None, "hen3") is None


def test_a_numeral_before_die_is_a_day_only_with_die_after_it():
    # -01108's shape: the writ's own teste after a recited term's "anno"
    # ("a die Pasch anno xx°. T. R. ap Wint iij°. die Febr.", read "ij")
    assert rfd.anno_reads_past_its_number(
        'x, anno Té xx* T. R. ap Wint ij". die Febg.', None, "hen3") == 20
    assert rfd.anno_reads_past_its_number(
        'x, anno Té xx* T. R. ap Wint ij". Febg. Mand', None, "hen3") is None


def test_the_first_number_must_be_the_days_year():
    assert _judge("hen3", "1221-11-22", "anno 3€. v. peundeé i Epm Wintoi."
                  ) == (rfd.ANNO, None)


def test_eodem_is_no_number():
    assert rfd.anno_reads_past_its_number(
        "x, anno eod. v. per eundem", None, "hen3") is None


def test_no_number_first_is_no_reading():
    assert rfd.anno_reads_past_its_number(
        "x, anno per eundem i Epm", None, "hen3") is None


def test_two_clauses_must_read_one_year():
    text = ("x, anno r. n. v. per eundem i Epm. Et alia, "
            "anno r. n. vj. per eundem i Epm.")
    assert rfd.anno_reads_past_its_number(text, None, "hen3") is None


def test_a_running_head_cut_needs_its_page_number_and_capitals():
    # a capitalised word alone is no running head: "Westm" stays read
    assert rfd.anno_reads_past_its_number(
        "x, anno x?. 84 Rotuli L", None, "hen3") is None


def test_a_later_ordinal_word_is_a_numeral_too():
    # "septimo" after the clerk's "v." is a year of the reign nothing
    # accounts for (the review's mutation: ordinals unread let it through)
    # (each segment of ANNO_RE's window is 12 characters at most, so the
    # ordinal must stand within it)
    assert rfd.anno_reads_past_its_number(
        "x, anno r. n. v. p eundem. septimo.", None, "hen3") is None
    assert rfd.anno_reads_past_its_number(
        "x, anno r. n. v. p eundem. W.", None, "hen3") == 5


def test_a_running_head_cut_needs_its_page_number():
    # capitals with no page number before them are no running head
    assert rfd.anno_reads_past_its_number(
        "x, anno x?. ROTULI L", None, "hen3") is None


@pytest.mark.parametrize("unit", ["lib.", "marc.", "sol.", "den.", "die"])
def test_each_word_that_says_a_numeral_counts_something(unit):
    assert rfd.anno_reads_past_its_number(
        f"x, anno v. p eundem. x. {unit} Wint", None, "hen3") == 5
    assert rfd.anno_reads_past_its_number(
        "x, anno v. p eundem. x. ad Wint", None, "hen3") is None


def test_the_ledger_says_why_the_clerks_number_was_read_first(tmp_path):
    import sqlite3
    path = str(tmp_path / "c.db")
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          volume_id INTEGER, monarch_id INTEGER, roll_type_id INTEGER,
          entry_order INTEGER, entry_date TEXT, year INTEGER, month INTEGER,
          date_confidence TEXT, raw_date_text TEXT, entry_text TEXT,
          regnal_year INTEGER, regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (1, 'hen3');
        INSERT INTO roll_types VALUES (1, 'close');
    """)
    conn.execute(
        "INSERT INTO entries VALUES (1,'past',1,1,1,1,'1220-11-22',1220,11,"
        "'inferred','xxij. die Nov.','T. H. xxij. die Nov. anno 3€. v."
        " peundeé i Epm Wintoi.',NULL,NULL)")
    conn.commit()
    conn.row_factory = sqlite3.Row
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_PAST] == 1
    assert [str(c["new"]) for c in got["cells"]] == ["5", str(rfd.COUNTED)]
    assert all("names that year first" in c["why"] for c in got["cells"])
    conn.close()
