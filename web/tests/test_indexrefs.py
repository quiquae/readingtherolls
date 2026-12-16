"""Index cross-references: parsing and family-suggestion integration."""

import sqlite3

from etl.indexrefs import xrefs_in_text, write_table, harvest  # noqa: F401
from etl.phonetic import skeleton
from web.analytics import similar_families


def test_xref_parse_keeps_spelling_refs_drops_office_refs():
    text = """Salvagius
.
See
Sauvage.
Hereford
, earl of.
See
Bohun.
Sadebergh
.
See
Sedbergh.
"""
    pairs = list(xrefs_in_text(text))
    assert ("Salvagius", "Sauvage") in pairs
    assert ("Sadebergh", "Sedbergh") in pairs
    # the office reference ("Hereford, earl of. See Bohun") must not parse
    assert all(p[0] != "Hereford" for p in pairs)


def _db_with_xrefs():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, surname TEXT,"
                 " surname_key TEXT, entry_count INT)")
    rows = [("Bohun", skeleton("Bohun"), 50), ("Boun", skeleton("Boun"), 20),
            ("Hereford", skeleton("Hereford"), 8)]
    conn.executemany("INSERT INTO persons (surname, surname_key, entry_count)"
                     " VALUES (?,?,?)", rows)
    from collections import Counter
    write_table(conn, Counter({("Boun", "Bohun"): 3,
                               ("Hereford", "Bohun"): 2}), quiet=True)
    return conn


def test_index_xref_boosts_family_suggestion():
    conn = _db_with_xrefs()
    out = similar_families(conn, skeleton("Bohun"), "Bohun")
    by_label = {o["label"]: o for o in out}
    assert by_label["Boun"]["via"] == "index"
    assert by_label["Boun"]["score"] == 1.0
    # title cross-ref (different first letter) is filtered out
    assert "Hereford" not in by_label


def test_suggestions_survive_missing_xref_table():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, surname TEXT,"
                 " surname_key TEXT, entry_count INT)")
    conn.execute("INSERT INTO persons (surname, surname_key, entry_count)"
                 " VALUES ('Bohun', ?, 5)", (skeleton("Bohun"),))
    # no name_xrefs table at all, must not raise
    assert isinstance(similar_families(conn, skeleton("Bohun"), "Bohun"), list)
