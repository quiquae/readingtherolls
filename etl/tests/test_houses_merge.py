"""One house, one row; two houses, two rows.

The clerks spell Ramsey six ways and the file proposed it six times, asking
a curator to decide the same house over and over. Joining them is only safe
if the join cannot swallow a second house that happens to share a
dedication, which is the standing danger in this corpus: "St. Mary" heads a
dozen houses in a dozen counties.
"""
from etl.houses import merge_spellings


def _row(name, kind="abbey", mentions=10, index_name="", titles="abbot:10",
         status="proposed"):
    return {"key": name.lower(), "name": name, "index_name": index_name,
            "kind": kind, "order": "", "county": "", "place": "",
            "place_slug": "", "place_confidence": "", "mentions": mentions,
            "entries": mentions, "first_year": "1300", "last_year": "1350",
            "titles": titles, "index_volumes": 0, "confidence": "uncertain",
            "evidence": "x; y", "example_entries": "", "status": status,
            "decided_by": "test", "note": ""}


def test_the_clerks_six_spellings_are_one_abbey():
    rows = merge_spellings([
        _row("Rameseye", mentions=446), _row("Ramesey", mentions=65),
        _row("Rammeseye", mentions=31), _row("Ramese", mentions=23),
        _row("Ramseye", mentions=11), _row("Rammeseie", mentions=5)],
        quiet=True)
    assert len(rows) == 1
    assert rows[0]["mentions"] == 581            # every mention counted once
    for spelling in ("Rameseye", "Rammeseie"):   # and none of them lost
        assert spelling in rows[0]["spellings"]


def test_one_dedication_over_two_places_stays_two_houses():
    rows = merge_spellings([_row("St. Mary, York"),
                            _row("St. Mary, Winchester")], quiet=True)
    assert len(rows) == 2, [r["name"] for r in rows]


def test_a_priory_and_an_abbey_of_one_name_stay_apart():
    rows = merge_spellings([_row("Lewes", kind="priory"),
                            _row("Lewes", kind="abbey")], quiet=True)
    assert len(rows) == 2


def test_the_printed_index_names_the_survivor():
    """The editors' headword wins over the commonest spelling, as it does
    for families: the index is the naming authority."""
    rows = merge_spellings([
        _row("Abyndon", mentions=346),
        _row("Abbendon", mentions=31, index_name="Abingdon abbey")], quiet=True)
    assert len(rows) == 1
    assert rows[0]["name"] == "Abingdon abbey"
    assert rows[0]["confidence"] == "exact"


def test_a_human_decision_is_never_merged_away():
    rows = merge_spellings([
        _row("Wenlok", mentions=363),
        _row("Wenloc", mentions=11, status="confirmed")], quiet=True)
    assert len(rows) == 1
    assert rows[0]["status"] == "confirmed"


def test_five_mentions_and_a_name_the_rolls_use_is_assertable():
    """The owner's line: five mentions, named as an institution or by its
    head. Below it, or named only by an order word, it stays uncertain."""
    named = merge_spellings([_row("Sporle", mentions=5, titles="prior:5")],
                            quiet=True)[0]
    assert named["confidence"] == "inferred"
    thin = merge_spellings([_row("Sporle", mentions=4, titles="prior:4")],
                           quiet=True)[0]
    assert thin["confidence"] == "uncertain"
    order_only = merge_spellings([_row("England", kind="friary", mentions=124,
                                       titles="friars:124")], quiet=True)[0]
    assert order_only["confidence"] == "uncertain"
