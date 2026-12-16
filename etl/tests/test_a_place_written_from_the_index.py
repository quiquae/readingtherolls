"""`etl.placelink --write-place`: the place a relink needs, written from the index.

`Pontoise` had no location row, and `misreading_of('pontoise', 'montrose',
2)` is true, so the link pass folded it into Montrose (Scotland): all 18
entries reading it sat there, although every one sits beside `Pontoise.` on
its scan (CPR 1307-13, June and July 1313, read 2026-10-08) and the editors'
indexes print `Pontoise, letters patent dated at` and `Pontoise
[Seine-et-Oise, France]`. `--relink` never creates a place, so this writes
one, from the index headword with its point read from Wikidata, and takes it
back. The fixture is that shape: Montrose and Paris, the variant `Pontoise`
on Montrose, three entries reading it.
"""
import csv
import hashlib
import sqlite3

import pytest

from etl import placelink

BECAUSE = "index of CPR 1307-13, leaf 799: Pontoise, letters patent dated at"
AT = (49.050833333333, 2.1008333333333)
SOURCE = "wikidata:Q201352"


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
        " (756, 'montrose', 'Montrose', 'Scotland', 56.708, -2.467,"
        "  'wikidata:Q420303', 0.9, 77, 'Montrose'),"
        " (1488, 'paris', 'Paris', 'France', 48.8566, 2.3522, 'manual', 0.85,"
        "  12, 'Paris');"
        "INSERT INTO entries VALUES (1, 'act-05439', 'Pontoise', 756),"
        " (2, 'act-05448', 'Pontoise', 756), (3, 'act-06115', 'Pontoise', 756),"
        " (4, 'act-montrose', 'Montrose', 756);"
        "INSERT INTO location_variants VALUES (34612, 756, 'Pontoise', 29,"
        " NULL), (100, 756, 'Montrose', 74, NULL);")
    conn.commit()
    return conn


def digest(conn) -> str:
    h = hashlib.sha256()
    for table in ("locations", "entries", "location_variants"):
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY id"):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def propose(conn, ledger, **kw):
    args = dict(name="Pontoise", county="France", at=AT, source=SOURCE,
                because=BECAUSE, path=ledger)
    args.update(kw)
    return placelink.place_proposal(conn, args.pop("name"), **args)


def test_one_place_is_written_whole_and_found_again_by_its_id(tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "places.csv")
    row = propose(conn, ledger)
    assert row["id"] == "1489"          # one past the highest id held
    assert placelink.place_holds(conn, row) == "absent"
    assert placelink.write_place(conn, row, ledger) == 1
    got = conn.execute("SELECT slug, canonical_name, county, latitude,"
                       " longitude, geocoding_source, geocoding_confidence,"
                       " entry_count, display_name FROM locations WHERE"
                       " id=1489").fetchone()
    assert got == ("pontoise", "Pontoise", "France", 49.050833333333,
                   2.1008333333333, SOURCE, 0.9, 0, "Pontoise")
    assert placelink.place_holds(conn, row) == "new"
    (on_file,) = list(csv.DictReader(open(ledger)))
    assert on_file["status"] == "acted" and BECAUSE in on_file["why"]
    assert on_file["latitude"] == "49.050833333333"
    # written once: again is nothing, and the ledger is unchanged
    before = open(ledger).read()
    assert placelink.write_place(conn, propose(conn, ledger), ledger) == 0
    assert open(ledger).read() == before


def test_a_written_place_is_grounded_so_the_link_pass_keeps_it(tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "places.csv")
    placelink.write_place(conn, propose(conn, ledger), ledger)
    _, _, grounded = placelink._existing(conn)
    assert "pontoise" in grounded


@pytest.mark.parametrize("kw, words", [
    (dict(because=" "), "--because"),
    (dict(source="manual"), "no authority"),
    (dict(source="wikidata:Q0"), "no authority"),
    (dict(source="wikidata:Q201352x"), "no authority"),
    (dict(at=(149.0, 2.1)), "no point"),
    (dict(at=(49.0, 200.0)), "no point"),
    (dict(name="Montrose"), "already carries"),
    (dict(name="MONTROSE"), "already carries"),
    (dict(name="Pountoise"), "no entry reads"),
    (dict(name="S"), "no place name"),
])
def test_a_place_is_refused_and_nothing_is_written(tmp_path, kw, words):
    conn = corpus(tmp_path / "c.db")
    ledger = tmp_path / "places.csv"
    before = digest(conn)
    with pytest.raises(placelink.NotThisRepair, match=words):
        propose(conn, str(ledger), **kw)
    assert digest(conn) == before and not ledger.exists()


def test_a_name_only_a_variant_row_carries_is_enough(tmp_path):
    conn = corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET raw_location_text='Pontoyse'"
                 " WHERE raw_location_text='Pontoise'")
    assert propose(conn, str(tmp_path / "p.csv"))["canonical_name"] \
        == "Pontoise"


def test_the_revert_waits_for_the_relink_and_then_takes_the_row_back(
        tmp_path):
    conn = corpus(tmp_path / "c.db")
    before = digest(conn)
    places, links = str(tmp_path / "places.csv"), str(tmp_path / "rel.csv")
    row = propose(conn, places)
    placelink.write_place(conn, row, places)
    cells, _ = placelink.relink_proposals(conn, "Pontoise", 1489, BECAUSE)
    assert placelink.apply_relink(conn, cells, links) == 4
    # entries and the variant row still link to it: the place stays, named
    n, left = placelink.revert_places(conn, places)
    assert n == 0 and "3 entries.location_id" in left[0]
    assert "1 location_variants.location_id" in left[0]
    assert placelink.place_holds(conn, row) == "new"
    assert placelink.revert_relinks(conn, links)[0] == 4
    n, left = placelink.revert_places(conn, places)
    assert (n, left) == (1, [])
    assert digest(conn) == before
    assert [r["status"] for r in csv.DictReader(open(places))] == ["proposed"]
    # written again, it takes the id the relink ledger names
    again = propose(conn, places)
    assert again["id"] == "1489"
    assert placelink.write_place(conn, again, places) == 1
    assert placelink.apply_relink(conn, cells, links) == 4
    # and the relink asked again is nothing to move, not a refusal, although
    # the reading now spells the place it is linked to
    assert placelink.relink_proposals(conn, "Pontoise", 1489, BECAUSE)[0] \
        == []


def test_an_id_another_place_took_is_refused(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    placelink.write_place(conn, propose(conn, places), places)
    placelink.revert_places(conn, places)
    conn.execute("INSERT INTO locations (id, slug, canonical_name) VALUES"
                 " (1489, 'wye', 'Wye')")
    conn.commit()
    before = digest(conn)
    with pytest.raises(RuntimeError, match="'Wye' now: another place took"):
        placelink.write_place(conn, propose(conn, places), places)
    assert digest(conn) == before
    # and the revert does not call the row it took back "left"
    assert placelink.revert_places(conn, places) == (0, [])


def test_a_place_a_later_pass_changed_is_left_by_name(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    row = propose(conn, places)
    placelink.write_place(conn, row, places)
    conn.execute("UPDATE locations SET latitude=49.0 WHERE id=1489")
    conn.commit()
    assert placelink.place_holds(conn, row) == "changed"
    n, left = placelink.revert_places(conn, places)
    assert n == 0 and "a later pass changed latitude" in left[0]
    assert conn.execute("SELECT 1 FROM locations WHERE id=1489").fetchone()
    # written already, so writing it again writes nothing and refuses nothing
    assert placelink.write_place(conn, propose(conn, places), places) == 0


def test_another_passs_ledger_is_refused(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = tmp_path / "places.csv"
    places.write_text(",".join(placelink.PLACE_FIELDS) + "\n"
                      "1489,pontoise,Pontoise,,,,,,,acted,etl.geofill,,\n")
    with pytest.raises(RuntimeError, match="etl.geofill"):
        placelink.revert_places(conn, str(places))


def test_the_gate_reads_the_corpus_not_the_ledger(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    placelink.write_place(conn, propose(conn, places), places)
    assert placelink.places_held(conn, places) == {
        "acted": 1, "held": ["Pontoise (1489)"], "changed": [], "lost": []}
    conn.execute("DELETE FROM locations WHERE id=1489")
    assert placelink.places_held(conn, places)["lost"] == [
        "Pontoise (1489): absent"]


@pytest.mark.parametrize("argv, says", [
    (["--write-place", "Pontoise", "--source", SOURCE], "needs --at"),
    (["--write-place", "Pontoise", "--at", "49.05,2.10"], "needs --at"),
    (["--write-place", "Pontoise", "--at", "49.05,2.10", "--source", SOURCE,
      "--to", "9"], "take no --relink"),
    (["--write-place", "Pontoise", "--at", "49.05,2.10", "--source", SOURCE,
      "--revert"], "take no --relink"),
    (["--write-place", "Pontoise", "--at", "49.05,2.10", "--source", SOURCE,
      "--relink", "Pontoise"], "take no --relink"),
    (["--revert-places", "--apply"], "takes only --ledger"),
    (["--revert-places", "--because", "x"], "takes only --ledger"),
    (["--revert-places", "--county", "France"], "takes only --ledger"),
    (["--revert-places", "--write-place", "Pontoise"], "takes only --ledger"),
    (["--county", "France", "--apply"], "belong to --write-place"),
    (["--at", "49.05,2.10", "--source", SOURCE, "--apply"],
     "belong to --write-place"),
])
def test_a_places_flags_out_of_place_write_nothing(tmp_path, argv, says,
                                                   capsys):
    """Each refusal is the guard's own, not a fall-through to a ledger that
    happens not to exist: the corpus holds a written place, its ledger is
    passed, and an unguarded `--revert-places` would take it back (the
    review of 2026-10-07 found a relink guard passing only because the
    default ledger was missing)."""
    db = tmp_path / "c.db"
    conn = corpus(db)
    places = str(tmp_path / "places.csv")
    placelink.write_place(conn, propose(conn, places), places)
    before, ledger = digest(conn), open(places).read()
    conn.close()
    assert placelink.main([str(db)] + argv + ["--ledger", places]) == 2
    assert says in capsys.readouterr().err
    assert digest(sqlite3.connect(db)) == before
    assert open(places).read() == ledger


def test_the_report_opens_the_corpus_read_only(tmp_path, monkeypatch):
    db = tmp_path / "c.db"
    corpus(db).close()
    opened = []
    real = placelink.db_connect

    def spy(path, readonly=False):
        opened.append(readonly)
        return real(path, readonly=readonly)
    monkeypatch.setattr(placelink, "db_connect", spy)
    argv = [str(db), "--write-place", "Pontoise", "--at", f"{AT[0]},{AT[1]}",
            "--source", SOURCE, "--because", BECAUSE, "--ledger",
            str(tmp_path / "places.csv")]
    assert placelink.main(argv) == 0
    assert opened == [True]
    assert placelink.main(argv + ["--apply"]) == 0
    assert opened == [True, False]


def test_no_county_is_written_as_none_not_as_an_empty_name(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    row = propose(conn, places, county=None)
    assert placelink.write_place(conn, row, places) == 1
    assert conn.execute("SELECT county IS NULL FROM locations WHERE"
                        " id=1489").fetchone() == (1,)
    assert placelink.place_holds(conn, row) == "new"


def test_a_ledger_only_write_puts_the_row_on_disk_and_nothing_in_the_corpus(
        tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    before = digest(conn)
    assert placelink.write_place(conn, propose(conn, places), places,
                                 write=False) == 0
    assert digest(conn) == before
    assert [r["status"] for r in csv.DictReader(open(places))] == ["proposed"]
    # a row the ledger only proposes is no write the gate can find lost
    assert placelink.places_held(conn, places) == {
        "acted": 0, "held": [], "changed": [], "lost": []}


def test_the_revert_needs_a_ledger(tmp_path):
    conn = corpus(tmp_path / "c.db")
    with pytest.raises(RuntimeError, match="no ledger"):
        placelink.revert_places(conn, str(tmp_path / "none.csv"))


def test_a_withdrawn_row_is_never_taken_back(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = tmp_path / "places.csv"
    placelink.write_place(conn, propose(conn, str(places)), str(places))
    places.write_text(places.read_text().replace(",acted,", ",withdrawn,"))
    assert placelink.revert_places(conn, str(places)) == (0, [])
    assert conn.execute("SELECT 1 FROM locations WHERE id=1489").fetchone()


def test_a_corpus_that_never_held_the_place_reads_proposed(tmp_path):
    """The ledger's status is a record of THIS corpus: reverting a copy that
    never had the row writes nothing and says the row is not acted here."""
    a = corpus(tmp_path / "a.db")
    places = str(tmp_path / "places.csv")
    placelink.write_place(a, propose(a, places), places)
    b = corpus(tmp_path / "b.db")
    assert placelink.revert_places(b, places) == (0, [])
    assert [r["status"] for r in csv.DictReader(open(places))] == ["proposed"]


# Written out here, not read from the module: a table dropped from
# `_LINKS_TO_A_PLACE` must fail its own case, not lose it.
LINKS = [("entries", "location_id"), ("location_variants", "location_id"),
         ("entry_places", "location_id"), ("attestations", "place_id"),
         ("religious_houses", "location_id"),
         ("collective_actors", "location_id"),
         ("location_identity", "location_id"),
         ("location_identity", "folded_into")]


@pytest.mark.parametrize("table, col", LINKS)
def test_anything_that_links_to_the_place_keeps_it(tmp_path, table, col):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    placelink.write_place(conn, propose(conn, places), places)
    if table not in ("entries", "location_variants"):
        other = "folded_into" if col == "location_id" else "location_id"
        extra = f", {other} INTEGER" if table == "location_identity" else ""
        conn.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY,"
                     f" {col} INTEGER{extra})")
    if table == "entries":
        conn.execute("INSERT INTO entries VALUES (9, 'act-x', 'Pontoise',"
                     " 1489)")
    elif table == "location_variants":
        conn.execute("INSERT INTO location_variants VALUES (9, 1489,"
                     " 'Pontoise', 1, NULL)")
    else:
        conn.execute(f"INSERT INTO {table} (id, {col}) VALUES (1, 1489)")
    n, left = placelink.revert_places(conn, places)
    assert n == 0 and f"1 {table}.{col}" in left[0]
    assert conn.execute("SELECT 1 FROM locations WHERE id=1489").fetchone()


def test_a_slug_or_name_another_row_holds_is_not_absent(tmp_path):
    conn = corpus(tmp_path / "c.db")
    row = {"id": "1489", "slug": "paris", "canonical_name": "Paris"}
    assert placelink.place_holds(conn, row) == "other"
    row = {"id": "1489", "slug": "paris-2", "canonical_name": "PARIS"}
    assert placelink.place_holds(conn, row) == "other"


def _place_gate(conn, ledger, monkeypatch):
    from etl import verify
    monkeypatch.setattr(placelink, "PLACE_LEDGER", ledger)
    ck = verify.Checks()
    verify.check_every_written_place_is_still_held(conn, ck)
    return ck.results[-1]


def test_the_gate_fails_a_place_a_rebuild_dropped(tmp_path, monkeypatch):
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    status, _, detail = _place_gate(conn, places, monkeypatch)
    assert status == "PASS" and "no place was written" in detail
    placelink.write_place(conn, propose(conn, places), places)
    status, _, detail = _place_gate(conn, places, monkeypatch)
    assert status == "PASS" and "Pontoise (1489)" in detail
    # a curator's county is a routine write: the row is changed, not lost
    conn.execute("UPDATE locations SET county='Seine-et-Oise' WHERE id=1489")
    status, _, detail = _place_gate(conn, places, monkeypatch)
    assert status == "WARN" and "county 'France' -> 'Seine-et-Oise'" in detail
    conn.execute("DELETE FROM locations WHERE id=1489")
    status, _, detail = _place_gate(conn, places, monkeypatch)
    assert status == "FAIL" and "1 of the 1" in detail


def test_the_command_writes_and_takes_back(tmp_path, capsys):
    db = tmp_path / "c.db"
    corpus(db).close()
    places = str(tmp_path / "places.csv")
    argv = [str(db), "--write-place", "Pontoise", "--county", "France",
            "--at", f"{AT[0]},{AT[1]}", "--source", SOURCE, "--because",
            BECAUSE, "--ledger", places]
    assert placelink.main(argv) == 0                  # report only
    assert "location 1489" in capsys.readouterr().out
    assert not sqlite3.connect(db).execute(
        "SELECT 1 FROM locations WHERE id=1489").fetchone()
    assert placelink.main(argv + ["--apply"]) == 0
    assert "--relink 'Pontoise' --to 1489" in capsys.readouterr().out
    assert placelink.main([str(db), "--revert-places", "--ledger",
                           places]) == 0
    assert "took back 1 place" in capsys.readouterr().out
    assert placelink.main(argv[:-2] + ["--source", "manual", "--ledger",
                                       places]) == 1


def test_a_name_or_a_slug_another_row_carries_is_refused(tmp_path):
    """By name whatever its case, where that row's slug is another
    (Abbeville's is `abbeville-12-edward-ii`), and by slug whatever that
    row's name."""
    conn = corpus(tmp_path / "c.db")
    conn.executescript(
        "INSERT INTO locations (id, slug, canonical_name) VALUES"
        " (282, 'abbeville-12-edward-ii', 'Abbeville'),"
        " (2000, 'pontoise', 'Pontoise Abbey');"
        "INSERT INTO entries VALUES (20, 'act-abb', 'ABBEVILLE', NULL);")
    for name, lid in (("ABBEVILLE", 282), ("Abbeville", 282),
                      ("Pontoise", 2000)):
        with pytest.raises(placelink.NotThisRepair, match=f"location {lid} "):
            propose(conn, str(tmp_path / "p.csv"), name=name)


def test_a_name_only_entries_read_is_enough(tmp_path):
    conn = corpus(tmp_path / "c.db")
    conn.execute("DELETE FROM location_variants WHERE variant_name='Pontoise'")
    assert propose(conn, str(tmp_path / "p.csv"))["id"] == "1489"


def test_a_new_place_takes_an_id_past_every_id_the_ledger_gave(tmp_path):
    """A row only proposed holds no corpus id, so the corpus's highest id
    alone would give the next place the same one."""
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    conn.execute("INSERT INTO entries VALUES (30, 'act-ps', 'Pont Ste', NULL)")
    first = propose(conn, places, name="Pont Ste")
    placelink.write_place(conn, first, places, write=False)
    assert (first["id"], propose(conn, places)["id"]) == ("1489", "1490")


def test_a_withdrawn_row_gives_its_id_and_slug_to_nothing(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = tmp_path / "places.csv"
    places.write_text(",".join(placelink.PLACE_FIELDS) + "\n"
                      "9999,pontoise,Pontoise,France,1,2,wikidata:Q1,0.9,"
                      "x,withdrawn,etl.placelink --write-place,,\n")
    row = propose(conn, str(places))
    assert row["id"] == "10000"         # its id is not this one's to take
    placelink.write_place(conn, row, str(places))
    assert [(r["id"], r["status"]) for r in csv.DictReader(open(places))] \
        == [("9999", "withdrawn"), ("10000", "acted")]


def test_the_write_refuses_another_passs_ledger(tmp_path):
    conn = corpus(tmp_path / "c.db")
    places = tmp_path / "places.csv"
    places.write_text(",".join(placelink.PLACE_FIELDS) + "\n"
                      "1500,wye,Wye,,,,,,,acted,etl.geofill,,\n")
    before = digest(conn)
    with pytest.raises(RuntimeError, match="etl.geofill"):
        placelink.write_place(conn, propose(conn, str(places)), str(places))
    assert digest(conn) == before


def test_an_id_something_already_names_is_not_written(tmp_path):
    """A row a rebuild dropped leaves links to its id: a place written there
    would inherit them."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO entries VALUES (40, 'act-orphan', 'Lost', 1489)")
    before = digest(conn)
    with pytest.raises(RuntimeError, match="already name location 1489"):
        placelink.write_place(conn, propose(conn, str(tmp_path / "p.csv")),
                              str(tmp_path / "p.csv"))
    assert digest(conn) == before


def test_another_ledger_is_no_place_ledger(tmp_path, capsys):
    db = tmp_path / "c.db"
    corpus(db).close()
    rel = tmp_path / "relinks.csv"
    rel.write_text("table,row_id,slug,column,old,new,why,status,proposed_by,"
                   "decided_by,note\n")
    argv = [str(db), "--write-place", "Pontoise", "--at", f"{AT[0]},{AT[1]}",
            "--source", SOURCE, "--because", BECAUSE, "--ledger", str(rel)]
    assert placelink.main(argv + ["--apply"]) == 2
    assert "not a place ledger" in capsys.readouterr().err


def pont_ste(path) -> sqlite3.Connection:
    """Enough `Pontoise` for the link pass to trust it, and three entries
    reading `Pont Ste`, which leaf 116 of `calendarpatentr05offigoog`
    prints as `Pont Ste. Maxence.`, linked nowhere."""
    conn = corpus(path)
    conn.executemany("INSERT INTO entries (slug, raw_location_text,"
                     " location_id) VALUES (?, ?, ?)",
                     [(f"pon-{i}", "Pontoise", 756) for i in range(20)]
                     + [(f"psm-{i}", "Pont Ste", None) for i in range(3)])
    conn.commit()
    return conn


def _write_and_relink(conn, tmp_path):
    places, links = str(tmp_path / "places.csv"), str(tmp_path / "rel.csv")
    placelink.write_place(conn, propose(conn, places), places)
    cells, _ = placelink.relink_proposals(conn, "Pontoise", 1489, BECAUSE)
    placelink.apply_relink(conn, cells, links)
    return places, links


def psm(conn) -> set:
    return {r[0] for r in conn.execute("SELECT location_id FROM entries WHERE"
                                       " raw_location_text='Pont Ste'")}


def test_the_control_the_link_pass_folds_pont_ste_into_a_trusted_pontoise(
        tmp_path):
    """Without the written place's ledger the pass folds `Pont Ste` into
    the grounded Pontoise, so the test below is not passing on a fixture
    the pass never folds."""
    conn = pont_ste(tmp_path / "c.db")
    _, links = _write_and_relink(conn, tmp_path)
    placelink.link_places(conn, None, apply=True, quiet=True, relinks=links,
                          places=str(tmp_path / "none.csv"))
    assert psm(conn) == {1489}


def test_the_link_pass_folds_nothing_into_a_written_place(tmp_path):
    conn = pont_ste(tmp_path / "c.db")
    places, links = _write_and_relink(conn, tmp_path)
    assert placelink.written_place_keys(conn, places) == {"pontoise"}
    placelink.link_places(conn, None, apply=True, quiet=True, relinks=links,
                          places=places)
    assert psm(conn) == {None}
    assert {r[0] for r in conn.execute(
        "SELECT location_id FROM entries WHERE raw_location_text="
        "'Pontoise'")} == {1489}
    # so the relink and the place can still both be taken back
    assert placelink.revert_relinks(conn, links)[0] == 24
    assert placelink.revert_places(conn, places) == (1, [])


def test_a_written_place_a_curator_changed_still_folds_nothing(tmp_path):
    conn = pont_ste(tmp_path / "c.db")
    places, links = _write_and_relink(conn, tmp_path)
    conn.execute("UPDATE locations SET county='Seine-et-Oise' WHERE id=1489")
    assert placelink.written_place_keys(conn, places) == {"pontoise"}
    placelink.link_places(conn, None, apply=True, quiet=True, relinks=links,
                          places=places)
    assert psm(conn) == {None}


def test_another_place_at_a_written_id_is_never_deleted(tmp_path):
    """The ledger says `acted`, but the row at its id is another place now
    (a rebuild reused it): the revert names it and deletes nothing."""
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    placelink.write_place(conn, propose(conn, places), places)
    conn.execute("UPDATE locations SET slug='wye', canonical_name='Wye'"
                 " WHERE id=1489")
    conn.commit()
    n, left = placelink.revert_places(conn, places)
    assert n == 0 and "another row" in left[0]
    assert conn.execute("SELECT canonical_name FROM locations WHERE"
                        " id=1489").fetchone() == ("Wye",)


def test_a_rerun_with_another_point_is_refused_and_the_ledger_kept(tmp_path):
    """Compared with what the ledger WROTE, not with itself: read against
    the new command, a re-run at another point was "changed", and the new
    point went into the ledger as though it had been written."""
    conn = corpus(tmp_path / "c.db")
    places = str(tmp_path / "places.csv")
    placelink.write_place(conn, propose(conn, places), places)
    before, ledger = digest(conn), open(places).read()
    with pytest.raises(placelink.NotThisRepair, match="another latitude"):
        propose(conn, places, at=(50.0, 3.0))
    with pytest.raises(placelink.NotThisRepair, match="another county"):
        propose(conn, places, county="Seine-et-Oise")
    assert digest(conn) == before and open(places).read() == ledger
    # the same values with other words are the same place, its words kept
    again = propose(conn, places, because="the scans again")
    assert again["why"] == list(csv.DictReader(open(places)))[0]["why"]
    assert placelink.write_place(conn, again, places) == 0
    assert open(places).read() == ledger


def test_a_reading_in_reach_of_a_written_place_and_another_stays_ambiguous(
        tmp_path):
    """Two names in reach is "we do not know" whichever of them was written:
    taking the written place out of the candidates instead would fold `Pont
    Ste` into the other one (the review of 2026-10-08)."""
    conn = pont_ste(tmp_path / "c.db")
    conn.execute("INSERT INTO locations (id, slug, canonical_name, latitude,"
                 " longitude, geocoding_source) VALUES (5, 'pont-sto',"
                 " 'Pont Sto', 1.0, 1.0, 'manual')")
    conn.executemany("INSERT INTO entries (slug, raw_location_text,"
                     " location_id) VALUES (?, 'Pont Sto', 5)",
                     [(f"sto-{i}",) for i in range(20)])
    places, links = _write_and_relink(conn, tmp_path)
    for ledger in (str(tmp_path / "none.csv"), places):
        placelink.link_places(conn, None, apply=True, quiet=True,
                              relinks=links, places=ledger)
        assert psm(conn) == {None}


def test_a_place_ledger_that_cannot_be_read_stops_the_link_pass(tmp_path):
    """Read as "no place written", it would let the pass fold into one."""
    conn = pont_ste(tmp_path / "c.db")
    places, links = _write_and_relink(conn, tmp_path)
    bad = tmp_path / "bad.csv"
    bad.write_text("table,row_id\nx,1\n")
    with pytest.raises(ValueError, match="not a place ledger"):
        placelink.link_places(conn, None, apply=True, quiet=True,
                              relinks=links, places=str(bad))
    assert psm(conn) == {None}


def test_a_written_place_a_later_pass_renamed_is_kept_under_its_new_name(
        tmp_path):
    conn = pont_ste(tmp_path / "c.db")
    places, _ = _write_and_relink(conn, tmp_path)
    conn.execute("UPDATE locations SET canonical_name='Pontoyse' WHERE"
                 " id=1489")
    assert placelink.written_place_keys(conn, places) == {"pontoyse"}
