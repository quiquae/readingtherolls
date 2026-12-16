"""Printed order as evidence about dates, in both directions.

The forward half of this is the half that was missing. `_days(a, b)` returns
b - a, so the original test fired only where an entry sat EARLIER than both
neighbours; 4,565 forward leaps were never looked at, every one of them still
presented as fact. One of them put a Close Roll writ naming a man dead since
1234 into 1259, and since nothing else in the corpus was dated to 1259, the
coverage page drew a band and promised a year the site does not hold.
"""
import sqlite3

from etl.sequence import (contradicted_by_head, flag_out_of_sequence,
                          out_of_sequence, phantom_years)


def _db(dates, regnal=None, years=None):
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " roll_type_id INTEGER);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " entry_order INTEGER, entry_date TEXT, date_confidence TEXT,"
        " regnal_year INTEGER, year INTEGER);"
        "INSERT INTO roll_types (id, code) VALUES (1, 'close');"
        "INSERT INTO volumes (id, volume_code, roll_type_id)"
        " VALUES (1, 'close/ia_vol1', 1);")
    for i, d in enumerate(dates):
        c.execute(
            "INSERT INTO entries (volume_id, entry_order, entry_date,"
            " date_confidence, regnal_year, year) VALUES (1,?,?,'inferred',?,?)",
            (i, d, regnal[i] if regnal else None,
             years[i] if years else (int(d[:4]) if d else None)))
    return c


def test_a_lone_date_contradicting_its_neighbours_is_caught():
    c = _db(["1313-08-20", "1312-01-05", "1313-08-27"])
    assert [b["date"] for b in out_of_sequence(c)] == ["1312-01-05"]


def test_a_date_that_leaps_FORWARD_is_caught_too():
    """The whole blind spot, in one row: 4,565 of these stood as fact."""
    c = _db(["1230-05-21", "1259-06-12", "1230-06-13"])
    assert [b["date"] for b in out_of_sequence(c)] == ["1259-06-12"]


def test_a_jump_inside_one_regnal_year_is_the_roll_not_a_misreading():
    """The guard that rescues 8,457 correct dates.

    Henry VII acceded in August, so 27 October 1506 and 15 May 1507 are both
    "22 Henry VII" — six months apart in the printed order and both right,
    because within a regnal year the roll is not chronological. Judged on the
    date jump alone this looks exactly like a misreading, and the pass used to
    withdraw it."""
    c = _db(["1506-10-27", "1507-05-15", "1506-11-10"],
            regnal=[22, 22, 22], years=[1506, 1507, 1506])
    assert out_of_sequence(c) == []


def test_a_jump_whose_regnal_year_ALSO_differs_is_still_caught():
    """The neighbours are the independent witness, and here they disagree."""
    c = _db(["1230-05-21", "1259-06-12", "1230-06-13"],
            regnal=[14, 43, 14], years=[1230, 1259, 1230])
    assert [b["date"] for b in out_of_sequence(c)] == ["1259-06-12"]


def test_ordinary_reordering_and_real_progression_are_left_alone():
    # a few days out of order is how clerks worked
    assert out_of_sequence(_db(["1313-08-20", "1313-08-18", "1313-08-27"])) == []
    # a steady march forward is not a defect
    assert out_of_sequence(_db(["1313-01-01", "1313-06-01", "1313-12-01"])) == []


def test_a_whole_page_shifted_together_is_not_flagged():
    """When neighbours move with it, the evidence points at a page, not an
    entry, and this rule must stay silent rather than guess."""
    c = _db(["1313-08-20", "1312-01-05", "1312-01-06", "1312-01-07"])
    assert [b["date"] for b in out_of_sequence(c)] == []


def test_applying_downgrades_confidence_and_is_idempotent():
    c = _db(["1313-08-20", "1312-01-05", "1313-08-27"])
    assert flag_out_of_sequence(c, apply=True, quiet=True) == 1
    assert c.execute("SELECT date_confidence FROM entries WHERE entry_date ="
                     " '1312-01-05'").fetchone()[0] == "uncertain"
    assert flag_out_of_sequence(c, apply=True, quiet=True) == 0


# --- the running head, for entries the date test cannot reach ---------------

def _page(odd_at=None, odd_regnal=None, odd_year=None, n=13):
    """A page under one running head: regnal 14, 1230, with one dissenter."""
    regnal = [14] * n
    years = [1230] * n
    if odd_at is not None:
        regnal[odd_at], years[odd_at] = odd_regnal, odd_year
    return _db([f"{y}-06-12" for y in years], regnal=regnal, years=years)


def test_a_lone_dissenting_regnal_year_is_found():
    c = _page(odd_at=6, odd_regnal=43, odd_year=1259)
    assert [b["head"] for b in contradicted_by_head(c)] == [14]


def test_the_regnal_year_turning_over_mid_page_is_left_alone():
    """14 beside 15 is the anniversary, not a misread; 237 entries do it."""
    assert contradicted_by_head(_page(odd_at=6, odd_regnal=15,
                                      odd_year=1231)) == []


def test_a_head_that_does_not_speak_with_one_voice_says_nothing():
    """A real page turn moves the rest of the window, not one entry."""
    c = _page()
    for order in range(6, 13):
        c.execute("UPDATE entries SET regnal_year=20, year=1236,"
                  " entry_date='1236-06-12' WHERE entry_order=?", (order,))
    assert contradicted_by_head(c) == []


def test_a_bad_numeral_that_never_moved_the_year_keeps_its_date():
    """8,703 entries carry an impossible regnal year and a sound date.

    The head supplied the year as usual and the junk numeral never reached
    `entry_date`. Withdrawing those would lose a good date to punish a field
    nobody dates by."""
    assert contradicted_by_head(_page(odd_at=6, odd_regnal=99,
                                      odd_year=1230)) == []


def test_a_year_held_only_by_a_contradicted_entry_is_reported():
    assert phantom_years(_page(odd_at=6, odd_regnal=43,
                               odd_year=1259)) == [("close", 1259)]


def test_a_year_other_entries_also_hold_is_not_a_phantom():
    """The dissenter is still wrong; the coverage band is still earned.

    The corroborating entries sit in their own volume with their own
    consistent head, which is what a real 1259 volume looks like — an entry
    that would itself be flagged cannot vouch for the year."""
    c = _page(odd_at=6, odd_regnal=43, odd_year=1259)
    c.execute("INSERT INTO volumes (id, volume_code, roll_type_id)"
              " VALUES (2, 'close/ia_vol2', 1)")
    for i in range(8):
        c.execute("INSERT INTO entries (volume_id, entry_order, entry_date,"
                  " date_confidence, regnal_year, year)"
                  " VALUES (2, ?, ?, 'exact', 43, 1259)",
                  (i, f"1259-07-{i + 1:02d}"))
    assert phantom_years(c) == []


def test_no_phantom_year_survives_the_pass():
    c = _page(odd_at=6, odd_regnal=43, odd_year=1259)
    assert phantom_years(c) == [("close", 1259)]
    flag_out_of_sequence(c, apply=True, quiet=True)
    assert phantom_years(c) == []
