"""`scripts/price_copies.py`: one act the inventory holds twice is one sum.

The 25 kind pages priced an act twice where the corpus holds it twice (18
November 2026): 1,817 priced rows sat in a second scan of a book the ledger
pairs, and a grant on the Patent Roll stood beside the order to pay it on the
Close Roll. These hold the two rules, what each refuses, which row is counted,
and that the summary and the pages count each act once."""
import sqlite3

from scripts import price_copies as pc
from scripts import price_kind_pages as kp
from scripts import prices_everything as pe

KEPT, SECOND = "close/ia_kept", "close/ia_second"
PAIRS = {SECOND: KEPT}
LATIMER = ("John le Latimer, knight, acknowledges that he owes to Peter de Sancto Johanne 50 marks; to be levied, in default "
           "of payment, of his lands and chattels in co. Surrey.")
LATIMER_AGAIN = ("_ John Je Latimer, knight, acknowledges that he owes to Peter de Sancto Johanne 50 marks; to be levied, in "
                 "default of payment, of his lands and chattels in co, Surrey.")
ATON = ("Gilbert de Aton, lord of Bardelby, acknowledges that he owes to Bartholomew de Badelesmere 50 marks; to be levied, "
        "in default of payment, of his lands and chattels in co. York.")
TERM = ("To the sheriffs of London. Order to pay to the said earl or to his attorney 50 marks for Michaelmas term last, in "
        "accordance with the king's grant to him of 100 marks, to be received yearly of the ferm of that city.")


def row(slug, roll="close", year="1332", kind="a private debt (recognisance)", way="between", pence="8000", unit="once"):
    return {"slug": slug, "year": year, "roll": roll, "way": way, "kind": kind, "pence": pence, "unit": unit,
            "role": pe.DEBT_SUBJECTS, "other_pence": "", "other_unit": "", "words": ""}


def at(volume, text="", page=581, place=0.5, persons=()):
    return pc.Where(volume, page, place, pe.around(text, 8000) if text else [], frozenset(persons))


def test_the_letters_compared_are_those_around_the_sum_the_inventory_prices():
    t = "Licence for John de Bek to enfeoff the prior of a messuage. For 4 mark paid in the hanaper."
    assert pe.around(t, 80) and pe.around(t, 80)[0].endswith("markpaidinthehanaper") and pe.around(t, 640) == []


def test_a_second_scan_of_one_book_is_counted_once():
    rows = [row("close-ia_kept-01"), row("close-ia_second-01")]
    where = {"close-ia_kept-01": at(KEPT, LATIMER), "close-ia_second-01": at(SECOND, LATIMER_AGAIN, place=0.51)}
    made = pc.count_once(rows, where, PAIRS)
    assert rows[1]["copy_of"] == "close-ia_kept-01" and rows[1]["copy_how"] == pc.SECOND_SCAN
    assert rows[0]["copy_of"] == "" and made == {pc.SECOND_SCAN: 1}


def test_two_acts_of_one_formula_and_sum_are_two():
    rows = [row("close-ia_kept-01"), row("close-ia_second-01")]
    where = {"close-ia_kept-01": at(KEPT, LATIMER), "close-ia_second-01": at(SECOND, ATON)}
    pc.count_once(rows, where, PAIRS)
    assert rows[1]["copy_of"] == ""


def test_an_order_repeated_next_term_is_not_its_copy():
    """Word for word, a year on, a fifth of the book away: another payment."""
    rows = [row("close-ia_kept-01"), row("close-ia_second-01", year="1333")]
    where = {"close-ia_kept-01": at(KEPT, TERM, page=447, place=0.30), "close-ia_second-01": at(SECOND, TERM, page=576, place=0.50)}
    pc.count_once(rows, where, PAIRS)
    assert rows[1]["copy_of"] == ""


def copies_on_pages(second_pages, kept_pages, far=None):
    """Ten copies one book's two scans number alike (or not), and one far pair whose words agree."""
    rows, where = [], {}
    for i, (sp, kp_) in enumerate(zip(second_pages, kept_pages)):
        text = LATIMER.replace("50 marks", f"{50 + i} marks")
        for vol, page, tag in ((KEPT, kp_, "kept"), (SECOND, sp, "second")):
            slug = f"close-ia_{tag}-{i:02d}"
            rows.append(row(slug, pence=str((50 + i) * 160)))
            where[slug] = pc.Where(vol, page, 0.05 + i / 20, pe.around(text, (50 + i) * 160), frozenset())
    if far:
        for vol, page, place, tag in ((KEPT, far[0], 0.70, "kept"), (SECOND, far[1], 0.71, "second")):
            slug = f"close-ia_{tag}-far"
            rows.append(row(slug))
            where[slug] = pc.Where(vol, page, place, pe.around(TERM, 8000), frozenset())
    return rows, where


def test_where_two_scans_number_pages_alike_a_copy_sits_within_four_pages():
    rows, where = copies_on_pages(range(100, 110), range(100, 110), far=(440, 576))
    pc.count_once(rows, where, PAIRS)
    assert sum(1 for r in rows if r["copy_of"]) == 10
    assert next(r for r in rows if r["slug"] == "close-ia_second-far")["copy_of"] == ""


def test_where_a_scan_numbers_its_pages_wrongly_its_place_in_the_book_decides():
    rows, where = copies_on_pages([7, 911, 52, 640, 3, 288, 75, 402, 19, 830], range(100, 110), far=(440, 576))
    pc.count_once(rows, where, PAIRS)
    assert sum(1 for r in rows if r["copy_of"]) == 11


def wages(slug, roll, year="1388", persons=(7,)):
    return row(slug, roll=roll, year=year, kind="wages, by the day", way="gives", pence="3", unit="a day"), \
        pc.Where(f"{roll}/ia_x", None, None, [], frozenset(persons))


def test_a_grant_and_the_order_to_pay_it_are_one_payment():
    (g, wg), (o, wo) = wages("patent-ia_x-01", "patent"), wages("close-ia_x-01", "close")
    pc.count_once([o, g], {g["slug"]: wg, o["slug"]: wo}, {})
    assert o["copy_of"] == g["slug"] and o["copy_how"] == pc.ANOTHER_ROLL and g["copy_of"] == ""


def test_an_act_of_no_named_kind_is_not_asked_across_rolls():
    """'The same kind' says nothing where no rule names the kind: Aymer Pauncefot's fine of 200 marks and John de
    Chelmersford's, a Fine Roll row opening with the tail of the act before it."""
    (a, wa), (b, wb) = wages("close-ia_x-01", "close"), wages("fine-ia_x-01", "fine")
    for r in (a, b):
        r["way"], r["kind"] = "?", "other"
    pc.count_once([a, b], {a["slug"]: wa, b["slug"]: wb}, {})
    assert a["copy_of"] == b["copy_of"] == ""


def test_on_one_roll_a_shared_person_is_no_witness():
    (a, wa), (b, wb) = wages("close-ia_x-01", "close"), wages("close-ia_x-02", "close")
    pc.count_once([a, b], {a["slug"]: wa, b["slug"]: wb}, {})
    assert a["copy_of"] == b["copy_of"] == ""


def test_two_rolls_need_a_person_in_both_and_three_years_at_most():
    (a, wa), (b, wb) = wages("patent-ia_x-01", "patent"), wages("close-ia_x-01", "close", persons=(8,))
    pc.count_once([a, b], {a["slug"]: wa, b["slug"]: wb}, {})
    assert b["copy_of"] == ""
    (a, wa), (b, wb) = wages("patent-ia_x-01", "patent"), wages("close-ia_x-01", "close", year="1392")
    pc.count_once([a, b], {a["slug"]: wa, b["slug"]: wb}, {})
    assert b["copy_of"] == ""
    (a, wa), (b, wb) = wages("patent-ia_x-01", "patent"), wages("close-ia_x-01", "close", year="1391")
    pc.count_once([a, b], {a["slug"]: wa, b["slug"]: wb}, {})
    assert b["copy_of"] == a["slug"]


def test_a_second_scan_read_again_bridges_no_other_roll():
    """A second scan's row holding two acts took one act's sum and the other's kind and person (Keynes's 80 acres and
    William Flore's repairs at Oakham, 1373-74): read again, it is its kept twin's, and only the twin is asked."""
    order = row("close-ia_kept-01", kind="an order to pay", way="gives", pence="2400", unit="a year")
    twin = row("close-ia_second-01", kind="the king's works", way="gives", pence="2400", unit="a year")
    works = row("patent-ia_x-01", roll="patent", year="1331", kind="the king's works", way="gives", pence="2400", unit="a year")
    text = ("Order to deliver to John son and heir of Thomas de Keynes 80 acres of pasture in Cheliton, saving to the king 10l. "
            "yearly of the issues thereof taken since 13 January last.")
    where = {order["slug"]: pc.Where(KEPT, 40, 0.10, pe.around(text, 2400), frozenset()),
             twin["slug"]: pc.Where(SECOND, 40, 0.10, pe.around(text, 2400), frozenset({9})),
             works["slug"]: pc.Where("patent/ia_x", None, None, [], frozenset({9}))}
    pc.count_once([order, twin, works], where, PAIRS)
    assert twin["copy_of"] == order["slug"] and works["copy_of"] == "" and order["copy_of"] == ""


def test_the_kept_scan_is_counted_then_the_fine_roll_before_the_patent():
    # The second scan's slug sorts first, so only the rule puts the kept scan's row first.
    rows = [row("close-ia_a_second-01"), row("close-ia_kept-01")]
    pc.count_once(rows, {"close-ia_kept-01": at(KEPT, LATIMER), "close-ia_a_second-01": at(SECOND, LATIMER_AGAIN)}, PAIRS)
    assert rows[0]["copy_of"] == "close-ia_kept-01"
    (p, wp), (f, wf) = wages("patent-ia_x-01", "patent"), wages("fine-ia_x-01", "fine", year="1389")
    pc.count_once([p, f], {p["slug"]: wp, f["slug"]: wf}, {})
    assert p["copy_of"] == f["slug"]


def test_the_summary_and_a_kind_page_count_each_act_once():
    rows = [row(f"close-ia_kept-{i:03d}", year=str(1300 + i), pence=str(160 * (1 + i % 5))) for i in range(60)]
    for r in rows[:6]:
        r["copy_of"], r["copy_how"] = rows[-1]["slug"], pc.ANOTHER_ROLL
    for r in rows[6:]:
        r.setdefault("copy_of", ""), r.setdefault("copy_how", "")
    s = pe.summarise(rows)
    k = next(d for d in s["kinds"] if d["kind"] == "a private debt (recognisance)")
    assert (k["priced"], k["copies"], s["priced"], s["copies"]) == (54, 6, 54, {pc.ANOTHER_ROLL: 6})
    assert len(kp.points(rows, "once", {})) == 54
    said = " ".join(kp.how("a private debt (recognisance)", "between", rows, "once", []).split())
    assert "0 priced entries here are a second scan" in said and "and 6 the act on another roll" in said


def test_the_ledger_pairs_decided_and_proposed_scans_alike(tmp_path):
    p = tmp_path / "scan_duplicates.csv"
    p.write_text("roll,volume,identifier,over,status\n"
                 "close,x,close/ia_a2,close/ia_a,connect\n"
                 "patent,x,patent/ia_b2,patent/ia_b,proposed\n"
                 "patent,x,patent/ia_c,,proposed\n"
                 "patent,x,patent/ia_d2,patent/ia_d,rejected\n", encoding="utf-8")
    assert pc.scan_pairs(str(p)) == {"close/ia_a2": "close/ia_a", "patent/ia_b2": "patent/ia_b"}


def corpus():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row      # as etl.db.connect hands rows back
    c.executescript("""
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
        CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT, volume_id INTEGER, entry_order INTEGER,
                              page_number INTEGER, is_canonical INTEGER);
        CREATE TABLE persons (id INTEGER PRIMARY KEY, entry_count INTEGER);
        CREATE TABLE entry_persons (id INTEGER PRIMARY KEY, entry_id INTEGER, person_id INTEGER);
        INSERT INTO volumes VALUES (1, 'close/ia_second');
        INSERT INTO entries VALUES (1, 's-1', 1, 1, 10, 0), (2, 's-2', 1, 2, 11, 0), (3, 's-3', 1, 3, 12, 1);
        INSERT INTO persons VALUES (7, 50), (8, 51);
        INSERT INTO entry_persons VALUES (1, 3, 7), (2, 3, 8);""")
    return c


def test_a_place_is_counted_over_every_entry_of_the_book():
    """A second scan's canonical rows are the few its twin could not take: only the whole volume places them."""
    assert pc.places(corpus(), ["close/ia_second"]) == {"s-1": (10, 0.0), "s-2": (11, 0.5), "s-3": (12, 1.0)}


def test_a_rarely_named_person_is_one_named_in_fifty_entries_or_fewer():
    assert pc.rare_persons(corpus()) == {3: frozenset({7})}
