"""The readers of `scripts/old_grants.py` and the dating added to `scripts/lost_letters.py`, on entries that
once misled them (docs/OLD_GRANTS_2026-11-17.md)."""
import re

from scripts import lost_letters as ll
from scripts import old_grants as og


def test_a_like_confirmation_and_a_list_item_are_confirmations():
    assert og.why("The like, in favour of Peter Rede of Dovorr, of letters patent dated 10 March, 41 Edward III., being "
                  "a grant to him, for life, of 10 marks yearly from the issues of Kent.", {"recital"}) == "confirmed"
    assert og.why("Letters patent dated 20 August, 12 Richard II, granting the custody of the forest of Wanberge to John "
                  "Hemyngford for life.", {"recital"}) == "confirmed"
    assert og.why("Eatification of the estate which Robert Bron has in the offices of the chief serjeanties.",
                  {"recital"}) == "confirmed"


def test_a_renewal_under_the_new_seal():
    assert og.why("Renewal, under the seal now in use, of a charter dated at Windsor 21 January, 40 Henry III granting to "
                  "Richard, bishop of Exeter, a weekly market.", {"recital"}) == "renewed"


def test_the_entrys_own_vacated_note_is_not_an_old_grant_revoked():
    t = ("Grant for life to the king's serjeant Richard Somer of a tenement in Essex, as granted by letters patent dated "
         "4 May, 20 Henry VI. Vacated because surrendered.")
    assert og.why(t, {"recital"}) != "revoked"


def test_the_fate_a_note_gives():
    assert og.fate_of("Vacated because otherwise below.") == "replaced"
    assert og.fate_of("To Richard de Holebrok. Vacated, because on the Liberate roll.") == "replaced"
    assert og.fate_of("Cancelled on payment, acknowledged by Richard de Granby.") == "paid"
    assert og.fate_of("Grant to John. Vacated because surrendered and cancelled.") == "surrendered"
    # the editor's note is no fate
    assert og.fate_of("The word 'Sumers' is here cancelled.") is None


def test_a_broken_seal_is_damage_and_the_editors_defaced_is_not():
    damaged = re.compile(og.TRACES["damaged"][1], re.I)
    assert damaged.search("Inspeximus of letters patent of Henry III. whereof the seal has been broken, dated at Reding")
    assert not damaged.search("Writ, 1 March, 17 Edward III (defaced). Buckingham.")


def test_the_kings_own_year():
    # Edward III acceded on 25 January 1327: his third year runs from 25 January 1329
    assert ll.own_year_date("of letters patent, dated 11 May in the king's third year, in his favour", "edw3") == "1329-05-11"
    assert ll.own_year_date("dated 12 Decemberin the king's fortieth year, which have been lost", "edw3") == "1366-12-12"
    assert ll.own_year_date("letters patent in his favour, the original letters lost", "edw3") == ""
