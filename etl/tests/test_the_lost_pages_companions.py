"""The lost pages' companions read only the rows the write added.

On 2026-12-15, measured on an APFS clone of the served corpus holding the 63
acts `etl.lostpages --apply` adds to Calendar of Patent Rolls, Richard II,
vol. 3 and Henry VI vol. 4, `etl.people --link-volumes` linked every entry
of the two volumes, not the 63: 505 links, 335 of them to the 8,216 served
entries of those volumes whose names the whole people layer had judged
otherwise, and 178 persons minted, most for served entries
(docs/review/2026-12-15-the-lost-pages-companions.md). A companion of an
insert into a served volume must be told which rows are new.

`--link-entries CSV` names them by slug, read from a ledger's `slug`
column, only its `acted` rows where it has a `status` column: the lost
pages' own row ledger, `data/aalt/lost_page_rows.csv`, is such a file.
"""
import csv
import sqlite3

import pytest

from etl import cli, people


def _ledger(path, rows, status=True):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["slug", "status"] if status else ["slug"])
        for r in rows:
            w.writerow(r if status else [r[0]])
    return str(path)


def test_the_slugs_are_the_acted_rows_of_a_ledger(tmp_path):
    p = _ledger(tmp_path / "rows.csv", [("a-1", "acted"), ("a-2", "reverted"),
                                        ("a-3", "acted"), ("a-1", "acted")])
    assert cli.slugs_from(p) == ["a-1", "a-3"]


def test_a_list_with_no_status_names_every_row(tmp_path):
    p = _ledger(tmp_path / "rows.csv", [("a-1", ""), ("a-2", "")],
                status=False)
    assert cli.slugs_from(p) == ["a-1", "a-2"]


def test_a_file_with_no_slug_column_is_refused(tmp_path):
    p = tmp_path / "rows.csv"
    p.write_text("id,status\n1,acted\n", encoding="utf-8")
    with pytest.raises(ValueError, match="slug"):
        cli.slugs_from(str(p))


def test_a_ledger_naming_no_row_is_refused(tmp_path):
    p = _ledger(tmp_path / "rows.csv", [("a-1", "reverted")])
    with pytest.raises(ValueError, match="names no"):
        cli.slugs_from(p)


def test_a_slug_the_corpus_does_not_hold_is_refused():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT)")
    conn.executemany("INSERT INTO entries VALUES (?, ?)", [(1, "a-1"),
                                                            (2, "a-2")])
    assert cli.entry_ids_for(conn, ["a-2", "a-1"]) == [2, 1]
    with pytest.raises(ValueError, match="a-9"):
        cli.entry_ids_for(conn, ["a-1", "a-9"])


# --- the people link -----------------------------------------------------

SERVED = [
    (1, 1, "patent-held-1", "Pardon to John de Sandale for a death."),
    # the same volume as the new rows, judged by the whole people layer:
    # its name has no record, and the whole layer chose to mint none
    (2, 2, "patent-new-1", "Grant to Walter Stakford of a messuage."),
]
NEW = [
    (3, 2, "patent-new-1a", "Grant to John de Sandale of the manor of Penbeher."),
    (4, 2, "patent-new-1b", "Protection for William Commartyn, going beyond seas."),
]


def _people_corpus(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
        CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,
                              slug TEXT UNIQUE, entry_text TEXT);
        CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,
            canonical_name TEXT NOT NULL, display_name TEXT, status TEXT,
            notes TEXT, entry_count INTEGER DEFAULT 0, forename TEXT,
            surname TEXT, surname_key TEXT, name_inferred INTEGER,
            odnb_url TEXT, wikidata_url TEXT, auto_created INTEGER);
        CREATE TABLE person_variants (id INTEGER PRIMARY KEY,
            person_id INTEGER NOT NULL, variant_name TEXT NOT NULL,
            frequency INTEGER DEFAULT 1, UNIQUE(person_id, variant_name));
        CREATE TABLE entry_persons (id INTEGER PRIMARY KEY,
            entry_id INTEGER NOT NULL, person_id INTEGER NOT NULL,
            confidence REAL, method TEXT, UNIQUE(entry_id, person_id));
        INSERT INTO volumes VALUES (1, 'patent/held'), (2, 'patent/new');
    """)
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?)", SERVED + NEW)
    conn.execute(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count, forename, surname, surname_key)"
        " VALUES (7, 'john-de-sandale', 'John de Sandale', 'John de Sandale',"
        " 'confirmed', 1, 'John', 'Sandale', 'sndl')")
    conn.execute("INSERT INTO entry_persons (entry_id, person_id, confidence,"
                 " method) VALUES (1, 7, 1.0, 'manual')")
    conn.commit()
    conn.close()


def _links(path):
    conn = sqlite3.connect(path)
    got = sorted(conn.execute("SELECT entry_id, person_id FROM entry_persons"))
    conn.close()
    return got


def test_the_people_link_reads_only_the_named_entries(tmp_path):
    db = str(tmp_path / "c.db")
    _people_corpus(db)
    rows = _ledger(tmp_path / "rows.csv", [("patent-new-1a", "acted"),
                                           ("patent-new-1b", "acted")])
    assert people.main([db, "--link-entries", rows, "--quiet"]) == 0
    links = _links(db)
    assert (1, 7) in links and (3, 7) in links    # a held name, linked
    assert any(e == 4 for e, _ in links)          # a new name, minted
    assert not any(e == 2 for e, _ in links)      # the served row, untouched
    conn = sqlite3.connect(db)
    names = [n for (n,) in conn.execute("SELECT canonical_name FROM persons")]
    conn.close()
    assert not any("Stakford" in n for n in names)


def test_the_volume_link_reads_the_whole_volume(tmp_path):
    """What the lost pages cannot use: the served row of the same volume is
    read and linked too (the measured 335)."""
    db = str(tmp_path / "c.db")
    _people_corpus(db)
    assert people.main([db, "--link-volumes", "patent/new", "--quiet"]) == 0
    assert any(e == 2 for e, _ in _links(db))


def test_link_entries_naming_a_slug_the_corpus_lacks_writes_nothing(tmp_path):
    db = str(tmp_path / "c.db")
    _people_corpus(db)
    rows = _ledger(tmp_path / "rows.csv", [("patent-new-1a", "acted"),
                                           ("patent-gone-9", "acted")])
    assert people.main([db, "--link-entries", rows, "--quiet"]) == 2
    assert _links(db) == [(1, 7)]


def test_link_entries_runs_alone(tmp_path, capsys):
    db = str(tmp_path / "c.db")
    _people_corpus(db)
    rows = _ledger(tmp_path / "rows.csv", [("patent-new-1a", "acted")])
    with pytest.raises(SystemExit):
        people.main([db, "--link-entries", rows, "--link-volumes",
                     "patent/new"])
    assert _links(db) == [(1, 7)]


# --- the place link ------------------------------------------------------
#
# The whole link pass (`etl.placelink <db> --apply`) decides every entry with
# a written place, recounts every location, rewrites every variant's
# frequency and drops every empty ungrounded location, so on the served
# corpus it moves rows no insert asked it to (2026-10-08: 866 links and 98
# places dropped on a clone). `only=` decides the named entries alone, by the
# same corpus-wide rules, and touches nothing else.

from etl import placelink                                  # noqa: E402
from etl.placelink import link_places                      # noqa: E402


@pytest.fixture()
def no_tracked_place_ledgers(tmp_path, monkeypatch):
    for name in ("RELINK_LEDGER", "PLACE_LEDGER", "LEFT_LEDGER",
                 "PLACED_LEDGER"):
        monkeypatch.setattr(placelink, name, str(tmp_path / f"{name}.csv"))


class Gaz:
    def __init__(self, names):
        self.by_key = {n: {"county": "Kent", "lat": 51.0, "lon": 1.0,
                           "confidence": "high"} for n in names}

    def lookup(self, canonical_name, raw=None):
        return self.by_key.get((canonical_name or "").lower())


def _places_corpus(path=":memory:"):
    c = sqlite3.connect(path)
    c.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " raw_location_text TEXT, location_id INTEGER);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT, county TEXT, latitude REAL, longitude REAL,"
        " geocoding_source TEXT, geocoding_confidence REAL,"
        " entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER, variant_name TEXT, frequency INTEGER,"
        " UNIQUE(location_id, variant_name));")
    c.execute("INSERT INTO locations VALUES (1, 'westminster', 'Westminster',"
              " 'Middlesex', 51.5, -0.13, 'os_gazetteer', 0.9, 100)")
    # debris the whole pass drops: no entries, no point, no curator
    c.execute("INSERT INTO locations VALUES (2, 'john-westminster',"
              " 'John Westminster', NULL, NULL, NULL, 'none', 0.0, 0)")
    c.execute("INSERT INTO location_variants (location_id, variant_name,"
              " frequency) VALUES (1, 'Westminster', 100)")
    c.executemany("INSERT INTO entries VALUES (?, ?, 'Westminster', 1)",
                  [(i, f"held-{i}") for i in range(1, 101)])
    c.executemany("INSERT INTO entries VALUES (?, ?, ?, NULL)", [
        (201, "new-1", "Westminster"),
        (202, "new-2", "Weatminster"),
        (203, "new-3", "Kempsey"),
        (301, "served-nowhere", "Westminster"),   # served, linked nowhere
    ])
    c.commit()
    return c


def _loc(c, eid):
    return c.execute("SELECT location_id FROM entries WHERE id = ?",
                     (eid,)).fetchone()[0]


def test_the_narrow_link_links_only_the_named_entries(no_tracked_place_ledgers):
    c = _places_corpus()
    got = link_places(c, Gaz(["westminster", "kempsey"]), apply=True,
                      quiet=True, only={201, 202, 203})
    assert _loc(c, 201) == 1
    assert _loc(c, 202) == 1                    # the corpus folds it, as whole
    kempsey = c.execute("SELECT id, entry_count, latitude FROM locations"
                        " WHERE canonical_name = 'Kempsey'").fetchone()
    assert kempsey is not None and kempsey[1] == 1 and kempsey[2] == 51.0
    assert _loc(c, 203) == kempsey[0]
    assert _loc(c, 301) is None                 # not named: left as it was
    assert got["linked"] == 3


def test_the_narrow_link_drops_and_recounts_nothing_else(
        no_tracked_place_ledgers):
    c = _places_corpus()
    c.execute("UPDATE locations SET entry_count = 90 WHERE id = 1")  # stale
    link_places(c, Gaz(["westminster", "kempsey"]), apply=True, quiet=True,
                only={201, 202})
    assert c.execute("SELECT COUNT(*) FROM locations WHERE id = 2"
                     ).fetchone()[0] == 1           # the debris stands
    # a stale count stays as stale as it was, plus the links added
    assert c.execute("SELECT entry_count FROM locations WHERE id = 1"
                     ).fetchone()[0] == 92
    freq = dict(c.execute("SELECT variant_name, frequency FROM"
                          " location_variants WHERE location_id = 1"))
    assert freq["Westminster"] == 101 and freq["Weatminster"] == 1


def test_the_narrow_link_again_writes_nothing(no_tracked_place_ledgers):
    c = _places_corpus()
    gaz = Gaz(["westminster", "kempsey"])
    link_places(c, gaz, apply=True, quiet=True, only={201, 202, 203})
    before = [list(c.execute(f"SELECT * FROM {t} ORDER BY id"))
              for t in ("entries", "locations", "location_variants")]
    got = link_places(c, gaz, apply=True, quiet=True, only={201, 202, 203})
    assert got["linked"] == 0
    assert [list(c.execute(f"SELECT * FROM {t} ORDER BY id"))
            for t in ("entries", "locations", "location_variants")] == before


def test_a_named_entry_already_linked_is_left_where_it_is(
        no_tracked_place_ledgers):
    c = _places_corpus()
    c.execute("UPDATE entries SET location_id = 2 WHERE id = 201")
    link_places(c, Gaz(["westminster"]), apply=True, quiet=True, only={201})
    assert _loc(c, 201) == 2


def test_the_whole_link_pass_moves_the_served_rows_too(
        no_tracked_place_ledgers):
    """What the insert cannot use: the served entry linked nowhere is linked
    and the debris dropped."""
    c = _places_corpus()
    link_places(c, Gaz(["westminster", "kempsey"]), apply=True, quiet=True)
    assert _loc(c, 301) == 1
    assert c.execute("SELECT COUNT(*) FROM locations WHERE id = 2"
                     ).fetchone()[0] == 0


def test_only_entries_from_the_command_line(tmp_path, no_tracked_place_ledgers):
    db = str(tmp_path / "p.db")
    _places_corpus(db).close()
    rows = _ledger(tmp_path / "rows.csv", [("new-1", "acted")])
    assert placelink.main([db, "--only-entries", rows, "--apply"]) == 0
    c = sqlite3.connect(db)
    assert _loc(c, 201) == 1 and _loc(c, 301) is None


def test_only_entries_beside_a_relink_is_refused(tmp_path,
                                                no_tracked_place_ledgers):
    db = str(tmp_path / "p.db")
    _places_corpus(db).close()
    rows = _ledger(tmp_path / "rows.csv", [("new-1", "acted")])
    assert placelink.main([db, "--only-entries", rows, "--relink",
                           "Westminster", "--to", "1", "--because", "x"]) == 2
    c = sqlite3.connect(db)
    assert _loc(c, 201) is None


def test_only_entries_naming_a_slug_the_corpus_lacks_writes_nothing(
        tmp_path, no_tracked_place_ledgers):
    db = str(tmp_path / "p.db")
    _places_corpus(db).close()
    rows = _ledger(tmp_path / "rows.csv", [("new-1", "acted"),
                                           ("new-9", "acted")])
    assert placelink.main([db, "--only-entries", rows, "--apply"]) == 2
    c = sqlite3.connect(db)
    assert _loc(c, 201) is None


# --- the canonical flag --------------------------------------------------
#
# `entries.is_canonical` is written only by a full `etl.precompute`, and a
# full run also rebuilds every person's and place's summary: on 2026-12-15 it
# moved 1,357 person summaries and 11 place summaries on a clone holding the
# lost pages' 63 rows, none of which the 63 could reach (no person or place
# was linked to them yet). `--only canonical` writes the flag alone.

from etl import precompute                                 # noqa: E402
from etl.db import connect as _connect                     # noqa: E402
from etl.tests.test_precompute import _corpus as _pc_corpus  # noqa: E402


def test_only_canonical_writes_the_flag_and_nothing_else(tmp_path):
    path = _pc_corpus(tmp_path, mode="identity")
    assert set(precompute.run(path, only="canonical", quiet=True)) == \
        {"canonical_entries"}
    c = _connect(path)
    flags = dict(c.execute("SELECT id, is_canonical FROM entries"))
    assert flags[5] == 0 and flags[1] == 1          # the second reading, not
    for t in ("facet_counts", "person_summary", "place_summary"):
        assert c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
    # a flag is no count, so it takes nothing to date (as --only folds):
    # the stamp says when the COUNTS were taken, and they were not
    assert not c.execute("SELECT 1 FROM sqlite_master WHERE name = 'meta'"
                         ).fetchone() or not c.execute(
        "SELECT 1 FROM meta WHERE key = 'precompute_built_at'").fetchone()
    c.close()


def test_only_canonical_from_the_command_line(tmp_path):
    path = _pc_corpus(tmp_path, mode="identity")
    assert precompute.main([path, "--only", "canonical", "--quiet"]) == 0
    c = _connect(path)
    assert c.execute("SELECT COUNT(*) FROM entries WHERE is_canonical = 1"
                     ).fetchone()[0] == 4
    c.close()


def test_link_entries_given_an_empty_path_writes_nothing(tmp_path):
    """The review of 2026-12-15: `--link-entries ""` was false to a truth
    test, so it fell through to the whole people pass and exited 0."""
    db = str(tmp_path / "c.db")
    _people_corpus(db)
    assert people.main([db, "--link-entries", "", "--quiet"]) == 2
    assert _links(db) == [(1, 7)]
