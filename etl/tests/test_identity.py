import sqlite3

from etl.identity import (canonical_readings, mint_entry_ids, mint_person_ids,
                          person_fingerprints)

EDITIONS = {"close/scanA": "ccr07", "close/scanB": "ccr07", "patent/scanC": "cpr01"}


def _db(entries, rereadings=(), entry_persons=(), persons=()):
    """entries: (id, volume_code, page_number, entry_order, text_hash)"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " page_number INTEGER, entry_order INTEGER, text_hash TEXT);"
        "CREATE TABLE entry_rereadings (id INTEGER PRIMARY KEY, entry_id INTEGER,"
        " other_id INTEGER);"
        "CREATE TABLE entry_persons (person_id INTEGER, entry_id INTEGER);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY);"
    )
    vol_ids = {}
    for eid, vcode, page, order, thash in entries:
        if vcode not in vol_ids:
            vol_ids[vcode] = len(vol_ids) + 1
            conn.execute("INSERT INTO volumes (id, volume_code) VALUES (?,?)",
                         (vol_ids[vcode], vcode))
        conn.execute("INSERT INTO entries (id, volume_id, page_number, entry_order,"
                     " text_hash) VALUES (?,?,?,?,?)",
                     (eid, vol_ids[vcode], page, order, thash))
    for kept, other in rereadings:
        conn.execute("INSERT INTO entry_rereadings (entry_id, other_id) VALUES (?,?)",
                     (kept, other))
    for pid, eid in entry_persons:
        conn.execute("INSERT INTO entry_persons (person_id, entry_id) VALUES (?,?)",
                     (pid, eid))
    for pid in persons or sorted({p for p, _ in entry_persons}):
        conn.execute("INSERT INTO persons (id) VALUES (?)", (pid,))
    conn.commit()
    return conn


def test_pinned_ids_are_edition_page_and_sequence():
    conn = _db([(1, "close/scanA", 532, 1, "h1"),
                (2, "close/scanA", 532, 2, "h2"),
                (3, "close/scanA", 533, 1, "h3")])
    got = {eid: sid for eid, sid, _f, _p, _fp in mint_entry_ids(conn, EDITIONS, prior={})}
    assert got == {1: "ccr07.532.1", 2: "ccr07.532.2", 3: "ccr07.533.1"}


def test_entries_without_a_page_are_marked_unpinned():
    conn = _db([(1, "close/scanA", None, 1, "h1"),
                (2, "close/scanA", None, 2, "h2")])
    rows = {eid: (sid, form) for eid, sid, form, _p, _fp
            in mint_entry_ids(conn, EDITIONS, prior={})}
    assert rows[1] == ("ccr07.x1", "unpinned")
    assert rows[2] == ("ccr07.x2", "unpinned")


def test_two_scans_of_one_writ_share_one_coordinate():
    """The whole point: a second reading stops being a second entry."""
    conn = _db(
        [(1, "close/scanA", 532, 1, "h1"),      # the fuller reading
         (9, "close/scanB", 532, 1, "h1b")],    # the same writ, second scan
        rereadings=[(1, 9)])
    rows = {eid: (sid, primary) for eid, sid, _f, primary, _fp
            in mint_entry_ids(conn, EDITIONS, prior={})}
    assert rows[1] == ("ccr07.532.1", 1), "the kept reading is primary"
    assert rows[9] == ("ccr07.532.1", 0), "the second reading is the same writ"
    assert canonical_readings(conn) == {9: 1}


def test_a_second_reading_never_consumes_a_sequence_number():
    """If it did, ingesting another scan would renumber every later entry."""
    conn = _db(
        [(1, "close/scanA", 532, 1, "h1"),
         (2, "close/scanA", 532, 2, "h2"),
         (9, "close/scanB", 532, 1, "h1b")],
        rereadings=[(1, 9)])
    rows = {eid: sid for eid, sid, _f, p, _fp
            in mint_entry_ids(conn, EDITIONS, prior={}) if p}
    assert rows == {1: "ccr07.532.1", 2: "ccr07.532.2"}


def test_a_recorded_id_is_reused_even_if_position_changed():
    """Re-parsing must not move a URL that has already been published."""
    conn = _db([(1, "close/scanA", 532, 1, "h1")])
    first = mint_entry_ids(conn, EDITIONS, prior={})
    fp = first[0][4]
    # Same writ, now read as the fourth act on the page. Its id must not move.
    conn2 = _db([(1, "close/scanA", 532, 4, "h1")])
    again = mint_entry_ids(conn2, EDITIONS, prior={fp: "ccr07.532.1"})
    assert again[0][1] == "ccr07.532.1"


def test_person_serials_survive_a_rename():
    conn = _db([(1, "close/scanA", 532, 1, "h1"), (2, "close/scanA", 533, 1, "h2")],
               entry_persons=[(5, 1), (5, 2)])
    entry_sid = {1: "ccr07.532.1", 2: "ccr07.533.1"}
    minted = mint_person_ids(conn, entry_sid, prior={})
    assert minted == [(5, "p1", person_fingerprints(conn, entry_sid)[5])]

    # The corpus is rebuilt, the person is renumbered internally and renamed;
    # the same attestations must return the same public serial.
    conn2 = _db([(1, "close/scanA", 532, 1, "h1"), (2, "close/scanA", 533, 1, "h2")],
                entry_persons=[(4242, 1), (4242, 2)])
    fp = person_fingerprints(conn2, entry_sid)[4242]
    again = mint_person_ids(conn2, entry_sid, prior={fp: "p1"})
    assert again[0][1] == "p1", "a rebuild reissued a different serial"


def test_serials_are_never_reused_for_a_different_person():
    conn = _db([(1, "close/scanA", 532, 1, "h1"), (2, "close/scanA", 533, 1, "h2")],
               entry_persons=[(7, 1), (8, 2)])
    entry_sid = {1: "ccr07.532.1", 2: "ccr07.533.1"}
    fp7 = person_fingerprints(conn, entry_sid)[7]
    minted = {pid: sid for pid, sid, _fp in
              mint_person_ids(conn, entry_sid, prior={fp7: "p1"})}
    assert minted[7] == "p1"
    assert minted[8] != "p1", "a taken serial was handed to a second person"


def test_two_entries_with_identical_text_do_not_claim_one_coordinate():
    """The clerks repeated themselves and the scan repeats them. Same edition,
    same text, same fingerprint — and, before this was fixed, the same id,
    which made a second run of the minter fail on the unique index."""
    conn = _db([(1, "close/scanA", 532, 1, "same"),
                (2, "close/scanA", 532, 2, "same")])
    rows = mint_entry_ids(conn, EDITIONS, prior={})
    sids = [sid for _e, sid, _f, primary, _fp in rows if primary]
    assert len(sids) == len(set(sids)), sids


def test_minting_twice_is_stable_and_does_not_collide():
    """Idempotence is the whole promise: run it again, get the same answer."""
    conn = _db([(1, "close/scanA", 532, 1, "same"),
                (2, "close/scanA", 532, 2, "same"),
                (3, "close/scanA", None, 3, "u1")])
    first = mint_entry_ids(conn, EDITIONS, prior={})
    prior = {fp: sid for _e, sid, _f, p, fp in first if p}
    second = mint_entry_ids(conn, EDITIONS, prior=prior)
    sids2 = [sid for _e, sid, _f, p, _fp in second if p]
    assert len(sids2) == len(set(sids2)), "a re-run handed one id to two records"
    assert {e: s for e, s, _f, p, _fp in first if p} == \
           {e: s for e, s, _f, p, _fp in second if p}, "a re-run moved an id"


def test_two_people_with_the_same_attestations_get_two_serials():
    """A conflation the corpus has not resolved is still two rows, and two
    rows need two URLs — sharing one would put two humans at one address."""
    conn = _db([(1, "close/scanA", 532, 1, "h1")],
               entry_persons=[(7, 1), (8, 1)])
    entry_sid = {1: "ccr07.532.1"}
    minted = mint_person_ids(conn, entry_sid, prior={})
    sids = [sid for _p, sid, _fp in minted]
    assert len(sids) == len(set(sids)), sids


def test_person_minting_twice_is_stable():
    conn = _db([(1, "close/scanA", 532, 1, "h1")],
               entry_persons=[(7, 1), (8, 1)])
    entry_sid = {1: "ccr07.532.1"}
    first = mint_person_ids(conn, entry_sid, prior={})
    prior = {fp: sid for _p, sid, fp in first}
    second = mint_person_ids(conn, entry_sid, prior=prior)
    assert first == second, "a re-run moved a person serial"
