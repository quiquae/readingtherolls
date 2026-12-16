"""A re-run of `etl.identity` keeps every person serial the corpus serves.

Measured 2026-11-10 on a clone of the served corpus, after ingesting the three
Iowa patent volumes: `etl.identity` run from a fresh worktree, which holds no
`curation/*.tsv` (they are git-ignored; only the 22 August `.tsv.gz` are
tracked), gave 121,241 of 285,423 persons a new serial with the SAME
fingerprint (p66048 -> p3530). `web/permalinks.py` resolves `/person/p66048`
through `person_identity`, so each of those was a published address broken.
Neither saved map would have saved them: the 21 September `.tsv` in the main
checkout lacks 101,694 of the served fingerprints, the `.gz` 93,070. The
served table was the only record of its own serials, so it is the prior.

Entries are NOT read back the same way, and the last test says why: read from
the served table, 88 coordinates moved, because a text edited after minting
can hand one entry another's old fingerprint.
"""
import sqlite3

from etl import identity
from etl.identity import _fingerprint, person_fingerprints

COORDS = {1: "ccr07.532.1", 2: "ccr07.532.2"}


def _setup(tmp_path, monkeypatch, minted=("h1", "h2"), now=("h1", "h2")):
    """A corpus minted when its two entries read `minted`, reading `now`."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "editions.csv").write_text(
        "edition_key,series,title,printed_from,printed_to,witness_count,witnesses\r\n"
        "ccr07,close,\"Close Rolls, Henry III (1231–1234)\",1231,1234,1,close/scanA\r\n")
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
        "CREATE TABLE persons (id INTEGER PRIMARY KEY);"
    )
    conn.executescript(identity.SCHEMA)
    conn.execute("INSERT INTO volumes VALUES (1, 'close/scanA')")
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?)",
                     [(1, 1, 532, 1, now[0]), (2, 1, 532, 2, now[1])])
    conn.executemany("INSERT INTO persons VALUES (?)", [(10,), (20,)])
    conn.executemany("INSERT INTO entry_persons VALUES (?,?)", [(10, 1), (20, 2)])
    # what the earlier mint wrote: the coordinates page and order give, under
    # the fingerprints of the texts read then, and two serials no fresh count
    # would give (a fresh mint says p1, p2)
    conn.executemany("INSERT INTO entry_identity VALUES (?,?,?,?,?)",
                     [(1, COORDS[1], "pinned", 1, _fingerprint("ccr07", minted[0], "")),
                      (2, COORDS[2], "pinned", 1, _fingerprint("ccr07", minted[1], ""))])
    pfp = person_fingerprints(conn, COORDS)
    conn.executemany("INSERT INTO person_identity VALUES (?,?,?)",
                     [(10, "p7", pfp[10]), (20, "p3", pfp[20])])
    conn.commit()
    return db, conn, pfp


def _held(db):
    conn = sqlite3.connect(db)
    try:
        return (dict(conn.execute("SELECT entry_id, stable_id FROM entry_identity")),
                dict(conn.execute("SELECT person_id, stable_id FROM person_identity")))
    finally:
        conn.close()


def _person_map(tmp_path, pfp, serials):
    (tmp_path / "curation").mkdir(exist_ok=True)
    (tmp_path / "curation" / "person_ids.tsv").write_text(
        "fingerprint\tstable_id\n"
        + "".join(f"{pfp[pid]}\t{sid}\n" for pid, sid in serials.items()))


def test_a_rerun_with_no_curation_files_keeps_the_served_serials(tmp_path, monkeypatch):
    db, conn, _pfp = _setup(tmp_path, monkeypatch)
    conn.close()
    assert not (tmp_path / "curation").exists()
    identity.run(str(db))
    entries, persons = _held(db)
    assert persons == {10: "p7", 20: "p3"}, "a re-run re-minted published serials"
    assert entries == COORDS


def test_the_corpus_outranks_a_map_from_another_corpus(tmp_path, monkeypatch):
    """A map from the full corpus (the 21 September .tsv) can name other
    serials for the same fingerprints; the served table is what readers cite."""
    db, conn, pfp = _setup(tmp_path, monkeypatch)
    conn.close()
    _person_map(tmp_path, pfp, {10: "p900", 20: "p901"})
    identity.run(str(db))
    _entries, persons = _held(db)
    assert persons == {10: "p7", 20: "p3"}


def test_a_corpus_with_no_person_table_still_reads_the_file(tmp_path, monkeypatch):
    """A fresh build has no table to read; the file is its prior, as before."""
    db, conn, pfp = _setup(tmp_path, monkeypatch)
    conn.execute("DROP TABLE person_identity")
    conn.commit()
    conn.close()
    _person_map(tmp_path, pfp, {10: "p900", 20: "p901"})
    identity.run(str(db))
    _entries, persons = _held(db)
    assert persons == {10: "p900", 20: "p901"}


def test_an_entry_coordinate_is_not_read_back_from_the_corpus(tmp_path, monkeypatch):
    """Entry 1 was minted reading h0 and is now re-read as h1, entry 2's text.
    Its new fingerprint is entry 2's OLD one, so a prior read from the served
    table gives entry 1 entry 2's coordinate and entry 2 a `-2` it never had.
    By page and order, both keep the coordinates they were cited by."""
    db, conn, _pfp = _setup(tmp_path, monkeypatch, minted=("h0", "h1"), now=("h1", "h1"))
    conn.close()
    identity.run(str(db))
    entries, _persons = _held(db)
    assert entries == COORDS


# ------------------------------------------------- a served address never moves

import pytest  # noqa: E402


def test_an_older_map_that_would_move_a_coordinate_writes_nothing(tmp_path, monkeypatch):
    """The 21 September file moved 88 served coordinates, exit 0. Now: refused."""
    db, conn, _pfp = _setup(tmp_path, monkeypatch)
    conn.close()
    (tmp_path / "curation").mkdir()
    (tmp_path / "curation" / "entry_ids.tsv").write_text(
        "fingerprint\tstable_id\tform\n"
        f"{_fingerprint('ccr07', 'h1', '')}\tccr07.532.9\tpinned\n")
    with pytest.raises(SystemExit, match="1 served entry coordinate"):
        identity.run(str(db))
    entries, persons = _held(db)
    assert entries == COORDS and persons == {10: "p7", 20: "p3"}, "it wrote anyway"


def test_an_unpinned_coordinate_may_become_pinned(tmp_path, monkeypatch):
    """Its page found: the one move the coordinates are designed to make."""
    db, conn, _pfp = _setup(tmp_path, monkeypatch)
    conn.execute("UPDATE entry_identity SET stable_id = 'ccr07.x1', form = 'unpinned'"
                 " WHERE entry_id = 1")
    conn.commit()
    conn.close()
    identity.run(str(db))
    entries, persons = _held(db)
    assert entries == COORDS
    assert persons == {10: "p7", 20: "p3"}


def test_a_serial_reminted_under_its_own_fingerprint_writes_nothing(tmp_path, monkeypatch):
    """What 121,241 persons suffered before served_serials: a fresh count."""
    db, conn, _pfp = _setup(tmp_path, monkeypatch)
    conn.close()
    monkeypatch.setattr(identity, "served_serials", lambda conn: {})
    monkeypatch.setattr(identity, "served_people", lambda conn: ({}, {}))
    with pytest.raises(SystemExit, match="2 served person serial"):
        identity.run(str(db))
    _entries, persons = _held(db)
    assert persons == {10: "p7", 20: "p3"}
