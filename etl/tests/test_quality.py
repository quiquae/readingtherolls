import sqlite3

from etl.quality import entry_outliers, person_outliers, report


def _db():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, surname TEXT,"
              " entry_count INTEGER, date_min TEXT, date_max TEXT)")
    c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_date TEXT,"
              " entry_text TEXT, source TEXT, primary_type TEXT,"
              " volume_id INTEGER)")
    c.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY, latitude REAL,"
              " longitude REAL, county TEXT)")
    c.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT)")
    return c


def test_impossible_spans_and_fragment_shapes_are_counted():
    c = _db()
    c.execute("INSERT INTO persons (surname, entry_count, date_min, date_max)"
              " VALUES ('Nevill', 5, '1300-01-01', '1330-01-01')")
    c.execute("INSERT INTO persons (surname, entry_count, date_min, date_max)"
              " VALUES ('Despenser', 900, '1233-01-01', '1475-01-01')")
    c.execute("INSERT INTO persons (surname, entry_count) VALUES ('Wvght', 1)")
    p = person_outliers(c)
    assert p["impossible_span"] == 1 and p["fragment_shaped"] == 1
    assert p["single_mention"] == 1


def test_a_year_unlike_its_neighbours_is_flagged():
    c = _db()
    for y, n in ((1300, 100), (1301, 900), (1302, 100)):
        for _ in range(n):
            c.execute("INSERT INTO entries (entry_date) VALUES (?)",
                      (f"{y}-01-01",))
    flagged = {a["year"] for a in entry_outliers(c)["year_anomalies"]}
    assert flagged == {1301}


def test_report_survives_a_minimal_corpus():
    assert set(report(_db())) == {"people", "places", "entries", "volumes"}
