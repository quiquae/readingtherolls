"""Three things were made faster by not computing what cannot matter.

Each is a pure short-circuit: the work removed was work whose result was
already determined. That is the only kind of optimisation safe to apply to a
scholarly resource without a human reading the diff, and it is only safe if
something checks that the answer really is unchanged -- so these tests carry
reference implementations of the slow paths and compare.

  1. `similar_families` compared a family against all 100,204 families in the
     corpus. `_name_match` rejects any candidate whose folded name starts
     with a different letter, so 96% of those comparisons were decided before
     they began.
  2. `_name_match` then ran difflib on every survivor. A ratio of 0.82 has a
     cheap necessary condition -- ratio() is 2M/T and M cannot exceed the
     shorter string -- so a pair with a short shared prefix and mismatched
     lengths cannot reach the threshold and does not need measuring.
  3. `table_exists` asked sqlite_master 24 times per person page for a set
     that cannot change while a request is running.
"""
from __future__ import annotations

import difflib
import sqlite3

import pytest

from etl.db import _schema_key, table_exists
from etl.textnorm import fold_name
from web import analytics
from web.analytics import _FORE_LC, _shared_prefix


def _name_match_before(target: str, cand: str):
    """web/analytics.py::_name_match as it stood at 27f1205."""
    t, c = fold_name(target), fold_name(cand)
    if len(t) < 3 or len(c) < 3 or t == c or c in _FORE_LC:
        return None
    if t[0] != c[0]:
        return None
    ratio = difflib.SequenceMatcher(None, t, c).ratio()
    pre = _shared_prefix(t, c)
    if pre >= 3 or ratio >= 0.82:
        return max(ratio, pre / max(len(t), len(c)))
    return None


# Real medieval spellings, including every pair the docstrings name as a
# case that must keep working, plus the shapes that exercise the bound:
# equal lengths, wildly unequal lengths, and a shared prefix of exactly 3.
NAMES = [
    "Molis", "Molyns", "Molynes", "Mohun", "Notingham", "Nottingham",
    "Lacy", "Lascy", "Burgh", "Burgherssh", "Burghersh", "Bradenestoke",
    "Boun", "Bohun", "Bohoun", "Clare", "Claver", "Clarell",
    "Warenna", "Warenne", "Sauvage", "Salvagius", "Despenser", "Spenser",
    "Hakelutel", "Hakelittel", "Hakelatel", "Baddeshawe", "Badlesmere",
    "Abc", "Abd", "Ab", "A", "", "Beauchamp", "Bello Campo",
]


class TestTheNameMatchShortCircuitChangesNothing:

    @pytest.mark.parametrize("target", NAMES)
    def test_every_pair_scores_the_same(self, target):
        for cand in NAMES:
            assert analytics._name_match(target, cand) == \
                _name_match_before(target, cand), (target, cand)

    def test_the_pairs_the_docstring_promises(self):
        """_name_match exists to pair Molis/Molyns and Notingham/Nottingham
        while rejecting Molis/Lacy. Those are the claims in its docstring and
        they are worth asserting directly, not only via the sweep above."""
        assert analytics._name_match("Molis", "Molyns") is not None
        assert analytics._name_match("Notingham", "Nottingham") is not None
        assert analytics._name_match("Molis", "Lacy") is None

    def test_the_bound_is_an_inequality_not_a_guess(self):
        """The short-circuit rests on ratio() <= 2*min/(lt+lc). If difflib
        ever exceeded that, the optimisation would drop real matches -- so
        check the inequality itself, on the corpus's own name shapes."""
        for a in NAMES:
            for b in NAMES:
                t, c = fold_name(a), fold_name(b)
                if len(t) < 3 or len(c) < 3:
                    continue
                ratio = difflib.SequenceMatcher(None, t, c).ratio()
                bound = 2 * min(len(t), len(c)) / (len(t) + len(c))
                assert ratio <= bound + 1e-12, (a, b, ratio, bound)


class TestTheCandidateBucketsHoldEveryPossibleMatch:

    def _index(self, labels):
        """The shape family_label_index returns: rows with surname_key,
        label and n."""
        return [{"surname_key": f"k{i}", "label": lab, "n": 1}
                for i, lab in enumerate(labels) if lab]

    def test_the_bucket_never_drops_a_scoring_candidate(self):
        """A candidate outside the bucket must be one _name_match rejects.
        This is the whole safety argument, so it is checked against the
        candidate set rather than assumed from the letter rule."""
        rows = self._index(NAMES)
        for target in NAMES:
            bucket = {id(r) for r in
                      analytics._candidates_by_initial(rows, target)}
            for r in rows:
                if id(r) in bucket:
                    continue
                assert analytics._name_match(target, r["label"]) is None, \
                    (target, r["label"])

    def test_a_rebuilt_index_is_noticed(self):
        """The buckets are cached against the index's identity, so a new
        corpus -- or any caller passing a fresh fetch -- must not be served
        the old corpus's families."""
        first = self._index(["Molis", "Molyns"])
        assert len(analytics._candidates_by_initial(first, "Molis")) == 2
        second = self._index(["Burgh", "Burgherssh", "Bohun"])
        got = analytics._candidates_by_initial(second, "Burgh")
        assert {r["label"] for r in got} == {"Burgh", "Burgherssh", "Bohun"}

    def test_a_target_too_short_to_score_gets_nothing(self):
        rows = self._index(NAMES)
        for odd in ("", "a", "ab"):
            assert analytics._candidates_by_initial(rows, odd) == []


class TestTableExistsStaysCorrectWhileCached:

    def test_it_answers_both_ways_on_a_real_file(self, tmp_path):
        p = tmp_path / "c.db"
        c = sqlite3.connect(str(p))
        c.execute("CREATE TABLE alpha (id INTEGER)")
        c.commit()
        assert table_exists(c, "alpha")
        assert not table_exists(c, "beta")

    def test_a_table_created_after_a_miss_is_seen(self, tmp_path):
        """The trap a naive per-connection cache would fall into, and the
        reason the key carries SQLite's schema_version: the ETL creates a
        table and then asks whether it exists. A stale 'no' would silently
        skip the work."""
        p = tmp_path / "c.db"
        c = sqlite3.connect(str(p))
        c.execute("CREATE TABLE alpha (id INTEGER)")
        c.commit()
        assert not table_exists(c, "beta")
        c.execute("CREATE TABLE beta (id INTEGER)")
        c.commit()
        assert table_exists(c, "beta"), \
            "a table created after a negative lookup is invisible"

    def test_two_different_databases_do_not_share_an_answer(self, tmp_path):
        """Both halves of the key earn their place. Two freshly created
        databases report schema_version 0, so a cache keyed on the version
        alone would hand one corpus's tables to another -- and the test
        suite builds a fixture per test, so this is the ordinary case."""
        a, b = tmp_path / "a.db", tmp_path / "b.db"
        ca, cb = sqlite3.connect(str(a)), sqlite3.connect(str(b))
        ca.execute("CREATE TABLE only_in_a (id INTEGER)")
        cb.execute("CREATE TABLE only_in_b (id INTEGER)")
        ca.commit()
        cb.commit()
        assert table_exists(ca, "only_in_a")
        assert not table_exists(ca, "only_in_b")
        assert table_exists(cb, "only_in_b")
        assert not table_exists(cb, "only_in_a")
        # and back again, so it is not merely the last-writer answering
        assert table_exists(ca, "only_in_a")
        assert not table_exists(ca, "only_in_b")

    def test_an_in_memory_database_is_not_cached(self):
        """It has no path, so nothing tells it from the next one. Two of them
        must not share an answer, which means neither may be cached."""
        m1, m2 = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
        assert _schema_key(m1) is None
        m1.execute("CREATE TABLE here (id INTEGER)")
        m1.commit()
        assert table_exists(m1, "here")
        assert not table_exists(m2, "here")

    def test_the_web_helper_uses_the_shared_one(self):
        """web/spine.py kept its own copy of the sqlite_master lookup -- the
        'open-code this SQL a dozen ways' that etl.db.table_exists was
        written to end -- and called it 24 times per person page."""
        from pathlib import Path
        src = (Path(__file__).resolve().parents[1] / "spine.py").read_text()
        assert "type='table' AND name=?" not in src, \
            "spine.py is querying sqlite_master directly again"
        assert "table_exists(conn, table)" in src
