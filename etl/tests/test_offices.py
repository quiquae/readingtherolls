"""The fasti/office layer: deriving office objects + holder succession from entries."""
import sqlite3

from etl import offices


def _db():
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE person_variants(person_id INT, variant_name TEXT);"
        "CREATE TABLE entries(id INTEGER PRIMARY KEY, entry_text TEXT, entry_date TEXT);"
        "INSERT INTO persons(id,canonical_name) VALUES (1,'Oliver de Sutton'),"
        " (2,'Anthony de Bek'),(3,'William de Lexinton');")
    for t, d in [
        ("Presentation of Oliver de Sutton, dean of Lincoln, to a church.", "1290-05-01"),
        ("Grant to Oliver de Sutton, dean of Lincoln.", "1295-03-01"),
        ("Grant to Anthony de Bek, dean of Lincoln.", "1275-01-01"),
        ("Mandate to William de Lexinton, dean of Lincoln.", "1255-01-01"),
    ]:
        c.execute("INSERT INTO entries(entry_text,entry_date) VALUES (?,?)", (t, d))
    return c


def test_build_offices_creates_office_with_holders():
    c = _db()
    res = offices.build_offices(c, quiet=True)
    assert res == {"offices": 1, "holders": 3}
    row = c.execute("SELECT slug, canonical_name, holder_count FROM offices").fetchone()
    # stored the way the editors write a headword, first word capitalised
    assert row == ("dean-of-lincoln", "Dean of Lincoln", 3)


def test_office_holders_form_a_dated_succession():
    c = _db()
    offices.build_offices(c, quiet=True)
    holders = c.execute(
        "SELECT p.canonical_name, oh.first_date, oh.entry_count FROM office_holders oh"
        " JOIN persons p ON p.id=oh.person_id JOIN offices o ON o.id=oh.office_id"
        " WHERE o.slug='dean-of-lincoln' ORDER BY oh.first_date").fetchall()
    assert [h[0] for h in holders] == [
        "William de Lexinton", "Anthony de Bek", "Oliver de Sutton"]
    assert holders[-1][2] == 2                       # Sutton held it across two entries


def test_office_holder_entries_records_the_source_entries():
    # the junction ties each holder to the ACTUAL entries the extractor read the office
    # from, so the office page can show the roll text behind the succession (auditable).
    c = _db()
    offices.build_offices(c, quiet=True)
    rows = c.execute(
        "SELECT e.entry_date FROM office_holder_entries ohe"
        " JOIN entries e ON e.id=ohe.entry_id JOIN offices o ON o.id=ohe.office_id"
        " WHERE o.slug='dean-of-lincoln' AND ohe.person_id=1"
        " ORDER BY e.entry_date").fetchall()
    assert [r[0] for r in rows] == ["1290-05-01", "1295-03-01"]   # Sutton's two entries
    assert c.execute("SELECT COUNT(*) FROM office_holder_entries").fetchone()[0] == 4


def test_build_offices_is_idempotent():
    c = _db()
    offices.build_offices(c, quiet=True)
    again = offices.build_offices(c, quiet=True)      # rebuild, no duplication
    assert again == {"offices": 1, "holders": 3}
    assert c.execute("SELECT COUNT(*) FROM offices").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM office_holder_entries").fetchone()[0] == 4


# --------------------------------------------------------------------------
# The decisions file: `web.curate` reported that "the rows promise that
# etl.offices will fold a confirmed variant, but that module has no reference
# to this file". It does now.
# --------------------------------------------------------------------------
def _merges_csv(tmp_path, rows):
    import csv
    from etl.offices import MERGE_FIELDS
    p = tmp_path / "title_merges.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MERGE_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in MERGE_FIELDS})
    return str(p)


def test_only_a_settled_row_folds_anything(tmp_path):
    path = _merges_csv(tmp_path, [
        {"head": "Sheriff of Kent", "variant": "Sheriff of Kant",
         "status": "acted"},
        {"head": "Sheriff of Kent", "variant": "Sheriff of Devon",
         "status": "proposed"},
        {"head": "Sheriff of Kent", "variant": "Sheriff of Surrey",
         "status": "rejected"},
        {"head": "Sheriff of Kent", "variant": "Sheriff of Kentt",
         "status": "confirmed"},
    ])
    got = offices.load_merges(path)
    assert got == {"sheriff of kant": "sheriff of kent",
                   "sheriff of kentt": "sheriff of kent"}


def test_a_chain_of_merges_lands_on_the_surviving_name(tmp_path):
    path = _merges_csv(tmp_path, [
        {"head": "Earl of Penbroke", "variant": "Earl of Pem",
         "status": "acted"},
        {"head": "Earl of Pembroke", "variant": "Earl of Penbroke",
         "status": "acted"},
    ])
    assert offices.load_merges(path)["earl of pem"] == "earl of pembroke"


def test_a_missing_decisions_file_folds_nothing(tmp_path):
    assert offices.load_merges(str(tmp_path / "nope.csv")) == {}
