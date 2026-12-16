"""The reader of `scripts/lost_letters.py`, on entries that once misled it.

Read by hand: 30 random rows, every row read as war, 55 placements
(docs/NETWORK_FINDINGS_LOST_LETTERS_2026-11-17.md). Each
test below is one of the misreadings found, or the reading that replaced it."""
from scripts import lost_letters as ll


def test_an_exemplification_on_oath_is_a_sworn_copy():
    r = ll.read("Exemplification, at the request of John Cophill, of the tenour of the enrolment of letters patent dated "
                "7 November, 1 Henry IV (see p. 72). These letters have been accidentally lost, as he and John Cliderowe "
                "have taken oath in Chancery, and will be surrendered if found.")
    assert (r["cause"], r["sworn"], r["swearer"]) == ("accident", "both", "the holder")
    assert r["cited"][0][0] == "1399-11-07"
    assert ll.act_of("Exemplification, at the request of John Cophill", r["doc"], "patent") == "copied"


def test_the_scans_lust_is_lost_and_the_swearer_another_man():
    r = ll.read("Exemplification, at the request of the burgesses of the town of Malmesbury, of the tenour of the enrolment "
                "of a charter. These letters have been casually lust, as John Fryse has made oath in Chancery, and will be "
                "surrendered if found.")
    assert (r["holder"], r["swearer"]) == ("a town", "another person")


def test_one_failed_reading_does_not_hide_the_next():
    # "Exemplification, on the oath ... that" fails as a clause; the originals after it must still be read
    r = ll.read("Exemplification, on the oath of Thomas de Dacre, knight, that the originals have been lost and will be "
                "surrendered, if found, of letters patent dated 8 July, 24 Henry VI.")
    assert r and r["clause"] == "originals have been lost"


def test_burned_in_a_siege_is_war_and_the_grant_is_made_again():
    t = ("Grant to Robert de Maule, in lieu of an annuity of 40l. at the exchequer lately granted to him by letters patent, "
         "which were burned in the siege of Calais, of 40l. yearly, to wit 20l. of the farm of Notingham.")
    r = ll.read(t)
    assert (r["cause"], r["what"]) == ("war", "an annuity or wages")
    assert ll.act_of(t, r["doc"], "patent") == "granted again"


def test_french_is_a_language_or_a_roll_not_a_war():
    r = ll.read("Exemplification, at the request of Thomas Beushef, yeoman of the king, of letters patent lost by accident, "
                "dated 22 March, 1 Richard II, confirming letters patent (in French) of the king when prince.")
    assert r["cause"] == "accident"
    r = ll.read("Exemplification of letters patent of protection. These letters have been casually lost, as Robert Achier "
                "has taken oath in Chancery, and will be surrendered if found. [French Roll, 9 Edward IV. m. 10.]")
    assert r["cause"] == "accident"


def test_no_document_lost():
    for t in ("Pardon to William Foghler of Sothecotes, for having stolen 6l. from William de Wandesford, chaplain.",
              "Vacated, because the writs were destroyed (fracta), and [it was] otherwise [ordered] by writ of privy seal.",
              "Order to the collectors, making taxation of the same according to his commission, as the prior has given "
              "the king to understand that those parts have been burnt by the Scotch rebels.",
              "Pardon to the king's lieges of the county of Northumberland, who for no small time have yearly been burned, "
              "despoiled and destroyed by sudden invasions of the king's enemies of Scotland.",
              "The date is supplied from the Fine Roll, the writ itself being badly torn.",
              "The casket shall be opened every three months, and if they are found to be good the masters shall have "
              "letters of acquittance."):
        assert ll.read(t) is None, t


# The place for the map. A small gazetteer stands in for the corpus's.
LOOK = ({}, {"york": "Yorkshire", "suthampton": "Hampshire", "edmund": "Suffolk", "hextildesham": "Suffolk"}, {})
BUSY = {"york", "suthampton", "edmund"}


def place(t: str) -> str:
    return ll.county_of(t, "a person, no rank given", "", LOOK, (len(t) - 20, len(t)), "patent", BUSY)[1]


def test_where_the_holder_lived():
    assert place("Exemplification, at the request of Peter a Clyf of Suthampton, merchant, of letters patent.") == "Hampshire"


def test_a_sealing_place_a_man_and_a_stray_row_are_no_place():
    assert place("Exemplification of a charter dated at York, 12 November, 12 Edward II, now lost.") == ""
    assert place("To Roger son and heir of Edmund de Mortuo Mari earl of March, whose letters were lost.") == ""
    # the corpus's only "Hexham" row (1 entry) is in Suffolk
    assert place("Inspeximus of an inquisition touching the possessions of the prior of Hextildesham.") == ""
