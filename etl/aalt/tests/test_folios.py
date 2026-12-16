"""The folio inside the place name: that it comes out, that the place is left
whole, and that a destroyed numeral is never repaired into a citation.

Every string here is a real `raw_location_text` from the served papal corpus,
not an invented one. No network, no served corpus at test time."""
import sqlite3

from etl.aalt import folios

# The glyph set the corpus derivation produced. Passed explicitly so these
# tests state what they depend on instead of reading a file that a curator
# may later have edited.
MARKERS = {"f", "ff", "£", "t", "i", "j", "c", "(", "e", "{", "ë"}


def test_the_folio_comes_out_and_the_place_is_left_whole():
    place, f = folios.split("Avignon. (f. 26 d.)", MARKERS)
    assert place == "Avignon"
    assert (f.number, f.side, f.confidence) == (26, "d", "exact")


def test_a_damaged_marker_is_still_a_folio():
    # `f` read as `£` is the single commonest damage in this series: 1,280
    # parentheses open with it, and the old pattern asked for a literal f.
    place, f = folios.split("Lyons. (£ 26d.)", MARKERS)
    assert place == "Lyons"
    assert (f.number, f.side) == (26, "d")


def test_an_unclosed_bracket_is_still_a_folio():
    place, f = folios.split("St. Peter's, Rome, (f. 22\\>", MARKERS)
    assert place == "St. Peter's, Rome"
    assert f is not None


def test_a_destroyed_numeral_is_kept_and_never_repaired():
    # "lid." is "11d." with the 1s read as an l and an i. The leaf is not
    # recoverable from the string, so no number is offered and the raw
    # survives for a reader to judge.
    place, f = folios.split("Avignon, (f. lid.)", MARKERS)
    assert place == "Avignon"
    assert f.number is None and f.raw == "lid." and f.confidence == "uncertain"


def test_clear_leading_digits_are_still_not_a_citation():
    """The rule that costs the most and is worth it.

    "(f. 9 Id.)" is folio 91d — the 1 was read as an I and drifted a space.
    Taking the leading run would cite folio 9, a real leaf holding a different
    writ, and look authoritative doing it."""
    _place, f = folios.split("Orvieto. (f. 9 Id.)", MARKERS)
    assert f is not None and f.number is None


def test_the_printed_spread_is_two_leaves():
    _place, f = folios.split("Avignon. (ff. 117, 118d.)", MARKERS)
    assert (f.number, f.number_to, f.side) == (117, 118, "d")
    assert f.ref == "ff.117-118d"


def test_the_editors_note_that_the_register_is_damaged():
    place, f = folios.split("Lateran. (fragment, f . 9.)", MARKERS)
    assert place == "Lateran" and f.fragment is True and f.number == 9


def test_the_comma_splits_the_itinerary_as_surely_as_the_folio():
    # "Avignon," and "Avignon" are one place printed two ways.
    assert folios.split("Avignon,", MARKERS)[0] == "Avignon"
    assert folios.split("Avignon", MARKERS)[0] == "Avignon"


def test_a_location_that_is_only_a_folio_leaves_no_place():
    place, f = folios.split("(f. 262c?.)", MARKERS)
    assert place is None and f is not None


def test_an_editors_note_is_not_a_folio():
    # These share the bracket and nothing else. "See Vol. 34, f. 26." is a
    # cross-reference and "(sic)" is a remark; neither is this entry's leaf.
    for text in ("Westminster (See Vol. 34, f. 26.)", "Rome (sic)",
                 "Avignon (As above, p. 129.)"):
        assert folios.split(text, MARKERS)[1] is None, text


def test_a_word_is_never_a_marker_however_numeric_it_looks():
    """`No.` and `See` open a numeral 100% of the time and are references
    too — just not to a folio. Only the word test tells them from a broken
    `f`, which is why `classify` asks it before it asks the proportion."""
    assert folios.classify("no", 1.0, 15, bar=0.65) == "word"
    assert folios.classify("see", 1.0, 9, bar=0.65) == "word"
    assert folios.classify("£", 0.99, 1280, bar=0.65) == "folio-marker"


def test_the_threshold_is_the_conventions_own_share():
    """Nothing here chose a number. `f.` is the printed convention, so no
    misreading of it can sit in the folio slot more reliably than it does."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "INSERT INTO roll_types VALUES (5,'papal');"
        "CREATE TABLE entries (raw_location_text TEXT, roll_type_id INT);")
    rows = ([("Avignon. (f. %d.)" % i, 5) for i in range(1, 21)]
            + [("Avignon. (£. %d.)" % i, 5) for i in range(1, 11)]
            + [("Avignon. (sic)", 5)] * 6)
    conn.executemany("INSERT INTO entries VALUES (?,?)", rows)
    graded = {r["marker"]: r["kind"] for r in folios.derive(conn)}
    assert graded["f"] == "folio-marker"
    assert graded["£"] == "folio-marker"
    assert graded["sic"] == "word"


def test_load_falls_back_to_the_convention_when_the_file_is_missing():
    """Reading fewer folios is a smaller fault than reading a bracket that
    was never one, so a fresh checkout still gets a clean "(f. 26d.)"."""
    got = folios.load("/nonexistent/folio_markers.csv")
    assert got == {"f", "ff"}
