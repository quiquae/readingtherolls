"""Place-mention links from the printed indexes' page references."""
import json
import sqlite3
import unittest

from etl.aalt.index_ingest import link_place_refs
from etl.locations import location_index


def _db():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE location_variants (location_id INT, variant_name TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INT,"
        " page_number INT, entry_text TEXT, location_id INT);"
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY, volume_ia_id TEXT,"
        " headword TEXT, entry_type TEXT, confidence TEXT, page_refs TEXT);")
    conn.execute("INSERT INTO volumes VALUES (1, 'patent/ia_voltest')")
    return conn


class TestLocationIndex(unittest.TestCase):
    def test_ambiguous_fold_dropped(self):
        conn = _db()
        conn.execute("INSERT INTO locations VALUES (1, 'Newton')")
        conn.execute("INSERT INTO locations VALUES (2, 'Newton ')")
        conn.execute("INSERT INTO locations VALUES (3, 'Thorpe')")
        idx = location_index(conn)
        self.assertNotIn("newton", idx)
        self.assertEqual(idx["thorpe"], 3)

    def test_variant_folds_count(self):
        conn = _db()
        conn.execute("INSERT INTO locations VALUES (1, 'Auckland')")
        conn.execute("INSERT INTO location_variants VALUES (1, 'Aukelond')")
        self.assertEqual(location_index(conn)["aukelond"], 1)


class TestLinkPlaceRefs(unittest.TestCase):
    def _seed(self, conn, text, headword="Thornage", page=44, own_loc=None):
        conn.execute("INSERT INTO locations VALUES (1, 'Thornage')")
        conn.execute("INSERT INTO locations VALUES (2, 'Somewhere')")
        conn.execute("INSERT INTO entries VALUES (10, 1, ?, ?, ?)",
                     (page, text, own_loc))
        conn.execute(
            "INSERT INTO printed_index (volume_ia_id, headword, entry_type,"
            " confidence, page_refs) VALUES ('voltest', ?, 'place', 'high', ?)",
            (headword, json.dumps([page])))

    def test_mention_links_when_text_contains_spelling(self):
        conn = _db()
        self._seed(conn, "Grant of lands in Thornage to the prior.", own_loc=2)
        self.assertEqual(link_place_refs(conn, quiet=True), 1)
        self.assertEqual(conn.execute(
            "SELECT entry_id, location_id, method FROM entry_places").fetchone(),
            (10, 1, "printed-index"))

    def test_no_link_without_text_evidence(self):
        conn = _db()
        self._seed(conn, "Grant of lands elsewhere entirely.", own_loc=2)
        self.assertEqual(link_place_refs(conn, quiet=True), 0)

    def test_dating_place_not_duplicated(self):
        conn = _db()
        self._seed(conn, "Dated at Thornage itself.", own_loc=1)
        self.assertEqual(link_place_refs(conn, quiet=True), 0)

    def test_idempotent(self):
        conn = _db()
        self._seed(conn, "Grant of lands in Thornage to the prior.", own_loc=2)
        link_place_refs(conn, quiet=True)
        self.assertEqual(link_place_refs(conn, quiet=True), 0)


if __name__ == "__main__":
    unittest.main()


class TestInvertedQualifiers(unittest.TestCase):
    def test_inverted_place_headword_rejoins(self):
        """'Sandal, Great' is the place GREAT SANDAL — the qualifier rejoins
        the headword and never becomes a variant (the John-Great bug)."""
        from etl.aalt.index_parser import parse_flush_line
        r = parse_flush_line("Sandal, Great, co. York, 123.", 500)
        self.assertEqual(r["headword"], "Great Sandal")
        self.assertNotIn("Great", r.get("variants") or [])

    def test_real_variants_still_extracted(self):
        from etl.aalt.index_parser import parse_flush_line
        r = parse_flush_line("Reding, Redinges, co. Berks, 45.", 500)
        self.assertEqual(r["headword"], "Reding")
        self.assertIn("Redinges", r["variants"])


class TestScanPlaceMentions(unittest.TestCase):
    def _db(self):
        conn = sqlite3.connect(":memory:")
        conn.executescript(
            "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
            " slug TEXT);"
            "CREATE TABLE location_variants (location_id INT, variant_name TEXT);"
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT,"
            " location_id INT);"
            "CREATE VIRTUAL TABLE entries_fts USING fts5(entry_text,"
            " content='entries', content_rowid='id');"
            "CREATE TABLE entry_places (id INTEGER PRIMARY KEY, entry_id INT,"
            " entry_id2 INT, location_id INT, confidence REAL, method TEXT);")
        conn.execute("DROP TABLE entry_places")
        conn.execute(
            "CREATE TABLE entry_places (id INTEGER PRIMARY KEY,"
            " entry_id INTEGER NOT NULL, location_id INTEGER NOT NULL,"
            " confidence REAL, method TEXT, UNIQUE(entry_id, location_id))")
        conn.execute("INSERT INTO locations VALUES (1, 'Kenilworth', 'kenilworth')")
        conn.execute("INSERT INTO locations VALUES (2, 'Sale', 'sale')")
        rows = [
            (1, "Grant of the castle of Kenilworth to the earl.", None),
            (2, "Confirmation of the sale of the manor there.", None),   # prose 'sale'
            (3, "At Kenilworth. The like to another.", 1),               # dating place
        ]
        conn.executemany("INSERT INTO entries VALUES (?,?,?)", rows)
        for i, t, _l in rows:
            conn.execute("INSERT INTO entries_fts (rowid, entry_text) VALUES (?,?)",
                         (i, t))
        return conn

    def test_a_name_is_read_whole_and_a_month_is_no_place(self):
        """A trigram index finds "Westminste" inside "Westminster"; the scan
        must not link it there, nor "March" from "2 March"."""
        from etl.aalt.index_ingest import scan_place_mentions
        conn = sqlite3.connect(":memory:")
        conn.executescript(
            "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
            " slug TEXT);"
            "CREATE TABLE location_variants (location_id INT, variant_name TEXT);"
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT,"
            " location_id INT);"
            "CREATE VIRTUAL TABLE entries_fts USING fts5(entry_text,"
            " content='entries', content_rowid='id', tokenize='trigram');"
            "CREATE TABLE entry_places (id INTEGER PRIMARY KEY,"
            " entry_id INTEGER NOT NULL, location_id INTEGER NOT NULL,"
            " confidence REAL, method TEXT, UNIQUE(entry_id, location_id));")
        conn.executemany("INSERT INTO locations VALUES (?, ?, ?)", [
            (1, "Westminste", "westminste"), (2, "March", "march"),
            (3, "Kenilworth", "kenilworth")])
        rows = [(1, "Grant at Westminster to the abbot.", None),
                (2, "Given on 2 March at the Tower.", None),
                (3, "To the bailiffs of Westminste, greeting.", None),
                (4, "Grant of the castle of Kenilworth.", None)]
        conn.executemany("INSERT INTO entries VALUES (?,?,?)", rows)
        for i, text, _l in rows:
            conn.execute("INSERT INTO entries_fts (rowid, entry_text) VALUES (?,?)",
                         (i, text))
        scan_place_mentions(conn, quiet=True)
        got = set(conn.execute("SELECT entry_id, location_id FROM entry_places"))
        self.assertEqual(got, {(3, 1), (4, 3)})

    def test_a_word_is_no_place_unless_it_is_placed(self):
        """An unplaced record named for a title, an act, a king, or a word its
        texts write lower-case, links nothing: "Commitment to" opens an act,
        "Edward II" is the king. A placed record of such a name still links,
        and an unplaced real place still does."""
        from etl.aalt.index_ingest import scan_place_mentions
        conn = sqlite3.connect(":memory:")
        conn.executescript(
            "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
            " slug TEXT, county TEXT, latitude REAL);"
            "CREATE TABLE location_variants (location_id INT, variant_name TEXT);"
            "CREATE TABLE offices (id INTEGER PRIMARY KEY, title TEXT);"
            "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, name TEXT);"
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT,"
            " location_id INT);"
            "CREATE VIRTUAL TABLE entries_fts USING fts5(entry_text,"
            " content='entries', content_rowid='id', tokenize='trigram');"
            "CREATE TABLE entry_places (id INTEGER PRIMARY KEY,"
            " entry_id INTEGER NOT NULL, location_id INTEGER NOT NULL,"
            " confidence REAL, method TEXT, UNIQUE(entry_id, location_id));")
        conn.executemany("INSERT INTO locations VALUES (?, ?, ?, ?, ?)", [
            (1, "Commitment", "commitment", None, None),
            (2, "Edward II", "edward-ii", None, None),
            (3, "Treasurer", "treasurer", None, None),
            (4, "Manor", "manor", None, None),
            (5, "Castle", "castle", "Norfolk", 52.7),
            (6, "Lyons", "lyons", None, None),
            (7, "Warden", "warden", "Kent", 51.1),
            (8, "Edward IT", "edward-it", None, None),
            (9, "Bailiff", "bailiff", "Kent", None),         # a county alone
            (10, "Steward", "steward", None, 51.2)])         # a point alone
        conn.executemany("INSERT INTO offices (title) VALUES (?)",
                         [("Treasurer",), ("Warden",), ("Bailiff",), ("Steward",)])
        conn.execute("INSERT INTO monarchs (name) VALUES ('Edward II')")
        rows = [(1, "Commitment to the abbot of the keeping of the manor.", None),
                (2, "Edward II, by letters of Edward II, granted it.", None),
                (3, "To the Treasurer and barons of the exchequer.", None),
                (4, "Manor of Thorpe, with the manor, the manor house, the manor"
                    " court and the manor mill.", None),
                (5, "Castle: the castle, the castle gate, the castle ditch and the"
                    " castle mill.", None),
                (6, "Given at Lyons, and sealed at Lyons.", None),
                (7, "Given at Warden in Kent.", None),
                (8, "Confirmation of letters of Edward IT, the king's father.", None),
                (9, "Given at Bailiff in Kent.", None),
                (10, "Given at Steward.", None)]
        conn.executemany("INSERT INTO entries VALUES (?,?,?)", rows)
        for i, text, _l in rows:
            conn.execute("INSERT INTO entries_fts (rowid, entry_text) VALUES (?,?)",
                         (i, text))
        scan_place_mentions(conn, quiet=True)
        got = set(conn.execute("SELECT entry_id, location_id FROM entry_places"))
        self.assertEqual(got, {(5, 5), (6, 6), (7, 7), (9, 9), (10, 10)})

    def test_capitalized_unique_names_link_and_prose_words_do_not(self):
        from etl.aalt.index_ingest import scan_place_mentions
        conn = self._db()
        added = scan_place_mentions(conn, quiet=True)
        got = conn.execute("SELECT entry_id, location_id, method"
                           " FROM entry_places").fetchall()
        self.assertEqual(added, 1)
        self.assertEqual(got, [(1, 1, "text-scan")])   # not the prose 'sale',
        # not the dating place (entry 3), and short 'Sale' is below min_len
