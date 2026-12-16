"""build_ia (coordinate parse of a local DjVu XML) + ingest into a corpus DB."""
import json
import sqlite3

from etl.aalt import build_ia, ingest


DJVU = ("<DjVuXML><BODY><OBJECT>"
        "<LINE><WORD coords='120,100,160,130'>44</WORD>"
        "<WORD coords='790,100,900,130'>CALENDAR</WORD></LINE>"
        "<LINE><WORD coords='210,200,260,230'>1273.</WORD>"
        "<WORD coords='430,200,470,230'>1</WORD>"
        "<WORD coords='600,200,720,230'>EDWARD</WORD>"
        "<WORD coords='900,200,940,230'>I.</WORD></LINE>"
        "<LINE><WORD coords='210,300,260,330'>Nov.</WORD>"
        "<WORD coords='300,300,330,330'>3.</WORD>"
        "<WORD coords='430,300,520,330'>Grant</WORD>"
        "<WORD coords='600,300,700,330'>to</WORD>"
        "<WORD coords='720,300,820,330'>William.</WORD></LINE>"
        "<LINE><WORD coords='210,400,360,430'>Westminster.</WORD>"
        "<WORD coords='430,400,520,430'>of</WORD>"
        "<WORD coords='600,400,700,430'>the</WORD>"
        "<WORD coords='720,400,820,430'>manor.</WORD></LINE>"
        # several body-only lines so the line-initial mode lands on the body column
        "<LINE><WORD coords='430,500,520,530'>To</WORD>"
        "<WORD coords='600,500,700,530'>hold</WORD>"
        "<WORD coords='720,500,820,530'>for</WORD>"
        "<WORD coords='900,500,940,530'>life</WORD></LINE>"
        "<LINE><WORD coords='430,600,600,630'>witnessed</WORD>"
        "<WORD coords='700,600,760,630'>by</WORD>"
        "<WORD coords='800,600,900,630'>the</WORD></LINE>"
        "<LINE><WORD coords='430,700,600,730'>chancellor</WORD>"
        "<WORD coords='700,700,760,730'>at</WORD>"
        "<WORD coords='800,700,940,730'>Westminster</WORD></LINE>"
        "<LINE><WORD coords='430,800,600,830'>on</WORD>"
        "<WORD coords='700,800,760,830'>the</WORD>"
        "<WORD coords='800,800,940,830'>aforesaid.</WORD></LINE>"
        "</OBJECT></BODY></DjVuXML>")

# a minimal corpus schema: monarchs, roll_types, volumes, entries + the FTS
# content table & insert trigger (so ingest exercises the real trigger path).
SCHEMA = """
CREATE TABLE monarchs(id INTEGER PRIMARY KEY, short_code TEXT);
CREATE TABLE roll_types(id INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE volumes(id INTEGER PRIMARY KEY, roll_type_id INT, monarch_id INT,
   volume_code TEXT, title TEXT, date_range_start TEXT, date_range_end TEXT, entry_count INT);
CREATE TABLE entries(id INTEGER PRIMARY KEY, slug TEXT, volume_id INT, roll_type_id INT,
   monarch_id INT, membrane TEXT, source TEXT, source_url TEXT, source_ref TEXT,
   raw_date_text TEXT, entry_date TEXT, date_confidence TEXT, year INT, month INT,
   regnal_year INT, raw_location_text TEXT, entry_text TEXT, entry_order INT,
   text_hash TEXT, primary_type TEXT, n_items INT);
CREATE VIRTUAL TABLE entries_fts USING fts5(entry_text, content='entries', content_rowid='id');
CREATE TRIGGER entries_ai AFTER INSERT ON entries BEGIN
  INSERT INTO entries_fts(rowid, entry_text) VALUES (new.id, new.entry_text);
END;
INSERT INTO monarchs VALUES (2,'edw1');
INSERT INTO roll_types VALUES (1,'patent');
"""


def test_build_volume_from_local_djvu(tmp_path):
    xml = tmp_path / "vol_djvu.xml"
    xml.write_text(DJVU, encoding="utf-8")
    # point the cache at a dir already holding the file so no network is needed
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "vol_djvu.xml").write_text(DJVU, encoding="utf-8")
    out = tmp_path / "out"
    r = build_ia.build_volume({"id": "vol", "reign": "edw1"}, str(cache), str(out),
                              split=False)
    assert r["entries"] == 1 and r["method"] == "coordinate"
    assert r["placed_pct"] == 100.0
    recs = [json.loads(l) for l in (out / "vol.jsonl").read_text().splitlines()]
    assert recs[0]["raw_location_text"] == "Westminster"
    # 3 Nov., 1 Edward I. He acceded 20 November, so his first regnal
    # year runs 20 Nov 1272 to 19 Nov 1273 and the 3rd of November in
    # it is the SECOND November, 1273. This fixture asserted 1272 and
    # was pinning the accession-month bug in place.
    assert recs[0]["entry_date"] == "1273-11-03"


def test_ingest_populates_entries_and_fts(tmp_path):
    db = tmp_path / "corpus.db"
    conn = sqlite3.connect(str(db))
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
    jsonl = tmp_path / "v.jsonl"
    jsonl.write_text(json.dumps({
        "source": "ia", "source_url": "https://archive.org/details/vol",
        "entry_date": "1300-05-01", "raw_location_text": "York",
        "entry_text": "Grant to William de Kaynesham of the manor of Penbeher.",
        "primary_type": "grant", "membrane": "5"}) + "\n", encoding="utf-8")

    r = ingest.ingest(str(db), [str(jsonl)], "patent/edw1_ia", "IA demo", "edw1", "patent")
    assert r["entries"] == 1
    conn = sqlite3.connect(str(db))
    row = conn.execute("SELECT source, raw_location_text, slug FROM entries").fetchone()
    assert row[0] == "ia" and row[1] == "York" and row[2].startswith("patent-edw1_ia")
    # FTS trigger fired -> the entry is searchable
    hit = conn.execute("SELECT COUNT(*) FROM entries e JOIN entries_fts f ON f.rowid=e.id"
                       " WHERE entries_fts MATCH 'Kaynesham'").fetchone()[0]
    assert hit == 1


def test_ingest_is_idempotent(tmp_path):
    db = tmp_path / "corpus.db"
    conn = sqlite3.connect(str(db)); conn.executescript(SCHEMA); conn.commit(); conn.close()
    jsonl = tmp_path / "v.jsonl"
    jsonl.write_text(json.dumps({"source": "ia", "entry_date": "1300-05-01",
                                 "entry_text": "A grant.", "primary_type": "grant"}) + "\n",
                     encoding="utf-8")
    ingest.ingest(str(db), [str(jsonl)], "patent/edw1_ia", "t", "edw1", "patent")
    ingest.ingest(str(db), [str(jsonl)], "patent/edw1_ia", "t", "edw1", "patent")
    conn = sqlite3.connect(str(db))
    assert conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 1   # not doubled
    assert conn.execute("SELECT COUNT(*) FROM volumes").fetchone()[0] == 1
