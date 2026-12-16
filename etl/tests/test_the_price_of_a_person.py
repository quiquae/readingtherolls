"""The reader of `scripts/ward_marriage_prices.py`, on entries that once misled it.

Each text is the calendar's own (10 November 2026). A wrong price here moves a
median the owner reads; a sale counted twice is a sale that did not happen."""
from scripts import ward_marriage_prices as w

STAFFORD = ("Remission, with the assent of the Council, to the earl of Stafford, who has been retained to stay with the "
            "king for life, of 1,000 of the 8,000 marks which he will pay to the king for his marriage, and grant to him "
            "that he may attermine the residue. If he die in the meantime, his heirs and executors are discharged.")


def read(text, roll="patent"):
    return w.read_entry(text, roll)


def test_an_earl_buying_his_own_marriage_is_the_dearest_marriage():
    r = read(STAFFORD)
    assert (r["what"], r["terms"], r["pence"], r["grantee"]) == ("marriage", "lump", 8000 * 160, "ward")


def test_a_licence_to_marry_whom_he_will_is_the_heirs_own_marriage():
    r = read("Licence, for 200 marks to be paid by John, son and heir of John de Odyngseles, whose marriage pertains to "
             "the king, for the said John son of John to marry whom he will of the king s peace and allegiance.", "fine")
    assert (r["what"], r["terms"], r["pence"], r["grantee"]) == ("marriage", "lump", 200 * 160, "ward")


def test_the_scans_20J_is_twenty_pounds_for_the_wardship_and_marriage():
    r = read("Grant to Walter Deverose, esquire, of the wardship and marriage of Eleanor, Agnes and Elizabeth, daughters "
             "and heirs of John Walweyn, esquire, tenant in chief, paying for the same 20J. in hand at the Receipt of the "
             "Exchequer, and finding sufficient maintenance for the said heirs.")
    assert (r["what"], r["terms"], r["pence"]) == ("both", "lump", 20 * 240)


def test_marks_of_gold_are_not_marks():
    r = read("Grant to John Maunsell, provost of Beverley, that if the king should not be able to warrant to him the "
             "wardship of the land and marriage of the heirs of Matthew Hose, which the king lately sold to him for 60 "
             "marks of gold, the king will save him harmless.")
    assert r["pence"] is None


def test_the_fee_for_confirming_anothers_sale_is_not_its_price():
    r = read("Confirmation of the sale by Queen Philippa to Joan, late the wife of Philip le Despenser, knight, of the "
             "custody of two parts of the lands late of the same Philip during the nonage of the heir, with the marriage "
             "of the heir, and so from heir to heir. By fine of 10s. paid in the hanaper.")
    assert (r["terms"], r["pence"], r["grantee"]) == ("no_figure", None, "mother")


def test_the_widow_of_the_wards_father_is_his_mother():
    r = read("Ratification of the grant which Richard de Holebrok, late steward of the king, made to Emma, late the wife "
             "of Hugh le Botiller, tenant in chief, of the custody of the land and heir of the said Hugh, with the "
             "marriage of the said heir, for a fine of 11 marks.")
    assert (r["what"], r["terms"], r["pence"], r["grantee"], r["market"]) == ("both", "lump", 11 * 160, "mother", "crown")


def test_a_marriage_covenant_between_two_men_is_not_a_wards_sale():
    r = read("Enrolment of acknowledgment of receipt by Thomas de la Dune from Sir Walter de Merton of 100 marks, in full "
             "settlement of a covenant between Walter and Thomas, concerning the marriage of Walter s niece, whom Thomas "
             "married.", "close")
    assert not r["what"]


def test_wards_still_to_fall_in_are_not_a_sale():
    r = read("Assignment to Hugh le Despenser the elder of all custodies and marriages on both sides of the Trent which "
             "are in the king s hand, or which shall first fall in, until he shall be satisfied in the sum of 2,086l. "
             "2s. 5d., in which the king is bound to him. Grant to him of the custody of the lands late of John de X, "
             "tenant in chief, with the marriage of the heir, for 200 marks.")
    assert not r["what"]


def test_a_lords_list_of_rights_is_not_a_marriage_sold():
    r = read("Grant to Richard de la Pole of the manor of Westhorp, with knights fees, advowsons, wardships, marriages, "
             "reliefs and escheats, to hold to him and his heirs.")
    assert not r["what"]


def row(slug, roll, year, pence, key, grantee, what="both"):
    return {"slug": slug, "roll": roll, "year": year, "pence": pence, "key": key, "grantee_name": grantee,
            "what": what, "terms": "lump", "words": "", "market": "crown"}


def test_one_sale_on_two_rolls_is_counted_once_and_two_buyers_are_two_sales():
    rows = [row("a", "fine", 1280, 3200, "|william|bntl", "Master Adam de Botindon"),
            row("b", "patent", 1280, 3200, "|william|bntl", "Master Adam de Botindon"),
            row("c", "fine", 1281, 3200, "|william|bntl", "William Trumwyne, knight"),
            row("d", "fine", 1283, 19200, "|oliver|langfrd", "John Biron", "wardship"),
            row("e", "patent", 1283, 19200, "|oliver|langfrd", "John Byrun"),
            row("f", "fine", 1311, 960000, "thomas|john|ap", "Ralph de Monte Hermerii"),
            row("g", "close", 1311, 960000, "|gilbert|t:glstr", "Ralph de Monte Hermerii")]
    w.collapse(rows)
    sale = {r["slug"]: r["sale"] for r in rows}
    assert sale["a"] == sale["b"] != sale["c"]
    assert sale["d"] == sale["e"]
    assert sale["f"] == sale["g"]
    assert sum(r["counted"] for r in rows) == 4
    assert next(r for r in rows if r["slug"] in "de" and r["counted"])["what"] == "both"


def test_a_price_paid_in_two_parts_is_both_parts():
    """10 December 2026: of 1,051 lump-sum sales, 6 name a sum paid in hand and another after it. Five give the total
    first and the parts after "to wit" or "viz."; one gives the parts alone and was priced by the first, 10 marks of 15."""
    parts = read("Inspeximus and confirmation of letters patent of Queen Philippa, dated at Shene, 8 October, 23 Edward "
                 "III, granting to John de Feriby of Sutton in Hatfeld, for 10 marks paid in hand and 5 marks to be paid "
                 "at her exchequer at Easter next, the custody of all lands late of Thomas de Saundeby, who held of her "
                 "in chief by knight service as of the honor of Tykhull, in the county of Nottingham, during the nonage "
                 "of William, his son and heir, with the marriage of the said heir; and so from heir to heir.")
    assert parts["pence"] == 15 * 160
    total_first = read("Commitment to William Loudesop, esquire, of the keeping of all the manors and lands late of Thomas "
                       "Wodhill, knight, to hold the same from Michaelmas next until the lawful age of Thomas the son and "
                       "heir, together with the marriage of the said heir, rendering yearly for the keeping of the said "
                       "manors and lands the extent thereof, paying 100 marks for the marriage, to wit, 50 marks in hand "
                       "and 50 marks at the feast of All Saints next, and finding fit maintenance for the heir.", "fine")
    assert total_first["pence"] == 100 * 160
    total_first_paid = read("Grant to John Wynter of the marriage of Joan, daughter and heir of Thomas Gyldesburgh, "
                            "paying 100 marks for the marriage, to wit, 50 marks paid in hand and 50 marks to be paid at "
                            "Michaelmas next.")
    assert total_first_paid["pence"] == 100 * 160
    pounds_after_marks = read("Grant to John de Feriby, for 10 marks paid in hand and 5l. to be paid at the Exchequer at "
                              "Easter next, of the custody of all lands late of Thomas de Saundeby, tenant in chief, "
                              "during the nonage of William, his son and heir, with the marriage of the said heir.")
    assert pounds_after_marks["pence"] == 10 * 160 + 5 * 240


def test_a_sale_keeps_its_name_when_an_earlier_sale_is_found():
    """A sale is named by the entry counted for it. Numbered in order of year, every later sale took a new name when
    one entry was newly dated: re-derived on 10 December 2026, 5,871 of 5,910 ledger rows moved for that alone, and a
    diff of the ledger could not show the 3 entries that really did."""
    def sales(rows):
        w.collapse(rows)
        return {r["slug"]: r["sale"] for r in rows}
    later = [row("b", "fine", 1300, 3200, "|william|bntl", "Master Adam de Botindon"),
             row("c", "patent", 1300, 3200, "|william|bntl", "Master Adam de Botindon")]
    before = sales([dict(r) for r in later])
    after = sales([row("a", "fine", 1280, 19200, "|oliver|langfrd", "John Biron")] + [dict(r) for r in later])
    assert before["b"] == before["c"] == after["b"] == after["c"]
    assert before["b"] in {"b", "c"}                          # the name of the entry the sale is counted by


def test_the_lands_county_is_the_one_after_the_lands_not_the_mainpernors():
    r = read("Commitment to William de la Pole, earl of Suffolk, by mainprise of John Stanlowe of the county of Lincoln, "
             "gentilman, and John Louthe of the county of Lincoln, gentilman, of the keeping of all the lands late of "
             "Robert Constable, late of Flaynburgh, co. York, knight, who held in chief, to hold until the full age of the "
             "heir, together with the marriage of the heir, paying 200 marks therefor.", "fine")
    assert r["county"] == "Yorkshire"


def test_a_buyers_county_is_no_witness_to_the_lands():
    r = read("Grant, for a fine of 200 marks, to Thomas Wale and Nicholaa his wife, executrix of the will of Robert de "
             "Arderne, and to Thomas Wakelyn, her co-executor, of the county of Northampton, of the wardship of the lands "
             "which Mary, late the wife of John Peyvre, tenant in chief, held in dower, with the marriage of the heir.", "fine")
    assert r["county"] == ""


def test_counties_named_without_co_are_read_and_the_first_is_kept():
    r = read("Grant, for 50 marks to be paid in two equal sums at Easter and Michaelmas by John de Preston, to him of the "
             "wardship of two-thirds of the lands and tenements in Kent and Sussex of John, son and heir of Henry "
             "Michelgrove, during his minority, together with his marriage.")
    assert r["county"] == "Kent"


def test_a_clerk_of_the_exchequer_is_a_crown_servant():
    r = read("Grant to Henry Wybbe, one of the clerks of the Exchequer, of two-thirds of a messuage, a carucate of land and "
             "6 acres of meadow in Schelve which are in the king s hand by reason of the minority of John de Schelve, son and "
             "heir of John de Schelve, to hold until the full age of the said heir, together with the heir s marriage, "
             "rendering to the king 6s. 8d. yearly for the said two-thirds, and 3s. 4d. for the marriage.", "fine")
    assert (r["grantee"], r["pence"], r["county"]) == ("crown_servant", 40, "")


def test_the_page_keeps_a_phone_at_its_width(tmp_path, monkeypatch):
    """At 390px the tables (439 to 653px) laid the page out at 674; seen in Chrome, not here.
    This holds the three things that fixed it: every table in a scroll box, the box
    positioned (its headers' absolute labels held the page at 477), long words broken."""
    from scripts import ward_marriage_view as v
    out = tmp_path / "page.html"
    monkeypatch.setattr("sys.argv", ["ward_marriage_view.py", "--out", str(out)])
    v.main()
    page = out.read_text(encoding="utf-8")
    assert page.count("<table") == page.count('<div class="tw"><table') > 5
    assert ".tw{position:relative;" in page and "overflow-wrap:break-word" in page
    # the like-for-like curve, its band and a hover target for every point of it
    assert 'id="like"' in page and 'class="band"' in page and page.count('class="hit"') == 49


def test_no_id_is_used_twice(tmp_path, monkeypatch):
    """The fee page titled a section `<h2 id="every">` and the chart's box was `id="every"`
    too, so its script bound the buttons to the heading and no click did anything; seen in
    Chrome, not here. No page may repeat an id, and no id the chart prints may be one a
    page prints around it."""
    import inspect
    import re

    from scripts import confirmation_view as cv
    from scripts import ward_marriage_view as v
    out = tmp_path / "page.html"
    monkeypatch.setattr("sys.argv", ["ward_marriage_view.py", "--out", str(out)])
    v.main()
    ids = re.findall(r'\bid="([^"]+)"', out.read_text(encoding="utf-8"))
    assert ids and len(ids) == len(set(ids))
    own = set(re.findall(r'\bid="([^"{]+)"', inspect.getsource(v.chart)))
    assert {"scatter", "dots", "tip", "data"} <= own
    assert not own & set(re.findall(r'\bid="([^"{]+)"', inspect.getsource(cv)))


def test_every_dot_carries_its_volume_reign_and_buyers():
    """The page filters the dots and draws their trend itself, so each dot must say its
    volume (the curve's band resamples volumes), its reign (the reign lines) and which
    buyer chips it answers to."""
    from scripts import ward_marriage_view as v
    _, sales = v.load()
    reign = {r["slug"]: "edw3" for r in sales}
    pts = v.ward_points(sales, reign)
    assert len(pts) == len(sales) > 800
    chips = set(v.PICKS) - {"all"}
    for p, r in zip(pts, sales):
        assert p["v"] and r["slug"].startswith(p["v"] + "-") and p["rg"] == "edw3"
        assert set(p["t"].split()) <= chips
    for key, (_, says) in v.PICKS.items():
        if key != "all":
            assert sum(key in p["t"].split() for p in pts) == sum(1 for r in sales if says(r)) > 0


# The audit of 10 November 2026: 40 sales drawn at random, the 10 dearest and the 10
# cheapest, read against their entries; 15 of the 60 carried a fault, and these are the rules.

def test_a_sum_rendered_on_named_days_is_a_price_not_a_farm():
    r = read("Commission to Richard Waldegrave of the keeping of all the lands late of Robert Cressoner, tenant in chief, "
             "during the minority of William his son and heir, with the marriage of the latter without disparagement, "
             "rendering to the king 200 marks, viz. 100 marks at Easter next, 50 marks at Michaelmas following and 50 marks "
             "at Easter following.")
    assert (r["what"], r["terms"], r["pence"]) == ("both", "lump", 200 * 160)


def test_a_sum_rendered_on_its_first_terms_and_then_yearly_is_a_farm():
    r = read("Commitment to William de Wykham of the wardship of the manor of Rokeford, late of William Botreaux, who held "
             "in chief, until the full age of the heir, rendering at the Exchequer 5 marks for Easter term last and "
             "Michaelmas term next, and thereafter 6 marks yearly by equal portions at Easter and Michaelmas.", "fine")
    assert r["terms"] == "yearly"


def test_his_next_heir_is_no_day_of_payment():
    r = read("Order to deliver to the queen a messuage held by the service of rendering to the lord of that manor for "
             "the time being 6s. for all services, and that John, son of the said Thomas, is his next heir and of the age "
             "of 14 years; and the king granted to the queen the wardship of the said messuage.", "close")
    assert r["terms"] != "lump"


def test_a_yearly_payment_said_well_before_the_sum_is_still_yearly():
    r = read("Confirmation to Guy Ferre of the custody of the manors of Brunne and Depyng, during the minority of Thomas, "
             "son and heir of John Wake, tenant in chief, subject to the yearly payment for the manor of Brunne of 101l. 15s. "
             "5d. and for that of Depyng of 306l. 18s. 10d. to the king.")
    assert r["terms"] != "lump"


def test_the_closing_hanaper_fee_is_the_letters_not_the_wards():
    r = read("Inspeximus and confirmation of letters patent granting to Richard Redman the custody of the lands late of "
             "Richard de Kirkebrid, chivaler, during the minority of his son and heir with the marriage of the latter. "
             "By p.s. and for 1 mark paid in the hanaper.")
    assert r["terms"] != "lump"


def test_a_price_paid_into_the_hanaper_in_the_grant_itself_is_a_price():
    r = read("Grant, for 40s. paid by him in the hanaper of the Chancery, to Thomas de Ellerton of the marriage of John, "
             "son and heir of William de Ellerton, tenant in chief, a minor in the king s ward.")
    assert (r["what"], r["terms"], r["pence"]) == ("marriage", "lump", 480)


def test_a_pardon_for_marrying_the_kings_ward_is_a_penalty():
    r = read("Pardon, for 200 marks paid in the hanaper, to Joan late the wife of Gerard Sothill, of her trespass in "
             "marrying Joan sister and heiress of Henry Poucher, deceased, to John son of the said Gerard; the marriage "
             "pertaining to the king by reason of the minority of the heiress.")
    assert (r["terms"], r["pence"]) == ("penalty", 200 * 160)


def test_the_widow_of_a_ward_buys_her_own_licence():
    r = read("Licence, for 40s. paid in the hanaper, for Margaret late the wife of Richard son and heir of William Gambon, "
             "tenant in chief, who died while a minor and in the king s custody, to marry whomsoever she will.")
    assert r["what"] == "widow_licence"


def test_a_sale_by_the_queen_is_a_resale_and_out_of_the_series():
    r = read("Confirmation of a sale by Margaret, queen of England, the king s consort, to John de Drokenesford, king s "
             "clerk, for 360l. of the custody, during the minority of the heirs, of the lands late of Thomas de Wodehill, "
             "tenant in chief, with the marriage of the heirs.")
    assert r["market"] == "resale"
    assert not w.in_series({**r, "marks": 540, "year": 1305, "counted": "1"})


def test_a_sale_by_him_the_escheator_is_the_kings():
    r = read("The like as last mentioned of a sale by him to Nicholas de Okham, king s clerk, for 4 marks of the marriage "
             "of John son and heir of William de Asprevill, tenant in chief.")
    assert (r["market"], r["terms"], r["pence"]) == ("crown", "lump", 640)


def test_a_grant_with_licence_to_assign_is_still_the_kings_sale():
    r = read("Grant, for a fine of 120 marks, to Matthew Bezil of the custody of the land and heirs of Roger de Norton, "
             "with the marriage of the heirs; with licence for him to assign or bequeath the same to whom he will.")
    assert (r["market"], r["terms"], r["pence"]) == ("crown", "lump", 120 * 160)


def test_a_steward_selling_for_the_king_is_the_crown():
    r = read("Appointment of John de Cobham, Hamo Hauvyn, Robert de Ludham and Master Henry de Bray to open the chests "
             "of the chirographers, and to view, make scrutiny of, and transcribe the charters, starrs and muniments "
             "therein. Pardon to William Page, keeper of Neugate gaol, for an escape. Ratification of a sale for 10l. made by "
             "Ralph de Sandwyco, king s steward, to Geoffrey de Stouhoni, cook, of the marriage of the son and heir of "
             "Walter de Aure, tenant in chief.")
    assert (r["market"], r["terms"], r["pence"]) == ("crown", "lump", 2400)


def test_a_fine_ending_the_act_before_is_not_this_acts_price():
    r = read("Licence for the alienation in mortmain by Laurence de Dunolm of a yearly rent of 20s. to a chaplain. "
             "By fine of 1 mark, Grant to Margaret de Davyntre, the king s nurse, for long service, of the custody, during "
             "minority of the heirs, of the lands of John Paynel, tenant in chief, with the marriage of the said heirs.")
    assert r["pence"] != 160


def test_two_heirs_of_two_families_for_one_price_are_a_bundle():
    r = read("Grant to Roger de Wilton of the custody during the minority of the heirs of (1) the lands in Cambok, late "
             "of Thomas de Leveresdale, who held by knight service; (2) the lands in Warthhole, late of William de "
             "Warthhole, with the marriages of the two heirs of the said Thomas and William. By fine of 20 marks.")
    assert r["bundle"] == 1


def test_paying_nothing_for_the_marriage_leaves_it_unpriced():
    r = read("Grant to the king s clerk, John de Saxton, to whom the king lately granted the wardship of two parts of the "
             "lands late of William de Stredleye, in consideration of a yearly farm of 8l. 17s. 10d. for the wardship and a "
             "payment of 40 marks for the marriage, of the wardship of the said two parts until the lawful age of Hugh, his "
             "brother and heir, together with his marriage, rendering yearly at the Exchequer 8 marks 12s. for the said "
             "wardship, and paying nothing for the marriage.", "fine")
    assert r["terms"] != "lump"


def test_a_payment_to_the_said_subject_is_no_price_to_the_king():
    r = read("Grant to Henry and others of the custody of the said William Heron and his lands during minority, with his "
             "marriage, on condition that if Richard should pay to the said Henry 500 marks at a certain day, the said "
             "Henry should enfeoff him.")
    assert r["pence"] != 500 * 160


def test_an_act_vacated_because_enrolled_again_is_a_copy():
    r = read("Grant to Andrew Lutcrell, for 100s. to be paid at the Exchequer, of the marriage of the son and heir of John "
             "Clavill, who held in chief. Vacated because otherwise below.", "fine")
    assert r["vacated"] == 1
    assert not w.in_series({**r, "marks": 7.5, "year": 1351, "counted": "1"})


def test_the_scan_drops_or_misreads_the_l_of_pounds():
    assert w.ocr_money("for 187. 4s. 4d. paid") == "for 18l. 4s. 4d. paid"
    assert w.ocr_money("paying for the marriage 107. in hand") == "paying for the marriage 10l. in hand"
    assert w.ocr_money("paying 100. in hand at the Exchequer") == "paying 100l. in hand at the Exchequer"
    assert w.ocr_money("in the year 1387. And") == "in the year 1387. And"


def test_a_price_paid_at_the_exchequer_is_the_kings_in_a_confirmation_of_anothers_grant():
    r = read("Confirmation of the grant to William de Ayremynne, king s clerk, of the custody of the lands of John de Grey, "
             "tenant in chief, by Master Adam de Orleton, king s clerk, to whom the king granted the same. Further grant to "
             "the same William de Ayremynne, in consideration of 60 marks paid by him at the Exchequer, of the custody of the "
             "same lands until the heir be of full age.")
    assert (r["market"], r["terms"], r["pence"]) == ("crown", "lump", 60 * 160)


def test_the_like_of_a_sale_by_her_is_the_queens_resale():
    r = read("The like of a sale by her to John de Drokenesford, king s clerk, for 283l. 6s. 8d. of the custody, during "
             "the minority of the heirs, of the lands late of Edward de Besill, tenant in chief, with the marriages of the heirs.")
    assert r["market"] == "resale"


def test_one_buyer_one_sum_and_a_father_a_letter_apart_is_one_sale():
    """Robert Passelewe's 400 marks for Henry de Cramniavill's heirs (1233) is read twice,
    from two scans of one volume, as Cramniavill and Crammavill: one sale, counted once."""
    def row(slug, father, key):
        return {**w.EMPTY, "slug": slug, "year": 1233, "roll": "patent", "what": "both", "terms": "lump",
                "pence": 400 * 160, "grantee_name": "Robert Passelewe", "father": father, "key": key, "words": ""}
    rows = [row("a", "Henry de Cramniavill", "|henry|kramnvl"), row("b", "Henry de Crammavill", "|henry|kramvl"),
            row("c", "Henry de Bohun", "|henry|bhn")]
    w.collapse(rows)
    assert rows[0]["sale"] == rows[1]["sale"] != rows[2]["sale"]
    assert sorted(r["counted"] for r in rows[:2]) == [0, 1]


def test_a_buyer_is_a_man_not_a_name_or_a_see():
    k = w.buyer_key
    assert k("Hugh le Despenser, the younger") == k("Hugh le Despencer") != ""
    assert k("W. bishop of Worcester") != k("A. bishop of Worcester")
    assert k("Elizabeth late the wife of John de Grey") == "" and k("the said Roger") == ""


def test_a_second_scan_of_one_book_at_the_first_scans_price_is_one_sale():
    def row(slug, pence, year, father, key, grantee):
        return {**w.EMPTY, "slug": slug, "year": year, "roll": "patent", "what": "both", "terms": "lump", "pence": pence,
                "grantee_name": grantee, "father": father, "key": key, "words": ""}
    rows = [row("patent-ia_patentrollsreig01lytegoog-1", 500 * 160, 1238, "Hugh de Gurnay", "|hugh|grn", "William de Cantilupe"),
            row("patent-ia_iowa_h3v3-1", 500 * 160, 1238, "Hugh de Gurnay", "|hugh|grn", "Robert de Gouyz"),
            row("patent-ia_iowa_h3v3-2", 300 * 160, 1238, "John Mare", "|john|mr", "Robert de Gouyz")]
    w.collapse(rows)
    assert rows[0]["sale"] == rows[1]["sale"] != rows[2]["sale"]


# 11 November 2026: of 21 counted sales to "another widow", 18 were the ward's mother. The act ties
# her late husband to the heir in its own words; the surname the family key repeats is seldom there.
def test_a_widow_whose_husbands_heir_or_lands_are_sold_is_the_mother():
    for text in (
            "Grant, for a fine of 100s., to Agnes, late the wife of Roger de Scotre, tenant in chief, of the marriage of "
            "Elizabeth his daughter and heir, a minor in the king s ward.",
            "Grant, for a fine of 50 marks, to Alice, late the wife of Henry de Dyve, tenant in chief, of the marriage of "
            "the heir of Henry and of the wardship of the lands late of Henry in Dadinton until the full age of the heir.",
            "Grant, for a fine of 70 marks, to Joan late the wife of John de Pabeham, tenant in chief, of the custody, during "
            "minority of John the heir, of two parts of her late husband s lands, with the marriage of the said heir.",
            "Appointment of Gerard Braybrok the younger, knight, and Isabella, late the wife of William de Byngham, to the "
            "custody of a messuage in Notyngham, in the king s hand by the death of Richard de Byngham, tenant in chief, and "
            "the minority of his kinsman and heir Robert son of William de Byngham, together with his marriage, paying "
            "therefor 40 marks at the Exchequer."):
        r = read(text, "fine")
        assert r["grantee"] == "mother", text[:60]
        assert r["grantee_basis"], text[:60]


def test_a_widow_remarried_is_still_the_mother():
    r = read("Commitment to William Clauxston and Eleanor his wife (late the wife of Richard the son and heir of John Darcy "
             "knight) of the keeping of all the lands late of the said John Darcy knight by reason of the minority of William "
             "Darcy the kinsman and heir of the said John; to hold the said keeping, together with the marriage of the said "
             "heir, paying for the said keeping and marriage 100 marks in hand.", "fine")
    assert (r["grantee"], r["grantee_basis"]) == ("mother", "the heir his son's")


def test_a_widow_buying_another_familys_heir_is_another_widow():
    r = read("Grant to Isabel de Hastyng, late the wife of Ralph de Monte Hermerii, for 200l. which she will pay at the "
             "Exchequer, of the wardship of the pourparty of Margery, elder sister and one of the heirs of Richard Foliot, "
             "tenant in chief, a minor in the king s ward, with her marriage.", "fine")
    assert r["grantee"] == "widow"


def test_the_earls_son_named_after_his_father_is_not_the_earl():
    # "brother and heir of Edmund son and heir of the said earl": the earl's widow is the heir's mother, not his grandmother.
    r = read("Commitment to Margaret, late the wife of Edmund, earl of Kent, tenant in chief, of the wardship of a third part "
             "of the manor of Caldecote, co. Huntingdon, until the lawful age of John, brother and heir of Edmund, son and "
             "heir of the said earl, at the rent of 102s. a year at the Exchequer.", "fine")
    assert r["grantee"] == "mother"


def test_a_jointures_heirs_of_the_husband_tie_nothing():
    assert w.widow_tie("Order to deliver to Thomas and Cassandra, his wife, late the wife of Philip le Bretun, the lands "
                       "jointly enfeoffed to them and to the heirs of Philip.", 0, "Philip le Bretun") == ("", "")


DESPENSER = ("Commitment to Elizabeth late the wife of Edward le Despenser, by mainprise of Thomas Brugge of the county of "
             "Gloucester and Henry Yakesleye of the county of Southampton, of the keeping of the manor of Bredeton, co, Wilts, "
             "which was held for . 263 life by Gilbert de Lespenser (sic), deceased, by demise of Hugh le Despenser, deceased, "
             "his brother, with reversion to Hugh and his heirs, and was charged by Hugh with a pension of 10 marks to be paid "
             "to the abbess and convent of Shaftesbury during the life of Joan le Despenser, his sister, a nun of the said "
             "house, now deceased, in aid of her sustenance, and is in the king s hand by the deaths of Gilbert and Joan and by "
             "reason of the minority of Thomas le Despenser, kinsman and heir of Hugh, to hold the same from Michaelmas last "
             "until the lawful age of Thomas, rendering 81. yearly at the Exchequer by equal portions at Easter and Michaelmas ; "
             "with clause touching maintenance of buildings ete. By bill of the treasurer.")
PEMBROKE = ("Grant to Agnes late the wife of Laurence de Hastynges, sometime ear] of Pembroke, that from 12 November, 25 Edward "
            "III, on which date the wardship of certain castles, lands, etc. of the late earl were committed on certain terms to "
            "her and John Hakeluyt, then her _ 1601. only, so long as the sustenance of the heir remains at her costs, instead "
            "of the 240/. payable under the said letters patent and the 2001. payable under later letters patent of 20 July, 29 "
            "Edward III king selling the marriage of the said heir to Agnes or any other, or of her being discharged of the "
            "sustenance of the heir, she shall be bound to answer in the wardrobe for 240/. yearly. By K.")


def test_a_pension_charged_on_the_lands_is_no_price():
    r = read(DESPENSER, "fine")
    assert r["terms"] != "lump" and (r["grantee"], r["grantee_basis"]) == ("mother", "the heir's surname")


def test_a_sum_payable_under_earlier_letters_is_no_price():
    r = read(PEMBROKE, "fine")
    assert (r["terms"], r["pence"], r["grantee"]) == ("yearly", 240 * 240, "mother")


def test_a_recited_sum_is_no_price():
    for before in ("charged with a pension of ", "and an annuity of ", "instead of the ", "Whereas the king lately sold to Roland Daneys for "):
        assert w.NOT_A_PRICE.search(before), before
    assert w.NOT_A_PRICE_AFTER.match(" payable under the said letters patent")
    assert not w.NOT_A_PRICE.search("he has made fine for ")


def test_his_daughter_and_heir_after_another_mans_name_is_not_the_widows():
    r = read("Grant to Isabel de Hastyng, late the wife of Ralph de Monte Hermerii, for 200l. which she will pay at the "
             "Exchequer, of the wardship of the lands late of Richard Foliot, tenant in chief, until the lawful age of Margery, "
             "his daughter and heir, with her marriage.", "fine")
    assert r["grantee"] == "widow"


def test_a_second_act_after_the_warrant_is_not_this_ones():
    r = read("Commitment to John Hakelut and Agnes, his wife, late the wife of Laurence de Hastynges, earl of Pembroke, of "
             "the wardship of the castle and town of Pembrok, late of the said earl, until the lawful age of the earl s "
             "heir. By K. &C. Whereas the king lately sold to Roland Daneys for 20l. the wardship of the lands late of "
             "Thomas de Basynge, together with the marriage of such heir; he has now granted the same to the said Roland "
             "for 100 marks in addition.", "fine")
    assert r["pence"] is None and r["grantee"] == "mother"


def test_a_price_paid_part_in_the_kings_debt_and_part_in_cash_is_both():
    r = read("Grant to Joan late the wife of William de Halghlee, executrix of his will, of the marriage of Hugh, son and "
             "heir of James Peverel, tenant in chief, a minor in the king s ward, for 12l. 16s. 3d. wherein the king was "
             "held to William for his wages and robes, as appears in four bills of the wardrobe delivered by her in "
             "Chancery, and for 27l. 3s. 9d. which she will pay at the Exchequer at Michaelmas next. By p.s.", "fine")
    assert (r["terms"], r["pence"], r["grantee"]) == ("lump", 40 * 240, "widow")


# 11 November 2026, the classes read by hand: a family's rank is its own, not its lord's; the sureties
# are not the buyer; a subject's receipt or bond is no crown sale.
def test_a_lords_title_is_not_the_tenants_family():
    r = read("Grant, for a fine of 40l., to Robert de Watevill of the wardship of two parts of the lands in Wrattyngge, co. "
             "Suffolk, late of Aubrey de Capeles, tenant by knight service of the inheritance of Gilbert de Clare, earl of "
             "Gloucester and Hertford, deceased, tenant in chief, of late in the king s hand, which are in the king s hand by "
             "reason of the minority of Joan, daughter and heir of the said Aubrey, to hold until her full age with her "
             "marriage. By K.", "fine")
    assert (r["pence"], r["family_rank"]) == (40 * 240, "none_stated")
    assert w.own_words("William Huggeford the younger, tenant in chief, and all lands late of Marjory late the wife of "
                       "William Huggeford, knight") .endswith("knight")


def test_the_sureties_are_not_the_buyer():
    r = read("Appointment of Henry, earl of Northumberland, for whom Robert Ogle of the county of Northumberland, knight, and "
             "John Middilton of the same, esquire, are sureties, to the custody of all the lands which have come into the king s "
             "hands by the death of Robert Conyers, during the minority of the said heir, together with the heir s marriage, "
             "paying for the marriage 330 marks.")
    assert r["grantee_name"].startswith("Henry, earl of Northumberland") and r["grantee_rank"] == "magnate"
    r = read("Appointment, by mainprise of John, lord of Beaumond, and John, lord of Cobham, of Richard Lescrope, lord of Bolton, "
             "to the custody of the lands and tenementa late of Robert Grey of Rotherfeld, from the date of his death until the "
             "majority of Joan, his daughter and heir, together with her marriage, paying 400l. at the Exchequer therefor.")
    assert r["grantee_name"].startswith("Richard Lescrope")
    # The scan can print the mainprise before the act's own word: it stays.
    r = read("by mainprise Commission, of John Fray of the county of Essex Westminster, and John Ward of the county of Warwick,"
             "to John Davys of the keepingof all lands late of Henry Ret ford, tenant in chief, during the minority of his son "
             "and heir, with the marriage of the latter without disparagement, paying to the king 200l. at Michaelmas next.")
    assert r["grantee_name"].startswith("John Davys")


def test_the_kings_knights_named_after_their_office_are_crown_servants():
    r = read("Appointment, by mainprise of William Audeleye of the county of Cambridge and Hugh Curteys of Middlesex, of the "
             "king s knights, Thomas de Percy and William Lescrope to the custody, during the minority of the heir, of the lands "
             "and tenements late of Brian de Stapilton, knight, tenant in chief, together with the marriage of the heir, "
             "rendering 400l. for the same at the Exchequer.")
    assert (r["grantee"], r["family_rank"]) == ("crown_servant", "knight")


def test_buyers_named_in_an_acquittance_a_notification_or_what_they_will_pay():
    r = read("Acquittance to Roger de Bello Campo for 100 marks paid at the king's receipt for the fine which he made for the "
             "marriages of the two daughters and heirs of Herbert de Sancto Quintino. By bill of the treasurer.")
    assert r["grantee_name"].startswith("Roger de Bello Campo") and r["bundle"] == 1
    r = read("Notification that Master Thomas de Levesham paid in the wardrobe 59l. of the fine for the wardship of two parts of "
             "the manor of Levesham until the full age of the heir of Godfrey de Melsa, tenant in chief; of which 100l. 5s. 4d. "
             "the king hereby acquits him.", "fine")
    assert r["grantee_name"].startswith("Master Thomas de Levesham")
    r = read("Commitment, by the, mainprise of William Slene. clerk, county of Lancaster, and for 120l. \\hich Katharine,late the "
             "wife ot Hugh de Swynford, knight, will pay the kingat the Exchequer,to 46 EDWARD III.—PART II. 203 1372, Membrane "
             "21—cont. the said Katharine of the keeping of two parts of the lands late of the said Hugh, who held in chief, in "
             "the king's hand by reason of the minority of Thomas, his son and heir, together with the marriage of the said Thomas.")
    assert (r["grantee"], r["pence"]) == ("mother", 120 * 240)


def test_a_licence_whose_fine_comes_first_and_the_aid_to_marry_that_is_none():
    r = read("To Walter de Gloucester, escheator beyond Trent. Order not to molest John Bleyth, son and heir of William Bleyth, "
             "a tenant in chief of the late king, concerning his marriage, as the king has given him licence, for a fine of "
             "40s., to marry where he likes.", "close")
    assert (r["what"], r["pence"], r["grantee"]) == ("marriage", 480, "ward")
    r = read("To the treasurer and barons of the exchequer. Order to acquit William de Fenes, son of Ingram de Fenes, of 32l. "
             "for five scutages, 5 marks for licence to agree, 6l. of the aid to marry the late king s daughter.", "close")
    assert r["what"] == ""


def test_a_subjects_receipt_and_a_bond_are_no_crown_sale():
    r = read("Cancelled on payment. Peter de Courtenay knight to Richard de Ponyngge, brother and heir of Thomas de Ponyngge. "
             "Receipt for 433l. 6s. 8d. in full payment for the said Richard s marriage, which the king in the third year of his "
             "reign gave to the said Peter in aid of his deliverance from prison; and licence to the said Richard to marry when "
             "and whom he shall please.", "close")
    assert r["market"] == "resale"
    r = read("Cancelled on payment. Deed of John de Vescy, witnessing that whereas the queen, the king s consort, has given to "
             "him in marriage her kinswoman, he grants that if Isabella die without an heir of her body begotten by him, he "
             "shall be bound to the queen and her heirs in 550l. to be paid after his death.", "close")
    assert r["terms"] != "lump"
    assert w.NOT_A_PRICE_AFTER.match(" of the fine for the wardship")


def test_a_request_and_the_scans_tiie_and_satisfaction_of_the_kings_debt():
    r = read("Grant to Thomas de Brokhull, at the request of the executors of the will of William de Clynton, late earl of "
             "Huntingdon, of the marriage of the heir of John de Wauton, for 20 marks.")
    assert r["grantee_rank"] == "none_stated"
    r = read("Acquittance to Constance late the wife of Richard de Tillebiry of 100 marks paid to John de London, escheator this "
             "side Trent, in part payment of a fine of 200 marks for the custody of the lands and marriage of the heirs of tiie "
             "said Richard.")
    assert (r["grantee"], r["pence"]) == ("mother", 200 * 160)
    r = read("Appointment, in full satisfaction of 427. 14s. 10d. wherein the king was bound to his yeoman Robert de Middelton by "
             "bills of his wardrobe, and for 10 marks which Robert will pay to him in the said wardrobe at Easter next, of the "
             "same Robert to have the keeping of all lands in the county of Salop late of William de la More, tenant in chief, "
             "during the nonage of John son of William son of the said William, the heir, with the marriage of the heir.")
    assert (r["terms"], r["pence"]) == ("lump", 42 * 240 + 14 * 12 + 10 + 10 * 160)


def test_each_licence_guard_alone():
    # The aid to marry the king's daughter is a feudal aid, not a licence's object.
    assert not w.LICENCE.search("pardon of 5 marks for licence, and of 6l. of the aid to marry the king s eldest daughter")
    # A licence to agree is a licence to settle a plea, whoever marries after it.
    assert not w.LICENCE.search("for licence to agree with Walter, who is to marry Joan")
    assert w.LICENCE.search("licence to the said Richard to marry when and whom he shall please")
    assert w.widow_tie("Grant to Constance late the wife of Richard de Tillebiry of the lands late of tiie said Richard", 0,
                       "Richard de Tillebiry") == ("mother", "the lands late of him")


def test_a_widows_marriage_sold_to_another_is_no_wards_sale():
    r = read("Grant, for a fine of 100 marks, to Ralph Basset of Drayton of that which pertains to the king of the marriage of "
             "Margaret, late the wife of Edmund, sometime baron of Stafford, tenant in chief, or of any fine to be made by her "
             "therefor, or of the forfeiture if she marry without licence.", "fine")
    assert (r["what"], r["pence"]) == ("widow_marriage", 100 * 160) and r["grantee"] != "ward"
    assert not w.in_series({**r, "marks": 100, "year": 1308, "counted": "1", "terms": "lump"})


def test_the_fine_she_would_make_for_her_marriage_is_not_a_ward_buying_their_own():
    r = read("Grant, for a fine of 19l., to R. elect of Dublin of that which pertains to the king of the marriage of Lucy, late "
             "the wife of Robert de la Mare, tenant in chief, or of the fine to be made by her for her marriage, or of the "
             "forfeiture pertaining to the king if she marry without the licence of the king or the said elect.", "fine")
    assert r["what"] == "widow_marriage" and r["grantee"] != "ward"


# 11 November 2026: of 10 counted sales whose buyer was "not stated", 6 were no crown sale of a ward.
def test_an_abbeys_keeping_saving_wards_and_marriages_sells_no_ward():
    r = read("Grant, for a fine of 600 marks, to the prior and convent of Rammeseye of the keeping of that abbey, void by the "
             "death of John, late abbot, from Thursday after All Saints last for twelve weeks, saving to the king knights fees "
             "and advowsons of churches, wards, reliefs and marriages; and if the voidance last longer, they shall pay.", "fine")
    assert r["what"] == ""


def test_deals_between_subjects_are_resales():
    for text in (
            "Richard son of Alan, son and heir of John son of Alan, acknowledges that he owes to R. bishop of Bath and Wells "
            "2,000 marks, for the marriage of Philip Burnel, the bishop s nephew.",
            "Acquittance of 50 marks this day received in full of 350 marks which the said Adam was bound to pay for the "
            "marriage of Thomas son and heir of John Basynge knight.",
            "Letters patent inspecting and confirming the demise by her made to the said queen of half of the marriage of "
            "Avelina her daughter, heir to William de Forz; the said 1,000l. to be paid within a month after Easter.",
            "Letters patent of the king's son Edward. Whereas Isabel, countess of Aumale, bought from the said Edward half of "
            "the marriage of Avelina her daughter, heir to William de Forz, for 1,000l. paid to him.",
            "received from Fulk de Penbrug 220 marks, due to him for the custody and marriage of the lands and heirs of Henry "
            "de Penbrug, deceased.",
            "Grant to William de Hamelton, clerk, that whereas Walter sold to William the marriage of John son and heir of "
            "Thomas de Saunton, together with the custody of the lands, for 160 marks paid to him by William beforehand."):
        assert read(text, "close")["market"] == "resale", text[:50]
    # Alexander sells for 250 what the king sold him for 125: the resale is told 230 characters after the ward.
    r = read("To Nicholas Burnel. Grant by Alexander to Henry Dyngel parson of Roppesleye, for payment of 250 marks, the marriage "
             "of Maud one of the daughters and heirs of John de Hastang tenant in chief, if unmarried, and if she be married "
             "whatever pertains to him the said Alexander for such marriage, the king on 20 August in the 47th year of his "
             "reign having by letters patent granted to the said Alexander, for payment of 125 marks at the exchequer, the "
             "marriage of the said Maud.", "close")
    assert r["market"] == "resale"


def test_another_recognisance_in_the_row_or_her_resale_leaves_a_crown_sale():
    # No act word between them, as in the row: the recognisance stands inside the window the resale is asked in.
    r = read("William son of Hugh acknowledges that he owes to Benedict de Normanton 20l.; to be levied of his lands. To the "
             "sheriff. The king has granted to Master Henry de Clif, canon of Salisbury, for a fine of 200 marks, the custody "
             "of all the lands that belonged to William Saffrey, tenant in chief, during the minority of his heir, with the "
             "marriage of the heir.", "close")
    assert r["pence"] == 200 * 160
    assert r["market"] == "crown"
    r = read("Whereas the king lately committed to Agnes late the wife of Thomas Fitz Eustace, tenant in chief, the custody "
             "during minority of the heir of two parts of the lands of the said Thomas, and granted to her the marriage of such "
             "heir for 20l. to be rendered there, and whereas Robert Parvyng has bought from her the marriage.")
    assert r["market"] == "crown"


def test_a_buyer_the_king_has_granted_to_and_an_heir_granted_his_own_marriage():
    r = read("To the barons of the exchequer. Notification that the king has granted to Geoffrey de Piccheford that he may pay "
             "the 40 marks in which he is indebted to the king for the marriage of Richard son and heir of Richard Sifrewast, "
             "tenant in chief, by ten marks yearly.", "close")
    assert r["grantee_name"].startswith("Geoffrey de Piccheford")
    r = read("To John Pokeswell escheator in Somerset. Order to give John son and heir of Adam Sabyne livery of the lands; and "
             "for 1 mark by him paid in the hanaper the king has granted to the said John his marriage and whatever may "
             "pertain to the king for the same.", "close")
    assert (r["grantee"], r["pence"]) == ("ward", 160)


def test_every_class_shown_is_defined_and_every_table_boxed_once(tmp_path, monkeypatch):
    """The owner, 11 November: "class = magnate wtf does that actually mean". A class the page shows
    with no definition, or a table in two scroll boxes, fails here."""
    from scripts import ward_marriage_view as v
    assert set(v.GRANTEE) <= set(v.GRANTEE_DEFS) and set(v.RANK) <= set(v.RANK_DEFS)
    assert all(len(d) == 3 and d[0] for d in [*v.GRANTEE_DEFS.values(), *v.RANK_DEFS.values()])
    out = tmp_path / "page.html"
    monkeypatch.setattr("sys.argv", ["ward_marriage_view.py", "--out", str(out)])
    v.main()
    page = out.read_text(encoding="utf-8")
    assert page.count('<details class="defs">') == 2 and 'class="tw"><div class="tw"' not in page
    assert "Rank stated, by period" in page and "Earl, duke or lord" in page and "Magnate" not in page
