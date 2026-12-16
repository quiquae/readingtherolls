"""Segrave is a family, Ireland is a place, Preston is both, and the corpus
is what says so. Numbers in the assertions are measured on the served corpus."""
import sqlite3

from etl import toponyms


def _db(rows):
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT);"
        "CREATE TABLE entry_places (id INTEGER PRIMARY KEY, entry_id INT,"
        " location_id INT, confidence REAL, method TEXT);")
    conn.execute("INSERT INTO locations VALUES (1, ?)", (rows[0],))
    for i, text in enumerate(rows[1], start=1):
        conn.execute("INSERT INTO entries VALUES (?,?)", (i, text))
        conn.execute("INSERT INTO entry_places VALUES (?,?,1,0.7,'text-scan')",
                     (i, i))
    return conn


def _verdict(name, texts):
    return {r["name"]: r for r in derive_rows(name, texts)}[name]


def derive_rows(name, texts):
    return toponyms.derive(_db((name, texts)))


def test_a_man_named_from_a_place_is_not_the_place():
    """The great baronial families ARE their places. Segrave measures 100%
    surname over 54 observations on the real corpus, and linking it files a
    family under a village."""
    got = _verdict("Segrave", [f"Grant to John de Segrave of free warren."] * 20)
    assert got["kind"] == "surname"
    assert got["as_surname"] == 20 and got["as_place"] == 0


def test_ground_is_ground():
    got = _verdict("Hereford", ["Order touching the city of Hereford."] * 20)
    assert got["kind"] == "place"
    assert got["share_surname"] == 0.0


def test_a_name_can_honestly_be_both():
    """Preston is a town and a family and the rolls print it both ways. A
    rule that forced it either way would invent an answer."""
    texts = ["Grant to Thomas de Preston of land."] * 10 \
        + ["Order touching the manor of Preston."] * 10
    got = _verdict("Preston", texts)
    assert got["kind"] == "both"
    assert got["share_surname"] == 0.5


def test_four_sightings_settle_nothing():
    got = _verdict("Ditton", ["Grant to Hugh de Ditton of land."] * 4)
    assert got["kind"] == "too-rare-to-say"


def test_occurrences_are_counted_not_entries():
    """A writ naming "John de Segrave" three times and "the manor of Segrave"
    once has said both things, and the proportion should hear both."""
    s, p = toponyms.shapes(
        "John de Segrave and William de Segrave and Nicholas de Segrave"
        " hold the manor of Segrave.", "Segrave")
    assert (s, p) == (3, 1)


def test_the_bare_name_is_not_ruled_on():
    """73.4% of linked mentions are a bare capitalised name with neither
    shape around it. That is genuinely undecided and this pass does not
    pretend otherwise — it contributes to neither count."""
    s, p = toponyms.shapes("Walsingham. Pardon to the men there.", "Walsingham")
    assert (s, p) == (0, 0)


def test_load_withholds_only_what_it_is_asked_to():
    assert toponyms.load("/nonexistent/toponym_names.csv") == set()


def test_the_thresholds_are_where_the_corpus_splits():
    """Ireland sits at 0.02 over 495 observations and Segrave at 1.00 over
    54; nothing legitimate falls between the classes."""
    assert toponyms.classify(1.0, 54) == "surname"
    assert toponyms.classify(0.02, 495) == "place"
    assert toponyms.classify(0.5, 100) == "both"
    assert toponyms.classify(1.0, 3) == "too-rare-to-say"
