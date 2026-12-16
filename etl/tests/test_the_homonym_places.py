"""scripts/homonym_places.py: the place the editors' index gives a location
drawn at a homonym, a point read from an authority, and the king's itinerary
as a witness the proposal never reads.

Built on 2026-11-10 for the 18 locations `scripts/weird_entries.py --section
itinerary` found (1,286 canonical acts, Kempton drawn in Shropshire). Each
guard here was run red against a mutation of the rule it pins."""
import csv
import pathlib
import sqlite3

import pytest

from etl.placelink import AUTHORITY
from scripts import homonym_places as hp

ROOT = pathlib.Path(__file__).resolve().parents[2]

SCHEMA = """
CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT, canonical_name TEXT,
  county TEXT, latitude REAL, longitude REAL, geocoding_source TEXT);
CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT, name TEXT);
CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT, volume_id INTEGER,
  location_id INTEGER, roll_type_id INTEGER, entry_date TEXT,
  date_confidence TEXT, is_canonical INTEGER);
CREATE TABLE printed_index (id INTEGER PRIMARY KEY, volume_ia_id TEXT,
  headword TEXT, forename TEXT, entry_type TEXT, county TEXT,
  description TEXT, page_refs TEXT, see TEXT, see_also TEXT, name_fold TEXT,
  confidence TEXT, leaf INTEGER, column INTEGER, raw TEXT);
"""
CANON = "e.is_canonical = 1"
HOME = (51.418, -0.405)          # the king's acts sit here
FAR = (52.4415, -2.942)          # the homonym the geocoder took


def _corpus():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO roll_types VALUES (?,?,?)",
                     [(1, "patent", "Patent Rolls"),
                      (2, "papal", "Papal Registers")])
    conn.executemany("INSERT INTO volumes VALUES (?,?)",
                     [(1, "patent/ia_bigvol"), (2, "patent/ia_smallvol")])
    conn.executemany(
        "INSERT INTO locations VALUES (?,?,?,?,?,?,?)",
        [(10, "kempton", "Kempton", "Shropshire", *FAR, "os_gazetteer"),
         (20, "windsor", "Windsor", "Berkshire", *HOME, "os_gazetteer")])
    return conn


def _act(conn, eid, lid, day, roll=1, vol=1, canonical=1):
    conn.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?)",
                 (eid, f"e-{eid}", vol, lid, roll, day, "exact", canonical))


def _index(conn, vol, headword, entry_type="place", county=None,
           description=None, see=None, leaf=1):
    conn.execute(
        "INSERT INTO printed_index (volume_ia_id, headword, entry_type,"
        " county, description, see, name_fold, leaf) VALUES (?,?,?,?,?,?,?,?)",
        (vol, headword, entry_type, county, description, see,
         hp.fold(headword), leaf))


@pytest.fixture
def only_kempton(monkeypatch):
    monkeypatch.setattr(hp, "PROPOSED", {10: hp.Point(
        "Middlesex", *HOME, "wikidata:Q6387153", "Kempton Park, manor")})
    monkeypatch.setattr(hp, "OPEN", {})
    monkeypatch.setattr(hp, "LOCATIONS", (10,))


def test_a_headword_gives_the_name_it_begins_with():
    assert hp.head_name("Buckden. oo. Huntingdon") == "Buckden"
    assert hp.head_name("Beaumont sur Oise [Oise]") == "Beaumont sur Oise"
    assert hp.head_name("Castle Rising [") == "Castle Rising"
    assert hp.head_name("‘Kempton") == "Kempton"


def test_a_county_is_read_from_the_column_a_co_or_a_bracket():
    assert hp.county_printed({"county": "Middlesex"}) == "Middlesex"
    assert hp.county_printed({"headword": "Buckden. oo. Huntingdon"}) \
        == "Huntingdon"
    assert hp.county_printed({"headword": "Cognac",
                              "description": "Connak [Charente]"}) \
        == "Charente"
    assert hp.as_label(hp.county_printed(
        {"headword": "Meilhan", "description": "Mylan [Lot et Garonne"})) \
        == "Gascony"
    assert hp.as_label("Hunting") == "Huntingdonshire"
    assert hp.as_label("Somerset") == "Somerset"   # unknown: as printed


def test_a_volume_s_index_speaks_for_the_acts_filed_in_it():
    # The volume holding 3 acts says Middlesex; the one holding 1 says Kent.
    # By rows they tie, and a tie read in insertion order chose Kent.
    conn = _corpus()
    _index(conn, "smallvol", "Kempton", county="Kent")
    _index(conn, "bigvol", "Kempton", county="Middlesex")
    said = hp.index_says(conn, "Kempton", {"bigvol": 3, "smallvol": 1})
    assert said["own"] == {"Middlesex": 3, "Kent": 1}
    assert hp.index_county(said) == ("Middlesex",
                                      "index: the acts' own volumes")


def test_a_cross_reference_is_followed_only_to_a_fuller_name():
    conn = _corpus()
    _index(conn, "bigvol", "Rising", entry_type="cross_reference",
           see="Castle Rising")
    _index(conn, "bigvol", "Castle Rising", county="Norfolk")
    _index(conn, "bigvol", "Kingscliffe", entry_type="cross_reference",
           see="Cliffe")
    _index(conn, "bigvol", "Cliffe", county="Kent")
    assert hp.index_says(conn, "Rising", {"bigvol": 2})["own"] \
        == {"Norfolk": 2}
    # every Cliffe is not King's Cliffe
    assert not hp.index_says(conn, "Kingscliffe", {"bigvol": 2})["own"]


def test_an_index_that_prints_another_county_refuses_the_point(
        only_kempton):
    conn = _corpus()
    _index(conn, "bigvol", "Kempton", county="Bedford")
    _act(conn, 1, 10, "1300-01-01")
    (row,), missing = hp.proposals(conn, CANON)
    assert not missing
    assert row["verdict"] == hp.REFUSED
    assert row["latitude"] == row["county"] == ""


def test_the_itinerary_measures_the_stored_and_the_proposed_point(
        only_kempton):
    conn = _corpus()
    _index(conn, "bigvol", "Kempton", county="Middlesex")
    for i, day in enumerate(("1300-01-01", "1300-01-02"), 1):
        _act(conn, i, 10, day)
    _act(conn, 3, 20, "1300-01-03")              # the king, two days on
    _act(conn, 4, 20, "1300-03-01")              # too far in time
    (row,), _ = hp.proposals(conn, CANON)
    assert row["verdict"] == hp.PROPOSED_VERDICT
    assert row["county"] == "Middlesex" and row["source"] == \
        "wikidata:Q6387153"
    assert (row["acts_judged"], row["acts_nearer"], row["acts_farther"]) \
        == ("2", "2", "0")
    assert row["nearest_km_proposed"] == "0"
    assert row["nearest_km_stored"] == f"{hp.km(*FAR, *HOME):.0f}"
    assert row["status"] == "proposed" and row["decided_by"] == ""


def test_a_papal_letter_is_no_act_of_the_king_s_itinerary(only_kempton):
    conn = _corpus()
    _act(conn, 1, 10, "1300-01-01")
    _act(conn, 2, 20, "1300-01-02", roll=2)      # a papal letter at "Windsor"
    (row,), _ = hp.proposals(conn, CANON)
    assert row["acts_judged"] == "0"


def test_a_non_canonical_reading_is_neither_judged_nor_a_neighbour(
        only_kempton):
    conn = _corpus()
    _act(conn, 1, 10, "1300-01-01")
    _act(conn, 2, 20, "1300-01-02", canonical=0)
    (row,), _ = hp.proposals(conn, CANON)
    assert row["acts_judged"] == "0"
    assert row["canonical_acts"] == "1"


def test_the_witness_says_when_it_cannot_judge():
    abroad = {"judged": 9, "stored_km": 714.0, "proposed_km": 775.0,
              "nearer": 1, "farther": 8, "beyond": 8}
    assert hp.itinerary_says(abroad, True).startswith("cannot judge")
    # nearer the stored point but within a household's ride of the proposed
    # one: the king travelling (Kempton, 6 April 1237, Feckenham 143 km)
    riding = {"judged": 10, "stored_km": 200.0, "proposed_km": 10.0,
              "nearer": 9, "farther": 1, "beyond": 0}
    said = hp.itinerary_says(riding, True)
    assert "a day or three's ride" in said and "shares the row" not in said
    # beyond reach of the proposed point: another place (Rome's "From")
    shared = {"judged": 3, "stored_km": 149.0, "proposed_km": 1344.0,
              "nearer": 0, "farther": 3, "beyond": 3}
    assert "another place shares the row" in hp.itinerary_says(shared, True)


def test_an_act_beyond_reach_of_the_proposed_point_is_counted(only_kempton):
    conn = _corpus()
    _index(conn, "bigvol", "Kempton", county="Middlesex")
    conn.execute("INSERT INTO locations VALUES (40, 'shrewsbury',"
                 " 'Shrewsbury', 'Shropshire', 52.707, -2.754, 'os')")
    _act(conn, 1, 10, "1300-01-01")
    _act(conn, 2, 40, "1300-01-02")    # the king in Shropshire that week
    (row,), _ = hp.proposals(conn, CANON)
    assert (row["acts_farther"], row["acts_beyond_reach"]) == ("1", "0")
    _act(conn, 3, 10, "1300-06-01")
    conn.execute("INSERT INTO locations VALUES (50, 'perth', 'Perth',"
                 " 'Perthshire', 56.396, -3.437, 'os')")
    _act(conn, 4, 50, "1300-06-02")    # Perth is over 400 km from Kempton
    (row,), _ = hp.proposals(conn, CANON)
    assert (row["acts_farther"], row["acts_beyond_reach"]) == ("2", "1")


def test_every_proposed_point_names_its_authority_and_no_location_twice():
    assert not set(hp.PROPOSED) & set(hp.OPEN)
    for lid, p in hp.PROPOSED.items():
        assert AUTHORITY.match(p.source), lid
        assert -90 <= p.lat <= 90 and -180 <= p.lon <= 180, lid
        assert p.county.strip(), lid


def test_the_ledger_holds_one_proposed_row_per_location_and_no_decision():
    path = ROOT / "data" / "aalt" / "homonym_places.csv"
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == hp.FIELDS
    assert sorted(int(r["location_id"]) for r in rows) == list(hp.LOCATIONS)
    assert {r["status"] for r in rows} == {"proposed"}
    assert {r["decided_by"] for r in rows} == {""}
    # a refused or unsettled row carries no point a write could take
    for r in rows:
        if r["verdict"] != hp.PROPOSED_VERDICT:
            assert r["latitude"] == r["longitude"] == r["source"] == ""


def test_the_curation_page_can_dispose_of_the_ledger():
    from web import curate
    spec = {s.filename: s for s in curate.SPECS}["homonym_places.csv"]
    assert spec.key == ("slug",) and spec.inert


def test_the_corpus_is_opened_read_only(tmp_path):
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
    before = db.stat().st_mtime_ns
    hp.main([str(db), "--ledger", str(tmp_path / "l.csv")])
    assert db.stat().st_mtime_ns == before
    assert not (tmp_path / "l.csv").exists()   # no --write-ledger, no file


def test_one_homonym_is_never_another_s_neighbour():
    # Every one of the 18 is drawn at a point in question, so none of them
    # may vouch for another, also when one place is measured alone (as the
    # three communes named Meilhan were): Bazas, drawn in Somerset, would
    # put Henry III's Gascon acts of 1254 in England.
    conn = _corpus()
    conn.execute("INSERT INTO locations VALUES (30, 'bazas', 'Bazas',"
                 " 'Somerset', 51.003, -2.418, 'os_gazetteer')")
    _act(conn, 1, 10, "1300-01-01")
    _act(conn, 2, 30, "1300-01-02")
    seen = hp.witness(conn, CANON, {10: HOME}, exclude={10, 30})
    assert seen[10]["judged"] == 0
    seen = hp.witness(conn, CANON, {10: HOME}, exclude={10})
    assert seen[10]["judged"] == 1


def test_a_name_that_sends_to_itself_is_counted_once():
    conn = _corpus()
    _index(conn, "bigvol", "Kempton", entry_type="cross_reference",
           see="Kempton")
    _index(conn, "bigvol", "Kempton", county="Middlesex")
    assert hp.index_says(conn, "Kempton", {"bigvol": 3})["own"] \
        == {"Middlesex": 3}


# 2026-11-11: the places the itinerary cannot see, a place abroad drawn in
# England while the king was abroad and the regent sealed at home.
GASCONY = (44.431, -0.212)       # Bazas, where the king's acts were sealed
SOMERSET = (51.003, -2.418)      # where the geocoder drew it
BORDEAUX = (44.838, -0.579)


def _gascon_corpus():
    conn = _corpus()
    conn.executemany(
        "INSERT INTO locations VALUES (?,?,?,?,?,?,?)",
        [(30, "bazas", "Bazas", "Somerset", *SOMERSET, "os_gazetteer"),
         (40, "bordeaux", "Bordeaux", "Gascony", *BORDEAUX, "manual")])
    return conn


@pytest.fixture
def only_bazas(monkeypatch):
    monkeypatch.setattr(hp, "PROPOSED", {30: hp.Point(
        "Gascony", *GASCONY, "wikidata:Q208427", "Bazas, commune")})
    monkeypatch.setattr(hp, "OPEN", {})
    monkeypatch.setattr(hp, "LOCATIONS", (30,))


def test_britain_leaves_out_ireland_and_the_french_coast():
    assert hp.in_britain(51.13, 1.31)            # Dover
    assert hp.in_britain(52.48, 1.75)            # Lowestoft
    assert hp.in_britain(57.14, -5.80)           # Skye
    assert not hp.in_britain(50.885, 1.663)      # Wissant
    assert not hp.in_britain(50.726, 1.614)      # Boulogne
    assert not hp.in_britain(49.92, 1.08)        # Dieppe
    assert not hp.in_britain(53.35, -6.26)       # Dublin
    assert not hp.in_britain(*GASCONY)


def test_a_king_s_absence_lists_a_place_drawn_at_home():
    conn = _gascon_corpus()
    # Henry III in Gascony from 6 August 1253 to 27 December 1254
    for i, day in enumerate(("1253-09-01", "1253-10-01"), 1):
        _act(conn, i, 30, day)                    # Bazas, drawn in Somerset
    _act(conn, 3, 20, "1253-09-02")               # the regent at Windsor
    for i, day in enumerate(("1255-01-10", "1255-03-01", "1256-01-01"), 4):
        _act(conn, i, 20, day)                    # Windsor, the king home
    _act(conn, 7, 40, "1253-09-03")               # Bordeaux, abroad
    read, rows = hp.absent_abroad(conn, CANON)
    assert read == 7
    assert [(r["location_id"], r["inside"], r["dated"]) for r in rows] \
        == [(30, 2, 2)]
    assert rows[0]["absences"] == "Henry III 1253 (2)"


def test_inside_an_absence_the_witness_confirms_abroad_and_cannot_refute(
        only_bazas):
    conn = _gascon_corpus()
    _index(conn, "bigvol", "Bazas", description="Vasatum [Gironde]")
    _act(conn, 1, 30, "1253-09-01")
    _act(conn, 2, 20, "1253-09-02")    # only the regent beside it: not judged
    _act(conn, 3, 30, "1253-11-01")
    _act(conn, 4, 40, "1253-11-02")    # the king at Bordeaux: judged, nearer
    _act(conn, 5, 30, "1300-01-01")
    _act(conn, 6, 20, "1300-01-02")    # the king at home: judged, farther
    (row,), _ = hp.proposals(conn, CANON)
    assert row["verdict"] == hp.PROPOSED_VERDICT and row["county"] == \
        "Gascony"
    assert (row["acts_judged"], row["acts_nearer"], row["acts_farther"],
            row["acts_beyond_reach"]) == ("2", "1", "1", "1")
    assert row["itinerary_says"].endswith(
        "; 1 more falls inside a king's absence abroad nearer the stored"
        " point, where the acts beside them may be the regent's at home, and"
        " are not judged")


def test_a_place_proposed_at_home_is_judged_by_every_act_beside_it(
        only_kempton):
    # The regent's own seats are at home: an absence hides nothing there.
    conn = _corpus()
    _index(conn, "bigvol", "Kempton", county="Middlesex")
    conn.execute("INSERT INTO locations VALUES (40, 'shrewsbury',"
                 " 'Shrewsbury', 'Shropshire', 52.707, -2.754, 'os')")
    _act(conn, 1, 10, "1253-09-01")
    _act(conn, 2, 20, "1253-09-02")    # beside the proposed point
    _act(conn, 3, 10, "1253-10-01")
    _act(conn, 4, 40, "1253-10-02")    # beside the stored point: judged too
    (row,), _ = hp.proposals(conn, CANON)
    assert (row["acts_judged"], row["acts_nearer"], row["acts_farther"]) \
        == ("2", "1", "1")
    assert "absence" not in row["itinerary_says"]


def test_a_row_the_absence_hides_is_no_check_that_read_nothing(
        tmp_path, only_bazas):
    def on_disk(conn, name):
        # commit first: with the inserts uncommitted the backup never
        # returned (killed after 25 s); committed, it takes no time
        conn.commit()
        disk = sqlite3.connect(tmp_path / name)
        conn.backup(disk)
        disk.close()
        return str(tmp_path / name)

    conn = _gascon_corpus()
    _act(conn, 1, 30, "1253-09-01")
    _act(conn, 2, 20, "1253-09-02")
    assert hp.main([on_disk(conn, "inside.db")]) == 0
    (row,), _ = hp.proposals(conn, CANON)
    assert row["itinerary_says"].startswith("cannot judge: its one act")
    conn.execute("UPDATE entries SET entry_date = '1300-01-01' WHERE id = 1")
    conn.commit()
    # outside any absence, with nothing beside it: a check that read nothing
    assert hp.main([on_disk(conn, "outside.db")]) == 2


def test_the_index_s_french_departments_and_hampshire_take_the_corpus_labels():
    assert hp.as_label("Pas de Calais") == "France"
    assert hp.as_label("Charente Inférieure") == "France"
    assert hp.as_label("Charente Inf.") == "France"
    assert hp.as_label("Southampton") == "Hampshire"
    assert hp.as_label("Hants") == "Hampshire"
    assert hp.as_label(hp.county_printed(
        {"description": "Seyntes [Charente Inférieure]"})) == "France"
