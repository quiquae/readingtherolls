"""A downloaded volume that the gap report cannot see is worse than a missing one.

etl.aalt.acquire decides where a volume lands by slugifying the series column
of whichever list it read, and etl.aalt.gapfill decides which volumes to probe
by walking a hardcoded map of those same directory names. Nothing joins the
two, and a directory absent from the map is silently skipped rather than
reported, so the volume sits on disk, is never probed, and the gap it fills is
still shown to readers as a hole. Fifteen volumes went that way at once when
acquire learned the inventory's name for the Latin Close Rolls.
"""
import csv
import os

from etl.aalt import gapfill
from etl.aalt.discover import SERIES_QUERIES
from etl.textnorm import slugify

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INVENTORY = os.path.join(ROOT, "data", "aalt", "aalt_calendar_inventory.csv")


def _inventory_series() -> set:
    if not os.path.exists(INVENTORY):
        return set()
    with open(INVENTORY, newline="", encoding="utf-8") as fh:
        return {r["series"] for r in csv.DictReader(fh) if r.get("series")}


def _unreported(series: set) -> list:
    """Series acquire would file where the gap report never looks.

    A series named in NOT_A_ROLL is a decision and does not count; anything
    else is the oversight this test exists to catch."""
    return sorted(s for s in series
                  if slugify(s, "_") not in gapfill.SERIES_DIRS
                  and slugify(s, "_") not in gapfill.NOT_A_ROLL)


def test_every_directory_the_inventory_can_create_is_probed():
    """acquire's non-candidate path names directories after the AALT inventory."""
    missing = _unreported(_inventory_series())
    assert missing == [], (
        "etl.aalt.acquire will write these series to directories the gap report"
        f" never opens: {missing}")


def test_every_directory_discovery_can_create_is_probed():
    """acquire's --candidates path names directories after discover's series."""
    missing = _unreported(set(SERIES_QUERIES))
    assert missing == [], (
        f"discovered series with nowhere to be reported: {missing}")


def test_a_series_is_either_reported_or_declined_never_both():
    """NOT_A_ROLL is an exclusion list, so a name in it must not also be mapped,
    or the exclusion would read as deliberate while the volume was probed."""
    assert not (gapfill.NOT_A_ROLL & set(gapfill.SERIES_DIRS))


def test_the_latin_editions_feed_their_english_series():
    """Rotuli Chartarum is charter rolls and the Latin Close Rolls are close
    rolls, whatever the title page calls them. Filing them under their own roll
    type would leave the English series looking as empty as before."""
    assert gapfill.SERIES_DIRS["rotuli_chartarum_record_commission"] == "charter"
    assert gapfill.SERIES_DIRS["close_rolls_latin_edition"] == "close"
    assert gapfill.SERIES_DIRS["patent_rolls_henry_iii"] == "patent"


def test_every_roll_probed_is_a_roll_type_the_corpus_has():
    """A directory mapped to a roll code nothing serves would fill no gap."""
    assert set(gapfill.SERIES_DIRS.values()) <= {
        "patent", "close", "fine", "charter", "liberate", "ipm", "papal",
        "inq-misc"}
