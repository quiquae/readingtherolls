"""The confirmation page's figures: a fee's label, the tariff, who paid more, and the new king's rush.

Measured on 24 November 2026 (a coverage run of the price tests): none of the page's eight functions ran under a test,
nor `confirmation_stats.rush`, which counts the rush's entries. And the rush's first-year ratio counted every later
regnal year, among them the years past the reign that the page's own note calls misread numerals ("88" for "38"):
Richard III's ratio was 1.77 where his reign's own years give 1.84 (the page prints 1.8 either way)."""
import re
import sqlite3

from scripts import confirmation_view as cv

cs = cv.cs                     # the module the page calls, not a second copy imported under another name


def fee(m, words="", king="hen5", kind="person", y=1415, **kw):
    return {"m": m, "words": words, "king": king, "grantee_type": kind, "y": y, **kw}


def test_a_half_mark_is_named_whatever_the_scan_wrote():
    assert cv.fee_label(fee(0.5, "For 4 mark paid in the hanaper")) == "½ mark"
    assert cv.fee_label(fee(3.0, "For 40s. paid in the hanaper")) == "40s."
    assert cv.fee_label(fee(3.0, "By fine.")) == "3 marks"


def test_the_tariff_names_each_sum_as_most_fees_wrote_it():
    fees = ([fee(0.5, "For ½ mark paid")] * 5 + [fee(3.0, "For 40s. paid")] * 2 + [fee(3.0, "For 3 marks paid")]
            + [fee(float(k)) for k in range(10, 22)])
    html = cv.tariff(fees)
    labels = re.findall(r'class="hb-l">([^<]+)<', html)
    assert labels[:2] == ["½ mark", "40s."] and len(labels) == 10
    assert re.search(r"½ mark: 5 fees, 25%", html)
    assert "The ten commonest of 20 fees; 4 are some other sum." in html


def test_who_paid_draws_a_dot_for_five_fees_or_more_and_a_king_with_twenty():
    fees = [fee(1.0)] * 6 + [fee(2.0, kind="religious")] * 4 + [fee(4.0, kind="town")] * 10 + [fee(1.0, king="ric3")] * 19
    html = cv.who_paid(fees)
    assert html.count('class="dp-dot') == 2                   # the people and the towns; four houses are too few
    assert "Henry V" in html and "Richard III" not in html     # nineteen fees: no row
    assert re.search(r'<th scope="row">Henry V</th><td class="n">1 <span class="muted">\(6\)</span></td>'
                     r'<td class="n"></td><td class="n">4 <span class="muted">\(10\)</span></td>', html)


def corpus(years: dict, reign=("1413-03-21", "1422-08-31")):
    """A Patent Roll of one king: {regnal year: canonical entries}, and a close-roll and a second reading beside it."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT, reign_start TEXT, reign_end TEXT);"
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, monarch_id INT, roll_type_id INT, is_canonical INT,"
        " regnal_year INT);"
        "INSERT INTO roll_types VALUES (1, 'patent'), (2, 'close');")
    conn.execute("INSERT INTO monarchs VALUES (1, 'hen5', ?, ?)", reign)
    for ry, n in years.items():
        conn.executemany("INSERT INTO entries (monarch_id, roll_type_id, is_canonical, regnal_year) VALUES (1, 1, 1, ?)",
                         [(ry,)] * n)
    conn.executemany("INSERT INTO entries (monarch_id, roll_type_id, is_canonical, regnal_year) VALUES (1, ?, ?, ?)",
                     [(2, 1, 1), (1, 0, 1), (1, 1, None)])
    return conn


def confirmations(counts: dict, roll="patent"):
    return [{"king": "hen5", "regnal_year": str(ry), "roll": roll} for ry, c in counts.items() for _ in range(c)]


def test_the_rush_counts_canonical_patent_entries_by_regnal_year():
    conn = corpus({1: 100, 2: 100})
    rows = confirmations({1: 30, 2: 6}) + confirmations({1: 9}, roll="close") + [{"king": "hen5", "regnal_year": "",
                                                                                   "roll": "patent"}]
    assert cs.rush(conn, rows) == {("hen5", 1): (30, 100), ("hen5", 2): (6, 100)}


def test_a_reign_has_the_regnal_years_its_days_give():
    conn = corpus({})
    conn.executemany("INSERT INTO monarchs (short_code, reign_start, reign_end) VALUES (?, ?, ?)",
                     [("ric3", "1483-06-26", "1485-08-22"), ("edw3", "1327-01-25", "1377-06-21")])
    assert cs.regnal_years(conn) == {"hen5": 10, "ric3": 3, "edw3": 51}


def test_the_first_year_is_set_against_the_years_the_reign_had():
    per = {("hen5", 1): (30, 100), ("hen5", 2): (54, 900), ("hen5", 14): (10, 10), ("hen5", 0): (5, 5)}
    assert cs.first_year_rates(per, "hen5", 10) == (300.0, 60.0)
    assert cs.first_year_rates(per, "edw3", 51) == (None, None)


def test_the_rush_draws_and_compares_only_years_the_reign_had():
    years = {ry: 100 for ry in range(1, 10)} | {10: 40, 14: 10}
    conn = corpus(years)
    rows = confirmations({1: 30, **{ry: 7 for ry in range(2, 10)}, 14: 10})
    html = cv.rush(conn, rows)
    assert "year 1 ×4.5" in html                 # 300 per 1,000 against 56 in 840; with year 14's 10 in 10, ×3.9
    assert len(re.findall(r'<rect class="r[1n]"', html)) == 9             # year 10 too few, year 14 past the reign
    assert html.count('class="r1"') == 1
    assert "1 years with fewer than 50 entries are left out" in html
