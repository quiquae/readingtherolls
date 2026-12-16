"""Theme/subject tagging."""
import sqlite3

from etl.themes import tag_themes, THEMES


def _db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE entries(id INTEGER PRIMARY KEY, entry_text TEXT)")
    rows = [
        (1, "Protection for pilgrims going beyond seas on pilgrimage to Rome."),
        (2, "Pardon for the felony of robbery and homicide, the gaol delivery."),
        (3, "Grant to the merchant of custom on wool at the staple."),
        (4, "Appointment of an escheator and keeper of the peace."),
    ]
    conn.executemany("INSERT INTO entries VALUES (?,?)", rows)
    conn.commit()
    return conn


def test_themes_assigned():
    conn = _db()
    tag_themes(conn, quiet=True)
    def themes(eid):
        return {r["theme"] for r in conn.execute(
            "SELECT theme FROM entry_themes WHERE entry_id=?", (eid,))}
    assert "pilgrimage" in themes(1)
    assert "crime" in themes(2)
    assert "trade" in themes(3)
    assert "office" in themes(4)


def test_idempotent():
    conn = _db()
    tag_themes(conn, quiet=True)
    n1 = conn.execute("SELECT COUNT(*) FROM entry_themes").fetchone()[0]
    tag_themes(conn, quiet=True)
    n2 = conn.execute("SELECT COUNT(*) FROM entry_themes").fetchone()[0]
    assert n1 == n2 and n1 > 0


def test_theme_labels_complete():
    assert all(isinstance(v, tuple) and len(v) == 2 for v in THEMES.values())
