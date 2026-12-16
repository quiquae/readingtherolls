"""The spot-check sample has been written empty, silently, and said so as
success.

Found 2026-09-28 while running `etl.verify` either side of the re-OCR fold:
`data/spot_check_sample.md` came back holding nothing but its own heading,
and `etl.verify` printed "Spot-check sample written to ..." as though it had
worked. `write_spot_sample` drew its 20 ids from `range(1, n + 1)` — a dense
1..n range the served corpus does not have. Measured: 584,660 entries whose
ids run **108,565 to 2,728,207**, so **0 of the 20 ids it picks exist**, every
row lookup fell through `if not row: continue`, and the sample was empty.

CLAUDE.md: "Every check reports how much it saw, so a selector that has
stopped matching says so instead of passing quietly: this project has shipped
a check that matched nothing and read as a pass." This was one.
"""
import sqlite3

import pytest

from etl.verify import write_spot_sample


@pytest.fixture()
def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_date TEXT, date_confidence TEXT, raw_date_text TEXT,"
        " location_id INTEGER, raw_location_text TEXT, membrane TEXT,"
        " entry_text TEXT, source_url TEXT);"
        "INSERT INTO locations (id, canonical_name) VALUES (1, 'Westminster');")
    return c


def _entries(db, ids):
    db.executemany(
        "INSERT INTO entries (id, slug, entry_date, date_confidence,"
        " raw_date_text, location_id, raw_location_text, membrane,"
        " entry_text, source_url) VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(i, f"entry-{i}", "1300-01-01", "inferred", "Jan. 1", 1,
          "Westm.", "m. 1", f"Grant to the abbot, number {i}.",
          f"https://archive.org/details/x#page/{i}") for i in ids])


def _sampled_slugs(path):
    return [ln[3:].strip() for ln in open(path).read().split("\n")
            if ln.startswith("## ")]


def test_the_sample_is_not_empty_when_ids_do_not_start_at_one(db, tmp_path):
    """The served corpus's ids begin at 108,565. Sampling range(1, n+1) finds
    none of them and writes a file with no entries in it."""
    _entries(db, range(500_000, 500_060))
    out = tmp_path / "spot_check_sample.md"
    write_spot_sample(db, str(out))
    assert len(_sampled_slugs(str(out))) == 20


def test_every_sampled_entry_is_a_real_row(db, tmp_path):
    _entries(db, [7, 4242, 999_999])
    out = tmp_path / "spot_check_sample.md"
    write_spot_sample(db, str(out))
    assert sorted(_sampled_slugs(str(out))) == ["entry-4242", "entry-7",
                                                "entry-999999"]


def test_a_corpus_smaller_than_the_sample_yields_all_of_it(db, tmp_path):
    _entries(db, [10, 20, 30])
    out = tmp_path / "spot_check_sample.md"
    write_spot_sample(db, str(out))
    assert len(_sampled_slugs(str(out))) == 3


def test_an_empty_corpus_writes_a_heading_and_does_not_raise(db, tmp_path):
    out = tmp_path / "spot_check_sample.md"
    write_spot_sample(db, str(out))
    assert _sampled_slugs(str(out)) == []
    assert "Spot-check sample" in open(out).read()


def test_the_sample_is_the_same_twenty_on_a_second_run(db, tmp_path):
    """Seeded on purpose: a spot check somebody is working through by hand
    must not reshuffle under them between two runs of etl.verify."""
    _entries(db, range(500_000, 500_060))
    a, b = tmp_path / "a.md", tmp_path / "b.md"
    write_spot_sample(db, str(a))
    write_spot_sample(db, str(b))
    assert _sampled_slugs(str(a)) == _sampled_slugs(str(b))
