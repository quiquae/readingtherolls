"""The reader of `scripts/raptus.py`, on entries that once misled it.

Each test is one reading found wrong while the classes were read by hand
(docs/RAPTUS_IN_THE_ROLLS_2026-11-18.md, "How it was checked"), or the case
that showed what the reader must keep."""
from scripts import raptus as rp


def test_one_raptus_read_five_ways_is_one_case_each_time():
    # the Beaumys raid of Good Friday 1347, as the Close Roll and a Fine Roll word it
    order = rp.read("To John de Dalton, knight. Order, upon pain of forfeiture, to have Margery de la Beche, without "
                    "injury to her person, before Lionel, keeper of England, as a cry has reached the king that John and "
                    "others of his confederacy have abducted by armed force the said Margery, joined in lawful wedlock "
                    "to Gerard del Isle, on the holy day of Good Friday before dawn, at her manor of Beaumes.")
    fine = rp.read("who were indicted by the king's writ before William de Thorp and his fellows, justices of oyer and "
                   "terminer, of the rape of Margery late the wife of Nicholas de la Beche, and of the death of Michael "
                   "de Ponynges 'le uncle'.")
    assert order["case"] and order["sense"] == "woman" and order["away"]
    assert fine["case"] and fine["sense"] == "woman" and fine["status"] == "widow"
    assert not fine["away"]


def test_a_crime_in_a_pardons_list_is_no_case():
    got = rp.read("Pardon to William Trotter of the county of York for all felonies committed by him, except "
                  "treasons, murder, rape and common larceny. By K.")
    assert got["case"] is False and got["senses"]["formula"] == 1


def test_the_four_pleas_of_an_irish_liberty_are_no_case():
    got = rp.read("excepting the four pleas of fire, rape, forestalling and treasure trove, and excepting also the "
                  "profit from investitures of bishoprics in that county")
    assert got["case"] is False


def test_a_rape_of_sussex_is_a_county_division():
    got = rp.read("Grant to John de Warenne of the castle and the rape of Lewes, with the knights' fees.")
    assert got["case"] is False and got["senses"]["sussex"] == 1


def test_captus_is_taken_and_not_a_misread_raptus():
    # one letter from raptus and in 1,340 entries: the first pass took 591 of them for raptus
    assert rp.family_of("captus") == (None, False)
    assert rp.family_of("eaptus") == (None, False)      # captus misread, one letter from both
    assert rp.read("Mandatum est vicecomiti quod Johannem captus et imprisonatus deliberet.") is None


def test_two_words_run_together_are_read_as_an_ocr_variant():
    got = rp.read("indicted of havingravished Joan the wife of Robert atte Welle with goods of the said Robert")
    assert got["case"] and got["approx"] and "havingravished" in got["variants"]
    assert got["goods"] and got["status"] == "wife" and not got["away"]


def test_a_name_or_an_abbreviation_is_no_ocr_slip():
    # "Rap'us" in 118 inquisitions and "Rapnor" for Radnor reached raptus by one letter until capitals were refused
    assert rp.family_of("Rap'us") == (None, False)
    assert rp.family_of("Rapnor") == (None, False)
    assert rp.family_of("rapnit") == ("latin", True)


def test_an_heir_taken_for_his_marriage_is_a_ward():
    got = rp.read("convicted at the suit of Richard le Chaucer and Mary his wife in the king's court for ravishing John "
                  "son and heir of Robert le Chaucer, whose marriage belonged to them")
    assert got["case"] and got["sense"] == "ward"


def test_timber_led_away_in_latin_is_goods():
    got = rp.read("Mandatum est vicecomiti quod non permittat maeremium aliquod abduci de bosco predicto.")
    assert got is not None and got["case"] is False


def test_an_index_page_is_no_entry():
    page = "Rape Cauardi, Eineric, vicomte de, 98. " + "Roucestre, John de la, 391. " * 20
    assert rp.read(page) is None


def test_the_victim_is_named_so_a_case_counts_once():
    got = rp.read("Pardon to Thomas de Whelesbergh for the rape of Joan late the wife of John le Hastang and the "
                  "robbery of her goods; with general pardon. By p.s.")
    assert got["victim"] == "Joan, wife of John le Hastang"
    assert rp.victim_of(" of the said Margery late the wife of Nicholas de la Beche") == \
        "Margery, wife of Nicholas de la Beche"


# Counting cases, not entries (2026-11-19): what the hand reading of the `person` rows and the away words found.

def _row(slug, year, victim="", accused="", act="pardon", roll="patent", snippet="", canonical=1, sense="woman"):
    return {"slug": slug, "year": year, "date": f"{year}-01-01", "roll": roll, "act": act, "canonical": canonical,
            "sense": sense, "victim": victim, "accused": accused, "snippet": snippet or slug,
            "_woman": rp.woman_of(victim)}


def test_a_ship_carried_away_is_no_woman():
    # 17 canonical rows held a "case" because a ship is "her" (CCR 1313-18, CPR 1313-17)
    got = rp.read("took a ship of his laden with divers goods and wares in the port of Great Yarmouth, co. Norfolk, "
                  "carried her and her cargo away, and assaulted the men and servants appointed to her custody.")
    assert got is None or got["case"] is False
    for text in ("had taken a certain great ship of Genoa, commonly called a Droumound, which had been laden in "
                 "foreign parts with wheat, wine, honey and other victuals for conveyance into the realm of England "
                 "for sale, at les Dounes by the port of Sandwich, being then under the king's protection and "
                 "safe-conduct, and carried her off to Calais",
                 "men of those parts pretending she was, broke her up and carried her off with her tackle and goods"):
        got = rp.read(text)
        assert got is None or got["case"] is False, text


def test_carried_away_his_wife_in_either_order_is_a_case():
    for text in ("Thomas Deyn and Robert Hobel by night forcibly carried away Amabilla his wife, with goods of his, "
                 "from Droslon to Karmardyn Castle, where they still detain her.",
                 "imprisoned him, took away his wife Isabella to Warwick and imprisoned her there",
                 "seized Joan the wife of Walter son of the said Hugh, and carried her off and still detaining her"):
        got = rp.read(text)
        assert got["case"] and got["sense"] == "woman", text


def test_a_relation_says_she_is_a_woman_where_her_forename_is_unknown():
    assert rp.victim_of(" of Roesia late the wife of John de Rale the younger") == "Roesia, wife of John de Rale"
    assert rp.victim_of(" of Mar- gery late the wife of Nicholas de la Beche") == "Margery, wife of Nicholas de la Beche"
    assert rp.victim_of(" of Henry, servant of John Peche") == ""


def test_a_wife_named_by_his_complaint_takes_her_husband():
    text = ("The like to Richard Talbot on complaint by Thomas ap Adam that Thomas son of Hugh de Gurney and others "
            "abducted Margery his wife at Beverstone, carried away his goods, and still withhold his wife from him.")
    first = text.index("abducted")
    assert rp.woman_of("Margery", text, first)[:2] == ("margery", "thomas")
    assert rp.woman_of("Margery", text, first)[2] == rp._surname("Thomas ap Adam")
    assert "Thomas son of Hugh de Gurney" in rp.accused_of(text, first)


def test_the_man_pardoned_is_the_accused():
    text = "Pardon to Robert Poyntell, clerk, for ravishing and abducting Parnell Vrenshe at Tyshurst."
    assert rp.accused_of(text, text.index("ravishing")) == ["Robert Poyntell"]


def test_one_woman_met_in_several_entries_is_one_case():
    rows = [_row("a", 1347, "Margery, wife of Nicholas de la Beche"),
            _row("b", 1352, "Margery, wife of Nicholas de la Beche"),
            _row("c", 1390, "Margery, wife of Nicholas de la Beche")]
    got = rp.join_cases(rows)
    assert got[0] == got[1] == "a" and got[2] == "c"      # 38 years on is another woman of that name


def test_two_joans_are_two_cases_and_two_husbands_two_women():
    rows = [_row("a", 1350, "Joan"), _row("b", 1350, "Joan"),
            _row("c", 1360, "Joan, wife of John Smyth"), _row("d", 1361, "Joan, wife of William Smyth")]
    got = rp.join_cases(rows)
    assert len(set(got)) == 4


def test_a_wife_named_only_by_her_husband_joins_his_rows():
    rows = [_row("a", 1253, "Joan, wife of John de Bathonia"), _row("b", 1254, "")]
    rows[1]["_woman"] = ("", "john", rp._surname("John de Bathonia"))
    assert len(set(rp.join_cases(rows))) == 1
    rows.append(_row("c", 1254, "Alice, wife of John de Bathonia"))
    assert len(set(rp.join_cases(rows))) == 3             # two wives named: the bare one goes with neither


def test_a_forename_and_an_accused_join_a_commission_to_its_pardon():
    rows = [_row("a", 1332, "Margery", accused="Thomas son of Hugh de Gurney", act="commission"),
            _row("b", 1334, "Margery", accused="Thomas de Gurney"),
            _row("c", 1334, "Margery", accused="John de Bello Campo")]
    got = rp.join_cases(rows)
    assert got[0] == got[1] != got[2]
    later = rows + [_row("d", 1360, "Margery", accused="Thomas de Gurney")]
    assert len(set(rp.join_cases(later))) == 3          # the same names 28 years on are another case
    s = rp.summarise([dict(r, case=c) for r, c in zip(rows, got)])
    assert s["commissions"] == 1 and s["commission_and_pardon"] == 1 and s["lags"] == [2]


def test_one_writ_read_twice_is_one_case_but_two_women_beside_each_other_are_two():
    text = ("Commission of oyer and terminer to John de Stonore on complaint by William de Sutton that Henry de "
            "Kyngeston and others broke his close at Sutton and ravished his wife")
    rows = [_row("a", 1340, snippet=text), _row("b", 1341, snippet=text + " By C.")]
    assert len(set(rp.join_cases(rows))) == 1
    rows = [_row("a", 1340, "Eleanor de Merton", snippet=text), _row("b", 1340, "Joan de Pelham", snippet=text)]
    assert len(set(rp.join_cases(rows))) == 2


def test_a_hand_reading_names_only_senses_the_reader_knows(tmp_path):
    path = tmp_path / "hand.csv"
    path.write_text("slug,sense,victim,why\na,woman,Alicia de Oxonia,her appeal\n", encoding="utf-8")
    assert rp.read_by_hand(str(path))["a"]["victim"] == "Alicia de Oxonia"
    path.write_text("slug,sense,victim,why\na,maybe,,\n", encoding="utf-8")
    import pytest
    with pytest.raises(ValueError):
        rp.read_by_hand(str(path))


def test_the_ledger_read_by_hand_holds_only_known_senses_once_each():
    got = rp.read_by_hand()
    assert len(got) >= 66
    assert all(r["sense"] in rp.CASES + rp.NO_CASE_BY_HAND for r in got.values())


def test_an_away_word_reads_what_it_takes():
    text = "the said William eloigned her from the custody of her mother and detains her"
    assert rp.object_of(text, text.index("eloigned")) == "woman"
    text = "goods forfeited to the king and eloigned the said goods and chattels"
    assert rp.object_of(text, text.index("eloigned")) == "goods"
    text = "boarded the ship, carried away the corn and salt, arrested the ship, and still detain her"
    assert rp.object_of(text, text.index("detain")) == "goods"


# The takings the away words found, given rows (2026-11-21): a case the hand read where no raptus word stands.

def _corpus(texts):
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT, language TEXT);
        CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT, year INTEGER, entry_date TEXT, page_number INTEGER,
                              entry_text TEXT, roll_type_id INTEGER, monarch_id INTEGER, volume_id INTEGER);
        INSERT INTO roll_types VALUES (1, 'close');
        INSERT INTO monarchs VALUES (1, 'edw3');
        INSERT INTO volumes VALUES (1, 'ccr2', 'en');
    """)
    for i, (slug, text) in enumerate(texts, 1):
        conn.execute("INSERT INTO entries VALUES (?, ?, 1332, '1332-05-01', 10, ?, 1, 1, 1)", (i, slug, text))
    return conn


HEIR = ("To the sheriff of Southampton. Order to take the heir of John de Warblyntone, tenant in chief, a minor in "
        "the king's wardship and whose marriage pertains to the king, as the king learns that the heir has been "
        "eloigned by certain men of that bailiwick.")
RAPE = "Pardon to John de Dalton for the rape of Margery, wife of Nicholas de Audeley, at Heleghe."


def test_a_taking_the_hand_read_in_the_away_words_has_a_row_found_by_hand(tmp_path):
    hand = tmp_path / "hand.csv"
    hand.write_text("slug,sense,victim,why\n"
                    "heir,ward,the heir of John de Warblyntone,a minor eloigned\n"
                    "goods,goods,,the same words read as no case\n", encoding="utf-8")
    conn = _corpus([("heir", HEIR), ("goods", HEIR.replace("heir has", "wool has")), ("none", "Order to pay 10l."),
                    ("rape", RAPE)])
    got = {r["slug"]: r for r in rp.survey(conn, out=None, hand=str(hand))["rows"]}
    assert set(got) == {"heir", "rape"}
    assert got["heir"]["found_by"] == "hand" and got["rape"]["found_by"] == "reader"
    assert got["heir"]["sense"] == "ward" and got["heir"]["victim"] == "the heir of John de Warblyntone"
    assert got["heir"]["words"] == "eloigned" and got["heir"]["away"] == 1 and "eloigned" in got["heir"]["snippet"]
    assert got["heir"]["estate"] == "" and got["heir"]["act"] == "order"
    assert rp.summarise(list(got.values()))["found_by"] == {"hand": 1, "reader": 1}


def test_a_case_is_found_by_hand_only_where_no_row_of_it_holds_a_raptus_word():
    rows = [_row("a", 1340, victim="Alice de Ry"), _row("b", 1341, victim="Alice de Ry")]
    rows[0]["found_by"], rows[1]["found_by"] = "hand", "reader"
    for r, c in zip(rows, rp.join_cases(rows)):
        r["case"] = c
    assert rp.summarise(rows)["found_by"] == {"reader": 1}


def test_the_ledger_read_by_hand_reads_each_row_once():
    import csv
    with open(rp.HAND, newline="", encoding="utf-8") as fh:
        slugs = [r["slug"] for r in csv.DictReader(fh)]
    assert len(slugs) == len(set(slugs)) == len(rp.read_by_hand())


def test_an_entry_is_read_by_the_away_word_that_takes_a_person_before_goods():
    text = "the goods and chattels were eloigned, and afterwards John eloigned her from the custody of her mother"
    m, took = rp.away_hit(text)
    assert took == "woman" and m.start() == text.index("eloigned her")
    assert rp.away_hit("Order to pay 10l. to the said John.") == (None, "")


def test_one_person_the_hand_described_in_two_rolls_is_one_case():
    # Mary Comyn's writ (an inquisition) and her answer in chancery (a Close Roll memorandum), both of 1314
    heiress = "the eldest daughter and co-heiress of Edmund Comyn"
    rows = [_row("writ", 1314, victim=heiress, roll="ipm", sense="ward"),
            _row("memorandum", 1314, victim=heiress, roll="close", sense="ward"),
            _row("other", 1314, victim="the heir of John de Warblyntone", roll="close", sense="ward"),
            _row("late", 1340, victim=heiress, roll="close", sense="ward")]
    got = rp.join_cases(rows)
    assert got[0] == got[1] and len(set(got)) == 3


# The taking words read by hand on 21 November 2026 (evening), in the rows no raptus word reaches: each form that
# took a person there, and the thing beside it that is no person.

def test_a_person_seized_and_carried_off_is_a_case():
    for text in ("laid violent hands on the bishop of Carlisle, who was in their company, seized and carried off "
                 "the bishop-elect of Durham, his brother, and one of the king's servants",
                 "to enquire who broke the houses of the nuns of Henynges at Henynges, seized and carried off Agnes* "
                 "Botener and committed other evils there"):
        got = rp.read(text)
        assert got and got["case"], text
    assert rp.read("to enquire who broke the houses of the nuns of Henynges, seized and carried off Agnes "
                   "Botener")["sense"] == "woman"


def test_goods_seized_and_carried_off_are_no_case():
    for text in ("divers men of the county of Southampton seized and carried away the wine, although it was not wreck",
                 "to enquire who seized and carried away divers goods of Robert Manfeld, clerk",
                 "and seized and carried away Roger de Haule's goods and chattels there",
                 "seized and carried away the king s goods, which were in the said waggons"):
        got = rp.read(text)
        assert got is None or got["case"] is False, text


def test_a_man_carried_off_from_his_lord_is_a_case():
    for text in ("on complaint by Richard, earl of Arundel, that Richard de Caldeford, clerk, and others carried away "
                 "John Solyere, his bondman, at Burdyngbury, co. Warwick, took away his goods",
                 "burned his house there, and at Watton carried off John de Hoton, his fellow canon, with his goods",
                 "set fire to the houses to burn him, led away Gilbert de Crakhale, his bondman, and assaulted his servants",
                 "took away fish, trees and other goods, carried off MichaelThressherof Northelynham, his servant there"):
        got = rp.read(text)
        assert got and got["case"], text
    got = rp.read("broke his close and carried off Roger his son's goods and chattels")
    assert got is None or got["case"] is False


def test_taking_her_away_is_a_taking():
    # the Moeles ward, 1338: the pardon to Henry de la Pomeray
    got = rp.read("for detaining against the king's will and mandate Isabella, daughter and one of the heirs of John "
                  "de Moeles, tenant in chief, whose marriage belongs to him, and afterwards taking her away from him "
                  "and marrying her to William de Botreaux the younger.")
    assert got and got["case"]


def test_an_heir_or_a_wife_carried_off_is_a_case():
    for text in ("despoiled John de Cherleton both of his wife and of her dower in lands and goods, causing her to be "
                 "carried off",
                 "but Robert, another son, maliciously carried off the said David, son of his elder brother, in the "
                 "lifetime of the said John, and still detains him",
                 "carried off his goods, carried away and still detain John his son and heir, whose marriage pertains "
                 "to him",
                 "threw a monk from off a horse on the king s highroad, carried him off to Horsford, spoiled him of his "
                 "habit and shoes, and imprisoned him"):
        got = rp.read(text)
        assert got and got["case"], text
    got = rp.read("and carried off the said Roger's goods to the value of 40l.")
    assert got is None or got["case"] is False


def test_a_place_or_a_ship_carried_away_is_no_person():
    # "[Name] was carried away" took Canterbury's chest of chirographs and Boston's timber; "she was carried off" a ship
    for text in ("the chest of chirographs of his Jewry of Canterbury was carried away by his enemies during the late "
                 "disturbance to Dover",
                 "a great part of the timber having been cast ashore between Salfletby and Boston was carried away by "
                 "divers men of those ports",
                 "what goods and victuals were in the said ship when she was carried off, and of the true value"):
        got = rp.read(text)
        assert got is None or got["case"] is False, text


def test_a_mans_goods_are_no_man_however_long_his_name():
    for text in ("seized and carried away Roger de Haule's goods", "and carried off the said Roger de Haule's goods"):
        got = rp.read(text)
        assert got is None or got["case"] is False, text


def test_a_hand_row_is_placed_at_the_taking_words_where_they_stand():
    # CPR 1317-21's second scan holds a commission, an appendix and an index in one 61,625-character row, which the
    # reader refuses as an index page; the hand's reading of it is placed at "led away", as its twin's is, so the two
    # scans of the writ stay one case
    r = {"slug": "x", "canon": 0, "roll": "patent", "king": "", "year": 1320, "entry_date": "", "volume_code": "",
         "page_number": "", "language": ""}
    text = ("Commission on complaint by Walter de Stirkland that they broke his close and houses, set fire to the houses "
            "to burn him, led away Gilbert de Crakhale, his bondman, and assaulted his servants.")
    row = rp._read_by_hand_only(r, 1320, text, {"sense": "man", "victim": ""})
    assert row["words"] == "led away gilbert de crakhale, his bondman" and row["act"] == "commission"


# A sexual word as the only witness (23 November 2026): of the 240 canonical rows a sexual word stands in with no
# raptus case, the husband's complaint of trespass tells two takings by "violated" and the passive "taken her away"
# alone, and the forms are read only where no raptus or taking word already makes the row a case.
WARYN = ("Commission to Thomas Pynchebek and William Boston to enquire who broke the close and house of William Waryn "
         "at Langetoft in the parts of Kesteven, co. Lincoln,violated Isabella his wife and carried off his goods.")
FRAUNCEYS = ("to answer the king for having broken and entered the close and houses of John Fraunceys at New Lemyngton "
             "on the Annunciation, 19 Henry VI, violated Joan,the wife of John and taken her away with goods to the "
             "value 20l. of the said John.")


def test_a_wife_violated_when_his_close_was_broken_is_a_case():
    for text in (WARYN, FRAUNCEYS):
        got = rp.read(text)
        assert got and got["case"] and got["sense"] == "woman", text
        assert "sexual" in got["families"] and got["status"] == "wife"


def test_a_wife_violated_with_no_close_broken_is_no_case():
    # a pardon for a killing on suspicion of adultery, 1354 ("had violate his wife"), here with the wife named, so
    # that the trespass and not the name refuses it
    for text in ("Pardon to Thomas for the death of John Neville, his servant, whom he killed because he suspected that "
                 "the said John, whom he saw carrying a pair of paternosters which he had given to his wife, had violated "
                 "his wife, whereof he is indicted.",
                 "Pardon to Thomas for the death of John Neville, his servant, whom he killed because he suspected that "
                 "the said John had violated Alice his wife, whereof he is indicted."):
        got = rp.read(text)
        assert got is None or got["case"] is False, text


def test_taken_her_away_is_a_taking_where_no_other_word_stands():
    got = rp.read("for having broken the close of John Fraunceys and taken her away with goods to the value of 20l.")
    assert got and got["case"] and got["families"] == ["away"]


def test_a_witness_is_read_only_where_no_case_stands():
    # the 862 rows the reader held before stay as they were: "taken her away" beside "ravished" adds nothing
    got = rp.read("broke his close and houses at Pecham, ravished Joan his wife and taken her away with his goods.")
    assert got["case"] and got["families"] == ["ravish"] and got["words"] == ["ravished"]


def test_a_ship_taken_away_is_no_woman():
    got = rp.read("boarded a ship of his called la Cristofre laden with wine, and have taken her away to Sluys.")
    assert got is None or got["case"] is False


def test_a_hand_row_is_placed_at_its_sexual_word_where_no_taking_word_stands():
    r = {"slug": "x", "canon": 1, "roll": "inq-misc", "king": "", "year": 1287, "entry_date": "", "volume_code": "",
         "page_number": "", "language": ""}
    text = ("Writ to the sheriff of Warwick to enquire who killed Gunnilda daughter of William le Parker. Inquisition: "
            "Walter's men took Gunnilda and beat her, and put her by force into Walter's bed; and Walter lay with her "
            "all night. She died within a month.")
    row = rp._read_by_hand_only(r, 1280, text, {"sense": "woman", "victim": "Gunnilda, daughter of William le Parker"})
    assert row["words"] == "lay with" and "lay with her" in row["snippet"] and row["sexual"] == 1


# A hand row placed at the words it was read by (28 November 2026): of the 58 rows the hand found, 18 sat at their
# opening, where `act_of` reads nothing before them, and the rest at the first away, taking or sexual word, which in
# a letter of several acts or a writ quoting a deed can be another act's. The ledger's `words` names the words the
# hand read the taking by, and the row is placed there where they stand once.
HOUEL = ("Pardon to Hubert Houel for withdrawing out of the king s keeping ae one of the daughters of Henry de "
         "Hastinges and marrying her without icence.")
_HAND_ROW = {"slug": "x", "canon": 1, "roll": "patent", "king": "", "year": 1253, "entry_date": "", "volume_code": "",
             "page_number": "", "language": ""}


def test_a_hand_row_is_placed_at_the_words_it_was_read_by():
    # patent-ia_patentrollsreig00offigoog-02213: no away or taking word stands, so the row sat at its opening and its
    # act read "other"; at "withdrawing out of the king s keeping" the act is the pardon it opens with
    hand = {"sense": "ward", "victim": "one of the daughters of Henry de Hastinges",
            "words": "withdrawing out of the king s keeping"}
    row = rp._read_by_hand_only(_HAND_ROW, 1250, HOUEL, hand)
    assert row["act"] == "pardon" and row["words"] == "withdrawing out of the king s keeping"
    assert row["snippet"].startswith("Pardon to Hubert Houel for withdrawing")


def test_the_hand_words_are_found_across_a_line_break_and_in_any_case():
    text = HOUEL.replace("out of the king s", "out\nof  the King s")
    hand = {"sense": "ward", "victim": "", "words": "Withdrawing out of the king s keeping"}
    row = rp._read_by_hand_only(_HAND_ROW, 1250, text, hand)
    assert row["act"] == "pardon" and row["words"] == "withdrawing out of the king s keeping"


def test_hand_words_that_do_not_stand_once_place_the_row_as_before():
    # words standing twice name no one place, and words a re-read text no longer holds name none: either way the
    # row is placed by the taking, away or sexual word, as before the ledger named any
    text = ("Order to the sheriff to take the heir, who is detained by Roger. Order to the escheator to enquire who "
            "detained the heir.")
    assert rp.hand_words_at(text, "detained") is None
    assert rp.hand_words_at(text, "eloigned") is None
    assert rp.hand_words_at(text, "") is None and rp.hand_words_at(text, "  ") is None
    assert rp.hand_words_at(text, "who detained the heir").group(0) == "who detained the heir"
    row = rp._read_by_hand_only(_HAND_ROW, 1250, text, {"sense": "ward", "victim": "", "words": "detained"})
    assert row["words"] == "detained" and row["snippet"].startswith("Order to the sheriff")


def test_a_ledger_without_words_places_its_rows_as_before(tmp_path):
    hand = tmp_path / "hand.csv"
    hand.write_text("slug,sense,victim,why\nheir,ward,the heir of John de Warblyntone,a minor eloigned\n",
                    encoding="utf-8")
    got = rp.survey(_corpus([("heir", HEIR)]), out=None, hand=str(hand))
    assert got["rows"][0]["words"] == "eloigned"
    assert not any(k.startswith("placed by hand") for k in got["tally"])


def test_a_man_a_that_clause_says_was_taken_or_died_is_no_doer():
    # placed at their words, the envoy's letter (papal-ia_calendarofentrie0000whbl-03964) and Beatrice Hanley's pardon
    # (patent-ia_calendarpatentr16offigoog-02485) read the man taken and the man dead as the accused
    envoy = ("To Robert de Pomayo, knight, castellan of Beaucaire. The pope is disturbed as hearing that Robert de "
             "Litelburs, knight, sent to the pope by king Edward, was on his return with papal letters, in company "
             "with Robert Swinfen, clerk, as they passed through the diocese of Valence, seized and despoiled of their "
             "horses")
    assert rp.accused_of(envoy, envoy.index("seized and despoiled")) == []
    heir = ("Whereas Thomas Rolleston and Beatrice his wife have given the king to understand that Robert Hanley her "
            "brother, whose heir she is, died seised of certain lands, and on his death they descended to her while a "
            "minor and afterwards the said Thomas married her without licence")
    assert rp.accused_of(heir, heir.index("the said Thomas married")) == []


def test_a_doer_described_as_one_who_was_is_still_the_doer():
    text = ("Commission on complaint by John de Acastre that Robert de Erkenden, who was his servant, and others "
            "imprisoned Iseult his wife at Holtby")
    assert rp.accused_of(text, text.index("imprisoned")) == ["Robert de Erkenden"]
    text = "on complaint by John de Acastre that Robert de Erkenden and others imprisoned her, and she was detained"
    assert rp.accused_of(text, text.index("imprisoned")) == ["Robert de Erkenden"]


def test_a_man_indicted_or_described_or_in_another_clause_is_still_the_doer():
    # the three a first, wider guard refused on the served corpus (28 November 2026): "were indicted" is the charge
    # (close-ia_calendarofclose02grea-02447), "that was Robert's servant" a description (patent-ia_calendarofpatent06grea-
    # 03094), and a "was" after a semicolon another clause's (patent-ia_calendarpatentr00blacgoog-00896)
    text = ("that Richard Blundel and John, parson of Bradden, were indicted before John de Verdon and his fellows, "
            "for taking Margery, wife of Adam de Cortenhale")
    assert rp.accused_of(text, text.index("for taking Margery")) == ["Richard Blundel"]
    text = ("on complaint by Robert de Haldenby that Adam Eyleston, William that was Robert's servant, and others "
            "ravished Joan his wife")
    assert rp.accused_of(text, text.index("ravished")) == ["Adam Eyleston"]
    text = ("pretending that John Hastynges held no lands of the king, with intent to have the marriage; which traverse "
            "was tried and found with the king, and then the said John ravished her")
    assert rp.accused_of(text, text.index("ravished")) == ["John Hastynges"]


def test_the_survey_places_a_hand_row_at_its_words_and_counts_what_it_could_not(tmp_path):
    hand = tmp_path / "hand.csv"
    hand.write_text("slug,sense,victim,why,words\n"
                    "houel,ward,one of the daughters of Henry de Hastinges,withdrawn from the king's keeping,"
                    "withdrawing out of the king s keeping\n"
                    "heir,ward,the heir of John de Warblyntone,a minor eloigned,the heir has been eloigned by certain\n"
                    "lost,ward,the heir of John de Warblyntone,a minor eloigned,the heir has been carried off\n",
                    encoding="utf-8")
    got = rp.survey(_corpus([("houel", HOUEL), ("heir", HEIR), ("lost", HEIR)]), out=None, hand=str(hand))
    rows = {r["slug"]: r for r in got["rows"]}
    assert rows["houel"]["act"] == "pardon" and rows["heir"]["words"] == "the heir has been eloigned by certain"
    assert rows["lost"]["words"] == "eloigned"
    assert got["tally"]["placed by hand at its words"] == 2
    assert got["tally"]["placed by hand as before: its words do not stand once"] == 1


def test_the_kings_peace_violated_in_a_broken_close_is_no_woman():
    got = rp.read("Commission to enquire who broke the close and houses of John de Grey at Rotherfeld, violated the "
                  "king's peace there and carried away his goods.")
    assert got is None or got["case"] is False


# Waryn's second commission, January 1384 (patent-ia_iowa_r2v2-02827): her husband is named only as the man whose
# close was broken, with no "complaint by", so the join read "Isabella" alone until the hand named her
WARYN_LIKE = ("Thomas Pynchebek and Richard Torold of Merston, to enquire touching the evildoers who broke the close "
              "and houses of William Waryn at Langetoft in the parts of Kesteven, co. Lincoln, ravished Isabella his "
              "wife, and took his goods.")


def test_a_wife_named_by_her_husbands_broken_close_takes_her_husband():
    waryn = ("isabella", "william", rp._surname("William Waryn"))
    assert rp.woman_of("Isabella", WARYN_LIKE, WARYN_LIKE.index("ravished")) == waryn
    assert rp.woman_of("Isabella", WARYN, WARYN.index("violated")) == waryn
    # a pardon's words: "broken the close of one John ... at Hiern" (patent-ia_iowa_h5v2-00431)
    text = ("Pardon to William Gosse, vicar of the parish church of Hiern, co. Kent, indicted of having on the night of "
            "Thursday before Midsummer last broken the close of one John Kemberteslond at Hiern and ravished Joan his "
            "wife and also of having on Wednesday before stolen a horse.")
    assert rp.woman_of("Joan", text, text.index("ravished")) == ("joan", "john", rp._surname("John Kemberteslond"))


def test_the_close_owner_is_named_by_his_surname_not_his_place():
    # "the close of John Chaldewell of Taxstede": Chaldewell is his name, Taxstede where he lived
    text = "Pardon to John Cook for having broken the close of John Chaldewell of Taxstede and ravished Katharine his wife."
    assert rp.woman_of("Katharine", text, text.index("ravished"))[2] == rp._surname("John Chaldewell")


def test_two_close_owners_or_a_far_one_name_no_husband():
    text = ("Commission to enquire who broke the closes and houses of John Brid and William Hayward at Stone and "
            "ravished Alice his wife.")
    assert rp.woman_of("Alice", text, text.index("ravished")) == ("alice", "", "")
    # "the close of the said John at Begerie" (patent-ia_iowa_e3v11-03129): a forename alone names no surname
    text = "also for having broken the close of the said John at Begerie, ravished Elizabeth his wife, stolen a horse."
    assert rp.woman_of("Elizabeth", text, text.index("ravished")) == ("elizabeth", "", "")
    text = ("Commission to enquire who broke the close of John Brid at Stone and carried away his goods, and to "
            "enquire further touching the evildoers who on the morrow of the Assumption last assaulted the men and "
            "servants of the abbot of Westminster at Pyriford and elsewhere in the county of Surrey and ravished Alice "
            "his wife.")
    assert rp.woman_of("Alice", text, text.index("ravished")) == ("alice", "", "")


def test_the_two_commissions_on_waryns_complaint_are_one_case_without_the_hand():
    rows = [_row("a", 1383, "Isabella", act="commission"), _row("b", 1384, "Isabella", act="commission")]
    for row, text, word in ((rows[0], WARYN, "violated"), (rows[1], WARYN_LIKE, "ravished")):
        row["_woman"] = rp.woman_of("Isabella", text, text.index(word))
    assert len(set(rp.join_cases(rows))) == 1


def test_a_wife_named_only_by_her_husband_takes_him_from_the_text():
    # until 26 November 2026 a row naming no woman returned before "the wife of" was asked, so the "one husband"
    # join had never fired on a real row (patent-ia_patentrollsreig00offigoog-02672, 1253)
    text = ("Commission to enquire touching the persons who came by night to the priory of the nuns of Stikeswald, "
            "broke the close and doors of the priory and abducted the wife of John de Bathonia; and to do justice on "
            "those found guilty.")
    first = text.index("abducted")
    assert rp.woman_of("", text, first) == ("", "john", rp._surname("John de Bathonia"))
    rows = [_row("a", 1253, "Joan, wife of John de Bathonia"), _row("b", 1253, "")]
    rows[1]["_woman"] = rp.woman_of("", text, first)
    assert len(set(rp.join_cases(rows))) == 1
    # "ravished Pernell his wife", where the reader cannot read Pernell as a woman's name: her husband still stands
    text = ("Pardon to Richard Peke for having broken the close and house of John Dawtre at Horsham, assaulted and "
            "ravished Pernell his wife there.")
    assert rp.woman_of("", text, text.index("ravished")) == ("", "john", rp._surname("John Dawtre"))


def test_a_complaint_names_the_husband_before_a_broken_close_does():
    # the complainant is the wronged husband even where the calendar gives him a forename alone, so the owner of a
    # close broken in the same complaint is not taken for him (no row of the 922 holds both)
    text = ("Commission on complaint by Thomas that John Brid broke the close of William Hayward at Stone and "
            "ravished Alice his wife.")
    assert rp.woman_of("Alice", text, text.index("ravished")) == ("alice", "", "")


def test_a_husband_named_with_his_place_is_keyed_by_his_surname():
    # "the wife of Richard Stanelok of Aylyngton" (close-ia_calendarofcloser02grea_0-01988, 1316): Aylyngton is
    # where he lived
    text = ("upon his indictment before William de Goldyngton and Robert de Maddyngle, justices to deliver Huntyngdon "
            "gaol, for the abduction of the wife of Richard Stanelok of Aylyngton and of his chattels to the value of "
            "1 mark.")
    assert rp.woman_of("", text, text.index("abduction")) == ("", "richard", rp._surname("Richard Stanelok"))


def test_the_plaintiff_of_a_plea_names_the_husband():
    # patent-ia_calendarpatentr05offigoog-02084 and patent-ia_iowa_e3v12-02628: outlawed "to answer" the husband's plea
    text = ("Pardon to Thomas de Dakenham and Alice de Hampton of their outlawry and waiver in the county of Kent for "
            "non-appearance before the king to answer touching a plea of Roger de Reyhamme that they abducted Margery "
            "his wife at Eastcherche in the island of Sheppeye, and carried away his goods.")
    assert rp.woman_of("Margery", text, text.index("abducted")) == ("margery", "roger", rp._surname("Roger de Reyhamme"))
    # the Iowa OCR's margin bar inside his name, and his place after it
    text = ("Pardon to John de Gretton, taillour, of his outlawry in the county of Stafford for non-appearance before the "
            "king to answer Thomas le ] Coupere of Boterdon touching a plea that he ravished Joan, his wife, at Grendon.")
    assert rp.woman_of("Joan", text, text.index("ravished")) == ("joan", "thomas", rp._surname("Thomas le Coupere"))
    # "William son of John de Austewyk": a son keeps his father's name
    # (patent-ia_iowa_e3v14-02023, whose OCR runs "king" into "to")
    text = ("Pardon to Adam de Overend of Austewyk of outlawry in the county of York for non-appearance before the "
            "kingto answer William son of John de Austewyk touching a plea that he ravished Margery his wife.")
    assert rp.woman_of("Margery", text, text.index("ravished")) == ("margery", "william", rp._surname("John de Austewyk"))


def test_the_man_a_trespass_was_committed_against_is_the_husband_not_the_accused():
    # close-ia_calendarofclos02grea-02954: until 27 November 2026 APPEALED read Ralph de Percy as the accused
    text = ("To Roger de Fulthorp, Robert Roos of Ingmanthorp, Edmund del Clay and John Kirkeby, justices appointed to "
            "hear and determine an alleged trespass by John Halsam committed against Ralph de Percy knight, by rape of "
            "Philippa his wife at Semere and abduction etc.")
    first = text.index("rape")
    assert rp.woman_of("Philippa", text, first) == ("philippa", "ralph", rp._surname("Ralph de Percy"))
    assert rp.accused_of(text, first) == ["John Halsam"]
    # an appeal brought against a man still names the accused
    text = "Pardon to John Dene of the appeal which Alice Bole brought against Walter Bole for the rape of her body."
    assert rp.accused_of(text, text.index("rape")) == ["Walter Bole"]


def test_a_husband_who_impleaded_names_the_accused_and_in_a_pardon_is_the_man_pardoned():
    # patent-ia_calendarofpatent05grea-02336: Thomas de Hidyngham, outlawed for not prosecuting his own writ
    text = ("Pardon to Thomas de Hidyngham of his outlawry in the city of London for not prosecuting before the king a "
            "writ whereby he impleaded Simon de Okham of having abducted Petronilla his wife with his goods at London.")
    first = text.index("abducted")
    assert rp.accused_of(text, first) == ["Simon de Okham"]
    assert rp.woman_of("Petronilla", text, first) == ("petronilla", "thomas", rp._surname("Thomas de Hidyngham"))
    # close-ia_calendarofclos02grea-01671: "he" is the Lombard set free, which no pattern reads, so no husband
    text = ("Order by mainprise of Francis Vyncheger to set free James Beel a Lumbard; as his complaint shews that he "
            "impleaded Geoffrey Kyndesley before the king for rape of Amabilla his wife.")
    first = text.index("rape")
    assert rp.accused_of(text, first) == ["Geoffrey Kyndesley"]
    assert rp.woman_of("Amabilla", text, first) == ("amabilla", "", "")


def test_a_complaint_the_ocr_misread_still_names_the_husband():
    # patent-ia_calendarpatentr05offigoog-01472 ("hy") and patent-ia_iowa_e3v11-02805 ("byStephen")
    text = ("Commission of oyer and terminer to John Inge on complaint hy John de Chuddelegh that John de Bello Campo of "
            "Ryme and others abducted Idonia his daughter and heiress at Axminstre.")
    assert rp.woman_of("Idonia", text, text.index("abducted")) == ("idonia", "john", rp._surname("John de Chuddelegh"))
    text = ("Commission of oyer and terminer to William de Skipwith on complaint byStephen de Shawe that Master Robert "
            "de Hakethorp of York, clerk, and others ravished Emma his wife at Beverley.")
    assert rp.woman_of("Emma", text, text.index("ravished")) == ("emma", "stephen", rp._surname("Stephen de Shawe"))
    # patent-ia_calendarpatentr04blacgoog-01034: a suggestion is a complaint by another name
    text = ("Order to the justiciary of Ireland, at the suggestion of John Sotheron, knight, that one John Eustace of "
            "Ireland came to the said John Sotheron s castle called Dengyn, broke and entered it and thence abducted "
            "Joan, his wife, whom he detains among the Irish.")
    assert rp.woman_of("Joan", text, text.index("abducted")) == ("joan", "john", rp._surname("John Sotheron"))


def test_a_complainant_named_with_his_place_is_keyed_by_his_name():
    # "on complaint by Hugh le Enveyse of Waledene": Waledene is where he lived
    text = "Commission on complaint by Hugh le Enveyse of Waledene that John Lucas and others ravished Alice his wife."
    assert rp.woman_of("Alice", text, text.index("ravished")) == ("alice", "hugh", rp._surname("Hugh le Enveyse"))
    assert rp._his_name("Thomas ap Adam") == "Thomas ap Adam"
    assert rp._his_name("John of Gaunt") == "John of Gaunt"
    assert rp._his_name("William son of John de Austewyk") == "William son of John de Austewyk"


def test_a_suit_far_back_or_a_forename_alone_names_no_husband():
    pad = "and divers other trespasses at divers places in the county, " * 5
    text = ("Pardon to John Cook for non-appearance to answer touching a plea of Roger de Reyhamme that he "
            + pad + "ravished Alice his wife.")
    assert rp.woman_of("Alice", text, text.index("ravished")) == ("alice", "", "")
    text = "Commission touching a trespass committed against Roger, by rape of Alice his wife."
    assert rp.woman_of("Alice", text, text.index("rape")) == ("alice", "", "")


def test_who_impleaded_is_not_the_man_pardoned():
    # "he impleaded" in a pardon is the man pardoned; "who impleaded" is the man named before it. Since 28 November
    # 2026 the reader reads that man as the man killed, Walter Fot, and never John Cook, the man pardoned
    text = ("Pardon to John Cook of the king's suit for the death of Walter Fot, who impleaded Roger Fot of having "
            "abducted Alice his wife.")
    first = text.index("abducted")
    assert rp.husband_named(text, first) == "Walter Fot"
    assert rp.woman_of("Alice", text, first) == ("alice", "walter", rp._surname("Walter Fot"))
    assert rp.accused_of(text, first) == ["Roger Fot"]


# close-ia_calendarofcloser392grea-02462 (1384): the May writ about Philippa de Percy's rape at Semere, whose woman is
# "Philippa wife of the said Ralph", her husband named by his forename alone
PERCY = ("To the same, being justices lately appointed to hear and determine an alleged trespass by John Halsham "
         "committed against Ralph de Percy knight, namely the rape and abduction of Philippa wife of the said Ralph "
         "with goods and chattels of her husband, damages 3,000l. etc.")


def test_the_wife_of_the_said_man_takes_the_surname_of_the_man_the_act_names():
    # until 27 November 2026 a forename alone gave her no surname, so these two writs stood apart from her other six
    first = PERCY.index("rape")
    assert rp.woman_of("Philippa, wife of Ralph", PERCY, first) == ("philippa", "ralph", rp._surname("Ralph de Percy"))
    assert rp.woman_of("Philippa, wife of Rauf", PERCY, first) == ("philippa", "ralph", rp._surname("Ralph de Percy"))
    # a husband the victim names in full keeps his own surname, whoever the suit names
    assert rp.woman_of("Philippa, wife of Ralph Neville", PERCY, first) == ("philippa", "ralph", rp._surname("Ralph Neville"))
    # a daughter takes her father's: patent-ia_calendarpatentr15offigoog-03142 (1439)
    text = ("General pardon to Walter Martyn of having broken and entered the house and close of John Cook of "
            "Tetishale, feloniously ravished Cecily Cook, daughter of the said John, and carried her off.")
    assert rp.woman_of("Cecily Cook, daughter of John", text, text.index("ravished")) == (
        "cecily", "john", rp._surname("John Cook"))


def test_the_said_man_with_a_stray_underscore_inside_his_name_is_still_read():
    # close-ia_calendarofclos02grea-02471, the canonical twin of the writ above, reads "Ralph de _ Percy"
    text = PERCY.replace("Ralph de Percy", "Ralph de _ Percy")
    assert rp.woman_of("Philippa, wife of Ralph", text, text.index("rape")) == (
        "philippa", "ralph", rp._surname("Ralph de Percy"))


def test_a_man_of_another_forename_lends_her_no_surname():
    # patent-ia_calendarofpatent16grea-01756 (1375): "Katharine, daughter of Katharine his wife", the wife of Richard
    # de Pontesbury, whose manor was broken; her mother is named, and Richard is no Katharine
    text = ("Commission to make inquisition touching the evildoers who broke the manor of Richard de Pontesbury at "
            "Alburbury, assaulted his men and servants, and ravished Katharine, daughter of Katharine his wife.")
    first = text.index("ravished")
    assert rp.woman_of("Katharine, daughter of Katharine", text, first) == ("katherine", "katherine", "")
    assert rp.woman_of("Philippa, wife of Ralph") == ("philippa", "ralph", "")       # no text to read him from


def test_an_act_that_names_no_man_lends_her_no_surname():
    # patent-ia_calendarofpaten03grea-01973: the OCR lost his surname ("John de of London"), and the act names no
    # other man. 18 of the 922 rows name their woman's man by one word where the act names nobody the reader reads
    text = ("Pardon to David de Betoigne for the rape of Alice, wife of John de of London, and the asportation of his "
            "goods.")
    assert rp.husband_named(text, text.index("rape")) == ""
    assert rp.woman_of("Alice, wife of John", text, text.index("rape")) == ("alice", "john", "")


def test_philippa_de_percys_writs_are_one_case():
    # 8 rows, 2 cases until 27 November 2026: the May writ naming "Ralph de Percy", the July writs, and the May writ
    # of "the said Ralph" with its twin, which joined nothing but each other
    rows = [_row("a", 1384, "Philippa, wife of Ralph de Percy", act="order", roll="close"),
            _row("b", 1384, "Philippa, wife of Ralph", act="order", roll="close"),
            _row("c", 1384, "Philippa, wife of Ralph de Percy", act="order", roll="close")]
    rows[1]["_woman"] = rp.woman_of("Philippa, wife of Ralph", PERCY, PERCY.index("rape"))
    assert len(set(rp.join_cases(rows))) == 1


def test_the_accused_is_keyed_by_his_name_not_his_place():
    # "Adam de Overend of Austewyk" (patent-ia_iowa_e3v14-02023): Austewyk is where he lived, so two men of one town
    # join nothing, and one man named with his town and without it joins
    rows = [_row("a", 1350, "Margery", accused="Adam de Overend of Austewyk"),
            _row("b", 1351, "Margery", accused="John Smyth of Austewyk"),
            _row("c", 1352, "Margery", accused="Adam de Overend")]
    got = rp.join_cases(rows)
    assert got[0] == got[2] != got[1]


# "the said John" named through a form the reader did not read until 28 November 2026: an appeal, a close broken on a
# named day, and the man killed. Each form was asked of every entry first (docs/RAPTUS_IN_THE_ROLLS_2026-11-18.md,
# "The said X, through three more forms").
DITTON = ("Order ... to set free Geoffrey Andreu vicar of Harleston, imprisoned in the gaol of Cantebrigge castle by "
          "reason of an appeal of John Ditton the elder against him made before the sheriff and coroners without the "
          "king s writ for rape and abduction of Isabel wife of the said John at Chesterton, with his goods and chattels.")


def test_an_appeal_names_the_man_who_brought_it():
    # close-ia_calendarofclos02grea-03353 (1385) and its twin: the appellor is the husband the said John points to
    first = DITTON.index("rape")
    assert rp.husband_named(DITTON, first) == "John Ditton"
    assert rp.woman_of("Isabel, wife of John", DITTON, first) == ("isabella", "john", rp._surname("John Ditton"))


def test_a_womans_own_appeal_lends_her_no_surname():
    # she may bring the appeal herself; then the appellor is no John, and the forenames must agree
    text = DITTON.replace("an appeal of John Ditton the elder", "an appeal of Isabel Ditton")
    first = text.index("rape")
    assert rp.husband_named(text, first) == "Isabel Ditton"
    assert rp.woman_of("Isabel, wife of John", text, first) == ("isabella", "john", "")


def test_an_appeal_far_back_names_no_husband():
    text = DITTON.replace("made before the sheriff", "made " + "and so on, " * 20 + "before the sheriff")
    assert rp.husband_named(text, text.index("rape")) == ""


def test_a_close_broken_on_a_named_day_still_names_its_owner():
    # patent-ia_calendarpatentr04blacgoog-01755 (1393): the day stands between the breaking and the close
    text = ("Pardon, at the supplication of the queen, to Richard Sutton, chaplain, indicted for breaking on Sunday "
            "before Christmas in the fifteenth year the close of John Maskarell, ravishing Clemence, wife of the said "
            "John, and when Robert Campion, one of the king s constables, would have arrested him")
    first = text.index("ravishing")
    assert rp.husband_named(text, first) == "John Maskarell"
    assert rp.woman_of("Clemence, wife of John", text, first) == ("clemence", "john", rp._surname("John Maskarell"))
    # a day of four words, as "the Monday after Christmas", is a day too
    longer = text.replace("on Sunday before Christmas", "on the Monday after Christmas")
    assert rp.husband_named(longer, longer.index("ravishing")) == "John Maskarell"


DEATH = ("Whereas John Hord, by false procurement, has been indicted of Westminster, the death of Richard de Walleford, "
         "the rape of Margery daughter of the said Richard and his wools carried away at Walleford, for which felonies "
         "one John de Stokton has been convicted")


def test_the_man_killed_is_the_man_the_said_name_points_to():
    # patent-ia_iowa_e3v10-02135 (1356): her father killed, she raped, in one indictment
    first = DEATH.index("rape")
    assert rp.husband_named(DEATH, first) == "Richard de Walleford"
    assert rp.woman_of("Margery, daughter of Richard", DEATH, first) == (
        "margery", "richard", rp._surname("Richard de Walleford"))


def test_the_man_killed_is_his_wife_s_husband():
    # patent-ia_iowa_e3v11-03129 (1361): "the death of John Fitz Hugh ... ravished Elizabeth his wife"; the close is
    # "of the said John", a forename alone, so the man killed is the only one the act names in full
    text = ("in the company of Roger de Bello Campo,for the death of John Fitz Hugh of Begerie alias John son of William "
            "son of Richard de Wiboldeston and Peter,servant of the said John; also for havingentered the close of the "
            "said John at Begerie,ravished Elizabeth his wife, stolen a horse")
    first = text.index("ravished")
    assert rp.woman_of("Elizabeth", text, first) == ("elizabeth", "john", rp._surname("John Fitz Hugh"))


def test_a_close_owner_outranks_a_man_killed():
    text = ("Pardon to Adam Smyth for the death of William Brown, and for breaking the close of John Gerard at Ely "
            "and ravishing Alice his wife.")
    assert rp.husband_named(text, text.index("ravishing")) == "John Gerard"


def test_two_men_killed_or_one_killed_far_back_name_no_husband():
    two = "Pardon to Adam Smyth for the death of John Brown and William Grey, and the rape of Alice his wife."
    assert rp.husband_named(two, two.index("rape")) == ""
    far = DEATH.replace("the death of Richard de Walleford, ", "the death of Richard de Walleford, " + "x " * 110)
    assert rp.husband_named(far, far.index("rape")) == ""


def test_a_refused_close_owner_is_not_replaced_by_a_man_killed():
    # two owners make "his wife" no one's the reader can name; the man killed, a third man, is not read in their place
    text = ("Pardon to Adam Smyth for the death of William Brown, and for breaking the close of John Gerard and "
            "Thomas Hert at Ely and ravishing Alice his wife.")
    assert rp.husband_named(text, text.index("ravishing")) == ""


# The act a row sits in, read from its opening (2026-11-28): `act_of` reads 600 characters back, and 227 of the 864
# reader rows read "other", 108 of them more than 600 characters after the opening that names their act.

FAR = ("Commission of oyer and terminer to William de Shareshull and Robert de Thorpe, on complaint by John de Wauton "
       "that " + "Thomas son of Simon Bacoun, Walter atte Hethe, Richard Spenser and others broke his close at "
       "Maddingle, co. Cambridge, felled his trees there, fished in his several fishery and took away fish, and "
       "assaulted his men and servants, " * 3 + "and ravished Joan his wife and carried her away with his goods.")
LIKE = ("The like to Thomas de Clavering of the county of Hertford, for the rape of Joan daughter of Walter de "
        "Mareys, whereof he is indicted.")
BASE = "Pardon to Robert de Hyninton, by reason of his services in Scotland, for the death of John Lovel."


def test_an_act_named_at_its_opening_beyond_the_600_characters_is_read():
    # patent-ia_iowa_e3v4-00810 and 19 more: a commission of oyer and terminer whose taking is told 623 to 1,985
    # characters on, read "other" because nothing in the 600 characters before it names an act
    first = FAR.index("ravished")
    assert first > 600
    assert rp.act_of(FAR, first) == "commission"


def test_the_like_takes_the_act_of_the_entry_it_repeats():
    # "The like to Thomas de Clavering", the like of a pardon: `entries.like_of_entry_id` names the entry repeated
    first = LIKE.index("rape")
    assert rp.act_of(LIKE, first) == "other"
    assert rp.act_of(LIKE, first, base=BASE) == "pardon"


def test_a_like_that_names_its_own_act_keeps_it():
    # "Licence to the same" is resolved to a base too (etl.likelinks): the act it names itself is its act
    text = FAR.replace("Commission of oyer and terminer to", "Licence to the same, at the request of")
    assert rp.act_of(text, text.index("ravished"), base=BASE) == "licence"


def test_the_act_read_before_the_place_outranks_the_opening():
    text = ("Grant to John de Wauton of the keeping of the manor of Maddingle. Order to the sheriff of Cambridge to "
            "arrest those who ravished Joan his wife.")
    assert rp.act_of(text, text.index("ravished"), base=BASE) == "order"


def test_an_act_word_deep_in_a_long_first_sentence_is_not_the_act():
    # "married her without licence", "with mandate to the mayor", "by her order": the act is named first or not at
    # all. close-ia_calendarofcloser14grea-00256, a mainprise, holds "licence" 263 characters into its first sentence
    # (since 30 November a memorandum is read as what it opens with: never the licence 263 characters in)
    text = ("Memorandum of a mainprise by Walter Southous and William de Fryskney of London that Joan, if she shall be "
            "ravished, or shall marry without their assent, shall not have the lands, nor go thither without the "
            "king's special licence")
    assert rp.named_at_opening(text) == "memorandum"
    assert rp.act_of(text, text.index("ravished")) == "memorandum"


def test_an_opening_the_scan_cut_from_its_act_name_names_no_act():
    # patent-ia_calendarofpatent06grea-00406 opens "to William Fyffyde, for the good service": its "Pardon" is lost
    text = "to William Fyffyde, for the good service he will do in making a voyage, of the rape of Joan Rokesle"
    assert rp.named_at_opening(text) == ""
    assert rp.named_at_opening("To the sheriff of Cornwall. Order to attach John de Carmynou") == "order"
    assert rp.named_at_opening("of oyer and terminer to Andrew de Harcla") == "commission"


def test_an_opening_that_names_the_king_s_means_names_no_act():
    # patent-ia_calendarpatentr02changoog-04916 (1350) opens "By an inquisition taken by the sheriff of Cambridge the
    # king has learned that": its act, 1,900 characters on, appoints men to take those named
    assert rp.named_at_opening("By an inquisition taken by the sheriff of Cambridge the king has learned") == ""


def test_a_whereas_names_the_act_it_recites_not_its_own():
    # 418 corpus openings of "Whereas", "Inasmuch" or "Because" hold an act word in their first 40 characters; 18 read,
    # each the act recited ("Whereas the king by writ commanded", "Whereas Henry III. granted"): their own act is at
    # their end ("the king of special grace has pardoned")
    assert rp.named_at_opening("Whereas the king by writ of privy seal commanded the treasurer") == ""
    assert rp.named_at_opening("Inasmuch as the king granted to Alan Plugenet the manor") == ""


def test_an_inquisition_s_warrant_at_its_opening_is_not_its_act():
    # ipm-ia_calendarofinquis02grea-00394 opens "417. Edward Knyvet, esquire. Commission 10 April, inquisition"
    text = ("417. Edward Knyvet, esquire. Commission 10 April, inquisition 28 April, 16 Henry VII. " + "He was seised "
            "at the time of his decease in fee of the under-mentioned land in Stanwey, held of the abbot. " * 8 +
            "Immediately after his death John Raynesford, knight, abducted the said Elizabeth to places unknown.")
    first = text.index("abducted")
    assert first > 600
    assert rp.act_of(text, first) == "commission"
    assert rp.act_of(text, first, opening=False) == "other"


def test_the_survey_reads_the_like_s_base_and_an_inquisition_as_one():
    # (an inquisition's record read "other" until 30 November; it is an inquisition, whatever warrant it opens with)
    ipm = ("417. Edward Knyvet, esquire. Commission 10 April, inquisition 28 April, 16 Henry VII. " + "He was seised "
           "at the time of his decease in fee of the under-mentioned land in Stanwey, held of the abbot. " * 8 +
           "Immediately after his death John Raynesford, knight, ravished the said Elizabeth.")
    conn = _corpus([("base", BASE), ("like", LIKE), ("far", FAR), ("ipm", ipm), ("misc", ipm)])
    conn.execute("INSERT INTO roll_types VALUES (2, 'ipm')")
    conn.execute("INSERT INTO roll_types VALUES (3, 'inq-misc')")
    conn.execute("UPDATE entries SET roll_type_id = 2 WHERE slug = 'ipm'")
    conn.execute("UPDATE entries SET roll_type_id = 3 WHERE slug = 'misc'")
    conn.execute("ALTER TABLE entries ADD COLUMN like_of_entry_id INTEGER")
    conn.execute("UPDATE entries SET like_of_entry_id = 1 WHERE slug = 'like'")
    got = {r["slug"]: r for r in rp.survey(conn, out=None, hand=None)["rows"]}
    assert set(got) == {"like", "far", "ipm", "misc"}
    assert got["like"]["act"] == "pardon" and got["far"]["act"] == "commission"
    assert got["ipm"]["act"] == "inquisition" and got["misc"]["act"] == "inquisition"


def test_a_row_the_hand_read_takes_its_like_s_act(tmp_path):
    # the hand rows read their act as the reader's do: "The like" is the act of the entry it repeats
    hand = tmp_path / "hand.csv"
    hand.write_text("slug,sense,victim,why\nlike,ward,the heir of John de Wyvill,a minor eloigned\n", encoding="utf-8")
    like = ("The like to the sheriff of Northampton touching the heir of John de Wyvill, as the king learns that the "
            "heir has been eloigned by certain men of that bailiwick.")
    conn = _corpus([("base", HEIR), ("like", like)])
    conn.execute("ALTER TABLE entries ADD COLUMN like_of_entry_id INTEGER")
    conn.execute("UPDATE entries SET like_of_entry_id = 1 WHERE slug = 'like'")
    got = {r["slug"]: r for r in rp.survey(conn, out=None, hand=str(hand))["rows"]}
    assert got["like"]["found_by"] == "hand" and got["like"]["act"] == "order"


def test_the_survey_reads_a_corpus_that_resolves_no_like():
    # a corpus etl.likelinks never ran on has no `like_of_entry_id`: the like reads its own opening, and nothing more
    got = {r["slug"]: r for r in rp.survey(_corpus([("base", BASE), ("like", LIKE)]), out=None, hand=None)["rows"]}
    assert got["like"]["act"] == "other"


# The rows still "other" (2026-11-30): 137 of the 922, measured by class on the served file. Four readings close the
# classes that name their act: in Latin, at a recital's end, as a protection or memorandum at the opening, and as an
# inquisition's record.

def test_a_latin_writ_names_its_act_in_latin():
    # the Latin Close and Patent Rolls of Henry III, each read "other" because ACTS knew only English words
    order = ("Pro Judeis Oxonie deliberandis. — Mandatum est constabulario Oxonie quod omnes Judeos quos cepit et "
             "captos tenet pro puero rapto deliberet.")
    misread = ("Pro thesaurario Sancti Pauli London', de respectu. — Mandatmn est justiciariis domini regis "
               "itinerantibus quod loquelam de raptu ponant in respectum.")
    mandamus = "Rex Majori et Vic London salutem. Mandamus vobis quod corpus Henrici le Bel captum pro raptu deliberetis."
    precipimus = "Rex Vic Suhampt salutem. Precipimus tibi quod sine dilatione capias Robertum pro raptu Agnetis."
    fled = ("Per eundem et consilium domini regis. De fuga perdonata. Rex omnibus baillivis et fidelibus suis salutem. "
            "Sciatis quod perdonavimus Willelmo fugam quam fecit pro raptu Alicie.")
    quit_ = ("Pro Roberto de Kima. — Rex omnibus ad quos etc. salutem. Sciatis quod remisimus et quietum omnino "
             "clamavimus Roberto sectam pacis nostre que ad nos pertinet pro raptu Matillidis.")
    leave = "— Dominus rex dedit licenciam Sixto Romano concordandi cum Avicia Pech' de raptu, unde ipsa eum appellavit."
    for text, act in ((order, "order"), (misread, "order"), (mandamus, "order"), (precipimus, "order"),
                      (fled, "pardon"), (quit_, "pardon"), (leave, "licence")):
        assert rp.act_of(text, text.index("rapt")) == act, text[:40]


RECITAL = ("Whereas Robert de Hete is indicted of having ravished Elizabeth late the wife of John de Hete and carried "
           "away goods of the said John; the king of special grace has pardoned him the suit of his peace and any "
           "consequent outlawries. By p.s.")


def test_a_recital_takes_the_act_the_king_answers_with_at_its_end():
    # 21 of the 26 recitals still "other" end "the king ... has pardoned" (patent-ia_iowa_e3v7-00451 and 20 more)
    assert rp.named_at_opening(RECITAL) == ""
    assert rp.answered_at_end(RECITAL) == "pardon"
    assert rp.act_of(RECITAL, RECITAL.index("ravished")) == "pardon"
    # the OCR glues the king to his verb (patent-ia_iowa_h4v4-01767, patent-ia_iowa_e3v14-00229)
    assert rp.answered_at_end(RECITAL.replace("the king of special grace has pardoned", "the kingpardons")) == "pardon"
    assert rp.answered_at_end(RECITAL.replace("the king of special grace has pardoned", "the kinghas pardoned")) == \
        "pardon"
    # "Inasmuch as a scandalous outcry ... the king has appointed" (patent-ia_iowa_e3v7-01728)
    appoint = ("Inasmuch as a scandalous outcry prevails that John de Haddon ravished Joan Pecche, the king has "
               "appointed Thomas de Ingelby to arrest him.")
    assert rp.answered_at_end(appoint) == "commission"
    # "the king ... has commanded the justices to stay process" (patent-ia_iowa_e3v7-02425)
    command = RECITAL.replace("has pardoned him the suit of his peace", "has commanded the justices to stay process")
    assert rp.answered_at_end(command) == "order"


def test_a_recital_reads_the_king_as_subject_not_as_object_or_owner():
    # patent-ia_calendarpatentr02changoog-01492: after the pardon, "the suit which pertains to the king for these
    # trespasses ... committed": a king after a preposition is no subject, and "committed" no act of his
    obj = RECITAL.replace("consequent outlawries.", "consequent outlawries, the suit which pertains to the king for "
                                                    "any felonies committed on this occasion.")
    assert rp.answered_at_end(obj) == "pardon"
    # patent-ia_iowa_e3v10-02135: "the king, because Ralph, earl of Stafford, has testified ... in divers of the
    # king's wars, has pardoned him": the possessive between the king and his verb is no other king
    owner = RECITAL.replace("the king of special grace has pardoned",
                            "the king, because the earl has testified that he served in the king's wars, has pardoned")
    assert rp.answered_at_end(owner) == "pardon"
    owner_ocr = owner.replace("the king's wars", "the king s wars")
    assert rp.answered_at_end(owner_ocr) == "pardon"
    # nor does a possessive begin a clause: "the king's escheator has restored the lands" is the escheator's act
    after = RECITAL.replace("consequent outlawries.", "consequent outlawries, and the king's escheator has restored "
                                                    "his lands to him.")
    assert rp.answered_at_end(after) == "pardon"
    assert rp.answered_at_end(after.replace("the king's escheator", "the king s escheator")) == "pardon"


def test_a_recital_whose_last_verb_is_no_act_names_none():
    # patent-ia_iowa_e3v15-00470: the pardon is recited; the king's own act is to restore lands
    restored = ("Whereas Robert was outlawed for the death and rape, which the king by letters patent has pardoned ; "
                "the king, of special grace, has restored the premises to the said Robert and Joan.")
    assert rp.answered_at_end(restored) == ""
    assert rp.act_of(restored, restored.index("rape")) == "other"
    committed = restored.replace("has restored the premises to", "has committed the keeping of the premises to")
    assert rp.answered_at_end(committed) == ""
    # patent-ia_patentrollsreig00offigoog-00239: the outlawry was null, shown "before the king"; no act of his
    null = ("Notification that, whereas William de Hastencot was outlawed for the violent abduction of Constance, it "
            "was shown before the king that that outlawry was null, and therefore he is to dwell safely in the realm.")
    assert rp.answered_at_end(null) == ""
    # "By an inquisition ... the king has learned that, whereas he, by writ ..., commanded": no recital read at its end
    # (patent-ia_calendarpatentr02changoog-04916, whose act is an appointment 1,900 characters on)
    learned = ("By an inquisition taken by the sheriff of Cambridge the king has learned that, whereas he, by writ of "
               "judgement, commanded the sheriff to deliver the manor, John Doget ravished Alice and carried her away.")
    assert rp.answered_at_end(learned) == ""
    # only a recital is read at its end: an opening that names nothing else stays "other"
    plain = RECITAL.replace("Whereas Robert de Hete is indicted", "Robert de Hete, indicted")
    assert rp.answered_at_end(plain) == ""
    assert rp.act_of(plain, plain.index("ravished")) == "other"


def test_a_protection_or_memorandum_is_read_only_where_it_opens_the_entry():
    # patent-ia_calendarpatentr10offigoog-03363, patent-ia_calendarofpaten04grea-03673, close-ia_calendarofclos01grea-02094
    assert rp.named_at_opening("Protection, for one year, for Joan, late the wife of Gilbert de Toutheby") == "protection"
    assert rp.named_at_opening("Safe-conduct for John de Leycestre, serjeant at arms") == "protection"
    assert rp.named_at_opening("Memorandum of a mainprise under a pain of 100/., made in chancery") == "memorandum"
    # an act ACTS knows is read first ("Memorandum of acknowledgment" is an acknowledgment, as on 28 November)
    assert rp.named_at_opening("Memorandum of acknowledgment by John de Ufford") == "acknowledgment"
    # inside an act the word is no act: "Indemnity to John, bishop of Exeter ... under the king's protection"
    inside = ("Indemnity, under the king's protection, to John, bishop of Exeter, with respect to his taking of "
              "Margaret daughter and heir of Thomas de Moun.")
    assert inside.index("protection") < rp.OPENING_CHARS
    assert rp.named_at_opening(inside) == ""
    assert rp.act_of(inside, inside.index("taking")) == "other"


def test_an_inquisition_s_record_is_an_inquisition_not_its_warrant():
    # 8 of the 12 inq-misc reader rows read "order" from their own warrant ("2216. Writ to the sheriff of
    # Northampton to enquire whether"), 1 "grant" from a grant the jurors recite
    misc = ("2216. Writ to the sheriff of Northampton to enquire whether William son of Ralph ravished Joan daughter of "
            "Hugh. Inquisition: he did not.")
    granted = ("153. Writ to John Abel, escheator. The said late king granted the wardship of the said manor and the "
               "marriage of the heir, whom Robert ravished.")
    conn = _corpus([("misc", misc), ("granted", granted), ("order", HEIR.replace("eloigned", "ravished"))])
    conn.execute("INSERT INTO roll_types VALUES (3, 'inq-misc')")
    conn.execute("UPDATE entries SET roll_type_id = 3 WHERE slug IN ('misc', 'granted')")
    got = {r["slug"]: r for r in rp.survey(conn, out=None, hand=None)["rows"]}
    assert got["misc"]["act"] == "inquisition" and got["granted"]["act"] == "inquisition"
    assert got["order"]["act"] == "order"


# The 80 rows still "other" (2026-12-01): a man of a pardon list, whose act is the list's head some rows before; a
# "The like" whose base etl.likelinks took from an editors' note; and Latin "abducere" of oaks.

def _ordered(texts):
    conn = _corpus(texts)
    conn.execute("ALTER TABLE entries ADD COLUMN entry_order INTEGER")
    conn.execute("UPDATE entries SET entry_order = id")
    return conn


STEYNES = ("Pardon to Walter atte Steynes of Whatton of the king's suit for the death of John son of Robert Watsone, "
           "as the king has learned that he killed him in self defence.")
ASKING = ("The like, at the asking of Edward, prince of Wales, and for good service done in the war of France, to the "
          "following, viz.: Thomas Merk. Letters of pardon, at the asking of the prince, for the following :")
ASTYN = "Adam Astyn, for the rape of Agnes Fraunceys of Bolton, co. Lancaster."
DERBY = "William de Derby, for the death of Richard Ewe of Perthyngton and for robbing the said Richard."


def test_a_man_of_a_pardon_list_takes_the_act_of_its_head():
    # e3v11's list: the pardon, the head naming pardon in its own clause, a man between, then Adam Astyn
    conn = _ordered([("steynes", STEYNES), ("head", ASKING), ("derby", DERBY), ("astyn", ASTYN)])
    got = {r["slug"]: r for r in rp.survey(conn, out=None, hand=None)["rows"]}
    assert got["astyn"]["act"] == "pardon"


def test_a_list_headed_by_the_like_takes_the_act_the_like_repeats():
    # "The like to the under-mentioned, viz." names no act: the list's act is the one before it, the pardon
    rapere = "Richard le Rapere of York for the death of Agnes Joye daughter of Alice Louely. By p.s."
    geveyli = "Thomas de Geveyli for the rape of Isabella de Treverbyn and other felonies. By p.s."
    berewyk = ("Pardon to Thomas de Berewyk, on account of good service in Scotland, for the death of Hervy de "
               "Bilton and for other felonies. By p.s.")
    conn = _ordered([("berewyk", berewyk), ("head", "The like to the under-mentioned, viz."), ("rapere", rapere),
                     ("geveyli", geveyli)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["geveyli"] == "pardon"


def test_a_man_with_no_list_head_before_the_act_reached_reads_no_act():
    # blacgoog-02118: the first act walking back is a commission, and no head stands between: the list is not
    # read as one act
    comm = ("Commission of oyer and terminer to William de Bereford and John de Bosco, on complaint by the abbot of "
            "Abyndon touching his yearly fair.")
    man = "William son of Nicholas de Veteri Ponte, for the rape of Maud wife of Simon, and of his outlawry."
    conn = _ordered([("comm", comm), ("x", "Alan le Venur, for trespasses."), ("man", man)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["man"] == "other"


def test_a_list_head_whose_clause_names_no_act_reads_none():
    # 01785: "By p.s. to the following, in consideration of their service" names no act, and is no like: refused,
    # though a licence stands beyond it
    lic = "Licence for Alexander de Balliolo to grant in fee simple the manor of Benyngton."
    frag = ("to the prior and convent of Crouland, for a fine of 40 marks. By p.s. to the following, in "
            "consideration of their service in Scotland :")
    man = "Robert de Kayton for the rape of Beatrice daughter of Elias, and for the death of Elias."
    conn = _ordered([("lic", lic), ("frag", frag), ("man", man)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["man"] == "other"


def test_a_list_walk_stops_at_the_act_it_reaches():
    # a head beyond the first act reached is another list's: 03047's pardon ends ": —", with no "following"
    head = "Pardon to Thomas Hankokson. Like letters of pardon for the following : Roger son of Richard."
    lic = "Licence for the abbot of Westminster to acquire land in mortmain."
    man = "Robert de Carynton, in the company of the prince, for the ravishment of Cecily daughter of Robert."
    conn = _ordered([("head", head), ("lic", lic), ("man", man)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["man"] == "other"


NOTE_LIKE = ("The like to Henry le Scrope and Hugh de Louthre, on complaint by Roger de Nonewyk that Robert de Maners "
             "and others ravished Joan his wife and carried away his goods.")
SCROPE_COMM = ("Commission of oyer and terminer to William Inge and Robert de Harwedon, on complaint by Hugh le "
               "Despenser touching an assault at Colne.")


def test_a_like_whose_base_is_an_editors_note_takes_the_act_before_it():
    # calendarofpaten02grea-02445: likelinks took "Writs.] By K." (the tail of "[Parl. Writs.]") as its base
    conn = _ordered([("comm", SCROPE_COMM), ("note", "Writs.] By K."), ("like", NOTE_LIKE)])
    conn.execute("ALTER TABLE entries ADD COLUMN like_of_entry_id INTEGER")
    conn.execute("UPDATE entries SET like_of_entry_id = 2 WHERE slug = 'like'")
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["like"] == "commission"


def test_a_like_whose_base_is_a_fragment_or_a_page_head_takes_the_act_before_it():
    for base in ("of the will of Eleanor, late held in dower on the day of her death.",
                 ") and others took and carried away his goods. By K.",
                 ". 485 Membrane 6d William Leoun and others took and carried away the goods.",
                 "If. Parr I. 593 Membrane 7d Roger le Bakere and others hunted therein.",
                 "Vacated because otherwise below by the same fine."):
        conn = _ordered([("comm", SCROPE_COMM), ("base", base), ("like", NOTE_LIKE)])
        conn.execute("ALTER TABLE entries ADD COLUMN like_of_entry_id INTEGER")
        conn.execute("UPDATE entries SET like_of_entry_id = 2 WHERE slug = 'like'")
        assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["like"] == "commission", base


def test_a_like_whose_base_names_an_act_the_reader_does_not_know_stays_other():
    # britgoog-04055: its base opens "Confirmation of a demise", no note and no fragment: the act before it (a grant)
    # is not the act repeated
    conf = "Confirmation of a demise for life by John of Brittany, earl of Rychemond, to Thomas de Fencotes."
    grant = "Grant, at the request of the same Geoffrey, to John Ace of the office of bailiff errant."
    like = "The like to the same of the abduction of Eleanor, late the wife of Hugh le Despenser, at the same place."
    conn = _ordered([("grant", grant), ("conf", conf), ("like", like)])
    conn.execute("ALTER TABLE entries ADD COLUMN like_of_entry_id INTEGER")
    conn.execute("UPDATE entries SET like_of_entry_id = 2 WHERE slug = 'like'")
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["like"] == "other"


def test_latin_abducere_of_oaks_is_goods_not_a_person():
    # the Close Rolls of Henry III: the king's grantees fell oaks and carry them away
    for text in ("Mandatum est Roberto de Ros quod residuum de xv. quercubus quod deest priori de Lenton', quas rex ei "
                 "dedit, permittat ipsum priorem sine impedimento prosternere et abducere. Teste rege ut supra.",
                 "Mandatum est P. de RivalT quod permittat ipeoa abbatem et moi dictum quercum pr< ad quarreram illam "
                 "c i m ipsam quercum abducere, de dono T. rege apud Lamb'.",
                 "Rex concessit quantum neccesse fuerit ad se hospitandum ibidem ; et inde sine impedimento chiminagii "
                 "abducere et extrahere. Teste rege apud Westmonasterium.",
                 "Mandatum est quod non permitterent aliqua mercimonia extra regnum regis abduci. Teste rege.",
                 "Mandatum est quod permittat eosdem fratres libere prosternere et ad domum suam abducere. Teste rege."):
        word = "abduci" if "abduci." in text else "abducere"
        at = text.index(word)
        assert rp.sense_of(text, at, at + len(word), "latin-abduct") == "goods", text[:40]
    taken = "Willelmus de Bosco Aliciam filiam Roberti vi abduxit et in custodia sua detinuit contra voluntatem suam."
    at = taken.index("abduxit")
    assert rp.sense_of(taken, at, at + len("abduxit"), "latin-abduct") != "goods"   # a person taken stays a case


def test_a_like_whose_base_is_a_note_inside_a_run_of_likes_takes_the_run_s_act():
    # calendarofpaten03grea-00927: "Vacated because otherwise below by the same fine." stands inside a run of likes,
    # so the row before the note is another like; the run's act is the commission before it
    run_like = "The like to John de Thorpe and Simon de Hedersete, on complaint by Alice de Kirkeby touching a trespass."
    conn = _ordered([("comm", SCROPE_COMM), ("a", run_like), ("note", "Vacated because otherwise below by the same "
                     "fine."), ("like", NOTE_LIKE)])
    conn.execute("ALTER TABLE entries ADD COLUMN like_of_entry_id INTEGER")
    conn.execute("UPDATE entries SET like_of_entry_id = 1 WHERE slug = 'a'")
    conn.execute("UPDATE entries SET like_of_entry_id = 3 WHERE slug = 'like'")
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["like"] == "commission"


def test_a_list_is_read_by_the_head_nearest_its_men():
    # a row can hold two heads: the last one before the men is theirs ("granted to the following persons" earlier in
    # the row is another list's); and "for the following" is a head as "to the following" is
    two = ("John Gyse, for the death of Walter, granted to the following persons. By p.s. Pardon in like terms to "
           "the following :")
    conn = _ordered([("two", two), ("astyn", ASTYN)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["astyn"] == "pardon"
    hank = "Pardon to Thomas Hankokson, for good service done. Like letters of pardon for the following :"
    conn = _ordered([("hank", hank), ("astyn", ASTYN)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["astyn"] == "pardon"


def test_a_head_s_clause_that_opens_with_to_is_no_order():
    # a fragment "to the prior of Crouland, for his service, to the following :" names no act: the ACTS order's
    # opening "to the" reads an entry's opening, not a clause's
    frag = "to the prior and convent of Crouland, for his service, to the following :"
    lic = "Licence for Alexander de Balliolo to grant in fee simple the manor of Benyngton."
    conn = _ordered([("lic", lic), ("frag", frag), ("astyn", ASTYN)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["astyn"] == "other"


def test_a_recital_after_a_list_s_head_is_no_man_of_the_list():
    # only an entry that opens as a man of a list is walked: a recital whose king restores (no act) stays "other"
    recital = ("Whereas Robert de Hete is indicted of having ravished Elizabeth late the wife of John de Hete; the "
               "king has restored to him his lands.")
    conn = _ordered([("head", "Pardon to the following, by reason of their service in Scotland :"),
                     ("recital", recital)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["recital"] == "other"


def test_an_entry_opening_with_an_act_s_noun_is_no_man_of_a_list():
    # e3v13-02419: "Appointment, during pleasure, of" names an act ACTS does not read ("appointment of" split); walked,
    # it took another commission's "The like to the following" six rows up
    comm = ("Commission to Thomas de Gretwell and John de Kelby to collect wool in the counties. By bill of the "
            "treasurer. The like to the following in the counties named :")
    appt = "Appointment, during pleasure, of Bernard Cok to arrest John Brok, who ravished Joan wife of Walter Cole."
    conn = _ordered([("comm", comm), ("appt", appt)])
    assert {r["slug"]: r["act"] for r in rp.survey(conn, out=None, hand=None)["rows"]}["appt"] == "other"
