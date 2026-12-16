"""Inferred persons recurring across entries must link to every entry."""
import sqlite3
from pathlib import Path

from etl import people
from etl.phonetic import skeleton

SCHEMA = Path(__file__).resolve().parents[2] / "db" / "schema_sqlite.sql"


def _conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA.read_text())
    people.ensure_schema(c)   # adds forename/surname/auto_created/etc.
    return c


def test_inferred_wife_links_all_entries():
    c = _conn()
    for nm in ("Walter de Somerton", "John de Wauton"):
        p = people.parse_name(nm)
        c.execute("INSERT INTO persons (canonical_name, forename, surname,"
                  " surname_key) VALUES (?,?,?,?)",
                  (nm, p["forename"], p["surname"], skeleton(p["surname"] or "")))
    rows = [
        (1, "The like to John de Wauton touching an appeal which Emma, late the"
            " wife of Walter de Somerton brings for the death of her husband."),
        (2, "The like to Thomas de Weiland touching an appeal which Emma, late"
            " the wife of Walter de Somerton brings for the death of her husband."),
    ]
    # entries table needs more NOT NULL columns? insert minimal via dynamic cols
    for eid, txt in rows:
        c.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id,"
            " monarch_id, source, source_url, date_confidence, entry_text)"
            " VALUES (?,?,1,1,1,'ref','http://x','exact',?)", (eid, f"e{eid}", txt))
    wid = c.execute("SELECT id FROM persons WHERE canonical_name='Walter de Somerton'").fetchone()[0]
    for eid, _ in rows:
        c.execute("INSERT INTO entry_persons (entry_id, person_id, confidence,"
                  " method) VALUES (?,?,1,'exact_string')", (eid, wid))
    c.commit()
    people.extract_relationships(c)
    em = c.execute("SELECT id FROM persons WHERE canonical_name='Emma de Somerton'").fetchone()
    assert em, "inferred wife not created"
    links = sorted(r[0] for r in c.execute(
        "SELECT entry_id FROM entry_persons WHERE person_id=?", (em[0],)))
    assert links == [1, 2], f"Emma should link to both entries, got {links}"
