"""`scripts/prices_everything.py`: every priced act in the calendars, sorted both ways.

A first sort by rules (11 November 2026). These hold its kinds, its units and
its reasons for reading a sum as no price, on the shapes the inventory met."""
import csv
import os

import pytest

from scripts import everything_view as ev
from scripts import prices_everything as pe


def test_money_the_king_takes_gives_and_what_subjects_owe_each_other():
    assert pe.kind_of("Licence for the alienation in mortmain by John de Bek to the prior of Ely of a messuage. By fine of 5 marks.") \
        == ("takes", "mortmain licence")
    assert pe.kind_of("Grant for life to Thomas de Lucy, king's yeoman, of 20 marks yearly at the Exchequer.") \
        == ("gives", "an annuity or pension")
    assert pe.kind_of("Order to pay to John Bluet 40s. for his expenses.") == ("gives", "an order to pay")
    assert pe.kind_of("John de Brok acknowledges that he owes to William de Hampton 20 marks; to be levied of his lands.") \
        == ("between", "a private debt (recognisance)")
    assert pe.kind_of("Ralph de Boys acknowledges that he owes to the king 100 marks.")[0] == "takes"
    assert pe.kind_of("Commission of oyer and terminer to John de Stonore. By fine of 1 mark.") == ("takes", "a commission (its fee)")


def test_a_sum_with_a_printed_fraction_keeps_its_kind():
    # A wage put as printed ("1½d.", read "14d.") is a wage still, and an annuity of 5½ marks an annuity.
    assert pe.kind_of("Appointment of Hugh Pope as keeper of the gate, taking 1½d. a day.") == ("gives", "wages, by the day")
    assert pe.kind_of("Grant for life to Ellen Brok of 5½ marks yearly at the Exchequer.") \
        == ("gives", "an annuity or pension")
    assert pe.amount("Appointment of Hugh Pope as keeper of the gate, taking 1½d. a day.", "gives") == (2, "a day")


def test_a_sum_is_paid_once_a_day_or_a_year():
    assert pe.amount("Appointment of John Bray as keeper of the park, taking 3d. a day for his wages.", "gives") == (3, "a day")
    assert pe.amount("Grant for life to John Hert of 10l. yearly at the Exchequer.", "gives") == (2400, "a year")
    assert pe.amount("Order to pay to the merchants of Lucca 500 marks lent to the king.", "gives") == (80000, "once")


def test_why_a_sum_is_no_price():
    assert pe.why_not("Licence for the alienation in mortmain of land to the value of 10 marks yearly.") == "the value or rent of land"
    assert pe.why_not("Grant to John of a rent of 2s. from a messuage in York.") in ("under 3s. 4d.", "the value or rent of land")
    assert pe.why_not("Mandate to the seneschal of Gascony touching 100l. of tours due from the merchants.") == \
        "a wage by the day, foreign money or a debt still owed"
    assert pe.why_not("A mandate with no money in it.") == "no sum"


def test_a_row_draws_its_median_by_50_years_only_with_two_points():
    assert ev.spark({"1300": 5.0}, 0.01, 1000) == ""
    line = ev.spark({"1300": 5.0, "1350": 3.0}, 0.01, 1000)
    assert line.startswith("<svg") and "1300–1349: 5" in line


# Every sum has a role (11 November 2026: "how are we deciding what is priced?"). Each text is a calendar's, read.
def role(text: str, way: str = "?") -> str:
    from scripts import ward_marriage_prices as wmp
    t = wmp.ocr_money(text)
    return pe.role_of(t, next(wmp.SUM.finditer(t)), way)


def test_each_role_from_the_words_around_its_sum():
    cases = (
        ("Pardon to Robert Hayward for not appearing to answer Thomas Wodehill touching a debt of 40s. Essex.", pe.LAW),
        ("Memorandum of a mainprise under a pain of 100l., made in chancery 11 July.", pe.PENALTY),
        ("the custom and subsidy of wools, hides and woolfells, to wit, on each sack of wool 49s. from denizens", pe.RATE),
        ("lands to the value of 20 marks yearly, provided that he answer for any surplus", pe.VALUE),
        ("held of the prior of Malton by the service of 6s. 8d. yearly for all service", pe.VALUE),
        ("repayment of 7,000 marks which he has lent to the king, grants that", pe.LOAN),
        ("Order to cause Roger de Molis to be acquitted of 35l. 2s. 6d. exacted from him by summons of the exchequer.", pe.DEBT_KING),
        ("Pardon to John Haclut of 12l. required from him by summons of the Exchequer.", pe.DEBT_KING),
        ("John de Brok acknowledges that he owes to William de Hampton 20 marks; to be levied of his lands.", pe.DEBT_SUBJECTS),
        ("Order to acquit Master Berard of 100s. in which he was amerced before the justices.", pe.FINE),
        ("to hold the same for five years, rendering 50 marks yearly at the Exchequer by equal portions", pe.RENDER),
        ("Liberate to John de Avennes without delay 100l. for Easter term", pe.PAYMENT),
        ("allocate to the sheriff, in the issues of those counties, 100 marks paid in the wardrobe to Peter", pe.MOVED),
        ("as above [p. 361l.], Richard having done fealty.", pe.NOT_MONEY),
        ("persons who have not appeared. By K. MEMBRANE 28d.", pe.NOT_MONEY),
    )
    for text, want in cases:
        assert role(text) == want, (text[:60], role(text))


def test_a_price_word_beats_where_it_was_paid_and_arrears_of_a_fee_are_paid_out():
    assert role("Pardon, for 50 marks to be paid at the Exchequer by William", "takes") == pe.PRICE_TO_KING
    assert role("Inberate to the said Thomas 575 marks arrears of his yearly fee of 500 marks.") == pe.PAYMENT
    assert role("out of 200l. arrears of the said farm now required of him") == pe.DEBT_KING


BARE_FOR = "Order to cause the land to be delivered to John de Ty for 40s. as agreed between him and the said William."


def test_in_an_act_of_no_named_kind_a_bare_for_is_no_price():
    assert pe.kind_of(BARE_FOR)[0] == "?"
    assert role(BARE_FOR, "?") == pe.UNREAD
    assert entry(BARE_FOR)[0] is None
    assert role("committed to the prior and convent for paying 600 marks to the king", "?") == pe.PRICE_TO_KING


def test_the_scans_four_mark_is_half_a_mark():
    from scripts import ward_marriage_prices as wmp
    t = "By p.s. and for 4 mark paid in the hanaper."
    m = next(wmp.SUM.finditer(t))
    assert pe.half_mark(m, wmp.pence(m.group(0))) == 80
    t = "for 4 marks paid in the hanaper."
    m = next(wmp.SUM.finditer(t))
    assert pe.half_mark(m, wmp.pence(m.group(0))) == 640


def entry(text: str) -> tuple:
    from scripts import ward_marriage_prices as wmp
    t = wmp.ocr_money(text)
    return pe.priced(t, *pe.kind_of(t))


def test_the_sum_a_kind_reads_is_asked_its_own_role():
    # An order to pay in an act of no named kind is the king paying, not a price.
    assert entry("To the sheriff of Oxford. Contrabreve to pay 30 marks without delay to the king's knight William.")[2] \
        == pe.PAYMENT
    # Money a Jew paid into the wardrobe is no payment by the king.
    assert entry("The like for Abraham son of Muriel, a Jew of London, for 60l. paid into the wardrobe to Brother Geoffrey.")[2] \
        != pe.PAYMENT
    # A mortmain licence's fine is a price; the lands' value beside it is not.
    assert entry("Licence for the alienation in mortmain by John de Bek to the prior of Ely of a messuage to the value of "
                 "10 marks yearly. By fine of 5 marks.")[:3] == (5 * 160, "once", pe.PRICE_TO_KING)
    # Sums that are all references are no money.
    assert entry("Confirmation of the grant as above [p. 361l.].")[2] in (pe.NOT_MONEY, pe.UNREAD)


def test_a_debt_with_no_suit_about_it_is_no_sum_sued_for():
    assert role("Order to pay to the merchants of Lucca the debt of 100l. which the king owes them.", "gives") != pe.LAW


# The owner, 11 November 2026: "dropdowns explaining how we generated all of this for each category", "this needs to
# be scholarly". A role or a kind shown with no definition fails here.
UNSORTED_KINDS = {"other", "an order, other", "a grant, other", "a memorandum or acquittance"}


def test_every_role_and_every_kind_with_a_page_is_defined():
    from scripts import everything_view as v
    from scripts import price_kind_pages as kp
    every_role = set(pe.PRICED_ROLES) | {pe.VALUE, pe.RATE, pe.LAW, pe.PENALTY, pe.MOVED, pe.NOT_MONEY, pe.UNREAD, pe.RECITED}
    assert every_role <= set(v.ROLE_DEFS)
    named = {k for k, _ in __import__("scripts.what_the_rolls_price", fromlist=["KINDS"]).KINDS} \
        | {k for k, _ in pe.GIVES} | {k for k, _ in pe.TAKES_TOO} | {k for k, _ in pe.BETWEEN}
    undefined = named - set(kp.NOTES) - set(kp.OWN_PAGE) - UNSORTED_KINDS
    # Kinds too small for a page of their own may lack a note; every kind with one has it.
    assert not undefined & {"mortmain licence", "an annuity or pension", "wages, by the day", "a private debt (recognisance)"}


def kind_rows(n: int = 120) -> list:
    rows = []
    for i in range(n):
        rows.append({"slug": f"patent-x-{i:05d}", "year": str(1300 + i), "roll": "patent", "way": "takes",
                     "kind": "mortmain licence", "pence": str(160 * (1 + i % 7)), "unit": "once", "role": pe.PRICE_TO_KING,
                     "other_pence": "", "other_unit": "", "words": "Licence for the alienation in mortmain by John de Bek"})
        rows.append({"slug": f"patent-y-{i:05d}", "year": str(1300 + i), "roll": "patent", "way": "takes",
                     "kind": "mortmain licence", "pence": "", "unit": "", "role": pe.VALUE, "other_pence": str(240 * (1 + i % 5)),
                     "other_unit": "a year", "words": "Licence for the alienation in mortmain of land to the value of 5l. yearly"})
    return rows


def test_a_kind_page_says_what_the_act_was_and_how_it_was_made():
    import random
    from scripts import price_kind_pages as kp
    page = kp.page("mortmain licence", "takes", kind_rows(), {}, random.Random(1))
    assert "Statute of Mortmain" in page and "Further reading" in page
    assert '<details class="how"><summary>How this was made</summary>' in page and "<code>mortmain" in page
    assert "What was given: the yearly value of the gifts" in page and "read the entry before quoting one" in page
    assert "Read by hand" in page and "Each act once" in page and "set aside for the entry it copies" in page
    assert kp.page("mortmain licence", "takes", kind_rows(40), {}, random.Random(1)) is None


def test_a_confirmation_is_priced_by_its_fee_whatever_it_opens_with():
    """10 December 2026: of the 2,853 entries the first sort filed as confirmations and priced, 889 were priced by another
    sum than their fee (746 print no fee at all), and 1,578 confirmations sat in other kinds, their fee counted as
    a market's or a mortmain licence's price. A confirmation has one reader, scripts/confirmation_prices.py."""
    market = ("Inspeximus and confirmation, in favour of Ralph Tyle and Alice his wife, of a charter granting to Henry de "
              "Enefeld a weekly market and a yearly fair at his manor. For ½ mark paid in the hanaper.")
    way, kind = pe.kind_of(market)
    assert pe.kind_and_price(market, way, kind, 80) == ("takes", pe.CONFIRMATION, 80, "once", pe.PRICE_TO_KING, None)
    recited = ("Inspeximus and confirmation to John Archer of letters patent dated 20 August, 9 Richard II, granting to "
               "him for life 6d. daily.")
    way, kind = pe.kind_of(recited)
    assert pe.kind_and_price(recited, way, kind, None) == ("takes", pe.CONFIRMATION, None, "", pe.RECITED, None)
    reference = ("Inspeximus and confirmation to Robert Tyntour of letters patent dated 3 November, 4 Henry IV [Calendar, "
                 "1401-1405, p. 167l.]; so that he be not retained with anyone else.")
    way, kind = pe.kind_of(reference)
    assert pe.kind_and_price(reference, way, kind, None)[4] == pe.NOT_MONEY     # an editor's page, as before
    lost = "Inspeximus and confirmation to Thomas Plomer of letters patent. By p.s. and for mark paid in the hanaper."
    way, kind = pe.kind_of(lost)
    assert pe.kind_and_price(lost, way, kind, 80)[2] == 80               # the fee its reader reads where the scan lost ½
    licence = "Licence, for 10 marks paid to the king, for Henry de Enefeld to hold a weekly market at his manor."
    way, kind = pe.kind_of(licence)
    assert pe.kind_and_price(licence, way, kind, pe.NOT_A_CONFIRMATION) == (way, kind, *pe.priced(licence, way, kind))
    assert pe.kind_and_price("A charter of no money.", "?", "other", pe.NOT_A_CONFIRMATION) is None


LIKE_HARE = ("The like, in favour of John Hare, of letters patent, dated 6 May, 40 Edward III., being a like grant to him "
             "of 5 marks yearly. By p.s.")


LIKE_YORK = ("The like of letters patent of Alexander, archbishop of York, dated 16 May, 1384, being a manumission of "
             "William son of Ralph Canon, chaplain. By p.s. and for 4 mark paid in the hanaper.")


def test_a_page_kind_the_inventory_lacks_is_an_error_not_a_quiet_miss():
    kinds = [{"kind": pe.CONFIRMATION, "priced": 1}, {"kind": "other", "priced": 2}]
    ev.apply_own_rows(kinds, {pe.CONFIRMATION: {"priced": 9}})
    assert [d["priced"] for d in kinds] == [9, 2]
    with pytest.raises(ValueError, match="no inventory kind"):
        ev.apply_own_rows(kinds, {"a kind renamed": {"priced": 5}})


def test_a_confirmation_its_readers_search_missed_is_priced_by_that_reader():
    """10 December 2026: 166 acts the inventory files as confirmations, 157 of them "The like" after one, were never read
    by the confirmation reader, whose search refuses "The like"; the inventory priced 109 of them by its own rules, most
    by a sum the confirmed letters grant ("being a like grant to him of 5 marks yearly"). Asked, the reader reads a fine
    where one is printed, and none where the sum is the letters'."""
    assert pe.reader_fee("patent-x-1", LIKE_HARE, []) is None
    assert pe.reader_fee("patent-x-2", LIKE_YORK, []) == 80                     # the ½ read as 4, as its reader reads it
    glued = ("Confirmationto William Bamesey, on the surrender of letters patent dated 2 October, 4 Henry IV, of a grant "
             "to him of 20 marks yearly. ByK. & for 20s. paid in the hanaper.")
    assert pe.reader_fee("patent-x-3", glued, []) == 240


def test_the_inventory_asks_the_fee_ledger_of_every_entry(monkeypatch):
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE roll_types (id INTEGER, code TEXT); INSERT INTO roll_types VALUES (1, 'patent');"
        "CREATE TABLE volumes (id INTEGER, volume_code TEXT); INSERT INTO volumes VALUES (1, 'v');"
        "CREATE TABLE entries (id INTEGER, slug TEXT, year INTEGER, roll_type_id INTEGER, entry_text TEXT,"
        " volume_id INTEGER, entry_order INTEGER, is_canonical INTEGER);"
        "CREATE TABLE monarchs (short_code TEXT, reign_start TEXT, reign_end TEXT)")
    market = ("Inspeximus and confirmation, in favour of Ralph Tyle, of a charter granting to Henry de Enefeld a weekly "
              "market at his manor, rendering yearly 2 marks. For ½ mark paid in the hanaper.")
    licence = "Licence, for 10 marks paid to the king, for Henry de Enefeld to hold a weekly market at his manor."
    conn.executemany("INSERT INTO entries VALUES (?, ?, 1300, 1, ?, 1, ?, 1)",
                     [(1, "patent-v-1", market, 1), (3, "patent-v-like", LIKE_HARE, 2), (4, "patent-v-york", LIKE_YORK, 3),
                      (2, "patent-v-2", licence, 4)])
    monkeypatch.setattr(pe, "confirmations", lambda: {"patent-v-1": 80})
    monkeypatch.setattr(pe.pc, "scan_pairs", lambda: {})
    monkeypatch.setattr(pe.pc, "places", lambda conn, twice: {})
    monkeypatch.setattr(pe.pc, "rare_persons", lambda conn: {})
    rows, _, _ = pe.collect(conn)
    got = {r["slug"]: (r["kind"], r["pence"], r["role"]) for r in rows}
    assert got["patent-v-1"][:2] == (pe.CONFIRMATION, 80)
    # The likes of the act above, which the ledger never read: priced by its reader, never by the letters' annuity.
    assert got["patent-v-like"] == (pe.CONFIRMATION, "", pe.RECITED)
    assert got["patent-v-york"] == (pe.CONFIRMATION, 80, pe.PRICE_TO_KING)
    assert got["patent-v-2"][0] != pe.CONFIRMATION and got["patent-v-2"][1] == 1600


def test_the_inventory_prices_each_confirmation_as_its_reader_does():
    """The inventory is built from the fee ledger; run apart, the two disagree, and nothing else would say so."""
    if not os.path.exists(pe.CSV_OUT):
        pytest.skip("no inventory here: python3 scripts/prices_everything.py --db data/rolls_current.db builds it")
    fees = pe.confirmations()
    with open(pe.CSV_OUT, encoding="utf-8") as fh:
        inv = {r["slug"]: r for r in csv.DictReader(fh)}
    both = [s for s in fees if s in inv]
    assert len(both) > 1000, f"only {len(both)} confirmations in the inventory"
    wrong = [s for s in both if inv[s]["kind"] != pe.CONFIRMATION or (int(inv[s]["pence"]) if inv[s]["pence"] else None) != fees[s]]
    assert not wrong, (len(wrong), wrong[:5], "rebuild: confirmation_prices.py, then prices_everything.py")
    # A confirmation the ledger lacks is priced, if at all, by its reader: a fee, paid to the king, once.
    unread = [r for s, r in inv.items() if r["kind"] == pe.CONFIRMATION and s not in fees and r["pence"]]
    odd = [r["slug"] for r in unread if (r["role"], r["unit"]) != (pe.PRICE_TO_KING, "once")]
    assert not odd, (len(odd), odd[:5], "rebuild: prices_everything.py prices these by the confirmation reader")


def test_a_kind_with_a_page_of_its_own_is_counted_as_that_page_counts_it():
    series = [{"y": 1300 + i, "m": float(i + 1), "slug": f"s{i}", "year": str(1300 + i)} for i in range(9)]
    d = ev.own_row(12, series)
    whole = ev.wv.stats([r["m"] for r in series])
    assert (d["entries"], d["priced"], d["n"], d["median"], d["q1"], d["q3"]) == (12, 9, 9, 5.0, whole["q1"], whole["q3"])
    assert d["by_50_years"] == {"1300": 5.0} and len(d["sample"]) == 3


def test_the_everything_page_gives_wards_and_confirmations_their_own_pages_figures(tmp_path, monkeypatch):
    """10 December 2026: the first sort gave confirmations a median of 2 marks, and 60 and 90 marks in 1200-99, from
    sums the confirmed grants recite; the confirmation page, linked from that row, says 1.5 marks, the hanaper fee."""
    from scripts import confirmation_view as cv
    from scripts import everything_view as v
    monkeypatch.setattr(v.kp, "pages", lambda: [])
    out = tmp_path / "e.html"
    monkeypatch.setattr("sys.argv", ["everything_view.py", "--out", str(out)])
    v.main()
    page = out.read_text(encoding="utf-8")
    for link, (_, series) in (("price-of-a-confirmation.html", cv.load()), ("price-of-a-person.html", v.wv.load())):
        row = page[page.index(f'<a href="{link}">'):].split("</tr>")[0]
        s = v.wv.stats([r["m"] for r in series])
        assert f'<td class="n">{len(series):,}</td>' in row and f'<td class="n">{v.wv.num(s["median"])}</td>' in row, row


def test_the_everything_page_says_what_priced_means(tmp_path, monkeypatch):
    from scripts import everything_view as v
    monkeypatch.setattr(v.kp, "pages", lambda: [])
    out = tmp_path / "e.html"
    monkeypatch.setattr("sys.argv", ["everything_view.py", "--out", str(out)])
    v.main()
    page = out.read_text(encoding="utf-8")
    assert 'What "priced" means' in page and "a sum the act itself pays, owes or charges" in page
    assert page.count('<td data-l="Read by hand">') >= 10 and "How this was made" in page
