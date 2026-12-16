import sqlite3

from etl.recall import usable_headword, volume_recall


def _db():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT)")
    c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
              " page_number INTEGER, entry_text TEXT)")
    c.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT)")
    c.execute("CREATE TABLE entry_persons (entry_id INTEGER, person_id INTEGER)")
    c.execute("CREATE TABLE printed_index (volume_ia_id TEXT, entry_type TEXT,"
              " headword TEXT, page_refs TEXT)")
    c.execute("INSERT INTO volumes VALUES (1, 'close/ia_vol')")
    return c


def test_garbled_index_headwords_are_not_counted_as_misses():
    """Counting them would measure the index's own OCR damage, not ours."""
    for bad in ("SCARSE ECE Shee", "Biase ce g sseeeey Justi", "Meee ONCE",
                "Eu", "de la Mare"):
        assert not usable_headword(bad), bad
    for good in ("Abberbury", "Abyndon", "Geoffrey Corton"):
        assert usable_headword(good), good


def test_a_miss_says_whether_the_name_was_read_or_only_unlinked():
    c = _db()
    # page 10: the name is in the text AND linked
    c.execute("INSERT INTO entries VALUES (1, 1, 10, 'Grant to Abberbury.')")
    c.execute("INSERT INTO persons VALUES (1, 'John Abberbury')")
    c.execute("INSERT INTO entry_persons VALUES (1, 1)")
    # page 11: the name is in the text but nobody was linked
    c.execute("INSERT INTO entries VALUES (2, 1, 11, 'Grant to Abyndon.')")
    # page 12: the name never appears at all
    c.execute("INSERT INTO entries VALUES (3, 1, 12, 'Something else.')")
    for head, refs in (("Abberbury", "[10]"), ("Abyndon", "[11]"),
                       ("Corfield", "[12]")):
        c.execute("INSERT INTO printed_index VALUES ('vol','person',?,?)",
                  (head, refs))
    r = volume_recall(c, "vol", misses=5)
    assert r["checked"] == 3 and r["found"] == 1 and r["read"] == 2
    by = {m["name"]: m["in_text"] for m in r["misses"]}
    assert by == {"Abyndon": True, "Corfield": False}
