"""`etl.themes --only-volumes`: the named volumes' entries get their tags,
nothing else moves.

On 2026-11-17, on a clone of the served corpus with three new Iowa volumes
ingested, the whole tag gave the 10,831 new rows their 18,773 tags and in
the same run re-tagged 160 served entries whose stored tags are no longer
what today's keywords give their text
(docs/review/2026-11-17-the-new-rows-tagged.md). These tests
pin the narrow pass: an entry outside the named volumes keeps every tag,
even one today's code would not give; an entry inside gets exactly the tags
the whole pass gives it; nothing is deleted.
"""
import sqlite3

import pytest

from etl import themes

PILGRIM = "Protection for pilgrims going beyond seas on pilgrimage to Rome."
ROBBERY = "Pardon for the felony of robbery and homicide, the gaol delivery."
WOOL = "Grant to the merchant of custom on wool at the staple."
NOTHING = "Ratification of the estate of Richard de la Mare."

HELD = [(1, PILGRIM, 1), (2, ROBBERY, 1), (3, NOTHING, 1)]
NEW = [(4, WOOL, 2), (5, ROBBERY, 2), (6, NOTHING, 2), (7, "", 2),
       (8, PILGRIM, 3), (9, None, 3)]


def _corpus(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY,"
                 " volume_code TEXT UNIQUE)")
    conn.executemany("INSERT INTO volumes VALUES (?, ?)",
                     [(1, "patent/held"), (2, "patent/new_a"),
                      (3, "patent/new_b")])
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " entry_text TEXT, volume_id INTEGER)")
    conn.executemany("INSERT INTO entries VALUES (?, ?, ?)", HELD)
    conn.commit()
    themes.tag_themes(conn, quiet=True)
    # the served layer is older than the code: a tag today's keywords would
    # not give, and one they would give that it lacks
    conn.execute("INSERT INTO entry_themes VALUES (3, 'land', 'keyword')")
    conn.execute("DELETE FROM entry_themes WHERE entry_id = 2"
                 " AND theme = 'law'")
    conn.execute("INSERT INTO entry_themes VALUES (1, 'church', 'index')")
    conn.executemany("INSERT INTO entries VALUES (?, ?, ?)", NEW)
    conn.commit()
    return conn


def _tags(conn, ids=None):
    rows = conn.execute("SELECT entry_id, theme, source FROM entry_themes"
                        " ORDER BY 1, 2, 3").fetchall()
    return [tuple(r) for r in rows if ids is None or r[0] in ids]


HELD_IDS = {i for i, _, _ in HELD}
NEW_IDS = {i for i, _, _ in NEW}


def test_the_held_entries_keep_every_tag_even_a_stale_one():
    conn = _corpus()
    before = _tags(conn, HELD_IDS)
    themes.tag_themes(conn, quiet=True, volume_ids=[2, 3])
    assert _tags(conn, HELD_IDS) == before
    assert (3, "land", "keyword") in before        # stale, and kept
    assert (2, "law", "keyword") not in before     # missing, and not added
    assert (1, "church", "index") in before


def test_the_named_entries_get_exactly_the_tags_the_whole_pass_gives():
    narrow = _corpus()
    stats = themes.tag_themes(narrow, quiet=True, volume_ids=[2, 3])
    whole = _corpus()
    themes.tag_themes(whole, quiet=True)
    assert _tags(narrow, NEW_IDS) == _tags(whole, NEW_IDS)
    assert {e for e, _, _ in _tags(narrow, NEW_IDS)} == {4, 5, 8}
    assert stats["entries_read"] == len(NEW)
    assert stats["written"] == stats["theme_tags"] == len(_tags(narrow, NEW_IDS))
    assert stats["themed_entries"] == 3
    assert stats["left"] == 0


def test_only_the_named_volumes_are_read():
    conn = _corpus()
    stats = themes.tag_themes(conn, quiet=True, volume_ids=[3])
    assert stats["entries_read"] == 2
    assert {e for e, _, _ in _tags(conn, NEW_IDS)} == {8}


def test_again_writes_nothing():
    conn = _corpus()
    themes.tag_themes(conn, quiet=True, volume_ids=[2, 3])
    once = _tags(conn)
    stats = themes.tag_themes(conn, quiet=True, volume_ids=[2, 3])
    assert _tags(conn) == once
    assert stats["written"] == 0
    assert stats["theme_tags"] > 0


def test_a_held_tag_inside_the_named_volumes_is_counted_and_left():
    conn = _corpus()
    conn.execute("INSERT INTO entry_themes VALUES (6, 'war', 'keyword')")
    stats = themes.tag_themes(conn, quiet=True, volume_ids=[2, 3])
    assert (6, "war", "keyword") in _tags(conn)
    assert stats["left"] == 1


def test_no_volume_named_tags_nothing():
    conn = _corpus()
    before = _tags(conn)
    stats = themes.tag_themes(conn, quiet=True, volume_ids=[])
    assert _tags(conn) == before
    assert stats["entries_read"] == stats["written"] == 0


def test_the_whole_pass_is_unchanged():
    conn = _corpus()
    themes.tag_themes(conn, quiet=True)
    assert (3, "land", "keyword") not in _tags(conn)   # replaced
    assert (2, "law", "keyword") in _tags(conn)
    assert (1, "church", "index") in _tags(conn)       # not a keyword row
    assert {e for e, _, _ in _tags(conn, NEW_IDS)} == {4, 5, 8}


@pytest.fixture
def corpus_file(tmp_path):
    path = tmp_path / "corpus.db"
    _corpus(str(path)).close()
    return path


def _file_tags(path):
    conn = sqlite3.connect(path)
    try:
        return _tags(conn)
    finally:
        conn.close()


def test_the_command_tags_the_named_volumes_and_says_so(corpus_file, capsys):
    before = _file_tags(corpus_file)
    assert themes.main([str(corpus_file), "--only-volumes", "patent/new_b"]) == 0
    after = _file_tags(corpus_file)
    assert [t for t in after if t not in before] == [(8, "pilgrimage", "keyword"),
                                                     (8, "travel", "keyword")]
    assert set(before) <= set(after)
    err = capsys.readouterr().err
    assert "read 2 entries of 1 volume(s)" in err
    assert "2 written" in err and "nothing else written" in err


def test_a_volume_that_is_not_there_writes_nothing(corpus_file, capsys):
    before = corpus_file.read_bytes()
    assert themes.main([str(corpus_file), "--only-volumes", "patent/new_b",
                        "patent/new_c"]) == 2
    assert corpus_file.read_bytes() == before
    assert "no such volume: patent/new_c" in capsys.readouterr().err


def test_a_volume_with_no_entries_is_refused(corpus_file, capsys):
    conn = sqlite3.connect(corpus_file)
    conn.execute("INSERT INTO volumes VALUES (4, 'patent/empty')")
    conn.commit()
    conn.close()
    before = _file_tags(corpus_file)
    assert themes.main([str(corpus_file), "--only-volumes", "patent/empty"]) == 2
    assert _file_tags(corpus_file) == before
    assert "hold no entries" in capsys.readouterr().err
