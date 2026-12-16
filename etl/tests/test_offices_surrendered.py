"""The surrender-and-regrant classes of `scripts/offices_surrendered.py`, one entry each
(docs/NETWORK_FINDINGS_OFFICES_2026-11-10.md: 20 of 24 read right)."""
from scripts import offices_surrendered as osr


def test_the_same_holder_on_new_terms():
    t = ("Grant for life to Thomas Cotes of an annuity of 10l. from the issues of the county of Kent, in lieu of a like "
         "grant to him by letters patent, which he has surrendered.")
    assert osr.kind(t) == ("same holder", "him")


def test_a_partner_added_in_survivorship():
    t = ("Grant in survivorship to Robert Twyford and Thomas Staunton, esquire, of 18l. yearly from the manor of "
         "Bollessovere, co. Derby; in lieu of a grant thereof for life to the said Robert, surrendered.")
    assert osr.kind(t)[0] == "partner added"


def test_handed_to_someone_else():
    t = ("Grant, for life, to the king's esquire Thomas Saintbarbe of the offices of constable and porter of Gloucestre "
         "castle in lieu of a grant to Thomas Ros, who has surrendered it.")
    assert osr.kind(t) == ("handed on", "Thomas Ros")
