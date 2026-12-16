"""A materialized count is a count nobody will check again.

Everything a page derived per request could be wrong once and be seen to be
wrong; these tables are written once per build and then quoted for a week, so
the double-counting they exist to remove has to be pinned here rather than
noticed later. 92,327 of the corpus's 584,660 entries are a second scan of the
same printed writ, and every assertion below is a hand-computed number over a
corpus of five entries, one of which is such a scan.

The fixture, once, so the numbers below can be checked by eye:

  entry 1  patent  Edward I   1300-01-01 exact      London   pardon
  entry 2  patent  Edward I   1305-06-02 exact      London   pardon, grant
  entry 3  close   Edward II  1312-03-03 inferred   York     grant
  entry 4  patent  Edward II  (undated)  uncertain  --       --
  entry 5  patent  Edward I   1300-01-01 exact      London   pardon
           ... and entry 5 is a SECOND READING of entry 1.

  Adam     in entries 1, 2 and 5      Cecily     in entry 2
  Beatrice in entries 1 and 3         Dionisia   in entry 5 ONLY
"""
from __future__ import annotations

import json

from etl import precompute
from etl.db import connect

_SCHEMA = """
CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT, name TEXT);
CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT, name TEXT);
CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT,
  canonical_name TEXT, county TEXT);
CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT, canonical_name TEXT);
CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT, volume_id INTEGER,
  roll_type_id INTEGER, monarch_id INTEGER, entry_date TEXT,
  date_confidence TEXT, year INTEGER, location_id INTEGER, entry_text TEXT);
CREATE TABLE entry_persons (id INTEGER PRIMARY KEY, entry_id INTEGER,
  person_id INTEGER, UNIQUE (entry_id, person_id));
CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INTEGER,
  item_order INTEGER, item_type TEXT, UNIQUE (entry_id, item_order));

INSERT INTO monarchs VALUES (1, 'edw1', 'Edward I'), (2, 'edw2', 'Edward II');
INSERT INTO roll_types VALUES (1, 'patent', 'Patent Rolls'),
                              (2, 'close', 'Close Rolls');
INSERT INTO volumes VALUES (1, 'patent/edw1_vol1');
INSERT INTO locations VALUES (1, 'london', 'London', 'Middlesex'),
                             (2, 'york', 'York', 'Yorkshire');
INSERT INTO persons VALUES (1, 'adam', 'Adam'), (2, 'beatrice', 'Beatrice'),
                           (3, 'cecily', 'Cecily'), (4, 'dionisia', 'Dionisia');

INSERT INTO entries VALUES
 (1, 'e1', 1, 1, 1, '1300-01-01', 'exact',     1300, 1, 'Pardon to Adam.'),
 (2, 'e2', 1, 1, 1, '1305-06-02', 'exact',     1305, 1, 'Pardon. Grant.'),
 (3, 'e3', 1, 2, 2, '1312-03-03', 'inferred',  1312, 2, 'Grant to Beatrice.'),
 (4, 'e4', 1, 1, 2, NULL,         'uncertain', NULL, NULL, 'Illegible.'),
 (5, 'e5', 1, 1, 1, '1300-01-01', 'exact',     1300, 1, 'Pardon to Adam.');

INSERT INTO entry_items (entry_id, item_order, item_type) VALUES
 (1, 1, 'pardon'), (2, 1, 'pardon'), (2, 2, 'grant'), (3, 1, 'grant'),
 (5, 1, 'pardon');

INSERT INTO entry_persons (entry_id, person_id) VALUES
 (1, 1), (1, 2), (2, 1), (2, 3), (3, 2), (5, 1), (5, 4);
"""

# entry 5 is the second reading; entry 1 is the reading kept.
_REREADINGS = """
CREATE TABLE entry_rereadings (id INTEGER PRIMARY KEY, entry_id INTEGER,
  other_id INTEGER, UNIQUE (other_id));
INSERT INTO entry_rereadings (entry_id, other_id) VALUES (1, 5);
"""
_IDENTITY = """
CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY, stable_id TEXT,
  form TEXT, is_primary INTEGER NOT NULL DEFAULT 1, fingerprint TEXT);
"""


def _corpus(tmp_path, mode: str = "rereadings") -> str:
    """Build the fixture. `mode` chooses which duplicate-marking tables exist,
    because the pass has to be right on a corpus that has neither, either, or
    both, and they can disagree."""
    path = str(tmp_path / f"corpus_{mode}.db")
    conn = connect(path)
    conn.executescript(_SCHEMA)
    if mode in ("rereadings", "identity_silent", "identity_overrides"):
        conn.executescript(_REREADINGS)
    if mode in ("identity", "identity_silent", "identity_overrides"):
        conn.executescript(_IDENTITY)
        rows = [(i, f"s{i}", "pinned", 1, f"f{i}") for i in (1, 2, 3, 4)]
        if mode == "identity":
            rows.append((5, "s1", "pinned", 0, "f1"))     # identity says: dupe
        if mode == "identity_overrides":
            rows.append((5, "s5", "pinned", 1, "f5"))     # identity says: keep
        # identity_silent: no row for entry 5 at all
        conn.executemany("INSERT INTO entry_identity VALUES (?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


def _facets(conn) -> dict:
    out: dict[str, dict[str, int]] = {}
    for r in conn.execute("SELECT facet, value, n FROM facet_counts"):
        out.setdefault(r[0], {})[r[1]] = r[2]
    return out


def _person(conn, pid: int) -> dict:
    r = conn.execute("SELECT * FROM person_summary WHERE person_id = ?",
                     (pid,)).fetchone()
    d = dict(r) if r else {}
    for k in ("top_places", "top_types"):
        if k in d:
            d[k] = json.loads(d[k])
    return d


def _place(conn, lid: int) -> dict:
    r = conn.execute("SELECT * FROM place_summary WHERE location_id = ?",
                     (lid,)).fetchone()
    d = dict(r) if r else {}
    if "top_types" in d:
        d["top_types"] = json.loads(d["top_types"])
    return d


# --- facet counts -----------------------------------------------------------

def test_facet_counts_exclude_the_second_reading(tmp_path):
    """The whole reason for the table. Every one of these numbers would be one
    higher if entry 5 were counted."""
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    conn = connect(path)
    f = _facets(conn)
    assert f["monarch"] == {"edw1": 2, "edw2": 2}
    assert f["roll_type"] == {"patent": 3, "close": 1}
    assert f["date_confidence"] == {"exact": 2, "inferred": 1, "uncertain": 1}
    assert f["county"] == {"Middlesex": 2, "Yorkshire": 1}
    assert f["decade"] == {"1300": 2, "1310": 1}
    # An act-type facet filters DOCUMENTS, so its count is documents: entry 2
    # enrols a pardon and a grant and is counted once under each.
    assert f["item_type"] == {"pardon": 2, "grant": 2}


def test_every_facet_dimension_is_built_and_labelled(tmp_path):
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    conn = connect(path)
    assert set(_facets(conn)) == set(precompute.FACETS)
    labels = {(r[0], r[1]): r[2] for r in
              conn.execute("SELECT facet, value, label FROM facet_counts")}
    assert labels[("monarch", "edw1")] == "Edward I"
    assert labels[("roll_type", "close")] == "Close Rolls"
    assert labels[("item_type", "pardon")] == "Pardon"   # etl.itemtypes vocab
    assert labels[("decade", "1300")] == "1300s"
    assert labels[("county", "Middlesex")] == "Middlesex"


# --- person summary ---------------------------------------------------------

def test_person_summary_matches_hand_computed_values(tmp_path):
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    conn = connect(path)

    adam = _person(conn, 1)          # entries 1 and 2 (5 is the second reading)
    assert adam["n_entries"] == 2
    assert adam["n_acts"] == 3       # one act in entry 1, two in entry 2
    assert adam["date_min"] == "1300-01-01"
    assert adam["date_max"] == "1305-06-02"
    assert adam["top_places"] == [[1, 2]]                 # London, twice
    assert adam["top_types"] == [["pardon", 2], ["grant", 1]]
    assert adam["n_companions"] == 2   # Beatrice in 1, Cecily in 2 — NOT
    #                                    Dionisia, who is only in entry 5

    beatrice = _person(conn, 2)      # entries 1 and 3
    assert beatrice["n_entries"] == 2
    assert beatrice["n_acts"] == 2
    assert beatrice["date_min"] == "1300-01-01"
    assert beatrice["date_max"] == "1312-03-03"
    assert beatrice["top_places"] == [[1, 1], [2, 1]]
    assert beatrice["n_companions"] == 1                  # Adam, in entry 1

    cecily = _person(conn, 3)        # entry 2 only
    assert cecily["n_entries"] == 1
    assert cecily["n_acts"] == 2
    assert cecily["date_min"] == cecily["date_max"] == "1305-06-02"
    assert cecily["n_companions"] == 1


def test_a_person_named_only_in_a_second_reading_gets_a_row_of_zeros(tmp_path):
    """Dionisia is named once, in the scan the corpus does not count. She still
    has a record and a page, so she has a row: a missing row is a hole every
    caller has to remember, and the one that forgets prints a crash."""
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    conn = connect(path)
    d = _person(conn, 4)
    assert d and d["n_entries"] == 0 and d["n_acts"] == 0
    assert d["date_min"] is None and d["date_max"] is None
    assert d["top_places"] == [] and d["top_types"] == []
    assert d["n_companions"] == 0
    assert conn.execute("SELECT COUNT(*) FROM person_summary").fetchone()[0] == 4


# --- place summary ----------------------------------------------------------

def test_place_summary_matches_hand_computed_values(tmp_path):
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    conn = connect(path)

    london = _place(conn, 1)         # entries 1 and 2, not 5
    assert london["n_entries"] == 2
    assert london["date_min"] == "1300-01-01"
    assert london["date_max"] == "1305-06-02"
    assert london["top_types"] == [["pardon", 2], ["grant", 1]]
    assert london["n_people"] == 3   # Adam, Beatrice, Cecily — not Dionisia

    york = _place(conn, 2)
    assert york["n_entries"] == 1
    assert york["top_types"] == [["grant", 1]]
    assert york["n_people"] == 1


# --- which table gets to say what is a duplicate ----------------------------

def test_entry_identity_alone_excludes_the_duplicate(tmp_path):
    """No entry_rereadings at all: is_primary carries the whole verdict."""
    path = _corpus(tmp_path, "identity")
    precompute.run(path, quiet=True)
    conn = connect(path)
    assert _facets(conn)["monarch"] == {"edw1": 2, "edw2": 2}
    assert _person(conn, 1)["n_entries"] == 2


def test_the_pairs_answer_where_entry_identity_is_silent(tmp_path):
    """A half-built entry_identity must not readmit the duplicates it has not
    reached. Entry 5 has no identity row; entry_rereadings names it, and that
    is enough."""
    path = _corpus(tmp_path, "identity_silent")
    precompute.run(path, quiet=True)
    conn = connect(path)
    assert _facets(conn)["monarch"]["edw1"] == 2
    assert _place(conn, 1)["n_entries"] == 2


def test_entry_identity_outranks_the_pairs_when_they_disagree(tmp_path):
    """The stated precedence, made visible: identity_overrides marks entry 5
    primary while the pairs still call it a second reading, and identity wins.
    If this ever flips, the counts move under every page at once."""
    path = _corpus(tmp_path, "identity_overrides")
    precompute.run(path, quiet=True)
    conn = connect(path)
    assert _facets(conn)["monarch"]["edw1"] == 3
    assert _person(conn, 1)["n_entries"] == 3


def test_a_corpus_with_neither_table_still_builds(tmp_path):
    """Older corpora, and the fixture DBs the web tests run on, have neither
    table. Counting everything is the only honest answer available then —
    refusing to count would be worse than the gap."""
    path = _corpus(tmp_path, "bare")
    conn0 = connect(path)
    assert not conn0.execute(
        "SELECT 1 FROM sqlite_master WHERE name IN ('entry_rereadings',"
        " 'entry_identity')").fetchall()
    conn0.close()
    out = precompute.run(path, quiet=True)
    # `canonical_entries` joined this pass when the predicate every counting
    # query ANDs in stopped being recomputed per statement and started being
    # written into entries.is_canonical (etl/canonical.py says why: 592 ms of
    # SQL on a median person page became 20 ms). On a corpus with neither
    # marker table every entry is canonical, which is the same "count
    # everything" answer this test is about.
    # And `one_pass_index` joined it when the index holding that column
    # did (etl.precompute.ONE_PASS_INDEX, 2026-11-07): 1 says it was written.
    # And the first request's two answers (WHOLE_NAMES, 2026-11-07): nobody
    # here is filed under half a Latin compound and the corpus holds no
    # word_vocab, so both are 0, which is the live computation's answer too.
    # And the persons' folds (PERSON_FOLDS, 2026-11-07): the corpus holds no
    # person_variants, which the person match joins, so no table is written
    # and the search folds every candidate itself.
    # And the subjects' counts (SUBJECT_FACTS, 2026-12-12): the corpus holds
    # no entry_tag, so no table is written and a subject page counts live.
    assert out == {"facet_counts": 13, "person_summary": 4,
                   "place_summary": 2, "canonical_entries": 5,
                   "one_pass_index": 1, "whole_names": 0,
                   "vocab_characters": 0, "person_folds": 0,
                   "subject_facts": 0}
    conn = connect(path)
    f = _facets(conn)
    assert f["monarch"] == {"edw1": 3, "edw2": 2}
    assert f["item_type"] == {"pardon": 3, "grant": 2}
    assert _person(conn, 1)["n_entries"] == 3
    assert _person(conn, 4)["n_entries"] == 1       # Dionisia is now counted
    assert _person(conn, 1)["n_companions"] == 3    # ... and is a companion
    assert _place(conn, 1)["n_entries"] == 3


# --- rebuild semantics ------------------------------------------------------

def _dump(conn) -> dict:
    return {t: conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
            for t in ("facet_counts", "person_summary", "place_summary")}


def test_rebuilding_is_idempotent(tmp_path):
    """Delete-then-insert, so a second run is the same corpus and not a corpus
    counted twice — the failure mode a materialized table invites."""
    path = _corpus(tmp_path)
    first = precompute.run(path, quiet=True)
    conn = connect(path)
    before = _dump(conn)
    conn.close()
    second = precompute.run(path, quiet=True)
    conn = connect(path)
    assert first == second
    after = _dump(conn)
    for table in before:
        assert [tuple(r) for r in before[table]] == \
               [tuple(r) for r in after[table]], table
    assert conn.execute("SELECT COUNT(*) FROM person_summary").fetchone()[0] == 4


def test_a_rebuild_follows_the_data_when_it_changes(tmp_path):
    """The other half of idempotence: re-running must not merely repeat itself,
    it must re-read. A stale count is the bug this pass can create."""
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    conn = connect(path)
    conn.execute("DELETE FROM entries WHERE id = 3")
    conn.execute("DELETE FROM entry_persons WHERE entry_id = 3")
    conn.execute("DELETE FROM entry_items WHERE entry_id = 3")
    conn.commit()
    conn.close()
    precompute.run(path, quiet=True)
    conn = connect(path)
    assert _facets(conn)["monarch"] == {"edw1": 2, "edw2": 1}
    assert "Yorkshire" not in _facets(conn)["county"]
    assert _place(conn, 2)["n_entries"] == 0
    assert _person(conn, 2)["n_entries"] == 1


def test_only_rebuilds_the_tables_named(tmp_path):
    """`facets` writes the subjects' counts too: a date write's companions
    run it, and the subjects' years move with the dates (SUBJECT_FACTS). And
    the place summary, whose span a place page prints (2026-12-15: 18 place
    rows stood stale on the served corpus behind the date writes' companions;
    etl/tests/test_the_summaries_are_current.py)."""
    path = _corpus(tmp_path)
    assert set(precompute.run(path, only="facets", quiet=True)) == \
        {"facet_counts", "subject_facts", "place_summary"}
    conn = connect(path)
    assert conn.execute("SELECT COUNT(*) FROM facet_counts").fetchone()[0] > 0
    assert conn.execute("SELECT COUNT(*) FROM person_summary").fetchone()[0] == 0
    conn.close()
    assert set(precompute.run(path, only="persons", quiet=True)) == \
        {"person_summary"}
    conn = connect(path)
    assert conn.execute("SELECT COUNT(*) FROM person_summary").fetchone()[0] == 4
    # written by `--only facets` above, and not again by `--only persons`
    assert conn.execute("SELECT COUNT(*) FROM place_summary").fetchone()[0] == 2


def test_only_index_on_a_corpus_without_the_flag_is_an_error(tmp_path):
    """Asked for by name, an index not written is a failure, not a log line
    `--quiet` hides."""
    path = _corpus(tmp_path)
    assert precompute.main([path, "--only", "index", "--quiet"]) == 1
    assert precompute.main([path, "--quiet"]) == 0
    assert precompute.main([path, "--only", "index", "--quiet"]) == 0


def test_the_cli_builds_the_tables(tmp_path):
    path = _corpus(tmp_path)
    assert precompute.main([path, "--quiet"]) == 0
    conn = connect(path)
    assert conn.execute("SELECT COUNT(*) FROM facet_counts").fetchone()[0] == 13
    # and stamps when it was taken, so a stale table can be told from a fresh
    # one without recomputing the thing this pass exists to avoid recomputing
    assert conn.execute("SELECT value FROM meta WHERE key ="
                        " 'precompute_built_at'").fetchone()[0]
