"""`etl.placelink --place`: a location already in the corpus, named as the
editors' index prints it and placed from an authority, its id kept.

Location 3800 is the editors' `Ashbourn [co. Derby]` (the Close Rolls
1330-33 index, leaf 640, prints `Ashbourn, Asshebourne, Ashborn-in-the-Peak
[co. Derby], ..., letters close dated at`; the Fine Rolls 1327-37 index,
leaf 527, `Ashbourn [co. Derby], writs and letters dated at, 272`), and was
shown as `Ashborn-in- The-Peak`, its entries' reading with its stray space,
with no county and no coordinates. `--write-place` inserts a row and could
not write one that exists; `--relink` moves links and names nothing. The id
stays because the relink pins need the place at exactly 3800, and
`canonical_name` stays because `link_places` links a reading by it: renamed,
the 10 entries reading `Ashborn-in- the-Peak` would be given a place of
their own by the next link pass (measured read-only on the served corpus,
2026-10-25). The fixture is that shape: 3800 with its four variant rows and
entries, and Sherburn, placed by the gazetteer.
"""
import hashlib
import sqlite3

import pytest

from etl import placelink, verify
from etl.indexnames import standardize_place_names

BECAUSE = ("index of CCR 1330-33, leaf 640: Ashbourn, Asshebourne,"
           " Ashborn-in-the-Peak [co. Derby]")
AT = (53.0167, -1.7167)
SOURCE = "wikidata:Q2190607"


def corpus(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT NOT NULL, county TEXT, latitude REAL,"
        " longitude REAL, geocoding_source TEXT, geocoding_confidence REAL,"
        " entry_count INTEGER DEFAULT 0, is_religious_house INTEGER DEFAULT 0,"
        " county_source TEXT, display_name TEXT, display_source TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " raw_location_text TEXT, location_id INTEGER);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER NOT NULL, variant_name TEXT NOT NULL,"
        " frequency INTEGER DEFAULT 1, source TEXT,"
        " UNIQUE(location_id, variant_name));"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " entry_type TEXT, county TEXT);"
        "CREATE TABLE printed_index_variants (volume_ia_id TEXT,"
        " canonical TEXT, variant TEXT, kind TEXT);"
        "INSERT INTO locations VALUES"
        " (692, 'sherburn', 'Sherburn', 'Yorkshire', 54.177682, -0.532869,"
        "  'os_gazetteer', 0.9, 28, 0, NULL, 'Sherburn', NULL),"
        " (3800, 'ashborn-in-the-peak', 'Ashborn-in- The-Peak', NULL, NULL,"
        "  NULL, 'none', 0.0, 23, 0, NULL, 'Ashborn-in- The-Peak', NULL),"
        " (64, 'ashbydavy', 'AshbyDavy', NULL, NULL, NULL, 'none', 0.0, 4, 0,"
        "  NULL, 'AshbyDavy', NULL);"
        "INSERT INTO location_variants VALUES"
        " (36422, 3800, 'Ashborn-in- the-Peak', 10, NULL),"
        " (35200, 3800, 'Ashbourn', 9, NULL),"
        " (65314, 3800, 'Asseburn', 1, 'printed-index'),"
        " (65315, 3800, 'Asshebourn', 1, 'printed-index'),"
        " (100, 692, 'Sherburn', 28, NULL),"
        " (101, 64, 'Ashby-Davy', 4, NULL);"
        "INSERT INTO entries VALUES"
        " (1, 'close-01476', 'Ashborn- in-the Peak', 3800),"
        " (2, 'close-01982', 'Ashbourn-in- the-Peak', 3800),"
        " (3, 'close-01985', 'Ashbourn-in- the-Peak', NULL),"
        " (4, 'fine-02472', 'Ashbourn', 3800),"
        " (5, 'close-00001', 'Ashborn-in- the-Peak', 3800),"
        " (6, 'sherburn-act', 'Sherburn', 692);")
    conn.commit()
    return conn


def digest(conn) -> str:
    h = hashlib.sha256()
    for table in ("locations", "entries", "location_variants"):
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY id"):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def propose(conn, ledger, lid=3800, **kw):
    args = dict(name="Ashbourn", county="Derbyshire", at=AT, source=SOURCE,
                because=BECAUSE, path=ledger)
    args.update(kw)
    return placelink.placing_proposals(conn, lid, args.pop("name"), **args)


def row3800(conn) -> tuple:
    return conn.execute(
        "SELECT id, slug, canonical_name, display_name, display_source,"
        " county, latitude, longitude, geocoding_source, geocoding_confidence"
        " FROM locations WHERE id=3800").fetchone()


def test_the_shown_name_county_and_point_are_written_and_nothing_else(
        tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    cells = propose(conn, ledger)
    assert [c["column"] for c in cells] == [
        "display_name", "display_source", "county", "latitude", "longitude",
        "geocoding_source", "geocoding_confidence"]
    assert {c["slug"] for c in cells} == {"ashborn-in-the-peak"}
    assert {(c["column"], c["old"]) for c in cells} >= {
        ("display_name", "Ashborn-in- The-Peak"), ("county", ""),
        ("latitude", ""), ("geocoding_source", "none"),
        ("geocoding_confidence", "0.0")}
    before = conn.execute("SELECT * FROM entries ORDER BY id").fetchall()
    variants = conn.execute(
        "SELECT * FROM location_variants ORDER BY id").fetchall()
    assert placelink.place_location(conn, cells, ledger) == 7
    assert row3800(conn) == (
        3800, "ashborn-in-the-peak", "Ashborn-in- The-Peak", "Ashbourn",
        "printed-index", "Derbyshire", 53.0167, -1.7167, SOURCE, 0.9)
    # no link, no variant row and no other place moved
    assert conn.execute("SELECT * FROM entries ORDER BY id").fetchall() \
        == before
    assert conn.execute("SELECT * FROM location_variants ORDER BY id"
                        ).fetchall() == variants
    assert conn.execute("SELECT * FROM locations WHERE id=692").fetchone()[5] \
        == -0.532869


def test_a_second_run_writes_nothing_and_the_revert_puts_back_every_cell(
        tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    first = digest(conn)
    assert placelink.place_location(conn, propose(conn, ledger), ledger) == 7
    applied = digest(conn)
    assert propose(conn, ledger) == []          # held already
    assert placelink.placed_held(conn, ledger)["written"] \
        == ["ashborn-in-the-peak"]
    n, left = placelink.revert_placed(conn, ledger)
    assert (n, left) == (7, [])
    assert digest(conn) == first
    # and back again, from the same ledger, to the same corpus
    assert placelink.place_location(conn, propose(conn, ledger), ledger) == 7
    assert digest(conn) == applied


def test_a_name_reset_by_a_rebuild_is_written_again_and_not_refused(
        tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    placelink.place_location(conn, propose(conn, ledger), ledger)
    conn.execute("UPDATE locations SET display_name='Ashborn-in- The-Peak',"
                 " display_source=NULL WHERE id=3800")
    conn.commit()
    assert placelink.placed_held(conn, ledger)["unwritten"] \
        == ["ashborn-in-the-peak"]
    cells = propose(conn, ledger)
    assert [c["column"] for c in cells] == ["display_name", "display_source"]
    assert placelink.place_location(conn, cells, ledger) == 2
    assert placelink.placed_held(conn, ledger)["written"] \
        == ["ashborn-in-the-peak"]


@pytest.mark.parametrize("kw, words", [
    ({"because": " "}, "--because"),
    ({"source": "manual"}, "no authority"),
    ({"source": "wikidata:Q0"}, "no authority"),
    ({"at": (95.0, 1.0)}, "no point on the earth"),
    ({"lid": 9999}, "no location has the id 9999"),
    ({"lid": 692, "name": "Sherburn"}, "placed already"),
    ({"name": "Ashbourne"}, "nothing filed under location 3800"),
    ({"name": "Ss"}, "no place name"),
])
def test_refused_where_the_evidence_does_not_hold(tmp_path, kw, words):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    with pytest.raises(placelink.NotThisRepair, match=words):
        propose(conn, ledger, **kw)


def test_a_name_another_place_carries_or_shows_is_refused(tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    conn.execute("INSERT INTO location_variants VALUES (7, 3800, 'Sherburn',"
                 " 1, NULL)")
    with pytest.raises(placelink.NotThisRepair, match="location 692"):
        propose(conn, ledger, name="Sherburn")
    conn.execute("UPDATE locations SET display_name='Ashbourn' WHERE id=692")
    with pytest.raises(placelink.NotThisRepair, match="already carries or"
                       " shows 'Ashbourn'"):
        propose(conn, ledger)


def test_the_index_pass_keeps_the_name_the_ledger_wrote(tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    placelink.place_location(conn, propose(conn, ledger), ledger)
    assert placelink.placed_names(conn, ledger) == {"ashborn-in-the-peak"}
    standardize_place_names(conn, quiet=True, placed=ledger)
    assert row3800(conn)[3:5] == ("Ashbourn", "printed-index")
    # every other place is still re-derived
    assert conn.execute("SELECT display_name FROM locations WHERE id=692"
                        ).fetchone()[0] == "Sherburn"
    # and without the ledger the rebuild step shows the reading again, which
    # is the fault the pin is for
    standardize_place_names(conn, quiet=True,
                            placed=str(tmp_path / "none.csv"))
    assert row3800(conn)[3:5] == ("Ashborn-in- The-Peak", None)


def test_a_name_the_corpus_no_longer_holds_is_not_kept(tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    placelink.place_location(conn, propose(conn, ledger), ledger)
    conn.execute("UPDATE locations SET display_name='Ashbourne' WHERE"
                 " id=3800")
    assert placelink.placed_names(conn, ledger) == set()


def test_the_gate_passes_held_warns_on_a_third_value_and_fails_on_an_original(
        tmp_path, monkeypatch):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    monkeypatch.setattr(placelink, "PLACED_LEDGER", ledger)

    def verdict():
        ck = verify.Checks()
        verify.check_every_placed_location_is_still_held(conn, ck)
        (status, _, detail), = ck.results
        return status, detail

    assert verdict()[0] == verify.PASS              # no ledger yet
    placelink.place_location(conn, propose(conn, ledger), ledger)
    status, detail = verdict()
    assert status == verify.PASS and "ashborn-in-the-peak" in detail
    conn.execute("UPDATE locations SET county='Derby' WHERE id=3800")
    assert verdict()[0] == verify.WARN
    conn.execute("UPDATE locations SET county='Derbyshire',"
                 " latitude=NULL WHERE id=3800")
    status, detail = verdict()
    assert status == verify.FAIL and "--place" in detail


def test_the_command_line_writes_only_with_apply_and_only_its_own_ledger(
        tmp_path):
    db = tmp_path / "c.db"
    conn = corpus(db)
    first = digest(conn)
    ledger = tmp_path / "placed.csv"
    base = [str(db), "--place", "3800", "--name", "Ashbourn", "--county",
            "Derbyshire", "--at", f"{AT[0]},{AT[1]}", "--source", SOURCE,
            "--because", BECAUSE, "--ledger", str(ledger)]
    assert placelink.main(base) == 0
    assert digest(conn) == first and not ledger.exists()
    assert placelink.main(base + ["--apply"]) == 0
    assert row3800(conn)[3] == "Ashbourn"
    assert placelink.main(base + ["--apply"]) == 0      # held: nothing
    assert placelink.main([str(db), "--revert-placed", "--ledger",
                           str(ledger)]) == 0
    assert digest(conn) == first


@pytest.mark.parametrize("extra", [
    ["--relink", "Ashbourn"], ["--to", "3800"], ["--revert"],
    ["--write-place", "Ashbourn"], ["--revert-places"],
    ["--reading", "Ashbourn"], ["--only", "close-01985"],
    ["--ledger", " "],
])
def test_a_place_takes_no_other_modes_flags(tmp_path, extra):
    db = tmp_path / "c.db"
    conn = corpus(db)
    first = digest(conn)
    argv = [str(db), "--place", "3800", "--name", "Ashbourn", "--at",
            f"{AT[0]},{AT[1]}", "--source", SOURCE, "--because", BECAUSE,
            "--apply"] + extra
    if "--ledger" not in extra:
        argv += ["--ledger", str(tmp_path / "placed.csv")]
    assert placelink.main(argv) == 2
    assert digest(conn) == first


@pytest.mark.parametrize("argv", [
    ["--name", "Ashbourn"],
    ["--place", "3800", "--name", "Ashbourn", "--source", SOURCE],
    ["--place", "3800", "--at", "53.0167,-1.7167", "--source", SOURCE],
    ["--revert-placed", "--apply"],
    ["--revert-placed", "--place", "3800"],
    ["--revert-placed", "--county", "Derbyshire"],
])
def test_a_place_without_what_it_needs_is_refused(tmp_path, argv):
    db = tmp_path / "c.db"
    conn = corpus(db)
    first = digest(conn)
    assert placelink.main([str(db)] + argv + [
        "--ledger", str(tmp_path / "placed.csv")]) == 2
    assert digest(conn) == first


def test_another_tools_ledger_is_refused_before_anything_is_written(
        tmp_path):
    db = tmp_path / "c.db"
    conn = corpus(db)
    first = digest(conn)
    relinks = tmp_path / "relinks.csv"
    relinks.write_text(
        "table,row_id,slug,column,old,new,why,status,proposed_by,"
        "decided_by,note\nentries,1,close-01476,location_id,,3800,x,acted,"
        "etl.placelink --relink,etl.placelink --relink,\n")
    kept = relinks.read_text()
    assert placelink.main([str(db), "--place", "3800", "--name", "Ashbourn",
                           "--at", f"{AT[0]},{AT[1]}", "--source", SOURCE,
                           "--because", BECAUSE, "--ledger", str(relinks),
                           "--apply"]) == 1
    assert digest(conn) == first and relinks.read_text() == kept


def test_the_name_flag_alone_never_reaches_the_link_pass(tmp_path):
    # Without the guard, `--name X --apply` fell through every mode to the
    # whole link pass, with --apply, as a relink's flags once did (the
    # review of 2026-10-07).
    db = tmp_path / "c.db"
    conn = corpus(db)
    first = digest(conn)
    assert placelink.main([str(db), "--name", "Ashbourn", "--apply"]) == 2
    assert digest(conn) == first


def test_placing_another_location_keeps_this_ones_rows_as_they_are(
        tmp_path):
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    placelink.place_location(conn, propose(conn, ledger), ledger)
    placelink.revert_placed(conn, ledger)
    other = propose(conn, ledger, lid=64, name="Ashby-Davy",
                    county="Lincolnshire", at=(52.9, -0.3),
                    source="wikidata:Q1")
    assert placelink.place_location(conn, other, ledger) == 7
    from etl import refile
    rows = refile.read_day_ledger(ledger)
    mine = [r for r in rows if r["slug"] == "ashborn-in-the-peak"]
    assert len(mine) == 7 and {r["status"] for r in mine} == {"proposed"}
    assert placelink.place_location(conn, propose(conn, ledger), ledger) == 7


def test_a_county_left_out_is_kept_and_an_empty_one_refused(tmp_path):
    # `"county": county or ""` wrote 'Derby' away to NULL (the review of
    # 2026-10-25, on this fixture)
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    conn.execute("UPDATE locations SET county='Derby' WHERE id=3800")
    cells = propose(conn, ledger, county=None)
    assert "county" not in [c["column"] for c in cells]
    placelink.place_location(conn, cells, ledger)
    assert row3800(conn)[5] == "Derby"
    with pytest.raises(placelink.NotThisRepair, match="names no county"):
        propose(conn, str(tmp_path / "other.csv"), county=" ")


def test_a_corpus_with_no_shown_name_column_is_refused_and_not_crashed(
        tmp_path, monkeypatch):
    conn = sqlite3.connect(tmp_path / "bare.db")
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT NOT NULL, county TEXT, latitude REAL,"
        " longitude REAL, geocoding_source TEXT, geocoding_confidence REAL,"
        " entry_count INTEGER DEFAULT 0);"
        "INSERT INTO locations VALUES (3800, 'ashbourn', 'Ashbourn', NULL,"
        " NULL, NULL, 'none', 0.0, 9);")
    with pytest.raises(placelink.NotThisRepair, match="etl.indexnames"):
        propose(conn, str(tmp_path / "placed.csv"))
    # and the gate says so instead of raising, with a ledger in place
    good = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    placelink.place_location(good, propose(good, ledger), ledger)
    monkeypatch.setattr(placelink, "PLACED_LEDGER", ledger)
    ck = verify.Checks()
    verify.check_every_placed_location_is_still_held(conn, ck)
    (status, _, detail), = ck.results
    assert status == verify.FAIL and "etl.indexnames" in detail


def test_a_placed_location_is_folded_into_no_more_than_before(tmp_path):
    # Placed, 3800's name is trusted, and `Ashbourn-in- the-Peak` within two
    # letters of it folded into it on the served corpus (the review of
    # 2026-10-25): held back there only by the left record. Here nothing
    # holds it, so only the placed ledger keeps the fold out.
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "placed.csv")
    none = str(tmp_path / "none.csv")
    as_before = placelink.link_places(conn, None, quiet=True, relinks=none,
                                      places=none, left=none, placed=none)
    placelink.place_location(conn, propose(conn, ledger), ledger)
    assert placelink.placed_place_keys(conn, ledger) \
        == {"ashborn-in- the-peak"}
    unpinned = placelink.link_places(conn, None, quiet=True, relinks=none,
                                     places=none, left=none, placed=none)
    # the fault: fold rules into it that were not there before
    assert unpinned["folded"] > as_before["folded"]
    placed = placelink.link_places(conn, None, quiet=True, relinks=none,
                                   places=none, left=none, placed=ledger)
    assert placed == as_before
