import sqlite3

import pytest

from etl.editions import (Edition, derive_editions, load_editions,
                          printed_range, write_editions)


def _db(volumes):
    """volumes: list of (volume_code, title, series_code)"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, roll_type_id INTEGER,"
        " volume_code TEXT, title TEXT);"
    )
    series_ids = {}
    for code, title, series in volumes:
        if series not in series_ids:
            series_ids[series] = len(series_ids) + 1
            conn.execute("INSERT INTO roll_types (id, code) VALUES (?,?)",
                         (series_ids[series], series))
        conn.execute("INSERT INTO volumes (roll_type_id, volume_code, title)"
                     " VALUES (?,?,?)", (series_ids[series], code, title))
    conn.commit()
    return conn


def test_printed_range_reads_the_title_page():
    assert printed_range("Close Rolls, Henry III (1225–1238)") == (1225, 1238)
    assert printed_range("Patent Rolls, Edward I (1272-1281)") == (1272, 1281)
    assert printed_range("Some Volume With No Range") == (None, None)


def test_two_scans_of_one_book_become_one_edition():
    conn = _db([
        ("close/ia_closerollsofreig03grea", "Close Rolls, Henry III (1225–1238)", "close"),
        ("close/ia_closerollsreign00britgoog", "Close Rolls, Henry III (1225–1238)", "close"),
        ("close/ia_closerollsofreig02grea", "Close Rolls, Henry III (1231–1234)", "close"),
    ])
    eds = derive_editions(conn)
    assert len(eds) == 2
    joined = next(e for e in eds if e.printed_from == 1225)
    assert joined.witness_count == 2
    assert joined.key == "ccr01"        # earliest printed range sorts first
    later = next(e for e in eds if e.printed_from == 1231)
    assert later.key == "ccr02"


def test_keys_order_by_printed_range_not_scan_name():
    conn = _db([
        ("patent/ia_zzz", "Patent Rolls, Edward I (1272–1281)", "patent"),
        ("patent/ia_aaa", "Patent Rolls, Henry III (1216–1226)", "patent"),
    ])
    eds = {e.key: e for e in derive_editions(conn)}
    assert eds["cpr01"].printed_from == 1216
    assert eds["cpr02"].printed_from == 1272


def test_existing_keys_are_never_renumbered(tmp_path):
    """A later ingest must not move keys that URLs already depend on."""
    path = tmp_path / "editions.csv"
    conn = _db([("close/b", "Close Rolls, Henry III (1231–1234)", "close")])
    write_editions(derive_editions(conn), path)
    assert load_editions(path) == {"close/b": "ccr01"}

    # An EARLIER volume arrives; naive ordering would make it ccr01 and push
    # the existing book to ccr02, breaking every URL already published.
    conn2 = _db([
        ("close/a", "Close Rolls, Henry III (1225–1238)", "close"),
        ("close/b", "Close Rolls, Henry III (1231–1234)", "close"),
    ])
    write_editions(derive_editions(conn2), path)
    assigned = load_editions(path)
    assert assigned["close/b"] == "ccr01", "existing key moved"
    assert assigned["close/a"] == "ccr02", "new volume did not get a fresh key"


def test_conflicting_prior_keys_refuse_to_guess(tmp_path):
    path = tmp_path / "editions.csv"
    write_editions([
        Edition(key="ccr01", series="close", title="A", printed_from=1225,
                printed_to=1238, witnesses=["close/a"]),
        Edition(key="ccr02", series="close", title="B", printed_from=1231,
                printed_to=1234, witnesses=["close/b"]),
    ], path)
    # Both witnesses now claim to be one edition — a real bibliographic
    # decision, not something to resolve silently.
    merged = [Edition(key="", series="close", title="A", printed_from=1225,
                      printed_to=1238, witnesses=["close/a", "close/b"])]
    with pytest.raises(SystemExit):
        write_editions(merged, path)
