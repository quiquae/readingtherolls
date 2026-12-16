"""A volume read from a HathiTrust download is credited to HathiTrust.

On 9 November 2026 HathiTrust became the only open home of 59 volumes this
corpus lacks, and `etl.aalt.ingest` writes source='ia' with an Archive address
built from the text's file stem. Without a source of its own, a HathiTrust
volume would cite archive.org/details/hathi_<id>, an item that has never
existed, and the site would credit the Internet Archive with it: September's
Iowa mistake again. Rehearsed that day with three Iowa volumes, ingest did
exactly that, and only `etl.provenance` put it right.
"""
import json
import sqlite3
from pathlib import Path

import pytest

from etl import provenance
from etl import verify
from etl.iiif import ia_identifier, page_evidence
from etl.migrate_multisource import VALID_SOURCES, widen_source_check
from web.citations import provider_name

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = (ROOT / "db" / "schema_sqlite.sql").read_text(encoding="utf-8")
# The served corpus's table, as built before 9 November 2026.
BEFORE = SCHEMA.replace("'uiowa','hathitrust'", "'uiowa'")
HTID = "mdp.35112103530053"
BABEL = f"https://babel.hathitrust.org/cgi/pt?id={HTID}"
CODE = f"close/ia_hathi_{HTID}"


def _corpus(path, schema=SCHEMA, source="ia",
            url=f"https://archive.org/details/hathi_{HTID}"):
    conn = sqlite3.connect(path)
    conn.executescript(schema)
    conn.execute("INSERT INTO roll_types (id, code, name) VALUES (1, 'close', 'Close Rolls')")
    conn.execute("INSERT INTO volumes (id, roll_type_id, monarch_id, volume_code)"
                 " VALUES (1, 1, 1, ?)", (CODE,))
    for i in range(3):
        conn.execute("INSERT INTO entries (slug, volume_id, roll_type_id, monarch_id,"
                     " source, source_url, entry_text, year)"
                     " VALUES (?, 1, 1, 1, ?, ?, 'To the sheriff of Kent.', 1436)",
                     (f"close-x-{i}", source, url))
    conn.commit()
    return conn


def _manifest(texts, url=BABEL):
    d = texts / "calendar_of_close_rolls"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({f"hathi_{HTID}.txt": {"url": url}}))


def test_the_schema_admits_every_source_and_nothing_else(tmp_path):
    conn = _corpus(tmp_path / "c.db", source="hathitrust", url=BABEL)
    assert set(VALID_SOURCES) == {"ref", "ia", "uiowa", "hathitrust"}
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE entries SET source='somewhere' WHERE id=1")


def test_the_served_table_is_widened_in_place_and_only_widened(tmp_path):
    conn = _corpus(tmp_path / "c.db", schema=BEFORE)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE entries SET source='hathitrust' WHERE id=1")
    conn.rollback()
    rows_before = conn.execute("SELECT * FROM entries ORDER BY id").fetchall()
    got = widen_source_check(conn)
    assert got["status"] == "widened"
    assert got["was"] == ["ref", "ia", "uiowa"] and got["now"][-1] == "hathitrust"
    assert conn.execute("SELECT * FROM entries ORDER BY id").fetchall() == rows_before
    fresh = sqlite3.connect(tmp_path / "c.db")       # the schema as a new reader sees it
    fresh.execute("UPDATE entries SET source='hathitrust' WHERE id=1")
    with pytest.raises(sqlite3.IntegrityError):
        fresh.execute("UPDATE entries SET source='somewhere' WHERE id=2")
    assert fresh.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert widen_source_check(fresh)["status"] == "already"


def test_a_table_with_no_check_is_left_alone(tmp_path):
    conn = sqlite3.connect(tmp_path / "c.db")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, source TEXT NOT NULL DEFAULT 'ref')")
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name='entries'").fetchone()[0]
    assert widen_source_check(conn)["status"] == "no-check"
    assert conn.execute("SELECT sql FROM sqlite_master WHERE name='entries'").fetchone()[0] == sql


def test_provenance_credits_hathitrust_from_the_manifest(tmp_path):
    _corpus(tmp_path / "c.db").close()
    _manifest(tmp_path / "texts")
    done = provenance.repair_hathitrust(str(tmp_path / "c.db"), quiet=True,
                                        texts=str(tmp_path / "texts"))
    assert done["volumes"] == 1 and done["entries"] == 3
    conn = sqlite3.connect(tmp_path / "c.db")
    assert conn.execute("SELECT DISTINCT source, source_url FROM entries").fetchall() == [
        ("hathitrust", BABEL)]
    again = provenance.repair_hathitrust(str(tmp_path / "c.db"), quiet=True,
                                         texts=str(tmp_path / "texts"))
    assert again["volumes"] == 0 and again["already"] == 1


def test_provenance_names_the_widening_when_the_table_refuses(tmp_path):
    _corpus(tmp_path / "c.db", schema=BEFORE).close()
    _manifest(tmp_path / "texts")
    with pytest.raises(SystemExit, match="--widen-sources"):
        provenance.repair_hathitrust(str(tmp_path / "c.db"), quiet=True,
                                     texts=str(tmp_path / "texts"))
    conn = sqlite3.connect(tmp_path / "c.db")
    assert conn.execute("SELECT DISTINCT source FROM entries").fetchall() == [("ia",)]


def test_a_volume_with_no_manifest_entry_is_left_and_named(tmp_path):
    _corpus(tmp_path / "c.db").close()
    _manifest(tmp_path / "texts", url="https://archive.org/details/elsewhere")
    done = provenance.repair_hathitrust(str(tmp_path / "c.db"), quiet=True,
                                        texts=str(tmp_path / "texts"))
    assert done["volumes"] == 0 and done["skipped"] == 1 and CODE in done["notes"][0]


def test_verify_holds_a_hathitrust_row_to_hathitrust(tmp_path):
    for url, want in ((BABEL, "PASS"), (f"https://archive.org/details/hathi_{HTID}", "FAIL")):
        conn = _corpus(tmp_path / f"{want}.db", source="hathitrust", url=url)
        ck = verify.Checks()
        verify.check_urls(conn, ck)
        rule = [r for r in ck.results if "source='hathitrust'" in r[1]]
        assert rule and rule[0][0] == want
        known = [r for r in ck.results if r[1] == "entries.source in known set"]
        assert known[0][0] == "PASS"


def test_the_page_and_the_credit_say_hathitrust_and_invent_nothing():
    ev = page_evidence("hathitrust", BABEL, leaf=12)
    assert ev == {"state": "volume", "volume_url": BABEL}     # no page is guessed
    assert ia_identifier(BABEL) is None                      # so no CC-BY is claimed
    assert provider_name("hathitrust") == "HathiTrust"
