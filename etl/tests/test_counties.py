"""The county vocabulary, and the audit that reads the corpus against it."""

import csv
import os
import sqlite3
import unittest

from etl import counties
from etl import countyaudit as A


class TestVocabulary(unittest.TestCase):
    def test_the_thirty_nine_counties_of_england(self):
        self.assertEqual(len(counties.ENGLISH_COUNTIES), 39)
        # a few that have been got wrong before: the palatinates, the odd
        # spelling, the one everybody forgets
        for name in ("Durham", "Cheshire", "Westmorland", "Rutland",
                     "Huntingdonshire", "Middlesex"):
            self.assertTrue(counties.is_english_county(name), name)
        self.assertFalse(counties.is_english_county("Westmoreland"),
                         "that spelling is the index's, not the county's")

    def test_every_realm_is_complete(self):
        self.assertEqual(len(counties.WALES), 13)
        self.assertEqual(len(counties.IRELAND), 32)
        self.assertEqual(len(counties.SCOTLAND), 34)  # Ross and Cromarty apart

    def test_abroad_is_never_a_county(self):
        """The whole point: 'county' for Saintes is a category error."""
        for label in ("Gascony", "France", "Italy", "Flanders", "Scotland",
                      "Papal court"):
            self.assertFalse(counties.is_county(label), label)
        self.assertEqual(counties.kind_of("Gascony"), "region")
        self.assertEqual(counties.kind_of("France"), "country")
        self.assertEqual(counties.kind_of("Papal court"), "institution")

    def test_kinds_are_from_the_declared_set(self):
        for name, reg in counties.REGIONS.items():
            self.assertIn(reg.kind, counties.KINDS, name)

    def test_a_modern_authority_is_not_a_county(self):
        for label in ("Greater London", "Highland", "Powys", "North Yorkshire",
                      "Scottish Borders", "City of Peterborough"):
            self.assertIsNone(counties.classify(label), label)


class TestShireGround(unittest.TestCase):
    """Whether it was a shire AT THE TIME, which is not what a modern map says."""

    def test_every_english_county_was_a_shire_throughout(self):
        for name in counties.ENGLISH_COUNTIES:
            self.assertEqual(counties.shire_ground(name)[0], "throughout", name)

    def test_the_welsh_shires_carry_the_act_that_made_them(self):
        # the Principality of 1284 against the March shired in 1536
        for name in ("Anglesey", "Caernarfonshire", "Merionethshire",
                     "Flintshire", "Cardiganshire", "Carmarthenshire"):
            when, why = counties.shire_ground(name)
            self.assertEqual(when, "part", name)
            self.assertIn("1284", why, name)
        for name in ("Monmouthshire", "Denbighshire", "Radnorshire",
                     "Montgomeryshire", "Brecknockshire"):
            when, why = counties.shire_ground(name)
            self.assertEqual(when, "after", name)
            self.assertIn("1536", why, name)

    def test_most_of_ireland_is_shired_after_this_corpus_ends(self):
        self.assertEqual(counties.shire_ground("Dublin")[0], "throughout")
        self.assertEqual(counties.shire_ground("Kilkenny")[0], "throughout")
        for name in ("Fermanagh", "Wicklow", "Longford", "Clare", "Westmeath"):
            self.assertEqual(counties.shire_ground(name)[0], "after", name)
        after = [n for n in counties.IRELAND
                 if counties.shire_ground(n)[0] == "after"]
        self.assertEqual(len(after), 20, "twelve medieval counties and liberties")

    def test_abroad_has_no_answer_at_all(self):
        for label in ("Gascony", "France", "Papal court", "not a place"):
            self.assertEqual(counties.shire_ground(label), ("", ""), label)

    def test_the_word_comes_from_the_declared_set(self):
        for name, reg in counties.REGIONS.items():
            expect = counties.SHIRE_GROUND if reg.kind == "county" else ("",)
            self.assertIn(reg.shire, expect, name)


class TestShireTown(unittest.TestCase):
    """Why the index can print a place with no county and mean nothing by it."""

    def test_a_shire_town_is_recognised_from_the_printed_forms(self):
        for name, county in (("York", "Yorkshire"), ("Berks", "Berkshire"),
                             ("Southampton", "Hampshire"),
                             ("Salop", "Shropshire"), ("Chester", "Cheshire")):
            self.assertEqual(counties.shire_town_of(name), county, name)

    def test_a_place_abroad_is_never_mistaken_for_a_shire_town(self):
        """The trap this rule exists to avoid: 'Pons' is a Gascon town, and a
        misreading test would hand it to Dorset."""
        for name in ("Pons", "Bazas", "Blaye", "Dax", "Amiens", "Wissant",
                     "Bordeaux", "Rome", "London"):
            self.assertIsNone(counties.shire_town_of(name), name)


class TestResolve(unittest.TestCase):
    def test_the_editors_name_shires_by_their_shire_town(self):
        for token, county in (("Salop", "Shropshire"),
                              ("Southampton", "Hampshire"),
                              ("Chester", "Cheshire"),
                              ("York", "Yorkshire"),
                              ("Lincoln", "Lincolnshire"),
                              ("Lancaster", "Lancashire")):
            self.assertEqual(counties.resolve(token)[0], county, token)

    def test_truncations_and_misreadings_reach_the_county(self):
        # 'Linc' truncated, then misread four ways by the scanner
        for token in ("Linc", "Line", "Lino", "Lince", "Linooln"):
            self.assertEqual(counties.resolve(token)[0], "Lincolnshire", token)
        self.assertEqual(counties.resolve("Wore")[0], "Worcestershire")
        self.assertEqual(counties.resolve("Nhamp")[0], "Northamptonshire")
        self.assertEqual(counties.resolve("Nhumb")[0], "Northumberland")

    def test_ambiguous_tokens_resolve_to_nothing(self):
        """A guess here puts a real place in the wrong shire."""
        for token in ("North", "Nor", "Mon", "Car", ""):
            self.assertIsNone(counties.resolve(token)[0], token)

    def test_england_and_wales_win_a_tie(self):
        """These are the calendars of the English chancery; 'Leie' is
        Leicestershire misread, not Leitrim."""
        self.assertEqual(counties.resolve("Leie")[0], "Leicestershire")
        self.assertEqual(counties.resolve("Lan")[0], "Lancashire")
        self.assertTrue(counties.resolve("Tipperary")[1].endswith("-elsewhere"))

    def test_basis_is_returned_with_the_answer(self):
        self.assertEqual(counties.resolve("Kent")[1], "exact")
        self.assertEqual(counties.resolve("Yor")[1], "prefix")
        self.assertEqual(counties.resolve("Deyon")[1], "misread")


class TestSharedWithOtherModules(unittest.TestCase):
    def test_nobody_restates_the_county_list(self):
        from etl import county_boundaries, geofill
        self.assertEqual(county_boundaries.KEEP,
                         set(counties.BRITISH_COUNTIES))
        for name in counties.COUNTY_NAMES:
            self.assertIn(name, geofill._KNOWN_COUNTIES, name)

    def test_the_foreign_registry_speaks_the_shared_vocabulary(self):
        """Every region geofill files a foreign place under must be a region
        this table knows, or the county pages grow a value nothing can explain."""
        from etl import geofill
        unknown = {v for v in geofill.FOREIGN_REGION.values()
                   if not counties.classify(v)}
        self.assertFalse(unknown, f"regions absent from etl.counties: {unknown}")


def _corpus():
    """A tiny corpus with one of each problem the audit exists to find."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, county TEXT, county_source TEXT,"
        " latitude REAL, longitude REAL, geocoding_source TEXT,"
        " geocoding_confidence REAL, entry_count INT DEFAULT 0)")
    conn.execute(
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY, headword TEXT,"
        " entry_type TEXT, county TEXT, description TEXT, volume_ia_id TEXT)")
    conn.execute(
        "CREATE TABLE printed_index_variants (id INTEGER PRIMARY KEY,"
        " canonical TEXT, variant TEXT, kind TEXT)")
    conn.executemany(
        "INSERT INTO locations (slug, canonical_name, county, latitude,"
        " longitude, geocoding_source, entry_count) VALUES (?,?,?,?,?,?,?)",
        [("saintes", "Saintes", "Gascony", 52.49, -1.92, "os_gazetteer", 98),
         ("rome", "Rome", "Somerset", 51.23, -2.32, "os_gazetteer", 30),
         ("yarm", "Yarm", "Yor", None, None, "none", 43),
         ("saham", "Saham", None, None, None, "none", 12),
         ("nowhere", "Nowhere", None, None, None, "none", 3),
         ("beauvais", "Beauvais", "Nottinghamshire", 53.0, -1.0,
          "os_gazetteer", 7),
         ("raylegh", "Raylegh", "Essex", None, None, "none", 2),
         ("wigmore", "Wigmore", "Bedfordshire", None, None, "none", 114),
         ("stirling", "Stirling", "Stirlingshire", 56.11, -3.93, "manual", 90)])
    rows = [("Saham", "place", "Norf", None, "v1"),
            ("Saham", "place", "Norfolk", None, "v2"),
            ("Saham", "place", "Norf", None, "v3"),
            ("Rome", "person", None, "court of", "v1"),
            ("Stirling", "place", "Stirling", None, "v1"),
            # Wigmore: the editors say Herefordshire, the field says Bedford
            ("Wigmore", "place", "Hereford", None, "v1"),
            ("Wigmore", "place", "Hereford", None, "v2"),
            ("Wigmore", "place", "Heref", None, "v3"),
            # 'Rayleigh' carries the county; 'Raylegh' is its spelling, so the
            # silence under the variant means nothing
            ("Rayleigh", "place", "Essex", None, "v1"),
            ("Rayleigh", "place", "Essex", None, "v2"),
            ("Rayleigh", "place", "Essex", None, "v3")]
    # Beauvais and Raylegh: named across volumes, never given a county
    for v in range(1, 8):
        rows.append(("Beauvais", "person", None, "", f"v{v}"))
        rows.append(("Raylegh", "person", None, "", f"v{v}"))
    conn.executemany(
        "INSERT INTO printed_index (headword, entry_type, county, description,"
        " volume_ia_id) VALUES (?,?,?,?,?)", rows)
    conn.execute("INSERT INTO printed_index_variants (canonical, variant, kind)"
                 " VALUES ('Rayleigh', 'Raylegh', 'place')")
    conn.commit()
    return conn


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.conn = _corpus()
        self.m = A.measure(self.conn, geojson=None)
        self.rows = {r["place"]: r for r in A.propose(self.m)}

    def test_the_index_settles_a_missing_county_through_its_abbreviation(self):
        r = self.rows["Saham"]
        self.assertEqual((r["proposed"], r["verdict"]), ("Norfolk", "set-county"))
        self.assertEqual(r["basis"], "printed-index")
        self.assertIn("3/3", r["note"])   # 'Norf' twice and 'Norfolk' once

    def test_a_place_abroad_under_an_english_county_is_offered_its_region(self):
        r = self.rows["Rome"]
        self.assertEqual((r["proposed"], r["verdict"]), ("Italy", "set-region"))
        self.assertEqual(r["kind"], "country")

    def test_an_index_abbreviation_in_the_county_field_is_expanded(self):
        r = self.rows["Yarm"]
        self.assertEqual((r["proposed"], r["verdict"]),
                         ("Yorkshire", "set-county"))

    def test_a_correct_county_abroad_is_left_alone(self):
        """Stirling under Stirlingshire is right. Only a county from the
        WRONG realm is an error."""
        self.assertNotIn("Stirling", self.rows)

    def test_a_place_with_no_evidence_gets_no_row(self):
        self.assertNotIn("Nowhere", self.rows)

    def test_the_index_never_putting_a_place_in_a_shire_is_evidence(self):
        """The general rule, with no list of foreign names in it: seven
        volumes name Beauvais and not one gives it a county."""
        r = self.rows["Beauvais"]
        self.assertEqual(r["verdict"], "review")
        self.assertEqual(r["basis"], "index-silent-across-volumes")
        self.assertEqual(r["proposed"], "",
                         "the machine finds the place, a human names the region")
        self.assertIn("7 volumes", r["note"])

    def test_a_spelling_the_editors_file_under_a_headword_is_not_evidence(self):
        """'Raylegh' is silent only because co. Essex is printed against
        'Rayleigh'. Reading that as 'not shire ground' would move a real Essex
        village abroad."""
        self.assertNotIn("Raylegh", self.rows)

    def test_the_index_outranks_a_county_nothing_else_supports(self):
        r = self.rows["Wigmore"]
        self.assertEqual((r["proposed"], r["verdict"]),
                         ("Herefordshire", "set-county"))
        self.assertEqual(r["basis"], "printed-index")
        self.assertIn("Bedfordshire", r["note"])

    def test_nothing_is_written_to_the_corpus(self):
        before = self.conn.execute(
            "SELECT county, latitude FROM locations ORDER BY id").fetchall()
        A.propose(A.measure(self.conn, geojson=None))
        after = self.conn.execute(
            "SELECT county, latitude FROM locations ORDER BY id").fetchall()
        self.assertEqual([tuple(r) for r in before], [tuple(r) for r in after])

    def test_every_proposal_carries_its_provenance(self):
        for place, r in self.rows.items():
            self.assertEqual(r["status"], "proposed", place)
            self.assertTrue(r["decided_by"], place)
            self.assertTrue(r["note"], place)
            self.assertIn(r["verdict"], ("set-county", "set-region", "review",
                                         "drop-coordinates"), place)
            if r["proposed"]:
                self.assertTrue(counties.classify(r["proposed"]),
                                f"{place} proposes {r['proposed']!r},"
                                " which is not in the shared vocabulary")


class TestBoundaryEvidence(unittest.TestCase):
    """The Saintes case needs polygons, so it gets its own fixture."""

    def setUp(self):
        import json
        import tempfile
        # a square standing in for Warwickshire, around Saintes' bad geocode
        gj = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": "Warwickshire"},
             "geometry": {"type": "Polygon", "coordinates": [[
                 [-2.2, 52.2], [-1.6, 52.2], [-1.6, 52.8], [-2.2, 52.8],
                 [-2.2, 52.2]]]}}]}
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".geojson",
                                               delete=False)
        json.dump(gj, self.tmp)
        self.tmp.close()
        self.conn = _corpus()

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_a_foreign_label_with_an_english_dot_loses_the_dot(self):
        rows = {r["place"]: r for r in
                A.propose(A.measure(self.conn, self.tmp.name))}
        r = rows["Saintes"]
        self.assertEqual(r["verdict"], "drop-coordinates")
        self.assertEqual(r["proposed"], "",
                         "the label was right; only the geocode was wrong")
        self.assertIn("Warwickshire", r["note"])


class TestDecisionsFile(unittest.TestCase):
    def _write(self, path, rows):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=A.FIELDS)
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in A.FIELDS})

    def test_a_human_verdict_survives_a_rerun(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "county_decisions.csv")
        self._write(path, [{"place": "Saham", "slug": "saham",
                            "proposed": "Suffolk", "verdict": "set-county",
                            "status": "confirmed", "decided_by": "curator",
                            "note": "checked against the 1305 volume"}])
        fresh = [{"place": "Saham", "slug": "saham", "entries": 12,
                  "recorded": "", "proposed": "Norfolk", "kind": "county",
                  "verdict": "set-county", "basis": "printed-index",
                  "status": "proposed", "decided_by": A.DECIDED_BY,
                  "note": "printed-index 3/3"}]
        n = A.write_decisions(fresh, path)
        with open(path, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(n, 0, "a decided row must not be re-proposed")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["proposed"], "Suffolk")
        self.assertEqual(rows[0]["decided_by"], "curator")


class TestApplier(unittest.TestCase):
    """The half that was missing: a confirmed row used to be one human's
    instruction to another, with nothing to carry it out."""

    def setUp(self):
        import tempfile
        self.conn = _corpus()
        self.path = os.path.join(tempfile.mkdtemp(), "county_decisions.csv")

    def _write(self, rows):
        with open(self.path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=A.FIELDS)
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in A.FIELDS})

    def _county(self, slug):
        return self.conn.execute("SELECT county FROM locations WHERE slug=?",
                                 (slug,)).fetchone()[0]

    def _row(self, **kw):
        base = {"place": "Wigmore", "slug": "wigmore", "entries": "114",
                "recorded": "Bedfordshire", "proposed": "Herefordshire",
                "kind": "county", "verdict": "set-county",
                "basis": "printed-index", "status": "proposed",
                "decided_by": A.DECIDED_BY, "note": "printed-index 3/3"}
        return {**base, **kw}

    def test_a_machine_proposal_does_nothing(self):
        self._write([self._row()])
        A.apply_decisions(self.conn, self.path, write=True)
        self.assertEqual(self._county("wigmore"), "Bedfordshire")

    def test_a_human_confirmation_is_carried_out(self):
        self._write([self._row(status="confirmed", decided_by="curator")])
        plan = A.apply_decisions(self.conn, self.path, write=True)
        self.assertEqual(self._county("wigmore"), "Herefordshire")
        self.assertEqual(len(plan["set the county"]), 1)
        src = self.conn.execute("SELECT county_source FROM locations"
                                " WHERE slug='wigmore'").fetchone()[0]
        self.assertIn("confirmed", src)

    def test_a_dry_run_changes_nothing(self):
        self._write([self._row(status="confirmed", decided_by="curator")])
        plan = A.apply_decisions(self.conn, self.path, write=False)
        self.assertEqual(len(plan["set the county"]), 1)
        self.assertEqual(self._county("wigmore"), "Bedfordshire")

    def test_a_review_row_is_never_an_instruction(self):
        self._write([self._row(status="confirmed", decided_by="curator",
                               verdict="review", proposed="")])
        A.apply_decisions(self.conn, self.path, write=True)
        self.assertEqual(self._county("wigmore"), "Bedfordshire")

    def test_a_decision_about_a_county_that_has_since_changed_is_refused(self):
        self._write([self._row(status="confirmed", decided_by="curator",
                               recorded="Shropshire")])
        plan = A.apply_decisions(self.conn, self.path, write=True)
        self.assertEqual(self._county("wigmore"), "Bedfordshire")
        self.assertTrue(any("changed" in k for k in plan))

    def test_a_county_the_vocabulary_does_not_know_is_refused(self):
        self._write([self._row(status="confirmed", decided_by="curator",
                               proposed="Herefordshirre")])
        plan = A.apply_decisions(self.conn, self.path, write=True)
        self.assertEqual(self._county("wigmore"), "Bedfordshire")
        self.assertTrue(any("vocabulary" in k for k in plan))

    def test_dropping_a_dot_leaves_the_county_alone(self):
        self._write([self._row(place="Beauvais", slug="beauvais",
                               recorded="Nottinghamshire", proposed="",
                               verdict="drop-coordinates", status="confirmed",
                               decided_by="curator")])
        A.apply_decisions(self.conn, self.path, write=True)
        r = self.conn.execute("SELECT county, latitude, geocoding_source FROM"
                              " locations WHERE slug='beauvais'").fetchone()
        self.assertEqual(r["county"], "Nottinghamshire")
        self.assertIsNone(r["latitude"])
        self.assertEqual(r["geocoding_source"], "dropped_county_decision")


class TestShippedDecisions(unittest.TestCase):
    """The file the curator actually reads."""

    def setUp(self):
        here = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        self.path = os.path.join(here, A.DECISIONS_CSV)
        if not os.path.exists(self.path):
            self.skipTest("no county_decisions.csv in this checkout")
        with open(self.path, encoding="utf-8", newline="") as f:
            self.rows = list(csv.DictReader(f))

    def test_every_row_says_who_and_how_sure(self):
        self.assertTrue(self.rows)
        for r in self.rows:
            self.assertTrue((r.get("decided_by") or "").strip(), r["place"])
            self.assertIn((r.get("status") or "").strip(),
                          ("proposed", "confirmed", "rejected"), r["place"])
            self.assertTrue((r.get("note") or "").strip(), r["place"])

    def test_no_proposal_invents_a_county(self):
        for r in self.rows:
            if r["proposed"]:
                self.assertTrue(counties.classify(r["proposed"]),
                                f"{r['place']} proposes {r['proposed']!r}")

    def test_a_review_row_proposes_nothing(self):
        for r in self.rows:
            if r["verdict"] == "review":
                self.assertEqual(r["proposed"], "", r["place"])


if __name__ == "__main__":
    unittest.main()
