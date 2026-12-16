"""The first request a worker serves reads two small tables, not the corpus.

On the VPS, after every deploy or restart, the first reader of each worker
waited 5.8 to 6.5 s for two answers no request could change: the names the
site shows for men filed under half a Latin compound (web.people.whole_names,
a scan of all 285,423 persons with twenty LIKEs a row, 3.7 to 5.5 s there,
2.7 s on the laptop) and the characters too rare in the vocabulary to be
anything but a misread (web.suggest._scanner_characters, every row of
word_vocab, 1.0 to 2.1 s there). Both are functions of the corpus file, so
etl.precompute now writes them at build time and the web reads them back.

What these tests hold:

* the tables say exactly what the live computation says;
* the web reads them, and does not compute, where they are;
* a table built from another list of Latin heads is not read, because the
  heads are a tracked file and not the corpus;
* a corpus without them still answers, live, as before;
* etl.verify fails a table the corpus has moved past.
"""
from __future__ import annotations

import shutil
import sqlite3

import pytest

from etl import latinheads, precompute
from etl.db import connect
from etl.nameparts import LATIN_SURNAME_HEADS
from web.tests.test_true_claims import _fixture_with_a_half_named_man


@pytest.fixture()
def corpus(db_path, tmp_path):
    p = tmp_path / "first.db"
    shutil.copy(db_path, p)
    _fixture_with_a_half_named_man(p).close()
    return p


def _web_whole_names(path):
    from web import people
    people._whole_cache.clear()
    conn = connect(str(path), readonly=True)
    try:
        return people.whole_names(conn)
    finally:
        conn.close()


def _live(path):
    conn = connect(str(path), readonly=True)
    try:
        return latinheads.whole_names(conn, LATIN_SURNAME_HEADS)
    finally:
        conn.close()


def test_the_fixture_has_a_man_to_restore(corpus):
    """Without one, every equality below would compare two empty answers."""
    live = _live(corpus)
    assert live["people"][900] == "Roger de Mortimer"
    assert live["names"]["Roger de Mortuo"] == "Roger de Mortimer"
    assert live["families"]["mort"] == "Mortimer"


def test_precompute_writes_the_whole_names_the_web_would_compute(corpus):
    live = _live(corpus)
    out = precompute.run(str(corpus), only="names", quiet=True)
    n = sum(len(v) for v in live.values())
    assert out["whole_names"] == n > 0
    conn = connect(str(corpus), readonly=True)
    try:
        assert precompute.read_whole_names(conn, LATIN_SURNAME_HEADS) == live
    finally:
        conn.close()


def test_the_web_reads_the_table_and_does_not_compute(corpus, monkeypatch):
    live = _live(corpus)
    precompute.run(str(corpus), only="names", quiet=True)

    def no_scan(*a, **k):
        raise AssertionError("the web scanned persons with the table there")
    monkeypatch.setattr(latinheads, "whole_names", no_scan)
    assert _web_whole_names(corpus) == live


def test_person_ids_come_back_as_ints(corpus):
    """The web asks `people[pid]` with an int; a TEXT key would miss."""
    precompute.run(str(corpus), only="names", quiet=True)
    got = _web_whole_names(corpus)
    assert got["people"] and all(isinstance(k, int) for k in got["people"])


def test_a_table_built_from_other_heads_is_not_read(corpus, monkeypatch):
    """The heads are data/aalt/latin_heads.csv, read when the code loads, so
    a curator's verdict can move them without the corpus moving at all."""
    precompute.run(str(corpus), only="names", quiet=True)
    conn = sqlite3.connect(str(corpus))
    conn.execute("UPDATE meta SET value = '[\"mortuo\"]'"
                 " WHERE key = ?", (precompute.WHOLE_NAMES_HEADS,))
    conn.commit()
    conn.close()
    expected = _live(corpus)         # before the count: it calls it too
    calls = []
    real = latinheads.whole_names

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)
    monkeypatch.setattr(latinheads, "whole_names", counted)
    assert _web_whole_names(corpus) == expected
    assert calls, "a table built from other heads was read"


def test_a_table_it_cannot_read_is_computed_live_not_raised(corpus):
    """Every page reads this map, so a row it cannot parse must cost the
    page its speed, not the reader the page."""
    precompute.run(str(corpus), only="names", quiet=True)
    conn = sqlite3.connect(str(corpus))
    conn.execute("INSERT INTO whole_names (kind, key, value)"
                 " VALUES ('people', 'Roger', 'Roger de Mortimer')")
    conn.commit()
    conn.close()
    assert _web_whole_names(corpus) == _live(corpus)


def test_the_two_answers_leave_the_counts_stamp_alone(corpus):
    """`precompute_built_at` dates the counts; a run writing only these two
    has counted nothing, and must not say it has."""
    conn = sqlite3.connect(str(corpus))
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,"
                 " value TEXT)")
    conn.execute("INSERT OR REPLACE INTO meta VALUES"
                 " ('precompute_built_at', 'then')")
    conn.commit()
    conn.close()
    for only in ("names", "characters"):
        precompute.run(str(corpus), only=only, quiet=True)
    conn = sqlite3.connect(str(corpus))
    try:
        assert conn.execute("SELECT value FROM meta WHERE key ="
                            " 'precompute_built_at'").fetchone() == ("then",)
    finally:
        conn.close()


def test_a_corpus_without_the_table_computes_live(corpus, monkeypatch):
    calls = []
    real = latinheads.whole_names

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)
    monkeypatch.setattr(latinheads, "whole_names", counted)
    got = _web_whole_names(corpus)
    assert calls and got["people"][900] == "Roger de Mortimer"


def test_the_gate_fails_a_table_the_corpus_has_moved_past(corpus):
    from etl import verify

    def lines():
        db = connect(str(corpus))
        try:
            ck = verify.Checks()
            verify.check_the_first_request_tables_are_current(db, ck)
            return {name: status for status, name, _ in ck.results}
        finally:
            db.close()

    name = "the whole-name table is the corpus's"
    assert lines()[name] == verify.WARN          # not written yet
    precompute.run(str(corpus), only="names", quiet=True)
    assert lines()[name] == verify.PASS
    conn = sqlite3.connect(str(corpus))
    conn.execute("UPDATE persons SET display_name = 'Roger de Mortuo Mari'"
                 " WHERE id = 900")
    conn.commit()
    conn.close()
    assert lines()[name] == verify.FAIL


# --- the characters a word holding one is a misread ----------------------

def _add_a_misread(path):
    """One word spelt with a letter the corpus barely uses, beside enough
    ordinary letters for it to be rare: in a five-entry vocabulary every
    letter is common, and the census would find nothing to compare."""
    conn = sqlite3.connect(str(path))
    conn.executemany("INSERT OR REPLACE INTO word_vocab (word, freq, skeleton)"
                     " VALUES (?, ?, ?)",
                     [("mortuü", 1, "mrt"), ("westminster", 100000, "wstmnstr")])
    conn.commit()
    conn.close()

def test_the_vocabulary_has_a_rare_character(corpus):
    from web import suggest
    _add_a_misread(corpus)
    suggest._scanner_characters.cache_clear()
    assert "ü" in suggest._scanner_characters(str(corpus))


def test_precompute_writes_the_census_the_web_would_count(corpus, monkeypatch):
    from web import suggest
    _add_a_misread(corpus)
    suggest._scanner_characters.cache_clear()
    live = suggest._scanner_characters(str(corpus))
    out = precompute.run(str(corpus), only="characters", quiet=True)
    assert out["vocab_characters"] > 0
    db = connect(str(corpus), readonly=True)
    try:
        assert precompute.read_vocab_characters(db) == \
            precompute.character_census(db)
    finally:
        db.close()

    def no_scan(*a, **k):
        raise AssertionError("the web read all of word_vocab with the"
                             " census there")
    monkeypatch.setattr(precompute, "character_census", no_scan)
    suggest._scanner_characters.cache_clear()
    assert suggest._scanner_characters(str(corpus)) == live
    suggest._scanner_characters.cache_clear()


def test_the_gate_fails_a_census_the_vocabulary_has_moved_past(corpus):
    from etl import verify
    name = "the character census is the vocabulary's"

    def status():
        db = connect(str(corpus))
        try:
            ck = verify.Checks()
            verify.check_the_first_request_tables_are_current(db, ck)
            return {n: s for s, n, _ in ck.results}[name]
        finally:
            db.close()

    assert status() == verify.WARN
    precompute.run(str(corpus), only="characters", quiet=True)
    assert status() == verify.PASS
    conn = sqlite3.connect(str(corpus))
    conn.execute("INSERT INTO word_vocab (word, freq, skeleton)"
                 " VALUES ('zzzq', 5, 'zzq')")
    conn.commit()
    conn.close()
    assert status() == verify.FAIL


def test_a_name_table_that_raises_is_computed_live(corpus, monkeypatch):
    """Every page calls this; a table that raises must cost the page its
    speed, not the reader the page."""
    expected = _live(corpus)
    precompute.run(str(corpus), only="names", quiet=True)

    def raises(*a, **k):
        raise sqlite3.OperationalError("no such column: kind")
    monkeypatch.setattr(precompute, "read_whole_names", raises)
    assert _web_whole_names(corpus) == expected


def test_a_census_that_raises_is_counted_live(corpus, monkeypatch):
    """Not taken for a census with no rare letter, which would switch the
    search box's debris filter off without a word."""
    from web import suggest
    _add_a_misread(corpus)
    suggest._scanner_characters.cache_clear()
    live = suggest._scanner_characters(str(corpus))
    assert "ü" in live
    precompute.run(str(corpus), only="characters", quiet=True)

    def raises(*a, **k):
        raise sqlite3.OperationalError("no such column: weight")
    monkeypatch.setattr(precompute, "read_vocab_characters", raises)
    suggest._scanner_characters.cache_clear()
    assert suggest._scanner_characters(str(corpus)) == live
    suggest._scanner_characters.cache_clear()


def _gate(path):
    from etl import verify
    db = connect(str(path))
    try:
        ck = verify.Checks()
        verify.check_the_first_request_tables_are_current(db, ck)
        return {n: s for s, n, _ in ck.results}
    finally:
        db.close()


@pytest.mark.parametrize("kind", ["people", "families", "names"])
def test_the_gate_compares_every_kind(corpus, kind):
    """web.people reads `families` and `names`; a gate that compared one
    kind would pass a table whose other kinds had drifted."""
    from etl import verify
    precompute.run(str(corpus), only="names", quiet=True)
    conn = sqlite3.connect(str(corpus))
    n = conn.execute("UPDATE whole_names SET value = value || ' (stale)'"
                     " WHERE rowid = (SELECT rowid FROM whole_names"
                     " WHERE kind = ? LIMIT 1)", (kind,)).rowcount
    conn.commit()
    conn.close()
    assert n == 1, f"the fixture holds no {kind} row to drift"
    assert _gate(corpus)["the whole-name table is the corpus's"] == verify.FAIL


def test_the_census_gate_compares_weights_not_only_letters(corpus):
    from etl import verify
    _add_a_misread(corpus)
    precompute.run(str(corpus), only="characters", quiet=True)
    conn = sqlite3.connect(str(corpus))
    conn.execute("UPDATE vocab_characters SET weight = weight + 1"
                 " WHERE ch = 'w'")
    conn.commit()
    conn.close()
    assert _gate(corpus)["the character census is the vocabulary's"] == \
        verify.FAIL


def test_asked_by_name_and_writing_nothing_fails(tmp_path):
    """The step-6 review's finding for `--only index`, here too."""
    empty = tmp_path / "empty.db"
    sqlite3.connect(str(empty)).close()
    assert precompute.main([str(empty), "--only", "names", "--quiet"]) == 1
    assert precompute.main([str(empty), "--only", "characters",
                            "--quiet"]) == 1


def test_only_names_both_new_tables():
    assert "names" in precompute.ONLY and "characters" in precompute.ONLY
