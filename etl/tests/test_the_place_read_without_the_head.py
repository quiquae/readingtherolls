"""The head-stripped reading, step 3: the place pass reads the same (TODO.md,
the item under "Found 2026-11-28: the day gate's survey proposes 10 cells",
2026-12-07).

Step 2 (`test_the_head_stripped_default.py`) gave 248 acts the day printed
beside them by looking each up in printed order without the running head's
tail it opens with (`. Part I. 309 Licence ...`, leaf 322 of
`calendarpatentr00offigoog`). The place pass looked the same acts up by
their own words, found none, and left each at the place it carried:
`-03070` reads 5 January and keeps the foot's Navenby where its page prints
Lincoln beside its day. Here the place pass looks an act up as the day pass
did, when asked (`survey_places(..., heads=True)`, `--places --heads`).
It is a report until the write: `etl.verify`'s place gate asks the default
survey, so the default and the write land together, as the notes' and the
addresses' did.
"""
import hashlib
import sqlite3

import pytest

from etl import collapsedday as cd
from etl import refile, sequence, verify
from etl.aalt import ocr_tesseract
from etl.aalt.parse_djvu import _parse_pages
from etl.tests.test_the_head_stripped_reading import URL, leaf322
from etl.tests.test_the_place_carried_with_the_day import (
    addressed_corpus, addressed_page)
from etl.tests.test_the_place_carried_with_the_day import (
    cache_of as vol87_cache)

# (id, name, latitude)
PLACES = [(10, "Lincoln", 53.23), (20, "Navenby", 53.1)]
# every other entry: how the place pipeline linked each reading
ELSEWHERE = [("l1", "Lincoln", 10, "1304-12-30"),
             ("l2", "Lincoln", 10, "1305-01-02"),
             ("n1", "Navenby", 20, "1305-01-15")]


@pytest.fixture
def days(tmp_path, monkeypatch):
    """The day and place ledgers at paths of the test's own, and no later
    ledger or by-name mark: the served corpus's are no fact about a
    fixture."""
    path = str(tmp_path / "days.csv")
    monkeypatch.setattr(cd, "LEDGER", path)
    monkeypatch.setattr(cd, "PLACE_LEDGER", str(tmp_path / "no_places.csv"))
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())
    monkeypatch.setattr(sequence, "LEDGER", str(tmp_path / "no_marks.csv"))
    return path


def corpus(tmp_path, text: str) -> str:
    """Leaf 322 as ingest wrote it, in Tesseract's order: every act carries
    the foot's `Jan. 15` and `Navenby`, and the licence opens with the
    running head's tail; and the corpus around it, which links `Lincoln`
    and `Navenby` each to one place."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (2, 'edw1');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 2);"
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "INSERT INTO roll_types VALUES (1, 'patent'), (2, 'papal');"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY,"
        " canonical_name TEXT, latitude REAL);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER,"
        " entry_text TEXT, regnal_year INTEGER, monarch_id INTEGER,"
        " volume_id INTEGER, raw_location_text TEXT, location_id INTEGER,"
        " roll_type_id INTEGER, date_confidence TEXT,"
        " entry_order INTEGER);")
    conn.executemany("INSERT INTO locations VALUES (?, ?, ?)", PLACES)
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol322", "edw1", split=True)
    assert [r["raw_date_text"] for r in as_read] == ["Jan. 15"] * 3
    assert [r["raw_location_text"] for r in as_read] == ["Navenby"] * 3
    assert as_read[0]["entry_text"].startswith(". Part I. 309 Licence")
    for i, r in enumerate(as_read, start=1):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, ?, 0, ?, '1305-01-15', 1305,"
            " 1, ?, 33, 2, 1, ?, 20, 1, 'inferred', ?)",
            (i, "abc"[i - 1], URL, r["raw_date_text"], r["entry_text"],
             r["raw_location_text"], i))
    for i, (slug, raw, lid, iso) in enumerate(ELSEWHERE, start=10):
        conn.execute(
            "INSERT INTO entries (id, slug, source_url, leaf, entry_date,"
            " entry_text, monarch_id, volume_id, raw_location_text,"
            " location_id, roll_type_id, date_confidence) VALUES (?, ?,"
            " 'https://archive.org/details/other', NULL, ?, 'Another act"
            " entirely.', 2, 1, ?, ?, 1, 'inferred')",
            (i, slug, iso, raw, lid))
    conn.commit()
    conn.close()
    return str(db)


def cache_of(tmp_path, text: str) -> str:
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    (cache / "vol322_leaf0.tsv").write_text(text)
    return str(cache)


def digest(db: str) -> str:
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT * FROM entries ORDER BY id").fetchall()
    conn.close()
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def cells_of(cells: list[dict]) -> dict:
    return {(c["slug"], c["column"]): (c["old"], c["new"]) for c in cells}


def repaired(tmp_path, days) -> tuple[str, str]:
    """Leaf 322's corpus after the day pass's write, which reads the heads
    by default: the licence takes `Jan. 5` without its head, the
    presentation `Jan. 12` as stored, and the signification keeps its own
    `Jan. 15`."""
    text = leaf322()
    db, cache = corpus(tmp_path, text), cache_of(tmp_path, text)
    assert cd.main([db, "--cache", cache, "--ledger", days, "--workers", "1",
                    "--apply"]) == 0
    conn = sqlite3.connect(db)
    assert cd.held(conn, days)["written"] == ["a", "b"]
    assert conn.execute("SELECT slug, raw_date_text, raw_location_text"
                        " FROM entries WHERE slug IN ('a', 'b')"
                        " ORDER BY slug").fetchall() == [
        ("a", "Jan. 5", "Navenby"), ("b", "Jan. 12", "Navenby")]
    conn.close()
    return db, cache


def placed(db: str, cache: str, **kw) -> tuple:
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, cache, workers=1, **kw)
    out = cd.place_proposals(conn, got)
    conn.close()
    return got, out


# --- the opt-in --------------------------------------------------------------

def test_the_default_place_survey_finds_no_act_of_a_head_stripped_row(
        tmp_path, days):
    db, cache = repaired(tmp_path, days)
    got, (cells, left, same) = placed(db, cache)
    assert got["heads"] is False
    # keyed on its own words, head and all, position holds no act of them
    assert left[cd.PLACE_NOT_ONE] == ["a"]
    assert cells_of(cells) == {
        ("b", "raw_location_text"): ("Navenby", "Lincoln"),
        ("b", "location_id"): ("20", "10")}
    assert not any(n["headed"] for n in got["rows"])


def test_with_heads_the_licence_takes_the_place_printed_beside_its_day(
        tmp_path, days):
    db, cache = repaired(tmp_path, days)
    got, (cells, left, same) = placed(db, cache, heads=True)
    assert got["heads"] is True
    assert cells_of(cells) == {
        ("a", "raw_location_text"): ("Navenby", "Lincoln"),
        ("a", "location_id"): ("20", "10"),
        ("b", "raw_location_text"): ("Navenby", "Lincoln"),
        ("b", "location_id"): ("20", "10")}
    assert not any(left.values()) and same == []
    rows = {n["slug"]: n for n in got["rows"]}
    # read without its head, which is no address: the head's path looks it
    # up by FEWER words, the address's by more
    assert (rows["a"]["headed"], rows["a"]["addressed"]) == (1, 0)
    assert (rows["b"]["headed"], rows["b"]["addressed"]) == (0, 0)
    # the place it takes is the one printed beside the day the day pass wrote
    assert (rows["a"]["position_date"], rows["a"]["position_place"]) == (
        "Jan. 5", "Lincoln")


def test_place_volume_reads_heads_from_the_job_s_sixth_element(tmp_path):
    """The job tuple is (identifier, cache, leaves, rows, corrections,
    heads): the sixth element alone decides whether the head is cut."""
    text = leaf322()
    cache = cache_of(tmp_path, text)
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol322", "edw1", split=True)
    act = {"slug": "a", "leaf": 0, "entry_text": as_read[0]["entry_text"],
           "raw_date_text": "Jan. 5", "old_raw": "Jan. 15",
           "raw_location_text": "Navenby", "reign": "edw1",
           "vol_reign": "edw1"}
    seen = {}
    for job in (("vol322", cache, [0], [act]),
                ("vol322", cache, [0], [act], True),
                ("vol322", cache, [0], [act], True, False),
                ("vol322", cache, [0], [act], True, True),
                ("vol322", cache, [0], [act], False, True)):
        n, = cd.place_volume(job)["rows"]
        seen[job[4:]] = (n["in_position"], n["headed"], n["position_place"])
    assert seen == {(): (0, 0, None), (True,): (0, 0, None),
                    (True, False): (0, 0, None),
                    (True, True): (1, 1, "Lincoln"),
                    (False, True): (1, 1, "Lincoln")}


def test_a_writ_read_with_its_address_is_not_headed(tmp_path, days):
    """Asked with the heads, a writ the day pass read with its address is
    still looked up with it, and counted as addressed, never as headed."""
    text = addressed_page()
    db, cache = addressed_corpus(tmp_path, text), vol87_cache(tmp_path, text)
    assert cd.main([db, "--cache", cache, "--ledger", days, "--workers", "1",
                    "--apply"]) == 0
    got, (cells, left, same) = placed(db, cache, heads=True)
    assert {n["slug"]: (n["addressed"], n["headed"]) for n in got["rows"]
            } == {"b": (1, 0)}
    assert {c["slug"] for c in cells} == {"b"}


# --- a report until the write ----------------------------------------------

@pytest.mark.parametrize("mode", [["--places", "--apply"],
                                  ["--places", "--write-ledger"],
                                  ["--places", "--revert"],
                                  [], ["--apply"], ["--revert"]])
def test_heads_is_a_report_beside_places_only(tmp_path, days, mode, capsys):
    db, cache = repaired(tmp_path, days)
    before = digest(db)
    ledger = tmp_path / "places.csv"
    rc = cd.main([db, "--cache", cache, "--workers", "1", "--ledger",
                  str(ledger), "--heads", *mode])
    assert rc == 2
    assert digest(db) == before and not ledger.exists()
    assert "--heads is a report beside --places" in capsys.readouterr().err


def test_places_heads_reports_the_acts_read_without_a_head(tmp_path, days,
                                                           capsys):
    db, cache = repaired(tmp_path, days)
    before = digest(db)
    capsys.readouterr()
    assert cd.main([db, "--places", "--heads", "--cache", cache,
                    "--workers", "1"]) == 0
    assert digest(db) == before
    out = capsys.readouterr().out
    assert ("1  of them read without the running head's tail they open"
            " with, as the day pass read them (1 act read so)") in out
    assert "2 acts the place" in out
    # without the flag the report says nothing of heads
    assert cd.main([db, "--places", "--cache", cache, "--workers", "1"]) == 0
    assert "running head's tail" not in capsys.readouterr().out


def test_the_place_gate_asks_the_default_survey(tmp_path, days, monkeypatch):
    """Until the write, the gate stays what it was: the presentation's
    place written, the licence is refused as not one act and the gate
    passes, although the survey with the heads would move it."""
    db, cache = repaired(tmp_path, days)
    places = str(tmp_path / "places.csv")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    monkeypatch.setattr(cd, "PLACE_LEDGER", places)
    monkeypatch.setattr(cd, "CACHE", cache)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row          # as etl.verify opens it
    ck = verify.Checks()
    verify.check_no_act_carries_another_acts_place_its_page_settles(conn, ck)
    conn.close()
    status, _, detail = ck.results[0]
    assert status == verify.PASS and "all 1 entries" in detail
    got, (cells, _, _) = placed(db, cache, heads=True, places=places)
    assert {c["slug"] for c in cells} == {"a"}
