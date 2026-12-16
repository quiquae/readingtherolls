"""One place read with a space, a quote or a stop is still one place.

The owner, 10 December 2026, on /place/west-minster: "still having west
minster vs westminster' vs westminster'. as different places???". Westminster
stood on nine pages; eight held 404 of its entries. The coordinate finder
never saw them: most were never geocoded, and West Minster was geocoded to a
real village in Kent, 61 km away.

Guarded here: every reading of Westminster folds into it, and no fold gives a
reading a place no person or editor gave its head, takes a place off the map,
or joins two places of one name (the code review of #477 found all three).
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import verify
from etl.placeaudit import county_key
from etl.placefold import fold_verdicts, ledger_rows, write_marks

WESTMINSTER = (51.50098, -0.126143)
SHEPPEY = (51.43, 0.752)


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT NOT NULL, county TEXT, county_source TEXT,"
        " latitude REAL, longitude REAL, geocoding_source TEXT,"
        " entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY, headword TEXT,"
        " entry_type TEXT, county TEXT, see TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INTEGER,"
        " entry_date TEXT);")
    N = None
    places = [
        (1, "westminster", "Westminster", "Middlesex", "printed-index",
         *WESTMINSTER, "manual", 1000),
        (2, "westminister", "Westminister", "Greater London", N,
         *WESTMINSTER, "os_gazetteer", 82),
        (3, "w-estminster", "W Estminster", N, N, N, N, N, 244),
        (4, "west-minster", "West Minster", "Kent", N, *SHEPPEY,
         "os_gazetteer", 10),
        (5, "westminster-3747", "Westminster.’", N, N, N, N, N, 9),
        (6, "sutton", "Sutton", "Surrey", N, 51.36, -0.19, "os_gazetteer", 400),
        (7, "sutton-7", "Sutton'", N, N, N, N, N, 33),
        (8, "windsor", "Windsor", "Berkshire", N, 51.48, -0.61, "manual", 500),
        (9, "w-indsor", "W Indsor", N, N, N, N, N, 17),
        # a garbled county against the editors' own
        (10, "neweastle-a", "Neweastle- Upon-Tyne", "North", N, N, N, N, 23),
        (11, "neweastle-b", "Neweastle-upon- Tyne", "Northumberland",
         "printed-index", N, N, N, 12),
        # two rows spelt alike, and a third spelling busier than both
        (12, "newport", "Newport", "Monmouthshire", N, 51.58, -3.0, "manual", 300),
        (13, "newport-13", "Newport", "Kent", N, 51.36, 0.9, "manual", 200),
        (14, "newport-14", "Newport'", "Hampshire", N, N, N, N, 500),
        # Lenn heads the coordinate rule's fold of Lenne
        (15, "lenn", "Lenn", N, N, 52.75, 0.40, "manual", 5),
        (16, "lenne", "Lenne", N, N, 52.75, 0.40, "manual", 3),
        (17, "lenn-17", "Lenn'", "Norfolk", N, N, N, N, 17),
        # a gazetteer's match the editors never confirm (Bazas is in Gascony)
        (18, "bazas", "Bazas", "Somerset", N, 51.1, -2.9, "os_gazetteer", 40),
        (19, "bazas-19", "Bazas.}", N, N, N, N, N, 15),
        # a placed spelling and a busier head with no point
        (20, "kings-clipstone", "King's Clipstone", N, N, 53.176, -1.108,
         "os_gazetteer", 3),
        (21, "kings-clipstone-21", "King’s Clipstone", "Nottinghamshire",
         "printed-index", N, N, N, 33),
        # a head with a point and no county, a name set in four counties
        (22, "stanford", "Stanford", N, N, 51.103, 1.040, "wikidata:Q3132713", 60),
        (23, "stanford-23", "Stanford'", N, N, N, N, N, 10),
        # two placements the editors both give, apart
        (24, "newark", "Newark", "Nottinghamshire", "printed-index", N, N, N, 90),
        (25, "new-ark", "New Ark", "Surrey", "printed-index", N, N, N, 6),
    ]
    c.executemany("INSERT INTO locations VALUES (?,?,?,?,?,?,?,?,?)", places)
    heads = ([("Westminster", "London")] * 12
             + [("Sutton", "Bedford")] * 13 + [("Sutton", "Shrop")] * 4
             + [("Windsor", "Berkshire")] * 22 + [("Windsor", "Dorset")] * 2
             + [("Windsor", "Wirksworth")]
             + [("Lenn", "Norfolk")] * 4
             + [("Stanford", "Bedford")] * 3 + [("Stanford", "Berks")] * 3
             + [("Stanford", "Essex")] * 3 + [("Stanford", "Norfolk")] * 3
             + [("Stanford", "Kent")])
    c.executemany("INSERT INTO printed_index (headword, entry_type, county)"
                  " VALUES (?,'place',?)", heads)
    # Two of West Minster's days are days Westminster issued on too.
    days = [(1, "1255-05-01"), (1, "1255-05-02"), (1, "1255-05-03"),
            (4, "1255-05-02"), (4, "1255-05-03")]
    c.executemany("INSERT INTO entries (location_id, entry_date) VALUES (?,?)",
                  days)
    c.commit()
    return c


def folded(conn, **kw):
    folds, _ = fold_verdicts(conn, **kw)
    return {f["variant_slug"]: f["head_slug"] for f in folds}


def refused(conn):
    _, out = fold_verdicts(conn)
    return {r["variant_slug"]: r for r in out}


def test_every_reading_of_westminster_folds_into_it(conn):
    f = folded(conn)
    for slug in ("westminister", "w-estminster", "west-minster",
                 "westminster-3747"):
        assert f[slug] == "westminster", slug


def test_a_county_a_gazetteer_gave_the_misreading_is_no_witness(conn):
    """The editors set Westminster in London twelve times and never in Kent."""
    folds, _ = fold_verdicts(conn)
    west = next(x for x in folds if x["variant_slug"] == "west-minster")
    assert west["rule"] == "letters"
    assert (west["days"], west["same_days"]) == (2, 2)


def test_the_editors_london_is_middlesex_not_londonderry():
    assert county_key("London") == county_key("Middlesex") == "london"
    assert county_key("Londonderry") == "londonderry"


def test_a_bare_spelling_of_a_name_set_in_two_counties_is_not_folded(conn):
    r = refused(conn)["sutton-7"]
    assert "2 counties" in r["why"] and "bedford" in r["why"]


def test_it_is_refused_whatever_the_head_carries(conn):
    """Stanford's head has a point and no county; Stanford' would have been
    placed in Kent, where the editors set it once among four other shires."""
    assert "4 counties" in refused(conn)["stanford-23"]["why"]


def test_the_indexs_own_noise_does_not_make_a_name_ambiguous(conn):
    """22 Berkshires, 2 Dorsets, 1 Wirksworth: one county set as a place."""
    assert folded(conn)["w-indsor"] == "windsor"


def test_a_bare_reading_takes_no_place_a_gazetteer_alone_gave(conn):
    assert "gazetteer's match" in refused(conn)["bazas-19"]["why"]


def test_no_fold_takes_a_place_off_the_map(conn):
    r = refused(conn)["kings-clipstone"]
    assert "off the map" in r["why"]
    for f in fold_verdicts(conn)[0]:
        v = conn.execute("SELECT latitude FROM locations WHERE id = ?",
                         (f["variant_id"],)).fetchone()[0]
        h = conn.execute("SELECT latitude FROM locations WHERE id = ?",
                         (f["head_id"],)).fetchone()[0]
        assert v is None or h is not None, f["variant_slug"]


def test_the_editors_county_outranks_a_garbled_one(conn):
    assert folded(conn)["neweastle-a"] == "neweastle-b"


def test_two_placements_the_editors_both_give_are_two_places(conn):
    assert "the editors place this spelling" in refused(conn)["new-ark"]["why"]


def test_two_rows_spelt_alike_block_their_whole_name(conn):
    r = refused(conn)
    for slug in ("newport", "newport-13", "newport-14"):
        if slug in r:
            assert "two places of one name" in r[slug]["why"], slug
    assert not {"newport", "newport-13", "newport-14"} & set(folded(conn))


def test_a_head_of_the_coordinate_rule_stays_a_head(conn):
    folds, _ = fold_verdicts(conn)
    f = {x["variant_slug"]: x["head_slug"] for x in folds}
    assert f["lenne"] == "lenn" and f["lenn-17"] == "lenn"
    heads = {x["head_id"] for x in folds}
    assert not heads & {x["variant_id"] for x in folds}, "a fold points at a fold"


def test_a_curators_veto_refuses_a_letters_fold(conn):
    assert "w-estminster" in folded(conn)
    assert "w-estminster" not in folded(
        conn, vetoed={("w-estminster", "westminster")})


def test_the_ledger_says_which_finder_folded_and_why_the_rest_were_not(conn):
    folds, out = fold_verdicts(conn)
    rows = {r["variant_slug"]: r for r in ledger_rows(folds, out)}
    assert rows["w-estminster"]["coordinate"] == ""
    assert "spaces and punctuation" in rows["w-estminster"]["note"]
    assert rows["westminister"]["coordinate"] == "51.50098,-0.126143"
    assert "counties" in rows["sutton-7"]["note"]


def gate(conn):
    ck = verify.Checks()
    verify.check_a_folded_place_still_points_at_a_place(conn, ck)
    (status, name, detail), = [r for r in ck.results
                               if r[1] == "folded places point at a place"]
    return status, detail


def test_the_gate_passes_a_fold_by_one_name_with_no_coordinate(conn):
    folds, _ = fold_verdicts(conn)
    write_marks(conn, folds)
    assert conn.execute("SELECT folded_into FROM location_identity"
                        " WHERE location_id = 3").fetchone()[0] == 1
    status, detail = gate(conn)
    assert status == verify.PASS, detail


def test_the_gate_fails_a_fold_whose_names_have_parted(conn):
    folds, _ = fold_verdicts(conn)
    write_marks(conn, folds)
    conn.execute("UPDATE locations SET canonical_name = 'Eastminster'"
                 " WHERE slug = 'w-estminster'")
    status, detail = gate(conn)
    assert status == verify.FAIL and "1 neither on one coordinate nor one name" in detail
