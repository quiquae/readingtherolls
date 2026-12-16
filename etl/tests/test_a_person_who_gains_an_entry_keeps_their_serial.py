"""A served person who gains an attestation keeps their serial.

Measured 2026-11-17 on a clone of the served corpus with the three Iowa
patent volumes ingested and linked (`etl.people --link-volumes`): run after
that pass, `etl.identity` gave 13,025 served persons a new serial (p943 ->
p285424), each a published `/person/p...` address, and exited 0. A person's
fingerprint hashes their first 12 entry coordinates, so a person attested
fewer than 12 times who gains one, or gains a coordinate that sorts among
their first 12, has a new fingerprint, and the serial was found by
fingerprint alone; `served_moves` refuses a serial change only under an
unchanged fingerprint. Run before it, the 8,282 persons that pass mints got
no serial at all. Now a served person whose attestations among the entries
the corpus already served still give the fingerprint it serves keeps its
serial by row id.
"""
import sqlite3

from etl import identity
from etl.identity import _fingerprint, person_fingerprints

EDITIONS = (
    "edition_key,series,title,printed_from,printed_to,witness_count,witnesses\r\n"
    "ccr07,close,\"Close Rolls, Henry III (1231–1234)\",1231,1234,1,close/scanA\r\n"
    "cpr53,patent,\"Patent Rolls, Henry III (1258–1266)\",1258,1266,1,patent/scanB\r\n")
COORDS = {1: "ccr07.532.1", 2: "ccr07.532.2"}


def _served(tmp_path, monkeypatch):
    """Two served persons, 10 in entry 1 and 20 in entry 2, serials p7 and
    p3, and a new volume ingested since: entry 3, unminted."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "editions.csv").write_text(EDITIONS)
    db = tmp_path / "corpus.db"
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " page_number INTEGER, entry_order INTEGER, text_hash TEXT);"
        "CREATE TABLE entry_rereadings (id INTEGER PRIMARY KEY, entry_id INTEGER,"
        " other_id INTEGER);"
        "CREATE TABLE entry_persons (person_id INTEGER, entry_id INTEGER);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY);")
    conn.executescript(identity.SCHEMA)
    conn.executemany("INSERT INTO volumes VALUES (?, ?)",
                     [(1, "close/scanA"), (2, "patent/scanB")])
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?)",
                     [(1, 1, 532, 1, "h1"), (2, 1, 532, 2, "h2"),
                      (3, 2, 1, 1, "h3")])
    conn.executemany("INSERT INTO persons VALUES (?)", [(10,), (20,)])
    conn.executemany("INSERT INTO entry_persons VALUES (?,?)", [(10, 1), (20, 2)])
    conn.executemany("INSERT INTO entry_identity VALUES (?,?,?,?,?)",
                     [(1, COORDS[1], "pinned", 1, _fingerprint("ccr07", "h1", "")),
                      (2, COORDS[2], "pinned", 1, _fingerprint("ccr07", "h2", ""))])
    pfp = person_fingerprints(conn, COORDS)
    conn.executemany("INSERT INTO person_identity VALUES (?,?,?)",
                     [(10, "p7", pfp[10]), (20, "p3", pfp[20])])
    conn.commit()
    return db, conn


def _serials(db):
    conn = sqlite3.connect(db)
    try:
        return dict(conn.execute("SELECT person_id, stable_id FROM person_identity"))
    finally:
        conn.close()


def test_a_person_who_gains_an_entry_keeps_their_serial(tmp_path, monkeypatch):
    db, conn = _served(tmp_path, monkeypatch)
    conn.execute("INSERT INTO entry_persons VALUES (10, 3)")   # the new volume
    conn.execute("INSERT INTO persons VALUES (30)")            # minted by it
    conn.execute("INSERT INTO entry_persons VALUES (30, 3)")
    conn.commit()
    conn.close()
    identity.run(str(db), write_files=False)
    serials = _serials(db)
    assert serials[10] == "p7" and serials[20] == "p3"
    assert serials[30] not in {"p7", "p3"}
    # and the next run, with entry 3 served too, moves nothing
    identity.run(str(db), write_files=False)
    assert _serials(db) == serials


def test_the_kept_serial_is_written_under_the_new_fingerprint(tmp_path, monkeypatch):
    db, conn = _served(tmp_path, monkeypatch)
    old_fp = dict(conn.execute("SELECT person_id, fingerprint FROM person_identity"))
    conn.execute("INSERT INTO entry_persons VALUES (10, 3)")
    conn.commit()
    conn.close()
    identity.run(str(db), write_files=False)
    conn = sqlite3.connect(db)
    rows = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT person_id, stable_id, fingerprint FROM person_identity")}
    sid = dict(conn.execute(
        "SELECT entry_id, stable_id FROM entry_identity WHERE is_primary = 1"))
    conn.close()
    assert rows[10][0] == "p7" and rows[10][1] != old_fp[10]
    assert rows[10][1] == _fingerprint(*sorted({sid[1], sid[3]})[:12])
    assert rows[20] == ("p3", old_fp[20])


def test_a_person_whose_served_entries_changed_takes_no_serial_by_row_id(
        tmp_path, monkeypatch):
    """Person 10 now holds entry 2 and not entry 1: its served attestations
    no longer give its served fingerprint, so its row id is no witness, and
    entry 2's own person keeps p3 although 10 comes first."""
    db, conn = _served(tmp_path, monkeypatch)
    conn.execute("UPDATE entry_persons SET entry_id = 2 WHERE person_id = 10")
    conn.commit()
    conn.close()
    identity.run(str(db), write_files=False)
    serials = _serials(db)
    assert serials[20] == "p3"
    assert serials[10] not in {"p7", "p3"}


def test_nothing_gained_nothing_moves(tmp_path, monkeypatch):
    db, conn = _served(tmp_path, monkeypatch)
    conn.close()
    identity.run(str(db), write_files=False)
    assert _serials(db) == {10: "p7", 20: "p3"}


def test_a_corpus_that_serves_no_serials_reads_none_back(tmp_path, monkeypatch):
    db, conn = _served(tmp_path, monkeypatch)
    conn.execute("DELETE FROM person_identity")
    conn.commit()
    assert identity.served_people(conn) == ({}, {})
    conn.close()


def test_a_twin_keeps_its_serial_when_the_other_gains(tmp_path, monkeypatch):
    """Two rows holding one entry were served as X (p7) and X-2 (p3). When
    the first gains an entry, the second becomes the first row holding X,
    and was given p7 while the first was re-minted: 7,649 of the 13,025
    re-minted on 2026-11-17 had gained nothing."""
    db, conn = _served(tmp_path, monkeypatch)
    conn.execute("UPDATE entry_persons SET entry_id = 1 WHERE person_id = 20")
    base = person_fingerprints(conn, {1: COORDS[1]})[10]
    conn.execute("DELETE FROM person_identity")
    conn.executemany("INSERT INTO person_identity VALUES (?,?,?)",
                     [(10, "p7", base), (20, "p3", _fingerprint(base, 2))])
    conn.execute("INSERT INTO entry_persons VALUES (10, 3)")
    conn.commit()
    conn.close()
    identity.run(str(db), write_files=False)
    assert _serials(db) == {10: "p7", 20: "p3"}


def test_a_kept_serial_is_never_minted_again_without_a_prior(tmp_path, monkeypatch):
    """Called with the served rows and an empty fingerprint map, a fresh
    serial must still skip every serial kept by row id."""
    db, conn = _served(tmp_path, monkeypatch)
    conn.executemany("INSERT INTO persons VALUES (?)", [(5,), (6,), (7,)])
    conn.execute("UPDATE person_identity SET stable_id = 'p1' WHERE person_id = 10")
    conn.commit()
    rows = identity.mint_person_ids(conn, COORDS, prior={},
                                    served=identity.served_people(conn))
    serials = [sid for _pid, sid, _fp in rows]
    assert len(serials) == len(set(serials))
    assert dict((pid, sid) for pid, sid, _fp in rows)[10] == "p1"
