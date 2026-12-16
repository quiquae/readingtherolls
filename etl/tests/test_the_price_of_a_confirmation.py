"""The reader of `scripts/confirmation_prices.py`, on entries that once misled it.

The scan reads ½ as 4: "For 4 mark paid" is half a mark, and read as four it
put the median fee at 3 marks instead of 1.5."""
from scripts import confirmation_prices as cp

TABLE = [("hen4", "1399-09-30", "1413-03-20"), ("ric2", "1377-06-22", "1399-09-29"), ("edw3", "1327-01-25", "1377-06-21")]


def test_four_mark_singular_is_half_a_mark():
    r = cp.read("Inspeximus and confirmation to the men of Acleye, co. Norfolk, of letters patent dated 17 November, "
                "6 Henry VI. For 4 mark paid in the hanaper.", TABLE)
    assert (r["terms"], r["pence"]) == ("fine", 80)


def test_a_fee_the_scan_ran_together_or_cut_short_or_wrote_in_words_is_read():
    """10 December 2026: 104 of the 9,148 confirmations read as feeless print a fee in the hanaper; 45 are read now,
    where the scan wrote "100s.paid", cut the word short at the page's foot ("hanape", "hana") or the calendar gave the
    sum in words ("For one mark")."""
    close = cp.read("Inspeximus and confirmation to John Wodehous of letters patent dated 12 May, 1 Henry IV, granting to "
                    "him for life 10 marks yearly; so that he be not retained with anyone else. ByK. & for 100s.paid in the "
                    "hanaper.", TABLE)
    assert (close["terms"], close["pence"]) == ("fine", 1200)
    cut = cp.read("Inspeximus and confirmation to John Smyth of letters patent granting to him for life 3d. daily; so that "
                  "he be not retained with anyone else. ByK. & for 2 marks paid in the hanape", TABLE)
    assert (cut["terms"], cut["pence"]) == ("fine", 320)
    words = cp.read("Inspeximus and confirmation to Nicholas Cheyne, for life, of the office of constable of his castle of "
                    "Caurs. For one mark paid in the hanaper.", TABLE)
    assert (words["terms"], words["pence"]) == ("fine", 160)
    # Two acts the scan ran into one entry: the act it opens with paid 20s.; the cut-short fee is the next act's.
    joined = cp.read("Inspeximus and confirmation to William Benys of letters patent dated 15 February, 1 Henry IV, "
                     "granting to him for life 3d. daily so that he be not retained with anyone else. ByK. & for 20$. paid "
                     "in the hanaper MEMBRANE 19. June 28. Inspeximus and confirmation to Eleanor the wife of Nicholas "
                     "Dagworth of letters patent dated 16 November, 2 Henry IV, granting to her for life the manors of "
                     "Maunfeld and Lyndeby. ByK. & for 5 marks paid in the hanape", TABLE)
    assert (joined["terms"], joined["pence"]) == ("fine", 240)


def test_a_half_mark_is_noted_as_read_from_a_4_only_where_it_was():
    """10 December 2026: every fee of 80d. carried the note "(the ½ read as 4)", and 412 of the 509 so noted print "½
    mark" or "6s. 8d." as the scan read them."""
    half = cp.read("Inspeximus and confirmation to the prior of Bath of a charter. By fine of ½ mark.", TABLE)
    assert (half["terms"], half["pence"], half["words"]) == ("fine", 80, "By fine of ½ mark")
    shillings = cp.read("Inspeximus and confirmation to the prior of Bath of a charter. By fine of 6s. 8d.", TABLE)
    assert (shillings["pence"], shillings["words"]) == (80, "By fine of 6s. 8d.")
    four = cp.read("Inspeximus and confirmation to the prior of Bath of a charter. For 4 mark paid in the hanaper.", TABLE)
    assert (four["pence"], four["words"]) == (80, "For 4 mark paid in the hanaper (the ½ read as 4)")


def test_four_marks_plural_is_four_marks():
    r = cp.read("Inspeximus and confirmation to the burgesses of New Wyndesore of a charter dated at Kenyngton, "
                "19 May, 17 Henry VI. For 4 marks paid in the hanaper.", TABLE)
    assert (r["terms"], r["pence"], r["grantee_type"]) == ("fine", 640, "town")


def test_a_lost_half_is_half_a_mark():
    r = cp.read("Inspeximus of letters patent, dated 20 October, 11 Edward I, granting licence for Nicholas Brisebon to "
                "build a horse-mill in Montgomery; and confirmation thereof to his kinsman and heir. By fine of mark. Hereford.",
                TABLE)
    assert (r["terms"], r["pence"]) == ("fine", 80)


def test_the_fee_is_the_closing_sum_not_a_recited_annuity():
    r = cp.read("Inspeximus and confirmation to Richard Gardemewe of letters patent 24 March, 22 Richard II, granting "
                "to him for life 20l. yearly from issues of the county of Kent. By p.s. and for 1 mark paid in the hanaper.",
                TABLE)
    assert (r["terms"], r["pence"], r["what"], r["cited"]) == ("fine", 160, "annuity_or_office", "ric2")


def test_in_favour_of_the_prior_and_monks_is_a_religious_house():
    r = cp.read("Inspeximus and confirmation in favour of the prior and monks of St. Nicholas, Exeter, of the following "
                "charters: 1. A charter of William I. By fine of 20s.", TABLE)
    assert (r["grantee_type"], r["pence"]) == ("religious", 240)


def test_the_scans_dollar_is_shillings():
    r = cp.read("Inspeximus and confirmation to Robert Lyversegge of letters patent dated 5 November, 10 Henry IV, "
                "granting to him for life 4d. daily. By K. & for 40$. paid in the hanaper.", TABLE)
    assert r["pence"] == 480


# The place of the house or town, for the map. A small gazetteer stands in for the corpus's.
HOUSE = {"barnwell": {"Cambridgeshire"}, "tavistock": {"Devon"}}
PLACES = {"radynges": "Berkshire", "bernewell": "Northamptonshire", "westminster": "Middlesex", "norwich": "Norfolk",
          "st mary": "Middlesex", "shaftesbury": "Dorset"}
MODERN = {"bernewell": "barnwell", "radynges": "reading"}
LOOK = (HOUSE, PLACES, MODERN)


def test_the_spliced_place_of_issue_gives_way_to_the_town():
    t = "Inspeximus and confirmation to the burgesses of the town of Westminster. Radynges of letters patent dated 20 February"
    assert cp.place_of(t, "town", "", LOOK) == ("Radynges", "Berkshire")


def test_a_spliced_place_of_issue_with_no_stop_gives_way_too():
    t = "Inspeximus of a writing of Margaret, abbess, and the convent of Westminster Shaftesbury, dated in their chapter house"
    assert cp.place_of(t, "religious", "Westminster", LOOK) == ("Shaftesbury", "Dorset")


def test_a_house_two_witnesses_put_in_two_counties_gets_no_dot():
    t = "Inspeximus and confirmation to the prior and canons of Bernewell, of letters patent dated 5 February"
    assert cp.place_of(t, "religious", "", LOOK) == ("", "")


def test_a_saint_is_no_place():
    t = "Inspeximus of letters patent of Astorgius, the abbot, and the convent of St. Mary, Lyre, of the order of St. Benedict"
    assert cp.place_of(t, "religious", "", LOOK) == ("", "")


def test_neither_of_two_places_the_place_of_issue_gets_no_dot():
    t = "Inspeximus and confirmation, in favour of the prior and canons of Norwich. Bernewelle, of a charter dated at Westminster"
    assert cp.place_of(t, "religious", "Westminster", LOOK) == ("", "")


def test_a_house_the_corpus_lacks_is_found_in_the_houses_list():
    t = "Inspeximus and confirmation to the abbot and convent of Tavistock of a charter dated at Winchester"
    assert cp.place_of(t, "religious", "Westminster", LOOK) == ("Tavistock", "Devon")


def test_a_places_own_name_beats_another_places_spelling():
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE locations (id INTEGER, canonical_name TEXT, county TEXT, entry_count INTEGER, display_name TEXT)")
    conn.execute("CREATE TABLE location_variants (location_id INTEGER, variant_name TEXT)")
    conn.executemany("INSERT INTO locations VALUES (?, ?, ?, ?, NULL)", [(9, "York", "Yorkshire", 17241), (4494, "Cork", "Cork", 11)])
    conn.executemany("INSERT INTO location_variants VALUES (?, ?)", [(9, "Cork"), (9, "York")])
    _, places, _ = cp.gazetteer(conn)
    assert places.get("york") == "Yorkshire" and "cork" not in places


# The audit of 10 November 2026: the two dearest fees were fines the letters recite, and
# the reader refused 528 confirmations with a fee for how the scan spelt their first word.

def test_a_fine_the_letters_recite_is_not_their_fee():
    r = cp.read("Confirmation, for a certain sum paid to the king, at the supplication of the executors of William lord of "
                "Latymer, of the late king s pardon to the said William of the fine of 20,000 marks imposed upon him for "
                "his misconduct while captain in Brittany. By p.s.", TABLE)
    assert r["terms"] == "no_figure"


def test_a_fine_remitted_or_made_for_something_else_is_not_the_fee():
    for t in ("Inspeximus of the record of a plea. Grant to John son of Reginald de Grey, who was at the taking of a "
              "stag with Reginald de Grey, whose fine of 300 marks has been remitted, that he be quit thereof.",
              "Exemplification of letters patent acknowledging the receipt from Joan Duket, abbess of Shaftesbury, of the "
              "fine of 100 marks which she made for the prioress and convent to have the custody of the abbey."):
        assert cp.read(t, TABLE)["terms"] == "no_figure"
    r = cp.read("Confirmation with additions to the abbot and convent of Ramsey of various grants. By K. and fine of "
                "80 marks, made before the Council.", TABLE)
    assert (r["terms"], r["pence"]) == ("fine", 80 * 160)


def test_the_half_read_as_a_pound_sign_or_a_bar_is_half_a_mark():
    for glyph in ("£", "J", "|", "\\", "^"):
        r = cp.read(f"Inspeximus and confirmation of letters patent of John, late bishop of Ely, granting for life to his "
                    f"squire the office of the parkership of Dounham. By fine of {glyph} mark.", TABLE)
        assert (r["terms"], r["pence"]) == ("fine", 80), glyph
    r = cp.read("Inspeximus and confirmation to John West of letters patent. By fine of 1 mark.", TABLE)
    assert r["pence"] == 160


def test_pounds_the_scan_read_as_seven_are_counted():
    r = cp.read("Confirmation of the foundation by the king s clerk Robert Wodelarke of the hall of St. Katharine the "
                "Virgin in Cambridge. By K. and for 187. 4s. 4d. paid in the hanaper.", TABLE)
    assert r["pence"] == 18 * 240 + 4 * 12 + 4


def test_a_confirmation_however_the_scan_spelt_it():
    for t in ("Insperimus and confirmation to William Pecche of letters patent", "Inspeaimus and confirmation to Peter",
              "and confirmation to William Hert of letters patent", "Confirmationto the abbot and convent of St. Albans",
              "Letters patent dated 4 March, 51 Edward III, inspecting and confirming letters patent",
              "The like, in favour of the abbot of Glastonbury, of letters patent, being an exemplification"):
        assert cp.opens_a_confirmation(t), t
    for t in ("Inspection of the rolls of the Exchequer", "Grant to the abbot in confirmation of his rights",
              "The like to the same for one year", "Pardon to John Pilk for trespass"):
        assert not cp.opens_a_confirmation(t), t


def test_a_fine_recited_as_his_or_as_imposed_is_not_the_fee():
    # each rule alone: "his fine of" with nothing after it to say so, and "a fine of ... imposed"
    for t in ("Inspeximus and confirmation of letters patent pardoning John Bloyou, and pardon to him of his fine of "
              "40 marks for the said trespass in the forest of Dertemore. By p.s.",
              "Inspeximus and confirmation of letters patent pardoning John Bloyou a fine of 100 marks imposed upon him "
              "for trespasses in the forest. By p.s."):
        assert cp.read(t, TABLE)["terms"] == "no_figure", t


def test_what_was_confirmed_and_who_asked_are_sorted():
    r = cp.read("Inspeximus and confirmation to the abbot and convent of Bukfast of a charter granting them a weekly "
                "market and a yearly fair at Bukfast. For 1 mark paid in the hanaper.", TABLE)
    assert (r["grant"], r["asker"]) == ("a market or fair", "an abbey")
    r = cp.read("Inspeximus and confirmation to John Pilkyngton, knight, of letters granting to him for life 20l. yearly "
                "at the Exchequer. By p.s. and for 20s. paid in the hanaper.", TABLE)
    assert (r["grant"], r["asker"]) == ("an annuity or rent for life", "a knight")


def test_the_published_pages_have_a_light_lock_once():
    from scripts import price_pages_site as site
    page = site.gated("<html><head></head><body><main>x</main></body></html>")
    assert page.count('id="gate"') == 1 and "localStorage" in page and site.GATE_WORD in page
    assert page.index('id="gate"') < page.index("<main>")
