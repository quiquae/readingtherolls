"""Person-separation detection: flag conflation envelopes with review evidence."""
import json
import sqlite3

from etl import personsplit


def _db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE entries(id INTEGER PRIMARY KEY, entry_date TEXT);"
        "CREATE TABLE entry_persons(entry_id INT, person_id INT);"
        "INSERT INTO persons VALUES (1,'Hugh le Despenser'),(2,'Joan Sackville');")
    eid = 1
    for yr in [1240, 1245, 1258, 1260, 1263, 1290, 1305, 1312, 1318, 1320, 1322, 1325]:
        c.execute("INSERT INTO entries VALUES (?,?)", (eid, f"{yr}-05-01"))
        c.execute("INSERT INTO entry_persons VALUES (?,1)", (eid,)); eid += 1
    for yr in [1275, 1276, 1277]:
        c.execute("INSERT INTO entries VALUES (?,?)", (eid, f"{yr}-05-01"))
        c.execute("INSERT INTO entry_persons VALUES (?,2)", (eid,)); eid += 1
    return c


def test_detect_flags_long_span_and_records_decade_evidence():
    c = _db()
    assert personsplit.detect(c, min_span=70, min_entries=8, quiet=True) == 1
    r = c.execute("SELECT * FROM person_split_candidates").fetchone()
    assert r["canonical_name"] == "Hugh le Despenser"
    assert r["span"] == 85 and r["n_entries"] == 12
    # the decade histogram exposes the generational clusters for a reviewer
    decades = json.loads(r["evidence"])["decades"]
    assert decades["1240"] == 2 and decades["1320"] == 3


def test_short_lived_person_is_not_flagged():
    c = _db()
    personsplit.detect(c, quiet=True)
    assert c.execute("SELECT count(*) FROM person_split_candidates"
                     " WHERE person_id=2").fetchone()[0] == 0


def test_detect_works_without_a_preset_row_factory():
    # the CLI connects with a plain (tuple) row factory; detect must still work,
    # since it reads rows by column name (regression for the wrapup crash).
    c = _db()
    c.row_factory = None
    assert personsplit.detect(c, min_span=70, min_entries=8, quiet=True) == 1


def test_detect_is_idempotent():
    c = _db()
    personsplit.detect(c, quiet=True)
    assert personsplit.detect(c, quiet=True) == 1
    assert c.execute("SELECT count(*) FROM person_split_candidates").fetchone()[0] == 1


# ---------------------------------------------------------------------------
# Durable splits: the editors' distinguishers propose, the curator confirms,
# page references attribute.
# ---------------------------------------------------------------------------
import os
import tempfile

from etl.personsplit import (load_person_splits, member_attribution,
                             propose_from_index)


def _split_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE person_variants (person_id INT, variant_name TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INT,"
        " page_number INT, entry_text TEXT, location_id INT);"
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY, volume_ia_id TEXT,"
        " headword TEXT, forename TEXT, description TEXT, raw TEXT,"
        " entry_type TEXT, page_refs TEXT);"
        "INSERT INTO volumes VALUES (1, 'patent/ia_voltest');")
    return conn


def _index_row(conn, headword, forename, desc, pages=()):
    conn.execute(
        "INSERT INTO printed_index (volume_ia_id, headword, forename,"
        " description, raw, entry_type, page_refs)"
        " VALUES ('voltest', ?, ?, ?, ?, 'person', ?)",
        (headword, forename, desc,
         f"{headword}, {forename or ''}, {desc or ''}", json.dumps(list(pages))))


def _propose(conn):
    fd, path = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    os.unlink(path)
    n = propose_from_index(conn, csv_path=path, quiet=True)
    return n, load_person_splits(path)


def test_both_generations_propose_with_contract():
    conn = _split_db()
    conn.execute("INSERT INTO persons VALUES (1, 'Hugh le Despenser')")
    _index_row(conn, "Despenser", "Hugh le", "the elder, earl of")
    _index_row(conn, "Despenser", "Hugh le", "the younger")
    n, splits = _propose(conn)
    assert n == 2
    rows = splits["hughledespenser"]
    assert {r["member"] for r in rows} == {"the elder", "the younger"}
    for r in rows:
        assert r["status"] == "proposed" and r["decided_by"]
        assert "Despenser" in r["evidence"]


def test_single_generation_is_not_a_split():
    conn = _split_db()
    conn.execute("INSERT INTO persons VALUES (1, 'Edward de Kendale')")
    _index_row(conn, "Kendale", "Edward de", "the elder")
    assert _propose(conn)[0] == 0


def test_forename_headword_junk_skipped():
    conn = _split_db()
    conn.execute("INSERT INTO persons VALUES (1, 'John John')")
    _index_row(conn, "John", "John", "the elder")
    _index_row(conn, "John", "John", "the younger")
    assert _propose(conn)[0] == 0


def test_existing_rows_never_rewritten():
    conn = _split_db()
    conn.execute("INSERT INTO persons VALUES (1, 'Hugh le Despenser')")
    _index_row(conn, "Despenser", "Hugh le", "the elder")
    _index_row(conn, "Despenser", "Hugh le", "the younger")
    fd, path = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    os.unlink(path)
    propose_from_index(conn, csv_path=path, quiet=True)
    assert propose_from_index(conn, csv_path=path, quiet=True) == 0


def test_pages_partition_by_qualifier():
    conn = _split_db()
    conn.execute("INSERT INTO entries VALUES"
                 " (10, 1, 5, 'To Hugh le Despenser the elder.', NULL)")
    conn.execute("INSERT INTO entries VALUES"
                 " (11, 1, 9, 'Hugh le Despenser the son holds.', NULL)")
    _index_row(conn, "Despenser", "Hugh le", "the elder", pages=[5])
    _index_row(conn, "Despenser", "Hugh le", "the younger", pages=[9])
    attr = member_attribution(conn, "hughledespenser",
                              ["the elder", "the younger"])
    assert attr["the elder"] == [10]
    assert attr["the younger"] == [11]


def test_lifespan_attribution_marks_overlap_ambiguous():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, year INT, entry_date TEXT,"
        " entry_text TEXT, slug TEXT);"
        "CREATE TABLE entry_persons (entry_id INT, person_id INT);")
    for i, y in enumerate([1250, 1280, 1300, 1320, 1400, None]):
        conn.execute("INSERT INTO entries VALUES (?,?,?,?,?)",
                     (i + 1, y, f"{y}-01-01" if y else None, "t", f"e{i}"))
        conn.execute("INSERT INTO entry_persons VALUES (?, 7)", (i + 1,))
    from etl.personsplit import lifespan_attribution, member_entries
    members = [{"member": "Q1", "label": "Elder", "from_year": "1240", "to_year": "1290"},
               {"member": "Q2", "label": "Younger", "from_year": "1280", "to_year": "1330"}]
    attr = lifespan_attribution(conn, 7, members)
    assert attr["Q1"]["solid"] == 1          # 1250
    assert attr["Q1"]["ambiguous"] == 1      # 1280 fits both
    assert attr["Q2"]["solid"] == 2          # 1300, 1320
    assert attr["_undated"] == 1 and attr["_outside"] == 1   # None; 1400
    rows = member_entries(conn, 7, members[0], members)
    assert [r["also_fits"] for r in rows] == [[], ["Younger"]]


# ---------------------------------------------------------------------------
# The spouse-count signal: the parent count's softer cousin
# ---------------------------------------------------------------------------

def _spouse_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE person_relationships(id INTEGER PRIMARY KEY,"
        " person_id INT, role TEXT, related_name TEXT, related_person_id INT);")
    return conn


def _wife_claim(conn, pid, name, related_pid=None):
    conn.execute(
        "INSERT INTO person_relationships(person_id,role,related_name,"
        " related_person_id) VALUES (?,?,?,?)", (pid, "wife", name, related_pid))


def _split_rows(path):
    import csv
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_a_record_with_many_distinct_spouses_is_flagged(tmp_path):
    from etl import personsplit
    conn = _spouse_db()
    conn.execute("INSERT INTO persons VALUES (1,'John de Ros')")
    for name in ("Margaret de Roos", "Amicia", "Mary Ros", "Ermina de Seton",
                 "Isabella le Rous"):
        _wife_claim(conn, 1, name)
    csv_path = tmp_path / "person_splits.csv"
    n = personsplit.propose_from_spouse_counts(conn, str(csv_path), quiet=True)
    assert n == 1
    row = _split_rows(csv_path)[0]
    assert row["envelope"] == "johnderos"
    assert row["member"] == "many-spouses"
    assert row["status"] == "proposed"
    assert row["decided_by"] == personsplit.SPOUSE_PROPOSER
    assert "Margaret de Roos" in row["evidence"]


def test_fewer_than_the_floor_is_not_flagged(tmp_path):
    from etl import personsplit
    conn = _spouse_db()
    conn.execute("INSERT INTO persons VALUES (1,'John Lestrange')")
    for name in ("Isolda le Straunge", "Ankaretta Lestraunge", "Maud le Strange"):
        _wife_claim(conn, 1, name)          # 3: real remarriage is plausible
    csv_path = tmp_path / "person_splits.csv"
    assert personsplit.propose_from_spouse_counts(
        conn, str(csv_path), quiet=True) == 0


def test_ocr_variants_and_matching_bare_forenames_do_not_inflate_the_count(tmp_path):
    from etl import personsplit
    conn = _spouse_db()
    conn.execute("INSERT INTO persons VALUES (1,'William de Ros')")
    # "Rose"/"Ros" is an OCR-close spelling of one wife; "Joan" appears bare
    # twice and must collapse to one claim, not two
    for name in ("Margery de Roos", "Margery de Ros", "Eustachia de Roos",
                 "Matilda de Ros", "Joan", "Joan"):
        _wife_claim(conn, 1, name)
    csv_path = tmp_path / "person_splits.csv"
    # 6 raw claims, but only 4 distinct people (Margery folds to one, the two
    # bare Joans fold to one): below the floor of 5, so nothing is flagged
    assert personsplit.propose_from_spouse_counts(
        conn, str(csv_path), quiet=True) == 0


def test_a_bare_forename_bucket_record_is_excluded(tmp_path):
    # "Joan" is a different, already-diagnosed bucket (is_unidentified_name)
    from etl import personsplit
    conn = _spouse_db()
    conn.execute("INSERT INTO persons VALUES (1,'Joan')")
    for name in ("John Arundell", "Robert Nevyll", "Thomas de Holand",
                 "William de Ufford", "Hugh de Lacy"):
        _wife_claim(conn, 1, name)
    csv_path = tmp_path / "person_splits.csv"
    assert personsplit.propose_from_spouse_counts(
        conn, str(csv_path), quiet=True) == 0


def test_a_self_relation_does_not_count_as_a_distinct_spouse(tmp_path):
    from etl import personsplit
    conn = _spouse_db()
    conn.execute("INSERT INTO persons VALUES (1,'Henry de Percy')")
    _wife_claim(conn, 1, "Henry de Percy", related_pid=1)  # self-relation
    for name in ("Eleanor de Percy", "Idonia de Percy", "Joan de Percy",
                 "Elizabeth de Percy"):
        _wife_claim(conn, 1, name)
    csv_path = tmp_path / "person_splits.csv"
    # 4 real distinct spouses, below the floor of 5 once the self-relation
    # is excluded -- proves the self-relation is not silently padding the count
    assert personsplit.propose_from_spouse_counts(
        conn, str(csv_path), quiet=True) == 0


def test_proposing_twice_does_not_duplicate_a_row(tmp_path):
    from etl import personsplit
    conn = _spouse_db()
    conn.execute("INSERT INTO persons VALUES (1,'John de Ros')")
    for name in ("Margaret de Roos", "Amicia", "Mary Ros", "Ermina de Seton",
                 "Isabella le Rous"):
        _wife_claim(conn, 1, name)
    csv_path = tmp_path / "person_splits.csv"
    personsplit.propose_from_spouse_counts(conn, str(csv_path), quiet=True)
    again = personsplit.propose_from_spouse_counts(conn, str(csv_path), quiet=True)
    assert again == 0
    assert len(_split_rows(csv_path)) == 1
