"""The rolls AALT's reign tables link, with the term their slot gives
(web/aalt/catalogue.py). Fixture: the 1377 and 1380 rows of RichardII.html."""
from pathlib import Path

from web.aalt.catalogue import load_catalogue, parse_reign_page

FIXTURE = (Path(__file__).parent / "fixtures" / "aalt" / "reign_rows.html").read_text()


def _rows(series):
    return {r.piece: r for r in parse_reign_page(FIXTURE, "RichardII.html")
            if r.series == series}


def test_slots_are_hilary_easter_trinity_michaelmas():
    rows = _rows("KB27")
    assert (rows["476"].term, rows["477"].term, rows["478"].term,
            rows["479"].term) == ("Hilary", "Easter", "Trinity", "Michaelmas")
    assert rows["477"].year == 1380
    assert rows["477"].url == "http://aalt.law.uh.edu/AALT2/R2/KB27no477"


def test_a_bracketed_slot_holds_two_rolls():
    rows = _rows("CP40")
    assert rows["466"].term == rows["467"].term == "Trinity"
    assert rows["468"].term == "Michaelmas" and rows["468"].year == 1377


def test_empty_slots_still_count():
    assert _rows("KB27")["467"].term == "Michaelmas"


def test_snapshot_covers_the_reign_pages():
    cat = load_catalogue()
    assert len(cat) >= 8771
    assert cat[("KB27", "477")].url.endswith("/AALT2/R2/KB27no477")
    assert cat[("KB27", "477")].term == "Easter"
    assert cat[("CP40", "647")].term == "Michaelmas" and cat[("CP40", "647")].year == 1422


def test_a_second_folder_for_one_piece_is_kept():
    assert "http://aalt.law.uh.edu/AALT6/R2/CP40no466" in load_catalogue()[("CP40", "466")].also
