"""Straight-line closeness, and the one thing it must never be called.

These tests exist mainly to hold a line: the pass computes crow-flying
distance, says so in every name it uses, and refuses to dress it up as travel
time. The water flag is the only refinement free offline data supports, and
its limits are pinned here too.
"""
import sqlite3
import unittest

from etl.geofill import (LandMask, ensure_neighbours, km_between, neighbours,
                         write_neighbours)

GEO = "web/static/geo/historic_counties.geojson"

# Real coordinates, so a change in the polygons shows up as a test failure
# rather than as a quietly wrong "near" on a place page.
BRISTOL = (51.4545, -2.5879)
CARDIFF = (51.4816, -3.1791)
BOSTON = (52.9740, -0.0224)
LYNN = (52.7517, 0.4020)
LONDON = (51.5074, -0.1276)
WESTMINSTER = (51.4995, -0.1248)
YORK = (53.9600, -1.0873)
BEVERLEY = (53.8425, -0.4269)


class TestDistance(unittest.TestCase):
    def test_known_distances(self):
        self.assertAlmostEqual(km_between(*LONDON, *WESTMINSTER), 0.9, delta=0.3)
        self.assertAlmostEqual(km_between(*YORK, *BEVERLEY), 45.2, delta=1.0)

    def test_distance_is_symmetric(self):
        self.assertAlmostEqual(km_between(*BRISTOL, *CARDIFF),
                               km_between(*CARDIFF, *BRISTOL), places=6)


class TestNeighbours(unittest.TestCase):
    places = [("york", "York", *YORK), ("beverley", "Beverley", *BEVERLEY),
              ("london", "London", *LONDON),
              ("westminster", "Westminster", *WESTMINSTER)]

    def test_only_places_within_the_radius_are_neighbours(self):
        got = neighbours(self.places, max_km=10)
        pairs = {(r["place"], r["other"]) for r in got}
        self.assertIn(("london", "westminster"), pairs)
        self.assertNotIn(("york", "beverley"), pairs)   # 45 km apart

    def test_a_place_is_never_its_own_neighbour(self):
        self.assertFalse([r for r in neighbours(self.places)
                          if r["place"] == r["other"]])

    def test_ungeocoded_places_are_left_out_not_guessed(self):
        got = neighbours(self.places + [("nowhere", "Nowhere", None, None)])
        self.assertFalse([r for r in got
                          if "nowhere" in (r["place"], r["other"])])

    def test_the_nearest_come_first_and_the_limit_is_honoured(self):
        # a radius wider than one degree of latitude must still reach: the
        # banding derives its span from max_km, it does not assume 40 km
        got = [r for r in neighbours(self.places, max_km=400, limit=2)
               if r["place"] == "london"]
        self.assertEqual([r["other"] for r in got], ["westminster", "beverley"])
        self.assertLess(got[0]["km"], got[1]["km"])

    def test_no_water_column_without_a_mask(self):
        self.assertEqual({r["water"] for r in neighbours(self.places)}, {""})


class TestLandMask(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        if not os.path.exists(GEO):
            raise unittest.SkipTest("historic county polygons not present")
        cls.mask = LandMask(GEO)

    def test_the_estuaries_are_caught(self):
        self.assertTrue(self.mask.crosses_water(*BRISTOL, *CARDIFF))   # Severn
        self.assertTrue(self.mask.crosses_water(*BOSTON, *LYNN))       # the Wash

    def test_dry_land_is_dry(self):
        self.assertFalse(self.mask.crosses_water(*LONDON, *WESTMINSTER))
        self.assertFalse(self.mask.crosses_water(*YORK, *BEVERLEY))

    def test_a_boundary_seam_is_not_a_sea(self):
        # Berwick-upon-Tweed to Tweedmouth is 0.8 km over a bridge; the
        # simplified polygons leave a hairline gap along the Tweed, and only
        # the consecutive-run rule keeps that from reading as a crossing.
        berwick, tweedmouth = (55.7708, -2.0050), (55.7645, -2.0033)
        self.assertNotEqual(self.mask.crosses_water(*berwick, *tweedmouth), True)

    def test_outside_the_coverage_the_answer_is_unknown_not_no(self):
        calais = (50.9513, 1.8587)
        self.assertIsNone(self.mask.crosses_water(*LONDON, *calais))


class TestMaterialisation(unittest.TestCase):
    def test_the_table_is_additive_and_rebuildable(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY,"
                     " slug TEXT, canonical_name TEXT, latitude REAL,"
                     " longitude REAL, geocoding_source TEXT)")
        conn.executemany("INSERT INTO locations VALUES (?,?,?,?,?,?)", [
            (1, "london", "London", LONDON[0], LONDON[1], "manual"),
            (2, "westminster", "Westminster", WESTMINSTER[0], WESTMINSTER[1],
             "manual"),
            (3, "york", "York", YORK[0], YORK[1], "manual"),
            (4, "bad", "Bad", 0.0, 0.0, "os_gazetteer_disputed"),
        ])
        ensure_neighbours(conn)
        write_neighbours(conn, quiet=True)
        got = conn.execute("SELECT location_id, other_id, straight_line_km"
                           " FROM place_neighbours").fetchall()
        self.assertEqual({(a, b) for a, b, _ in got}, {(1, 2), (2, 1)})
        # a rerun replaces rather than duplicates
        write_neighbours(conn, quiet=True)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM place_neighbours"
                                      ).fetchone()[0], 2)

    def test_the_column_says_straight_line(self):
        conn = sqlite3.connect(":memory:")
        ensure_neighbours(conn)
        cols = {r[1] for r in conn.execute(
            "PRAGMA table_info(place_neighbours)")}
        self.assertIn("straight_line_km", cols)
        self.assertNotIn("travel_time", cols)
        self.assertNotIn("hours", cols)
        self.assertNotIn("days", cols)


if __name__ == "__main__":
    unittest.main()
