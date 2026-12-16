import sqlite3
import unittest

from etl.geofill import (fill_from_supplement, fill_from_xrefs,
                         harvest_counties)


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " county TEXT, latitude REAL, longitude REAL, geocoding_source TEXT,"
        " geocoding_confidence REAL, entry_count INT DEFAULT 0)")
    return conn


class TestSupplement(unittest.TestCase):
    def test_fills_empty_and_forces_corrections(self):
        import csv, tempfile, os
        conn = _db()
        conn.executemany(
            "INSERT INTO locations (canonical_name, latitude, longitude,"
            " geocoding_source, geocoding_confidence) VALUES (?,?,?,?,?)",
            [("Tower of London", None, None, "none", 0.0),
             ("Ensham", 54.95, -1.62, "os_gazetteer", 0.9),   # known-bad
             ("Westminster", 51.5, -0.13, "os_gazetteer", 0.9)])
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                         newline="") as f:
            w = csv.writer(f)
            w.writerow(["name", "county", "latitude", "longitude", "note",
                        "force"])
            w.writerow(["Tower of London", "Greater London", "51.5081",
                        "-0.0759", "", ""])
            w.writerow(["Ensham", "Oxfordshire", "51.7796", "-1.3742",
                        "correction", "1"])
            w.writerow(["Westminster", "x", "0", "0", "must not apply", ""])
            path = f.name
        try:
            n = fill_from_supplement(conn, path, quiet=True)
        finally:
            os.unlink(path)
        self.assertEqual(n, 2)
        rows = {r[0]: r for r in conn.execute(
            "SELECT canonical_name, latitude, geocoding_source FROM locations")}
        self.assertAlmostEqual(rows["Tower of London"][1], 51.5081)
        self.assertAlmostEqual(rows["Ensham"][1], 51.7796)   # forced
        self.assertAlmostEqual(rows["Westminster"][1], 51.5)  # untouched


class TestXrefInherit(unittest.TestCase):
    def _with_xrefs(self, pairs):
        conn = _db()
        conn.execute("CREATE TABLE name_xrefs (source_name TEXT,"
                     " target_name TEXT, source_key TEXT, target_key TEXT,"
                     " n_seen INT)")
        conn.executemany("INSERT INTO name_xrefs VALUES (?,?,'','',1)", pairs)
        return conn

    def test_single_target_same_letter_inherits(self):
        conn = self._with_xrefs([("Wolvesey", "Winchester")])
        conn.executemany(
            "INSERT INTO locations (canonical_name, latitude, longitude,"
            " county, geocoding_source, geocoding_confidence)"
            " VALUES (?,?,?,?,?,?)",
            [("Winchester", 51.06, -1.31, "Hampshire", "os_gazetteer", 0.9),
             ("Wolvesey", None, None, None, "none", 0.0)])
        self.assertEqual(fill_from_xrefs(conn, quiet=True), 1)
        lat, src = conn.execute(
            "SELECT latitude, geocoding_source FROM locations"
            " WHERE canonical_name='Wolvesey'").fetchone()
        self.assertAlmostEqual(lat, 51.06)
        self.assertEqual(src, "index_xref")

    def test_multi_target_county_subentry_skipped(self):
        conn = self._with_xrefs([("Bedford", "Eaton Bray"),
                                 ("Bedford", "Harold")])
        conn.executemany(
            "INSERT INTO locations (canonical_name, latitude, longitude,"
            " county, geocoding_source, geocoding_confidence)"
            " VALUES (?,?,?,?,?,?)",
            [("Eaton Bray", 51.87, -0.59, "Beds", "os_gazetteer", 0.9),
             ("Bedford", None, None, None, "none", 0.0)])
        self.assertEqual(fill_from_xrefs(conn, quiet=True), 0)

    def test_different_first_letter_skipped(self):
        conn = self._with_xrefs([("Saltre", "Budleigh Salterton")])
        conn.executemany(
            "INSERT INTO locations (canonical_name, latitude, longitude,"
            " county, geocoding_source, geocoding_confidence)"
            " VALUES (?,?,?,?,?,?)",
            [("Budleigh Salterton", 50.63, -3.32, "Devon", "os_gazetteer", 0.9),
             ("Saltre", None, None, None, "none", 0.0)])
        self.assertEqual(fill_from_xrefs(conn, quiet=True), 0)

    def test_monarch_junk_row_skipped(self):
        conn = self._with_xrefs([("Edward II", "Eltham")])
        conn.executemany(
            "INSERT INTO locations (canonical_name, latitude, longitude,"
            " county, geocoding_source, geocoding_confidence)"
            " VALUES (?,?,?,?,?,?)",
            [("Eltham", 51.45, 0.05, "Greater London", "manual", 0.85),
             ("Edward II", None, None, None, "none", 0.0)])
        self.assertEqual(fill_from_xrefs(conn, quiet=True), 0)


class TestCountyHarvest(unittest.TestCase):
    def test_majority_county_wins_disagreement_dropped(self):
        import os, tempfile
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "a.txt"), "w", encoding="utf-8") as f:
            f.write("Saham\n, co. Norfolk,\n64.\nWalton\n, co. Suffolk, 3.\n")
        with open(os.path.join(d, "b.txt"), "w", encoding="utf-8") as f:
            f.write("Saham, co. Norfolk, 12. Walton, co. Surrey, 9.\n"
                    "Walton, co. Kent, 2. Walton, co. Essex, 5.\n")
        got = harvest_counties(d)
        from etl.locations import location_match_key as k
        self.assertEqual(got.get(k("Saham")), "Norfolk")
        self.assertNotIn(k("Walton"), got)   # no >=80% agreement


if __name__ == "__main__":
    unittest.main()


class TestIndexPrimaryCounties(unittest.TestCase):
    def test_index_overrides_with_historic_county(self):
        import os, tempfile
        from etl.geofill import apply_index_counties
        from etl.locations import location_match_key as k  # noqa
        conn = _db()
        conn.executemany(
            "INSERT INTO locations (canonical_name, latitude, longitude,"
            " county, geocoding_source, geocoding_confidence) VALUES (?,?,?,?,?,?)",
            [("Westminster", 51.5, -0.13, "Greater London", "os_gazetteer", 0.9),
             ("Paris", 48.8, 2.3, "France", "manual", 0.85)])
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "i.txt"), "w", encoding="utf-8") as f:
            # index says Westminster is in Middlesex (historic), Paris co. none
            f.write("Westminster, co. Middlesex, 1. Westminster, co. Middlesex, 2.\n")
        apply_index_counties(conn, d, quiet=True)
        west = conn.execute("SELECT county FROM locations WHERE canonical_name='Westminster'").fetchone()[0]
        paris = conn.execute("SELECT county FROM locations WHERE canonical_name='Paris'").fetchone()[0]
        self.assertEqual(west, "Middlesex")      # index (historic) wins
        self.assertEqual(paris, "France")        # manual/foreign untouched

    def test_stray_index_token_not_written(self):
        import os, tempfile
        from etl.geofill import apply_index_counties
        conn = _db()
        conn.execute("INSERT INTO locations (canonical_name, county,"
                     " geocoding_source) VALUES ('Foo', 'Kent', 'os_gazetteer')")
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "i.txt"), "w", encoding="utf-8") as f:
            f.write("Foo, co. Zzz, 1. Foo, co. Zzz, 2.\n")   # not a real county
        apply_index_counties(conn, d, quiet=True)
        # unknown token must not overwrite the existing county
        self.assertEqual(conn.execute("SELECT county FROM locations WHERE canonical_name='Foo'").fetchone()[0], "Kent")


class TestCountyNormalize(unittest.TestCase):
    def test_modern_labels_fold_to_historic(self):
        from etl.geofill import normalize_counties
        conn = _db()
        conn.executemany(
            "INSERT INTO locations (canonical_name, county) VALUES (?,?)",
            [("A", "North Yorkshire"), ("B", "East Riding of Yorkshire"),
             ("C", "Yorkshire"), ("D", "Greater London"), ("E", "Reading"),
             ("F", "County Durham"), ("G", "Kent"),               # already historic
             ("H", "Highland")])                                  # ambiguous, left alone
        normalize_counties(conn, quiet=True)
        got = dict(conn.execute(
            "SELECT canonical_name, county FROM locations").fetchall())
        self.assertEqual(got["A"], "Yorkshire")
        self.assertEqual(got["B"], "Yorkshire")
        self.assertEqual(got["C"], "Yorkshire")
        self.assertEqual(got["D"], "Middlesex")
        self.assertEqual(got["E"], "Berkshire")
        self.assertEqual(got["F"], "Durham")
        self.assertEqual(got["G"], "Kent")       # untouched
        self.assertEqual(got["H"], "Highland")   # untouched (ambiguous)


class TestMergeLocations(unittest.TestCase):
    def test_truncated_spelling_folds_into_canonical(self):
        import tempfile
        from etl.geofill import merge_locations
        conn = _db()
        conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INT)")
        conn.execute("CREATE TABLE location_variants (location_id INT,"
                     " variant_name TEXT, frequency INT, UNIQUE(location_id, variant_name))")
        # two rows that are really one place (canonical + a truncation)
        conn.execute("INSERT INTO locations (id, canonical_name, entry_count) VALUES (1,'Bury St. Edmunds',2)")
        conn.execute("INSERT INTO locations (id, canonical_name, entry_count) VALUES (2,'Bury St',3)")
        conn.executemany("INSERT INTO entries (id, location_id) VALUES (?,?)",
                         [(1,1),(2,1),(3,2),(4,2),(5,2)])
        # a CONFIRMED 'same' decision applies; a proposed one would not
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("name_a,name_b,verdict,status,decided_by,note\n"
                    "Bury St,Bury St. Edmunds,same,confirmed,test,truncation\n")
            decisions = f.name
        merge_locations(conn, quiet=True, decisions_csv=decisions)
        # the truncation row is gone; its entries moved to the canonical one
        self.assertIsNone(conn.execute(
            "SELECT id FROM locations WHERE canonical_name='Bury St'").fetchone())
        cnt = conn.execute("SELECT entry_count FROM locations WHERE id=1").fetchone()[0]
        self.assertEqual(cnt, 5)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM entries WHERE location_id=1").fetchone()[0], 5)
        # the spelling is kept as a variant
        self.assertTrue(conn.execute("SELECT 1 FROM location_variants WHERE"
            " location_id=1 AND variant_name='Bury St'").fetchone())


class TestNameCleaning(unittest.TestCase):
    """Regnal-year/date stripping and clause-cut in place-name normalisation."""
    def test_strips_regnal_and_year(self):
        from etl.locations import normalize_location
        self.assertEqual(normalize_location("Westminster. 11 Edw. II"), "Westminster")
        self.assertEqual(normalize_location("Westminster, 10 Edward II"), "Westminster")
        self.assertEqual(normalize_location("Kennington, 5 Ric. II"), "Kennington")
        self.assertEqual(normalize_location("York, 1334"), "York")

    def test_cuts_runon_clause_but_keeps_abbreviations(self):
        from etl.locations import normalize_location
        self.assertEqual(normalize_location("Westminster. Alexander de Uneney"),
                         "Westminster")
        self.assertEqual(normalize_location("York. Membrane 5"), "York")
        # real compounds and St. dedications survive
        self.assertEqual(normalize_location("Bury St. Edmunds"), "Bury St. Edmunds")
        self.assertEqual(normalize_location("Newcastle upon Tyne"),
                         "Newcastle upon Tyne")


class TestRecanonicalizeAndSuggest(unittest.TestCase):
    def _rich_db(self):
        conn = _db()
        conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INT)")
        conn.execute("CREATE TABLE location_variants (location_id INT,"
                     " variant_name TEXT, frequency INT, UNIQUE(location_id, variant_name))")
        return conn

    def test_recanonicalize_folds_dated_duplicate(self):
        from etl.geofill import recanonicalize_locations
        conn = self._rich_db()
        conn.execute("INSERT INTO locations (id, canonical_name, entry_count) VALUES (1,'Westminster',20)")
        conn.execute("INSERT INTO locations (id, canonical_name, entry_count) VALUES (2,'Westminster. 11 Edw. II',1)")
        conn.executemany("INSERT INTO entries (id, location_id) VALUES (?,?)",
                         [(i, 1) for i in range(1, 21)] + [(21, 2)])
        recanonicalize_locations(conn, quiet=True)
        self.assertIsNone(conn.execute("SELECT id FROM locations WHERE"
            " canonical_name LIKE '%Edw%'").fetchone())
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM entries WHERE"
            " location_id=1").fetchone()[0], 21)

    def test_suggest_is_nondestructive_and_skips_short_names(self):
        from etl.geofill import suggest_location_merges
        conn = self._rich_db()
        # a clear typo of a dominant long name, and a short pair that must NOT pair
        conn.execute("INSERT INTO locations (id, canonical_name, entry_count) VALUES (1,'Westminster',5000)")
        conn.execute("INSERT INTO locations (id, canonical_name, entry_count) VALUES (2,'Westmiuster',1)")
        conn.execute("INSERT INTO locations (id, canonical_name, entry_count) VALUES (3,'York',900)")
        conn.execute("INSERT INTO locations (id, canonical_name, entry_count) VALUES (4,'Cork',1)")
        sug = suggest_location_merges(conn, apply=False)
        pairs = {(s["name"], a["name"]) for s, a in sug}
        self.assertIn(("Westmiuster", "Westminster"), pairs)
        self.assertNotIn(("Cork", "York"), pairs)          # too short to risk
        # non-destructive: both rows still present
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM locations").fetchone()[0], 4)


# ---------------------------------------------------------------------------
# One place, seven rows: the joints of a name, and the county cut short
# ---------------------------------------------------------------------------
class TestNameFolds(unittest.TestCase):
    def _db_with_rows(self, rows):
        conn = _db()
        conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INT)")
        conn.execute("CREATE TABLE location_variants (location_id INT,"
                     " variant_name TEXT, frequency INT,"
                     " UNIQUE(location_id, variant_name))")
        conn.row_factory = sqlite3.Row
        for i, (name, county, lat, n) in enumerate(rows, start=1):
            conn.execute("INSERT INTO locations (id, canonical_name, county,"
                         " latitude, longitude, entry_count) VALUES (?,?,?,?,?,?)",
                         (i, name, county, lat, None if lat is None else -0.1, n))
            conn.executemany("INSERT INTO entries (location_id) VALUES (?)",
                             [(i,)] * n)
        return conn

    def test_the_joints_of_a_name_are_not_words_in_it(self):
        from etl.locations import place_fold
        for a, b in (("Tower of London", "Tower London"),
                     ("Berwick-upon-Tweed", "Berwick-on- Tweed"),
                     ("Newcastle upon Tyne", "Newcastle-on- Tyne"),
                     ("The Grove", "La Grove")):
            self.assertEqual(place_fold(a), place_fold(b), (a, b))

    def test_only_the_first_word_may_be_a_misread_article(self):
        """"Tho Tower", "Fhe Tower" and "He Tower" are all "The Tower" with a
        letter wrong. "Win Ter" is not "Win"."""
        from etl.locations import place_fold
        for bad in ("Tho Tower", "Fhe Tower", "He Tower", "The Tower"):
            self.assertEqual(place_fold(bad), place_fold("Tower"), bad)
        self.assertNotEqual(place_fold("Win Ter"), place_fold("Win"))

    def test_a_qualifier_is_never_taken_for_a_joint(self):
        """"Upper" is one letter from "super" and Upper Lambourn is a village."""
        from etl.locations import place_fold
        self.assertNotEqual(place_fold("Upper Lambourn"), place_fold("Lambourn"))
        self.assertNotEqual(place_fold("New Temple"), place_fold("Temple"))
        self.assertNotEqual(place_fold("King's Cliffe"), place_fold("Cliffe"))

    def test_a_name_made_only_of_joints_keeps_its_own_fold(self):
        from etl.locations import place_fold
        self.assertTrue(place_fold("The"))
        self.assertNotEqual(place_fold("The"), place_fold("La"))

    def test_the_looser_fold_never_separates_what_the_tighter_one_joined(self):
        """"Towerof London" folds to the Tower only on the tighter key, and
        "Tower London" only on the looser one, so a row claims both."""
        from etl.geofill import name_folds
        full, glued, spaced = (name_folds("Tower of London"),
                               name_folds("Towerof London"),
                               name_folds("Tower London"))
        self.assertTrue(set(full) & set(glued))
        self.assertTrue(set(full) & set(spaced))

    def test_the_tower_spellings_fold_and_the_pinned_name_survives(self):
        """Five spellings of the Tower, two rows out. The lost "of" and the
        misread article are folded by rule; the BARE word is not, because
        "Tower" is "Tower of London" with a word missing and no rule may
        decide that (see TestFoldProposals). The survivor is the pinned row
        even though the unpinned one is twice as busy."""
        from etl.geofill import merge_fold_duplicates
        conn = self._db_with_rows([
            ("Tower of London", "Middlesex", 51.5, 3095),
            ("Tower", None, None, 6379),          # busiest, and not on the map
            ("Tower London", None, None, 530),
            ("Towerof London", None, None, 37),
            ("Tho Tower", None, None, 12),
        ])
        merge_fold_duplicates(conn, quiet=True)
        rows = {r["canonical_name"]: r["entry_count"] for r in conn.execute(
            "SELECT canonical_name, entry_count FROM locations")}
        self.assertEqual(rows, {"Tower of London": 3095 + 530 + 37,
                                "Tower": 6379 + 12})

    def test_a_county_cut_short_is_not_a_different_county(self):
        from etl.geofill import normalize_county
        self.assertEqual(normalize_county("Northumber"), "Northumberland")
        self.assertEqual(normalize_county("Middle"), "Middlesex")
        self.assertEqual(normalize_county("Nottingham"), "Nottinghamshire")
        # fits four counties, so it says nothing and is left alone
        self.assertEqual(normalize_county("North"), "North")
        # three letters is an initialism, not a truncation
        self.assertEqual(normalize_county("Yor"), "Yor")
        # a real county is never rewritten into a longer one
        self.assertEqual(normalize_county("Kent"), "Kent")
        self.assertEqual(normalize_county("Durham"), "Durham")

    def test_no_county_name_is_a_prefix_of_another(self):
        """The measurement the truncation rule rests on, asserted rather than
        assumed: if one county's name opened another's, expanding a prefix
        could pick the wrong one."""
        from etl.geofill import _KNOWN_COUNTIES
        names = sorted(_KNOWN_COUNTIES)
        self.assertEqual([(a, b) for a in names for b in names
                          if a != b and b.lower().startswith(a.lower())], [])

    def test_newcastle_joins_its_pin_once_the_county_reads_straight(self):
        from etl.geofill import merge_fold_duplicates
        conn = self._db_with_rows([
            ("Newcastle upon Tyne", "Northumberland", 55.0, 1706),
            ("Newcastle-on- Tyne", "Northumber", None, 491),
        ])
        merge_fold_duplicates(conn, quiet=True)
        self.assertEqual(conn.execute("SELECT canonical_name, entry_count FROM"
                                      " locations").fetchone()[1], 2197)

    def test_a_real_county_disagreement_still_holds_two_rows_apart(self):
        from etl.geofill import merge_fold_duplicates
        conn = self._db_with_rows([
            ("Berwick-upon-Tweed", "Northumberland", 55.7, 1788),
            ("Berwick-on- Tweed", "Berwick", None, 1599),
        ])
        merge_fold_duplicates(conn, quiet=True)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM"
                                      " locations").fetchone()[0], 2)


class TestFoldProposals(unittest.TestCase):
    def _conn(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
            " county TEXT, latitude REAL, longitude REAL, entry_count INT)")
        return conn

    def _rows(self, conn, path):
        import csv
        from etl.geofill import propose_fold_decisions
        propose_fold_decisions(conn, path, quiet=True)
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    def test_a_name_said_shorter_is_proposed_and_not_applied(self):
        import os
        import tempfile
        conn = self._conn()
        conn.executemany("INSERT INTO locations (canonical_name, county,"
                         " latitude, longitude, entry_count) VALUES (?,?,?,?,?)",
                         [("Tower of London", "Middlesex", 51.5, -0.07, 3095),
                          ("Tower", None, None, None, 6379)])
        path = os.path.join(tempfile.mkdtemp(), "place_decisions.csv")
        rows = self._rows(conn, path)
        self.assertEqual([(r["name_a"], r["name_b"], r["verdict"], r["status"])
                          for r in rows],
                         [("Tower", "Tower of London", "same", "proposed")])
        # nothing was merged: a 'same' row acts only once a human confirms it
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM"
                                      " locations").fetchone()[0], 2)

    def test_a_short_name_that_fits_two_pinned_places_is_left_alone(self):
        """"Newton" is in every county; a proposal that guessed between them
        would be worse than none."""
        import os
        import tempfile
        conn = self._conn()
        conn.executemany("INSERT INTO locations (canonical_name, county,"
                         " latitude, longitude, entry_count) VALUES (?,?,?,?,?)",
                         [("Newton Abbot", "Devon", 50.5, -3.6, 40),
                          ("Newton Ferrers", "Devon", 50.3, -4.0, 40),
                          ("Newton", None, None, None, 90)])
        path = os.path.join(tempfile.mkdtemp(), "place_decisions.csv")
        self.assertEqual(self._rows(conn, path), [])


class TestPinCertainty(unittest.TestCase):
    def _conn(self, rows):
        conn = sqlite3.connect(":memory:")
        conn.execute(
            "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
            " county TEXT, latitude REAL, longitude REAL, geocoding_source TEXT,"
            " geocoding_confidence REAL, entry_count INT DEFAULT 0)")
        conn.executemany(
            "INSERT INTO locations (canonical_name, county, latitude, longitude,"
            " geocoding_source, geocoding_confidence) VALUES (?,?,?,?,?,?)", rows)
        return conn

    def _certainty(self, conn):
        from etl.geofill import restate_certainty
        restate_certainty(conn, None, quiet=True)
        return {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT canonical_name, geocoding_certainty, geocoding_confidence"
            " FROM locations")}

    def test_the_word_says_what_was_done_and_the_number_follows_it(self):
        got = self._certainty(self._conn([
            ("Bordeaux", "Gascony", 44.8, -0.5, "manual", 0.85),
            ("Melrose", "Roxburghshire", 55.6, -2.7, "wikidata:Q1", 0.9),
            ("Walton", None, 51.0, -0.4, "wikidata:Q2", 0.5),
            ("Salopbirs", "Shropshire", 52.7, -2.7, "index_xref", 0.6),
            ("Avignon", "Papal court", None, None, "none", 0.0),
        ]))
        self.assertEqual(got["Bordeaux"], ("exact", 0.9))
        self.assertEqual(got["Melrose"], ("exact", 0.9))
        self.assertEqual(got["Walton"], ("uncertain", 0.3))
        self.assertEqual(got["Salopbirs"], ("inferred", 0.6))
        self.assertEqual(got["Avignon"], ("none", 0.0))

    def test_a_place_the_corpus_puts_abroad_is_not_pinned_in_somerset(self):
        """Rome's county column says Somerset because the county was read off
        the very dot in question. The foreign register knows better, and it is
        asked about the NAME."""
        got = self._certainty(self._conn([
            ("Rome", "Somerset", 51.2, -2.3, "os_gazetteer", 0.9),
            ("Bordeaux", "Gascony", 44.8, -0.5, "manual", 0.9),
        ]))
        self.assertEqual(got["Rome"][0], "uncertain")
        self.assertEqual(got["Bordeaux"][0], "exact")   # a hand named this one

    def test_a_pin_the_pass_cannot_re_derive_keeps_its_own_grade(self):
        """No gazetteer to ask: a pass that cannot work an answer out must not
        replace it with a worse one."""
        got = self._certainty(self._conn([
            ("Berwick-upon-Tweed", "Northumberland", 55.7, -2.0,
             "os_gazetteer", 0.9)]))
        self.assertEqual(got["Berwick-upon-Tweed"], ("exact", 0.9))
