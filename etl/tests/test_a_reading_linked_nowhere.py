"""`etl.placelink`: a reading linked nowhere, given the place its index names.

Three acts of April 1331 read `Pont Ste`, linked nowhere: Tesseract kept the
first of two margin lines, and leaves 116 and 123 of
`calendarpatentr05offigoog` and 124 of its second copy print `Pont Ste.` over
`Maxence.` beside them (read 2026-10-08). The index prints `Pont Ste.
Maxence, in France, letters patent dated at, 103, 110, 122.` `--relink`
refused the reading ("0 variant rows carry 'Pont Ste'") and `--write-place`
refused the index's name ("no entry reads 'Pont Ste. Maxence'"). The fixture
is that shape: three entries reading `Pont Ste` linked nowhere, beside a
trusted Pontoise.
"""
import hashlib
import sqlite3

import pytest

from etl import placelink

AT = (49.301111111111, 2.6036111111111)
SOURCE = "wikidata:Q1336775"
INDEX = ("index of CPR 1330-34, leaf 717: Pont Ste. Maxence, in France,"
         " letters patent dated at, 103, 110, 122.")
SCANS = "leaves 116 and 123 print Pont Ste. over Maxence. beside each act"
NAME, READING = "Pont Ste. Maxence", "Pont Ste"


def corpus(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT NOT NULL, county TEXT, latitude REAL,"
        " longitude REAL, geocoding_source TEXT, geocoding_confidence REAL,"
        " entry_count INTEGER DEFAULT 0, display_name TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " raw_location_text TEXT, location_id INTEGER);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER NOT NULL, variant_name TEXT NOT NULL,"
        " frequency INTEGER DEFAULT 1, source TEXT,"
        " UNIQUE(location_id, variant_name));"
        "INSERT INTO locations VALUES"
        " (4815, 'pontoise', 'Pontoise', 'France', 49.05, 2.10,"
        "  'wikidata:Q201352', 0.9, 20, 'Pontoise');"
        "INSERT INTO location_variants VALUES (34612, 4815, 'Pontoise', 20,"
        " NULL);")
    conn.executemany("INSERT INTO entries (slug, raw_location_text,"
                     " location_id) VALUES (?, ?, ?)",
                     [(f"pon-{i}", "Pontoise", 4815) for i in range(20)]
                     + [("act-01203", READING, None),
                        ("act-01272", READING, None),
                        ("act-01240", READING, None)])
    conn.commit()
    return conn


def digest(conn) -> str:
    h = hashlib.sha256()
    for table in ("locations", "entries", "location_variants"):
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY id"):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def write(conn, places, name=NAME, **kw):
    args = dict(county="France", at=AT, source=SOURCE, because=INDEX,
                path=places, reading=READING)
    args.update(kw)
    row = placelink.place_proposal(conn, name, **args)
    placelink.write_place(conn, row, places)
    return int(row["id"])


def psm(conn) -> set:
    return {r[0] for r in conn.execute("SELECT location_id FROM entries"
                                       " WHERE raw_location_text=?",
                                       (READING,))}


def test_a_reading_linked_nowhere_goes_to_its_place_and_comes_back(tmp_path):
    conn = corpus(tmp_path / "c.db")
    before = digest(conn)
    places, links = str(tmp_path / "places.csv"), str(tmp_path / "rel.csv")
    lid = write(conn, places)
    assert lid == 4816
    cells, got = placelink.relink_proposals(conn, READING, lid, SCANS)
    assert got["from"] is None and got["left"] == []
    assert [(c["table"], c["slug"], c["old"], c["new"]) for c in cells] == [
        ("entries", s, "", "4816")
        for s in ("act-01203", "act-01272", "act-01240")]
    assert all("linked nowhere" in c["why"] and SCANS in c["why"]
               for c in cells)
    assert placelink.apply_relink(conn, cells, links) == 3
    assert psm(conn) == {4816}
    # no variant row is minted: it would be a link nothing records
    assert not conn.execute("SELECT 1 FROM location_variants WHERE"
                            " location_id=4816").fetchone()
    again, _ = placelink.relink_proposals(conn, READING, lid, SCANS)
    assert again == []
    assert placelink.relinks_held(conn, links)["written"] == [
        "act-01203", "act-01240", "act-01272"]
    # the place waits for the relink, then both come back out
    n, left = placelink.revert_places(conn, places)
    assert n == 0 and "3 entries.location_id still link to it" in left[0]
    assert placelink.revert_relinks(conn, links) == (3, [])
    assert psm(conn) == {None}
    assert placelink.revert_places(conn, places) == (1, [])
    assert digest(conn) == before


def test_an_entry_reading_it_linked_somewhere_is_left_by_name(tmp_path):
    conn = corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET location_id=4815 WHERE slug='act-01240'")
    lid = write(conn, str(tmp_path / "places.csv"))
    cells, got = placelink.relink_proposals(conn, READING, lid, SCANS)
    assert [c["slug"] for c in cells] == ["act-01203", "act-01272"]
    assert got["left"] == [("act-01240", 4815)]


@pytest.mark.parametrize("reading, because, to, says", [
    ("Pont Ste", "", 4816, "--because"),
    ("Pont Ste", SCANS, 9999, "no location 9999"),
    ("Pont Sainte", SCANS, 4816, "nothing to relink"),
])
def test_a_relink_from_nowhere_is_refused(tmp_path, reading, because, to,
                                          says):
    conn = corpus(tmp_path / "c.db")
    write(conn, str(tmp_path / "places.csv"))
    with pytest.raises(placelink.NotThisRepair, match=says):
        placelink.relink_proposals(conn, reading, to, because)


def test_the_revert_takes_it_back_to_nowhere_whatever_it_reads(tmp_path):
    """The relink's own revert LEAVES an entry no longer reading a spelling
    it relinked, because its old link would give that reading another
    place's. Back to nowhere puts no link back, so nothing is left."""
    conn = corpus(tmp_path / "c.db")
    links = str(tmp_path / "rel.csv")
    lid = write(conn, str(tmp_path / "places.csv"))
    placelink.apply_relink(
        conn, placelink.relink_proposals(conn, READING, lid, SCANS)[0], links)
    conn.execute("UPDATE entries SET raw_location_text='Pont Ste. Maxence'"
                 " WHERE slug='act-01203'")
    assert placelink.revert_relinks(conn, links) == (3, [])
    assert {r[0] for r in conn.execute("SELECT location_id FROM entries"
                                       " WHERE slug LIKE 'act-%'")} == {None}


def test_the_link_pass_leaves_an_entry_linked_from_nowhere(tmp_path):
    """A location named for the reading makes `pont ste` a key the pass
    resolves, so without the ledger it moves the three (the control); with
    it they stay where the relink sent them, and no variant row is minted
    for them on the written place."""
    for pinned in (False, True):
        conn = corpus(tmp_path / f"c{pinned}.db")
        places = str(tmp_path / f"places{pinned}.csv")
        links = str(tmp_path / f"rel{pinned}.csv")
        lid = write(conn, places)
        placelink.apply_relink(
            conn, placelink.relink_proposals(conn, READING, lid, SCANS)[0],
            links)
        conn.execute("INSERT INTO locations (id, slug, canonical_name,"
                     " geocoding_source, latitude) VALUES (5000, 'pont-ste',"
                     " 'Pont Ste', 'manual', 49.0)")
        placelink.link_places(conn, None, apply=True, quiet=True,
                              relinks=links if pinned else
                              str(tmp_path / "none.csv"), places=places)
        assert psm(conn) == ({4816} if pinned else {5000})
        assert bool(conn.execute(
            "SELECT 1 FROM location_variants WHERE location_id=4816"
        ).fetchone()) is False
        if pinned:
            assert placelink.revert_relinks(conn, links) == (3, [])
            assert placelink.revert_places(conn, places) == (1, [])


@pytest.mark.parametrize("kw, says", [
    (dict(reading="Paris"), "does not spell"),
    (dict(reading=None), "no entry reads 'Pont Ste. Maxence'"),
    (dict(reading="Pont Ste. Max"), "no entry reads 'Pont Ste. Max'"),
])
def test_the_reading_a_place_is_written_for_is_read_and_spells_it(
        tmp_path, kw, says):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    with pytest.raises(placelink.NotThisRepair, match=says):
        write(conn, places, **kw)
    assert not conn.execute("SELECT 1 FROM locations WHERE id=4816"
                            ).fetchone()


def test_the_ledger_says_which_reading_the_place_was_written_for(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    write(conn, places)
    (row,) = placelink.read_place_ledger(places)
    assert row["canonical_name"] == NAME and row["slug"] == "pont-ste-maxence"
    assert "for the reading 'Pont Ste'" in row["why"]


def test_the_commands_write_relink_and_say_nothing_moves_again(tmp_path,
                                                                capsys):
    db = tmp_path / "c.db"
    corpus(db).close()
    places, links = str(tmp_path / "places.csv"), str(tmp_path / "rel.csv")
    assert placelink.main([str(db), "--write-place", NAME, "--reading",
                           READING, "--county", "France", "--at",
                           f"{AT[0]},{AT[1]}", "--source", SOURCE,
                           "--because", INDEX, "--ledger", places,
                           "--apply"]) == 0
    assert "--relink 'Pont Ste' --to 4816" in capsys.readouterr().out
    relink = [str(db), "--relink", READING, "--to", "4816", "--because",
              SCANS, "--ledger", links]
    assert placelink.main(relink) == 0                # report only
    out = capsys.readouterr().out
    assert "no variant row carries it" in out and "act-01203" in out
    assert psm(sqlite3.connect(db)) == {None}
    assert placelink.main(relink + ["--apply"]) == 0
    assert "wrote 3 cells" in capsys.readouterr().out
    assert placelink.main(relink + ["--apply"]) == 0
    assert "nothing to move" in capsys.readouterr().out
    assert psm(sqlite3.connect(db)) == {4816}


@pytest.mark.parametrize("argv", [
    ["--reading", READING, "--apply"],
    ["--revert-places", "--reading", READING],
    ["--relink", READING, "--to", "4816", "--because", SCANS, "--reading",
     READING],
])
def test_a_reading_with_no_place_to_write_is_refused(tmp_path, argv, capsys):
    db = tmp_path / "c.db"
    conn = corpus(db)
    before = digest(conn)
    conn.close()
    assert placelink.main([str(db)] + argv) == 2
    assert "Nothing written" in capsys.readouterr().err
    assert digest(sqlite3.connect(db)) == before


def test_the_gate_fails_an_entry_back_where_it_was_linked_nowhere(
        tmp_path, monkeypatch):
    from etl import verify
    conn = corpus(tmp_path / "c.db")
    links = str(tmp_path / "rel.csv")
    lid = write(conn, str(tmp_path / "places.csv"))
    placelink.apply_relink(
        conn, placelink.relink_proposals(conn, READING, lid, SCANS)[0], links)
    monkeypatch.setattr(placelink, "RELINK_LEDGER", links)

    def gate():
        ck = verify.Checks()
        verify.check_no_relinked_place_has_come_undone(conn, ck)
        return ck.results[-1]
    status, _, detail = gate()
    assert status == "PASS" and "all 3 rows" in detail
    conn.execute("UPDATE entries SET location_id=NULL WHERE slug='act-01272'")
    status, _, detail = gate()
    assert status == "FAIL" and "act-01272" in detail


def _relinked(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places, links = str(tmp_path / "places.csv"), str(tmp_path / "rel.csv")
    lid = write(conn, places)
    placelink.apply_relink(
        conn, placelink.relink_proposals(conn, READING, lid, SCANS)[0], links)
    conn.execute("INSERT INTO locations (id, slug, canonical_name,"
                 " geocoding_source, latitude) VALUES (5000, 'pont-ste',"
                 " 'Pont Ste', 'manual', 49.0)")
    return conn, places, links


def test_an_entry_a_later_pass_moved_is_no_longer_pinned(tmp_path):
    """Pinned only while it holds where the relink sent it: one a later
    pass moved is decided by the link pass as any other entry is (the
    review's probes of 2026-10-08: pinned wherever it was, it stayed at
    the later pass's place)."""
    conn, places, links = _relinked(tmp_path)
    conn.execute("UPDATE entries SET location_id=4815 WHERE"
                 " slug='act-01203'")
    assert placelink.relinked_from_nowhere(conn, links) == {
        r[0]: 4816 for r in conn.execute(
            "SELECT id FROM entries WHERE slug IN ('act-01240',"
            " 'act-01272')")}
    placelink.link_places(conn, None, apply=True, quiet=True, relinks=links,
                          places=places)
    assert dict(conn.execute(
        "SELECT slug, location_id FROM entries WHERE slug LIKE 'act-%'")) \
        == {"act-01203": 5000, "act-01272": 4816, "act-01240": 4816}


def test_a_withdrawn_or_foreign_row_pins_nothing(tmp_path):
    import csv
    conn, places, links = _relinked(tmp_path)
    rows = list(csv.DictReader(open(links)))
    for r in rows:
        r["status"] = "withdrawn"
    with open(links, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert placelink.relinked_from_nowhere(conn, links) == {}
    placelink.link_places(conn, None, apply=True, quiet=True, relinks=links,
                          places=places)
    assert psm(conn) == {5000}


def test_only_the_exact_reading_moves_and_nothing_is_left_twice(tmp_path):
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO entries (slug, raw_location_text, location_id)"
                 " VALUES ('act-lower', 'pont ste', NULL)")
    links = str(tmp_path / "rel.csv")
    lid = write(conn, str(tmp_path / "places.csv"))
    cells, _ = placelink.relink_proposals(conn, READING, lid, SCANS)
    assert "act-lower" not in {c["slug"] for c in cells}
    placelink.apply_relink(conn, cells, links)
    again, got = placelink.relink_proposals(conn, READING, lid, SCANS)
    assert again == [] and got["left"] == []      # at `to` is not "left"
    assert conn.execute("SELECT location_id FROM entries WHERE"
                        " slug='act-lower'").fetchone() == (None,)


def test_a_name_read_whole_says_no_reading_in_its_why(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    write(conn, places, name=READING, reading=None)
    (row,) = placelink.read_place_ledger(places)
    assert "for the reading" not in row["why"]


def test_a_reading_only_a_variant_row_carries_is_enough(tmp_path):
    """On a place it does not spell, so a relink can bring it."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("DELETE FROM entries WHERE raw_location_text='Pont Ste'")
    conn.execute("INSERT INTO locations (id, slug, canonical_name) VALUES"
                 " (756, 'montrose', 'Montrose')")
    conn.execute("INSERT INTO location_variants VALUES (99, 756,"
                 " 'Pont Ste', 1, NULL)")
    assert write(conn, str(tmp_path / "places.csv")) == 4816


@pytest.mark.parametrize("variant_on", [4815, None])
def test_a_reading_no_relink_could_bring_is_refused(tmp_path, variant_on):
    """Linked only to a place it spells (`Pont Ste` spells Pontoise by
    `one_place`), or linked nowhere by no entry, the place would stand
    empty: the relink would refuse, as it refused `Westminster`."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET location_id=4815 WHERE"
                 " raw_location_text='Pont Ste'")
    if variant_on:
        conn.execute("INSERT INTO location_variants VALUES (99, ?,"
                     " 'Pont Ste', 1, NULL)", (variant_on,))
    with pytest.raises(placelink.NotThisRepair, match="no relink could"):
        write(conn, str(tmp_path / "places.csv"))


def test_entries_linked_nowhere_are_not_enough_where_a_variant_row_spells(
        tmp_path):
    """The relink goes from nowhere only where NO variant row carries the
    reading. With one row on a place the reading spells it takes the
    variant path and refuses, so the 3 entries linked nowhere were never
    the relink's to move, and the place would stand empty (the review of
    the served write, 2026-10-09, executed on this shape)."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO locations (id, slug, canonical_name) VALUES"
                 " (900, 'elsewhere', 'Elsewhere')")
    conn.execute("INSERT INTO location_variants VALUES (99, 4815,"
                 " 'Pont Ste', 1, NULL)")
    with pytest.raises(placelink.NotThisRepair, match="spells"):
        placelink.relink_proposals(conn, READING, 900, SCANS)
    with pytest.raises(placelink.NotThisRepair, match="no relink could"):
        write(conn, str(tmp_path / "places.csv"))


def test_two_variant_rows_are_refused_as_the_relink_refuses_them(tmp_path):
    """On places it does not spell, entries linked nowhere beside them: the
    relink needs exactly one row, so it would refuse."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO locations (id, slug, canonical_name) VALUES"
                 " (756, 'montrose', 'Montrose'), (692, 'sherburn',"
                 " 'Sherburn')")
    conn.executemany("INSERT INTO location_variants VALUES (?, ?,"
                     " 'Pont Ste', 1, NULL)", [(98, 756), (99, 692)])
    with pytest.raises(placelink.NotThisRepair, match="2 variant rows"):
        placelink.relink_proposals(conn, READING, 756, SCANS)
    with pytest.raises(placelink.NotThisRepair,
                       match="2 variant rows.*no relink could"):
        write(conn, str(tmp_path / "places.csv"))


def test_a_variant_row_naming_no_location_counts_as_the_relink_counts_it(
        tmp_path):
    """Read without a join, as the relink reads it: a variant row naming no
    location is one row, on a place the reading cannot spell, so the relink
    moves it and the guard accepts. A join onto `locations`, or a missing
    place read as spelled, passed every test before (the review of the
    served write, 2026-10-09: 4 of its 13 mutations survived)."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET location_id=4815 WHERE"
                 " raw_location_text='Pont Ste'")
    conn.execute("INSERT INTO location_variants VALUES (99, 9999,"
                 " 'Pont Ste', 1, NULL)")
    lid = write(conn, str(tmp_path / "places.csv"))
    cells, _ = placelink.relink_proposals(conn, READING, lid, SCANS)
    assert [(c["table"], c["old"], c["new"]) for c in cells] == [
        ("location_variants", "9999", "4816")]


def test_the_rows_are_compared_as_the_relink_compares_them(tmp_path):
    """Exactly, as the relink's `=` does (the served columns carry no
    collation). A variant row `pont ste` on Pontoise, which `Pont Ste`
    spells, is no row of the reading's, so the relink goes from nowhere and
    the guard accepts; and an entry reading `pont ste` linked nowhere is
    none the relink would move, so beside two `Pont Ste` linked to
    Pontoise the guard refuses."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO location_variants VALUES (99, 4815,"
                 " 'pont ste', 1, NULL)")
    lid = write(conn, str(tmp_path / "places.csv"))
    cells, _ = placelink.relink_proposals(conn, READING, lid, SCANS)
    assert len(cells) == 3
    conn = corpus(tmp_path / "d.db")
    conn.execute("UPDATE entries SET location_id=4815 WHERE"
                 " raw_location_text='Pont Ste'")
    conn.execute("UPDATE entries SET raw_location_text='pont ste',"
                 " location_id=NULL WHERE slug='act-01240'")
    with pytest.raises(placelink.NotThisRepair, match="no relink could"):
        write(conn, str(tmp_path / "places_d.csv"))
    assert placelink._from_nowhere(conn, READING, 4815, SCANS)[0] == []


def test_nothing_to_move_writes_nothing(tmp_path, capsys):
    conn, places, links = _relinked(tmp_path)
    conn.commit()
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    conn.close()
    ledger = open(links).read()
    assert placelink.main([path, "--relink", READING, "--to", "4816",
                           "--because", SCANS, "--ledger", links,
                           "--apply"]) == 0
    out = capsys.readouterr().out
    assert "nothing to move" in out and "wrote" not in out
    assert open(links).read() == ledger
