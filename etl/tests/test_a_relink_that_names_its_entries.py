"""`etl.placelink --relink ... --only SLUG`: a relink from nowhere that moves
only the entries it names.

Five entries read `Ashbourn-in- the-Peak`, linked nowhere (2026-10-10, second
pass). On the scans (leaves 348 and 347 of `calendarofclose02grea` and its
second copy) two of them, `-01982` (the Southampton recognizances, `Sept.
3.`) and `-01984` (William de Clynton, Dover, `Sept. 4.`), sit beside
`Ashbourn-in- / the-Peak.` and belong at 3800, the editors' `Ashbourn [co.
Derby]`. The second copy's `-01952` must not go: it is six acts in one
entry, from a request printed beside `Aug. 27. Kingscliffe.`, and linked it
would put that request on 3800's page. `--relink` from nowhere moved EVERY
entry reading a spelling and linked nowhere, so it could not take two and
leave three. The fixture is that shape.
"""
import hashlib
import shlex
import sqlite3

import pytest

from etl import placelink


@pytest.fixture(autouse=True)
def _scratch_ledgers(tmp_path, monkeypatch):
    """A guard that regresses must not let a test write the TRACKED ledgers:
    `--revert --only A` without its guard reverts the default relink ledger
    (the review of 2026-10-24, F5)."""
    monkeypatch.setattr(placelink, "RELINK_LEDGER",
                        str(tmp_path / "tracked_relinks.csv"))
    monkeypatch.setattr(placelink, "PLACE_LEDGER",
                        str(tmp_path / "tracked_places.csv"))
    monkeypatch.setattr(placelink, "LEFT_LEDGER",
                        str(tmp_path / "tracked_left.csv"))
    monkeypatch.setattr(placelink, "PLACED_LEDGER",
                        str(tmp_path / "tracked_placed.csv"))

READING = "Ashbourn-in- the-Peak"
TO = 3800
SCANS = ("leaf 348 prints Sept. 3. / Ashbourn-in- / the-Peak. beside the"
         " recognizances and Sept. 4. beside the order to William de Clynton")
A, B = "close-01982", "close-01984"
OTHERS = ["close-01985", "close2-01952", "close2-01953"]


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
        "INSERT INTO locations (id, slug, canonical_name, entry_count) VALUES"
        " (3800, 'ashborn-in-the-peak', 'Ashborn-in- The-Peak', 21),"
        " (692, 'sherburn', 'Sherburn', 28);"
        "INSERT INTO location_variants VALUES (35200, 3800, 'Ashbourn', 9,"
        " NULL);")
    conn.executemany("INSERT INTO entries (slug, raw_location_text,"
                     " location_id) VALUES (?, ?, ?)",
                     [(f"ash-{i}", "Ashbourn", TO) for i in range(9)]
                     + [(s, READING, None) for s in [A, B] + OTHERS])
    conn.commit()
    return conn


def digest(conn) -> str:
    h = hashlib.sha256()
    for table in ("locations", "entries", "location_variants"):
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY id"):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def links(conn) -> dict:
    return dict(conn.execute("SELECT slug, location_id FROM entries WHERE"
                             " raw_location_text=?", (READING,)))


def test_only_the_named_entries_move_and_the_rest_are_left_by_name(tmp_path):
    conn = corpus(tmp_path / "c.db")
    before = digest(conn)
    ledger = str(tmp_path / "rel.csv")
    cells, got = placelink.relink_proposals(conn, READING, TO, SCANS,
                                            only={A, B})
    assert [(c["table"], c["slug"], c["old"], c["new"]) for c in cells] == [
        ("entries", A, "", "3800"), ("entries", B, "", "3800")]
    assert got["from"] is None and got["left"] == []
    assert got["unnamed"] == OTHERS
    assert all("named by --only" in c["why"] and SCANS in c["why"]
               for c in cells)
    assert placelink.apply_relink(conn, cells, ledger) == 2
    assert links(conn) == {A: TO, B: TO, **{s: None for s in OTHERS}}
    # the same command again moves nothing, and leaves the same three
    again, got = placelink.relink_proposals(conn, READING, TO, SCANS,
                                            only={A, B})
    assert again == [] and got["unnamed"] == OTHERS
    assert placelink.relinks_held(conn, ledger)["written"] == [A, B]
    assert placelink.revert_relinks(conn, ledger) == (2, [])
    assert digest(conn) == before


def test_a_named_entry_already_there_is_nothing_to_move(tmp_path, capsys):
    """And it is said, by name: a name the report never mentions reads as a
    name the relink took (the review of 2026-10-24, F3)."""
    db = tmp_path / "c.db"
    conn = corpus(db)
    conn.execute("UPDATE entries SET location_id=3800 WHERE slug=?", (A,))
    conn.commit()
    cells, got = placelink.relink_proposals(conn, READING, TO, SCANS,
                                            only={A, B})
    assert [c["slug"] for c in cells] == [B]
    assert got["unnamed"] == OTHERS and got["already"] == [A]
    assert placelink.main([str(db), "--relink", READING, "--to", str(TO),
                           "--because", SCANS, "--ledger",
                           str(tmp_path / "rel.csv"), "--only", A]) == 0
    assert f"ALREADY {A}: linked to 3800 already" in capsys.readouterr().out


def test_an_empty_reading_is_refused(tmp_path):
    """`--relink ''` relinked every blank margin linked nowhere (the review
    of 2026-10-24, F4)."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO entries (slug, raw_location_text) VALUES"
                 " ('blank-0', ''), ('blank-1', ' ')")
    for reading in ("", " "):
        with pytest.raises(placelink.NotThisRepair, match="needs a reading"):
            placelink.relink_proposals(conn, reading, TO, SCANS)


def test_the_gates_remedy_names_the_entries_and_moves_only_them(
        tmp_path, monkeypatch):
    """The gate printed `--relink <reading> --to <id>` as the remedy for a
    relink come undone, and for a relink from nowhere that command moves
    every entry reading the spelling: `-01952` with the rest (the review of
    2026-10-24, F1). It now prints each relink with `--only` for every
    entry linked from nowhere, and that command moves exactly them."""
    from etl import verify
    db = tmp_path / "c.db"
    conn = corpus(db)
    ledger = str(tmp_path / "rel.csv")
    placelink.apply_relink(conn, placelink.relink_proposals(
        conn, READING, TO, SCANS, only={A, B})[0], ledger)
    conn.execute("UPDATE entries SET location_id=NULL WHERE slug=?", (A,))
    conn.commit()
    monkeypatch.setattr(placelink, "RELINK_LEDGER", ledger)
    ck = verify.Checks()
    verify.check_no_relinked_place_has_come_undone(conn, ck)
    status, _, detail = ck.results[-1]
    (cmd,) = placelink.relink_remedies(conn, [A], ledger)
    assert cmd == f"--relink 'Ashbourn-in- the-Peak' --to 3800 --only {A}"
    assert status == "FAIL" and f"{cmd} --because" in detail
    conn.close()
    assert placelink.main([str(db)] + shlex.split(cmd)
                          + ["--because", SCANS, "--ledger", ledger,
                             "--left-ledger", str(tmp_path / "left.csv"),
                             "--apply"]) == 0
    assert links(sqlite3.connect(db)) == {A: TO, B: TO,
                                          **{s: None for s in OTHERS}}


def test_the_remedy_for_a_variant_row_relink_is_the_relink(tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "rel.csv")
    conn.execute("UPDATE location_variants SET location_id=692")
    conn.execute("UPDATE entries SET location_id=692 WHERE raw_location_text"
                 "='Ashbourn'")
    placelink.apply_relink(conn, placelink.relink_proposals(
        conn, "Ashbourn", TO, SCANS)[0], ledger)
    assert placelink.relink_remedies(conn, ["Ashbourn", "ash-0"], ledger) \
        == ["--relink Ashbourn --to 3800"]


def test_without_only_every_entry_linked_nowhere_moves_as_before(tmp_path):
    conn = corpus(tmp_path / "c.db")
    cells, got = placelink.relink_proposals(conn, READING, TO, SCANS)
    assert [c["slug"] for c in cells] == [A, B] + OTHERS
    assert got["unnamed"] == []
    assert not any("--only" in c["why"] for c in cells)


@pytest.mark.parametrize("change, only, says", [
    (None, {A, "close-09999"}, "close-09999: no entry has that slug"),
    (None, {A, "ash-3"}, "ash-3: it reads 'Ashbourn'"),
    ("UPDATE entries SET location_id=692 WHERE slug='close-01984'", {A, B},
     "close-01984: it is linked to 692"),
    (None, set(), "names no entry"),
    ("INSERT INTO location_variants VALUES (1, 692, 'Ashbourn-in- the-Peak',"
     " 1, NULL)", {A, B}, "a variant row moves every entry"),
])
def test_a_named_entry_the_relink_cannot_take_is_refused(tmp_path, change,
                                                         only, says):
    conn = corpus(tmp_path / "c.db")
    if change:
        conn.execute(change)
    with pytest.raises(placelink.NotThisRepair, match=says):
        placelink.relink_proposals(conn, READING, TO, SCANS, only=only)


def test_only_on_a_reading_a_variant_row_carries_is_refused(tmp_path):
    """A variant row moves every entry linked through it, so naming some of
    them would be a promise the relink cannot keep."""
    conn = corpus(tmp_path / "c.db")
    with pytest.raises(placelink.NotThisRepair, match="variant row"):
        placelink.relink_proposals(conn, "Ashbourn", 692, SCANS,
                                   only={"ash-1"})


def test_the_link_pass_keeps_the_named_and_decides_the_rest_as_before(
        tmp_path):
    """A location named for the reading makes its key one the pass
    resolves: the three left move there, and the two named stay where the
    relink sent them (`relinked_from_nowhere`, keyed by entry)."""
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "rel.csv")
    placelink.apply_relink(conn, placelink.relink_proposals(
        conn, READING, TO, SCANS, only={A, B})[0], ledger)
    conn.execute("INSERT INTO locations (id, slug, canonical_name,"
                 " geocoding_source, latitude) VALUES (5000,"
                 " 'ashbourn-in-the-peak-2', 'Ashbourn-in- the-Peak',"
                 " 'manual', 53.0)")
    placelink.link_places(conn, None, apply=True, quiet=True,
                          relinks=ledger, places=str(tmp_path / "pl.csv"))
    assert links(conn) == {A: TO, B: TO, **{s: 5000 for s in OTHERS}}


def test_the_command_moves_the_named_and_names_the_rest(tmp_path, capsys):
    db = tmp_path / "c.db"
    corpus(db).close()
    ledger = str(tmp_path / "rel.csv")
    argv = [str(db), "--relink", READING, "--to", str(TO), "--because",
            SCANS, "--ledger", ledger, "--left-ledger",
            str(tmp_path / "left.csv"), "--only", A, "--only", B]
    assert placelink.main(argv) == 0                  # report only
    out = capsys.readouterr().out
    assert ("the 2 entries named by --only go to 'Ashborn-in- The-Peak'"
            " (3800)") in out
    assert f"    {A}" in out and f"    {B}" in out
    for s in OTHERS:
        assert f"LEFT {s}: linked nowhere, not named by --only" in out
    assert links(sqlite3.connect(db)) == {s: None for s in [A, B] + OTHERS}
    assert placelink.main(argv + ["--apply"]) == 0
    assert "wrote 2 cells" in capsys.readouterr().out
    assert placelink.main(argv + ["--apply"]) == 0
    assert "nothing to move" in capsys.readouterr().out
    assert links(sqlite3.connect(db)) == {A: TO, B: TO,
                                          **{s: None for s in OTHERS}}


def test_a_refused_name_writes_nothing_and_says_so(tmp_path, capsys):
    db = tmp_path / "c.db"
    conn = corpus(db)
    before = digest(conn)
    conn.close()
    assert placelink.main([str(db), "--relink", READING, "--to", str(TO),
                           "--because", SCANS, "--ledger",
                           str(tmp_path / "rel.csv"), "--only", A, "--only",
                           "ash-3", "--apply"]) == 1
    assert "REFUSED" in capsys.readouterr().err
    assert digest(sqlite3.connect(db)) == before


@pytest.mark.parametrize("argv", [
    ["--only", A, "--apply"],                       # no --relink: link pass
    ["--revert", "--only", A],
    ["--write-place", "X", "--at", "1,2", "--source", "wikidata:Q1",
     "--because", "b", "--only", A],
    ["--revert-places", "--only", A],
])
def test_only_without_a_relink_is_refused(tmp_path, argv, capsys):
    db = tmp_path / "c.db"
    conn = corpus(db)
    before = digest(conn)
    conn.close()
    assert placelink.main([str(db)] + argv) == 2
    assert "Nothing written" in capsys.readouterr().err
    assert digest(sqlite3.connect(db)) == before


def test_a_withdrawn_row_has_no_remedy(tmp_path):
    import csv
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "rel.csv")
    placelink.apply_relink(conn, placelink.relink_proposals(
        conn, READING, TO, SCANS, only={A})[0], ledger)
    with open(ledger, newline="") as fh:
        rows = list(csv.DictReader(fh))
    rows[0]["status"] = "withdrawn"
    with open(ledger, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert placelink.relink_remedies(conn, [A], ledger) == []
