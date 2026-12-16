"""The act-type audit: telling a missing rule from a broken scan from a
badly cut entry, and the before/after harness that makes a rule change visible.
"""
import sqlite3

from etl import typeaudit as ta


def bucket(text):
    return ta.diagnose(text)[0]


def test_a_real_act_with_no_rule_is_called_an_act():
    # the calendar's own formula shape: an act noun and a preposition
    assert bucket("Power to Philip de Wylegheby to sell all custodies and"
                  " marriages in his bailiwick.") == "act"
    assert bucket("Promise to Orlandinus de Podio, citizen and merchant of"
                  " Lucca, to pay a debt.") == "act"


def test_an_act_named_after_the_addressee_is_called_an_act():
    assert bucket("To John Carneles, escheator in Norhamptonshire. Summons to"
                  " attend the next parliament.") == "act"


def test_a_formula_that_names_no_act_noun_is_still_an_act():
    assert bucket("George de Castello acknowledges that he owes to Robert de"
                  " Harewedon 100 marks.") == "act"
    assert bucket("John de Lavynton came before the king, on Tuesday after"
                  " Michaelmas, and sought to replevy his land.") == "act"


def test_scan_damage_is_separated_from_a_missing_rule():
    assert bucket("_ To the sheriffs of London.") == "ocr"
    assert bucket("Insperimus and confirmation of letters patent.") == "ocr"


def test_a_cut_in_the_wrong_place_is_separated_too():
    # the opening words are the tail of the sentence before it
    assert bucket("to Robert de Purle to restore to R. bishop of Chichester"
                  " the temporalities of the bishopric.") == "fragment"
    assert bucket("John Warrewyk ; Northampton.") == "fragment"


def test_an_elliptical_entry_is_its_own_diagnosis():
    # nothing in the text can type it: only its antecedent can
    assert bucket("The like to Thomas de Fyssheburn.") == "elliptical"


def test_prose_that_names_no_act_is_not_claimed():
    assert bucket("Whereas the king commanded John de London, king's clerk,"
                  " escheator this side Trent, to provide for her"
                  " maintenance.") == "prose"


def test_the_head_word_is_the_act_word_after_an_address():
    # clustering on this groups entries by the rule they are missing
    assert ta.head_word("To John de Crumbwell, constable of the Tower of"
                        " London. Order to continue the mainprise.") == "Order"
    # an abbreviation's period does not end the addressee clause
    assert ta.head_word("To Henry Sturmy, escheator in co. Southampton."
                        " Summons to attend.") == "Summons"
    assert ta.head_word("Pardon to John for the death of Hugh.") == "Pardon"


def _corpus(tmp_path, rows):
    db = tmp_path / "t.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " entry_text TEXT, source_file TEXT, primary_type TEXT)")
    conn.executemany("INSERT INTO entries (id, entry_text, source_file,"
                     " primary_type) VALUES (?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return str(db)


def test_the_diff_reports_what_the_current_rules_would_change(tmp_path):
    db = _corpus(tmp_path, [
        (1, "Pardon to John for the death of Hugh.", "a.txt", "pardon"),
        (2, "George de Castello acknowledges that he owes to Robert 100"
            " marks; to be levied, in default of payment.", "a.txt", "other"),
    ])
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rep = ta.reclassify(conn)
    conn.close()
    assert rep["stored"]["other"] == 1 and rep["current"]["recognisance"] == 1
    assert rep["moved"] == 1
    assert rep["moves"][0]["from"] == "other"
    assert rep["moves"][0]["to"] == "recognisance"


def test_the_diff_carries_the_like_across_entries_as_enrich_does(tmp_path):
    # an inherited type is part of the delta, so the harness has to walk the
    # page in order exactly as the pipeline does
    db = _corpus(tmp_path, [
        (1, "Pardon to John for the death of Hugh.", "a.txt", "pardon"),
        (2, "The like to William.", "a.txt", "pardon"),
        (3, "The like to Robert.", "b.txt", "other"),
    ])
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rep = ta.reclassify(conn)
    conn.close()
    assert rep["current"]["pardon"] == 2     # entry 2 inherits, entry 3 cannot
    assert rep["current"]["other"] == 1
