"""The parallel-text engine: REF and OCR versions of the same dates teach
spelling equivalences; ambiguity teaches nothing."""
import sqlite3
import unittest

from etl.parallel_text import (aligned_pairs, confusions, dominant_targets,
                               edit_distance)


def _db(rows):
    """rows: (source, date, place_name)"""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, source TEXT,"
        " entry_date TEXT, location_id INT);")
    ids = {}
    for src, date, name in rows:
        if name not in ids:
            cur = conn.execute("INSERT INTO locations (canonical_name) VALUES (?)",
                               (name,))
            ids[name] = cur.lastrowid
        conn.execute("INSERT INTO entries (source, entry_date, location_id)"
                     " VALUES (?,?,?)", (src, date, ids[name]))
    return conn


class TestEditDistance(unittest.TestCase):
    def test_basic_and_cap(self):
        self.assertEqual(edit_distance("newcastle", "neweastle"), 1)
        self.assertEqual(edit_distance("abc", "abc"), 0)
        # far-apart strings stop early at cap+1
        self.assertEqual(edit_distance("carlisle", "denham", cap=2), 3)


class TestAlignedPairs(unittest.TestCase):
    def test_pair_attested_across_dates(self):
        rows = []
        for d in ("1300-01-01", "1300-02-02", "1300-03-03"):
            rows += [("ref", d, "Newcastle upon Tyne"),
                     ("ia", d, "Neweastle upon Tyne")]
        pairs = aligned_pairs(_db(rows))
        self.assertEqual(pairs[("Neweastle upon Tyne", "Newcastle upon Tyne")], 3)

    def test_fold_equal_names_never_pair(self):
        rows = [("ref", "1300-01-01", "Kingston on Thames"),
                ("ia", "1300-01-01", "KingstononThames")]
        self.assertEqual(len(aligned_pairs(_db(rows))), 0)

    def test_ambiguous_date_teaches_nothing(self):
        # two plausible REF targets on the same date (both 1 edit away) -> skip
        rows = [("ref", "1300-01-01", "Stafford"), ("ref", "1300-01-01", "Stamford"),
                ("ia", "1300-01-01", "Staford")]
        self.assertEqual(len(aligned_pairs(_db(rows))), 0)

    def test_dominant_target_gates(self):
        pairs = {("Neweastle", "Newcastle"): 5, ("Neweastle", "Newborough"): 1}
        from collections import Counter
        dom = dominant_targets(Counter(pairs), min_count=3, min_share=0.8)
        self.assertEqual(dom["Neweastle"][0], "Newcastle")
        # below min_count -> no mapping
        dom = dominant_targets(Counter({("A", "B"): 2}), min_count=3)
        self.assertEqual(dom, {})


class TestConfusions(unittest.TestCase):
    def test_character_mistake_learned(self):
        from collections import Counter
        conf = confusions(Counter({("Neweastle", "Newcastle"): 4}))
        self.assertEqual(conf[("e", "c")], 4)


if __name__ == "__main__":
    unittest.main()


class TestSmoothing(unittest.TestCase):
    def test_attested_possessor_repaired_same_length(self):
        from etl.parallel_text import smooth_possessives
        poss = frozenset({"king"})
        before = "at the king s command"
        after = smooth_possessives(before, poss)
        self.assertEqual(after, "at the king's command")
        self.assertEqual(len(after), len(before))     # item offsets stay valid

    def test_unattested_split_left_alone(self):
        from etl.parallel_text import smooth_possessives
        poss = frozenset({"king"})
        self.assertEqual(smooth_possessives("his attorne s in England", poss),
                         "his attorne s in England")

    def test_shillings_untouched(self):
        from etl.parallel_text import smooth_possessives
        poss = frozenset({"king"})
        self.assertEqual(smooth_possessives("paying king s. yearly", poss),
                         "paying king s. yearly")
