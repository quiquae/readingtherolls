"""`etl.rowledger`: what a chain of companions wrote, row by row, and put back.

On 2026-12-15 the lost pages' companions, rehearsed on a clone holding the 63
acts `etl.lostpages --apply` adds, wrote into 16 tables, and after them
`etl.lostpages --revert` refused all 63: their rows held cells it had not
written and five tables pointed at them. No companion records what it wrote
(which persons it minted, which counts it raised), so the chain had no way
back but the recovery clone, which takes every later write with it
(docs/review/2026-12-15-the-lost-pages-companions.md, §7).

The ledger is the comparison of the file before the companions and the file
after, written as data: every row added, removed or changed. Its revert puts
back only what still holds as recorded, and names the rest.
"""
import sqlite3

import pytest

from etl import rowledger


def _db(path):
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,
                              entry_text TEXT, location_id INTEGER);
        CREATE TABLE persons (id INTEGER PRIMARY KEY, name TEXT,
                              entry_count INTEGER);
        CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INTEGER,
                                  item_text TEXT);
        CREATE VIRTUAL TABLE items_fts USING fts5(item_text,
            content='entry_items', content_rowid='id');
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE folds (person_id INTEGER, fold TEXT,
                            PRIMARY KEY (person_id, fold)) WITHOUT ROWID;
        CREATE TABLE redirects (old_path TEXT PRIMARY KEY, new_path TEXT);
    """)
    c.executemany("INSERT INTO entries VALUES (?,?,?,?)", [
        (1, "a-1", "Grant to John de Sandale.", 7),
        (2, "a-2", "The like of Thomas.", None),
        (3, "new-1", "Pardon to William Stakford.", None),  # the insert's
    ])
    c.executemany("INSERT INTO persons VALUES (?,?,?)",
                  [(10, "John de Sandale", 4), (11, "Thomas", 2)])
    c.execute("INSERT INTO entry_items VALUES (100, 1, 'Grant to John')")
    c.execute("INSERT INTO items_fts (rowid, item_text) VALUES"
              " (100, 'Grant to John')")
    c.executemany("INSERT INTO meta VALUES (?,?)",
                  [("build_date", "before"), ("stamp", "s0")])
    c.execute("INSERT INTO folds VALUES (10, 'johndesandale')")
    c.execute("INSERT INTO redirects VALUES ('/entry/a-1', '/entry/x.1.1')")
    c.commit()
    return c


def _companions(c):
    """What the chain does: a cell on the new row, a cell on a held row, a
    minted person, a raised count, an item and its FTS row, a stamp written
    by INSERT OR REPLACE (a new rowid), a WITHOUT ROWID row, a redirect."""
    c.execute("UPDATE entries SET location_id = 7 WHERE id = 3")
    c.execute("UPDATE entries SET location_id = 9 WHERE id = 2")
    c.execute("INSERT INTO persons VALUES (12, 'William Stakford', 1)")
    c.execute("UPDATE persons SET entry_count = 5 WHERE id = 10")
    c.execute("INSERT INTO entry_items VALUES (101, 3, 'Pardon to William')")
    c.execute("INSERT INTO items_fts (rowid, item_text) VALUES"
              " (101, 'Pardon to William')")
    c.execute("INSERT OR REPLACE INTO meta VALUES ('build_date', 'after')")
    c.execute("INSERT INTO folds VALUES (12, 'williamstakford')")
    c.execute("INSERT INTO redirects VALUES ('/entry/new-1', '/entry/x.2.1')")
    c.commit()


def _state(path):
    c = sqlite3.connect(path)
    out = {}
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'"
                          " AND name NOT LIKE 'items_fts%'"
                          " AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        out[t] = sorted(c.execute(f"SELECT * FROM {t}").fetchall(), key=repr)
    out["fts"] = sorted(r[0] for r in c.execute(
        "SELECT rowid FROM items_fts WHERE items_fts MATCH 'pardon OR grant'"))
    c.close()
    return out


@pytest.fixture()
def chain(tmp_path):
    before = str(tmp_path / "before.db")
    after = str(tmp_path / "after.db")
    _db(before).close()
    import shutil
    shutil.copy(before, after)
    c = sqlite3.connect(after)
    _companions(c)
    c.close()
    return before, after, str(tmp_path / "ledger.csv")


def test_the_ledger_records_every_row_the_companions_moved(chain):
    before, after, led = chain
    got = rowledger.record(before, after, led)
    assert got == {"added": 5, "removed": 1, "changed": 3}
    rows = rowledger.read(led)
    assert {(r["table"], r["change"]) for r in rows} >= {
        ("entries", "changed"), ("persons", "added"), ("persons", "changed"),
        ("entry_items", "added"), ("meta", "added"), ("meta", "removed"),
        ("folds", "added"), ("redirects", "added")}
    # a virtual table and its shadow tables are never recorded
    assert not any(r["table"].startswith("items_fts") for r in rows)


def test_the_revert_puts_back_the_file_before_the_companions(chain):
    before, after, led = chain
    rowledger.record(before, after, led)
    c = sqlite3.connect(after)
    got = rowledger.revert(c, led)
    c.close()
    assert got["left"] == []
    assert _state(after) == _state(before)


def test_the_revert_deletes_an_items_fts_row_with_its_item(chain):
    before, after, led = chain
    rowledger.record(before, after, led)
    c = sqlite3.connect(after)
    rowledger.revert(c, led)
    assert c.execute("SELECT rowid FROM items_fts WHERE items_fts MATCH"
                     " 'pardon'").fetchall() == []
    # rank 1: compare the index with its content table, not only itself
    c.execute("INSERT INTO items_fts(items_fts, rank) VALUES"
              " ('integrity-check', 1)")
    c.close()


def test_a_cell_moved_since_is_left_and_named(chain):
    before, after, led = chain
    rowledger.record(before, after, led)
    c = sqlite3.connect(after)
    c.execute("UPDATE persons SET entry_count = 6 WHERE id = 10")  # a later pass
    c.execute("UPDATE persons SET name = 'W. Stakford' WHERE id = 12")
    c.commit()
    got = rowledger.revert(c, led)
    left = {(t, k) for t, k, _ in got["left"]}
    assert ("persons", "10") in left and ("persons", "12") in left
    assert c.execute("SELECT entry_count FROM persons WHERE id = 10"
                     ).fetchone()[0] == 6
    assert c.execute("SELECT COUNT(*) FROM persons WHERE id = 12"
                     ).fetchone()[0] == 1
    # everything else went back
    assert c.execute("SELECT location_id FROM entries WHERE id = 2"
                     ).fetchone()[0] is None
    c.close()


def test_the_revert_again_puts_back_nothing(chain):
    before, after, led = chain
    rowledger.record(before, after, led)
    c = sqlite3.connect(after)
    rowledger.revert(c, led)
    again = rowledger.revert(c, led)
    assert again["restored"] == 0 and again["left"] == []
    c.close()
    assert _state(after) == _state(before)


def test_the_ledger_marks_what_it_put_back(chain):
    before, after, led = chain
    rowledger.record(before, after, led)
    c = sqlite3.connect(after)
    rowledger.revert(c, led)
    c.close()
    assert {r["status"] for r in rowledger.read(led)} == {"reverted"}


def test_recording_over_a_ledger_is_refused(chain):
    before, after, led = chain
    rowledger.record(before, after, led)
    with pytest.raises(rowledger.RowLedgerError):
        rowledger.record(before, after, led)


def test_a_blob_and_a_float_survive_the_ledger(tmp_path):
    before, after = str(tmp_path / "b.db"), str(tmp_path / "a.db")
    for p in (before, after):
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, b BLOB, f REAL)")
        c.execute("INSERT INTO t VALUES (1, x'00ff', 0.1)")
        c.commit()
        c.close()
    c = sqlite3.connect(after)
    c.execute("UPDATE t SET b = x'0102', f = 1.0 / 3")
    c.execute("INSERT INTO t VALUES (2, x'ff', 2.5e-9)")
    c.commit()
    led = str(tmp_path / "l.csv")
    rowledger.record(before, after, led)
    rowledger.revert(c, led)
    assert c.execute("SELECT * FROM t").fetchall() == [(1, b"\x00\xff", 0.1)]
    c.close()


def test_the_command_records_and_reverts(chain, capsys):
    before, after, led = chain
    assert rowledger.main(["record", before, after, "--out", led]) == 0
    assert rowledger.main(["revert", after, "--ledger", led]) == 0
    assert _state(after) == _state(before)


def test_the_command_refuses_a_missing_ledger(tmp_path):
    db = str(tmp_path / "x.db")
    sqlite3.connect(db).close()
    assert rowledger.main(["revert", db, "--ledger",
                           str(tmp_path / "none.csv")]) == 2


def test_a_table_rebuilt_by_delete_and_insert_is_read_by_content(tmp_path):
    """`etl.urlmap` deletes and re-inserts every redirect: by rowid all of
    them move; by content only the new one is added."""
    before, after = str(tmp_path / "b.db"), str(tmp_path / "a.db")
    for p in (before, after):
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE url_redirects (old_path TEXT PRIMARY KEY,"
                  " new_path TEXT, kind TEXT)")
        c.executemany("INSERT INTO url_redirects VALUES (?,?,'entry')",
                      [(f"/entry/a-{i}", f"/entry/x.{i}") for i in range(5)])
        c.commit()
        c.close()
    c = sqlite3.connect(after)
    rows = c.execute("SELECT * FROM url_redirects").fetchall()
    c.execute("DELETE FROM url_redirects")
    c.executemany("INSERT INTO url_redirects VALUES (?,?,?)",
                  [("/entry/new-1", "/entry/y.1", "entry")] + rows)
    c.commit()
    led = str(tmp_path / "l.csv")
    assert rowledger.record(before, after, led) == \
        {"added": 1, "removed": 0, "changed": 0}
    rowledger.revert(c, led)
    assert sorted(c.execute("SELECT * FROM url_redirects")) == sorted(rows)
    c.close()


def test_an_fts_table_a_trigger_keeps_is_left_to_its_trigger(tmp_path):
    """`entries_fts` is kept by triggers on `entries`: a second, manual
    `delete` would corrupt the index."""
    before, after = str(tmp_path / "b.db"), str(tmp_path / "a.db")
    for p in (before, after):
        c = sqlite3.connect(p)
        c.executescript("""
            CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT);
            CREATE VIRTUAL TABLE notes_fts USING fts5(body, content='notes',
                content_rowid='id');
            CREATE TRIGGER notes_ad AFTER DELETE ON notes BEGIN
              INSERT INTO notes_fts(notes_fts, rowid, body)
              VALUES ('delete', old.id, old.body); END;
            CREATE TRIGGER notes_ai AFTER INSERT ON notes BEGIN
              INSERT INTO notes_fts(rowid, body) VALUES (new.id, new.body); END;
            INSERT INTO notes VALUES (1, 'held words');
        """)
        c.commit()
        c.close()
    c = sqlite3.connect(after)
    c.execute("INSERT INTO notes VALUES (2, 'Stakford words')")
    c.commit()
    led = str(tmp_path / "l.csv")
    rowledger.record(before, after, led)
    rowledger.revert(c, led)
    assert c.execute("SELECT rowid FROM notes_fts WHERE notes_fts MATCH"
                     " 'words'").fetchall() == [(1,)]
    c.execute("INSERT INTO notes_fts(notes_fts, rank) VALUES"
              " ('integrity-check', 1)")
    c.close()


def test_an_added_row_already_gone_is_no_row_left(tmp_path):
    """The served corpus's stamps are withdrawn by triggers: the revert's own
    UPDATE of an entry deletes `meta.subject_facts_stamp`, which the chain
    had added, before the ledger reaches it (rehearsed 2026-12-15). A row
    the revert would delete and nothing holds is gone, not left; a row held
    at its rowid with other values is left."""
    before, after = str(tmp_path / "b.db"), str(tmp_path / "a.db")
    for p in (before, after):
        c = sqlite3.connect(p)
        c.executescript("""
            CREATE TABLE entries (id INTEGER PRIMARY KEY, place INTEGER);
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TRIGGER stamp_stale AFTER UPDATE ON entries BEGIN
              DELETE FROM meta WHERE key = 'stamp'; END;
            INSERT INTO entries VALUES (1, NULL);
        """)
        c.commit()
        c.close()
    c = sqlite3.connect(after)
    c.execute("UPDATE entries SET place = 7 WHERE id = 1")
    c.execute("INSERT INTO meta VALUES ('stamp', 's1')")   # re-stamped after
    c.execute("INSERT INTO meta VALUES ('other', 'o1')")
    c.commit()
    led = str(tmp_path / "l.csv")
    rowledger.record(before, after, led)
    c.execute("UPDATE meta SET value = 'o2' WHERE key = 'other'")  # moved
    c.commit()
    got = rowledger.revert(c, led)
    assert [(t, why) for t, _, why in got["left"]] == \
        [("meta", "the row moved since")]
    assert got["gone"] == 1
    assert c.execute("SELECT * FROM entries").fetchall() == [(1, None)]
    c.close()


def test_a_removed_row_whose_key_a_later_write_holds_is_left_and_named(
        chain, capsys):
    """The review of 2026-12-15: every served write ends with a stamp, an
    INSERT OR REPLACE into `meta`, so after any later write the ledger's
    removed `meta` rows meet their key held again. The revert raised a
    UNIQUE constraint and put back nothing; now the later row stands, left
    and named, and the rest of the ledger is put back."""
    before, after, ledger = chain
    rowledger.record(before, after, ledger)
    c = sqlite3.connect(after)
    c.execute("INSERT OR REPLACE INTO meta VALUES ('build_date', 'later')")
    c.commit()
    c.close()
    assert rowledger.main(["revert", after, "--ledger", ledger]) == 1
    err = capsys.readouterr().err
    assert "its key is held again" in err
    c = sqlite3.connect(after)
    assert c.execute("SELECT value FROM meta WHERE key = 'build_date'"
                     ).fetchone() == ("later",)
    assert c.execute("SELECT entry_count FROM persons WHERE id = 10"
                     ).fetchone() == (4,)
    assert c.execute("SELECT count(*) FROM persons WHERE id = 12"
                     ).fetchone() == (0,)
    assert c.execute("SELECT count(*) FROM redirects WHERE old_path ="
                     " '/entry/new-1'").fetchone() == (0,)
    c.close()


def test_a_removed_item_comes_back_to_its_fts(tmp_path):
    """A row the companions removed from a table an FTS5 index reads by
    content comes back with its index row: the index is asked again."""
    before = str(tmp_path / "before.db")
    after = str(tmp_path / "after.db")
    _db(before).close()
    import shutil
    shutil.copy(before, after)
    c = sqlite3.connect(after)
    c.execute("INSERT INTO items_fts (items_fts, rowid, item_text) VALUES"
              " ('delete', 100, 'Grant to John')")
    c.execute("DELETE FROM entry_items WHERE id = 100")
    c.commit()
    c.close()
    ledger = str(tmp_path / "ledger.csv")
    rowledger.record(before, after, ledger)
    c = sqlite3.connect(after)
    got = rowledger.revert(c, ledger)
    assert got["restored"] == 1 and not got["left"]
    assert [r for (r,) in c.execute(
        "SELECT rowid FROM items_fts WHERE items_fts MATCH 'grant'")] == [100]
    c.execute("INSERT INTO items_fts (items_fts, rank) VALUES"
              " ('integrity-check', 1)")
    c.close()


def test_the_revert_is_one_transaction_with_only_removed_rows(
        tmp_path, monkeypatch):
    """A removed row goes back inside a savepoint; with no write before it,
    a savepoint would open the transaction itself and its release commit
    it, so a failure on a later row left the earlier ones written."""
    before = str(tmp_path / "before.db")
    after = str(tmp_path / "after.db")
    c = _db(before)
    c.execute("INSERT INTO entry_items VALUES (102, 2, 'Like to Thomas')")
    c.execute("INSERT INTO items_fts (rowid, item_text) VALUES"
              " (102, 'Like to Thomas')")
    c.commit()
    c.close()
    import shutil
    shutil.copy(before, after)
    c = sqlite3.connect(after)
    for rid, text in ((100, "Grant to John"), (102, "Like to Thomas")):
        c.execute("INSERT INTO items_fts (items_fts, rowid, item_text)"
                  " VALUES ('delete', ?, ?)", (rid, text))
    c.execute("DELETE FROM entry_items WHERE id IN (100, 102)")
    c.commit()
    c.close()
    ledger = str(tmp_path / "ledger.csv")
    rowledger.record(before, after, ledger)
    calls = []
    real = rowledger._fts

    def fails_second(conn, fts, table, row, op):
        calls.append(op)
        if len(calls) == 2:
            raise RuntimeError("the second row fails")
        return real(conn, fts, table, row, op)
    monkeypatch.setattr(rowledger, "_fts", fails_second)
    c = sqlite3.connect(after)
    with pytest.raises(RuntimeError):
        rowledger.revert(c, ledger)
    c.close()
    c = sqlite3.connect(after)
    assert c.execute("SELECT count(*) FROM entry_items").fetchone() == (0,)
    c.close()


def test_a_cell_rewritten_with_an_equal_value_of_another_type_is_left(
        tmp_path):
    """5 and 5.0 compare equal in Python; a later pass that wrote 5.0 where
    the companions wrote 5 wrote a cell of its own, which the revert must
    leave, not put back over."""
    before = str(tmp_path / "before.db")
    after = str(tmp_path / "after.db")
    c = sqlite3.connect(before)
    c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v)")  # no affinity
    c.execute("INSERT INTO t VALUES (1, 3)")
    c.commit()
    c.close()
    import shutil
    shutil.copy(before, after)
    c = sqlite3.connect(after)
    c.execute("UPDATE t SET v = 5 WHERE id = 1")
    c.commit()
    c.close()
    ledger = str(tmp_path / "ledger.csv")
    rowledger.record(before, after, ledger)
    c = sqlite3.connect(after)
    c.execute("UPDATE t SET v = 5.0 WHERE id = 1")
    c.commit()
    got = rowledger.revert(c, ledger)
    assert got["restored"] == 0 and len(got["left"]) == 1
    assert c.execute("SELECT v, typeof(v) FROM t").fetchone() == (5.0, "real")
    c.close()
