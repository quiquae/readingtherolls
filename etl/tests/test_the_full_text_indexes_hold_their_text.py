"""etl.verify asks both full-text indexes whether they hold the text each entry
holds now (2026-12-15: the trigram index held 8,014 served rows with a text
they no longer had, and every check passed)."""
import sqlite3
from pathlib import Path

from etl import verify

SCHEMA = Path(__file__).resolve().parents[2] / "db" / "schema_sqlite.sql"


def _db(tmp_path):
    """entries with the two indexes and their triggers, as the schema writes
    them; a row-factory connection, as etl.db.connect gives the gate."""
    stmts, buf = [], ""
    for line in SCHEMA.read_text().splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            stmts.append(buf.strip())
            buf = ""
    want = ("entries_fts USING", "entries_trgm USING",
            "TRIGGER IF NOT EXISTS entries_ai ",
            "TRIGGER IF NOT EXISTS entries_ad ")
    c = sqlite3.connect(tmp_path / "c.db")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT)")
    picked = [s for s in stmts if any(w in s for w in want)]
    assert len(picked) == 4
    for s in picked:
        c.execute(s)
    for t in ("Grant to the abbot of Meaux of a whole tenth.",
              "Pardon to John Smith of Kyngeston.", "", None, "ab"):
        c.execute("INSERT INTO entries (entry_text) VALUES (?)", (t,))
    c.commit()
    return c


def _run(c):
    ck = verify.Checks()
    verify.check_the_full_text_indexes_hold_their_text(c, ck)
    return {name: (status, detail) for status, name, detail in ck.results}


def test_a_corpus_in_step_passes_every_line(tmp_path):
    res = _run(_db(tmp_path))
    assert len(res) == 3
    assert {s for s, _ in res.values()} == {verify.PASS}, res
    assert "0 of 5 rows read" in res[
        "every entry's trigram size is its text's"][1]


def test_a_rewrite_without_the_index_fails_and_is_named(tmp_path):
    c = _db(tmp_path)
    c.execute("UPDATE entries SET entry_text = entry_text || ' before"
              " the feast of Easter' WHERE id = 1")
    c.commit()
    res = _run(c)
    assert res["entries_trgm holds the text each entry holds now"][0] == verify.FAIL
    assert res["entries_fts holds the text each entry holds now"][0] == verify.FAIL
    size = res["every entry's trigram size is its text's"]
    assert size[0] == verify.FAIL and "1 of 5 rows read" in size[1]
    assert "(first: id 1)" in size[1]


def test_a_rewrite_of_the_same_length_is_seen_by_the_rank_check_alone(tmp_path):
    c = _db(tmp_path)
    c.execute("UPDATE entries SET entry_text = replace(entry_text, 'Smith',"
              " 'Smyth') WHERE id = 2")
    c.commit()
    res = _run(c)
    assert res["every entry's trigram size is its text's"][0] == verify.PASS
    assert res["entries_trgm holds the text each entry holds now"][0] == verify.FAIL


def test_a_rebuild_puts_it_right(tmp_path):
    c = _db(tmp_path)
    c.execute("UPDATE entries SET entry_text = 'Writ of aid.' WHERE id = 3")
    c.commit()
    assert _run(c)["entries_trgm holds the text each entry holds now"][0] == verify.FAIL
    for t in ("entries_fts", "entries_trgm"):
        c.execute(f"INSERT INTO {t}({t}) VALUES('rebuild')")
    c.commit()
    assert {s for s, _ in _run(c).values()} == {verify.PASS}


def test_the_gate_writes_nothing(tmp_path):
    """The integrity check is an INSERT, so it counts as a change; what the
    gate must not do is leave one in the file or a transaction open."""
    c = _db(tmp_path)
    f = tmp_path / "c.db"
    before = f.read_bytes()
    _run(c)
    assert not c.in_transaction
    assert f.read_bytes() == before


def test_the_size_rule_is_the_tokenizers():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize='trigram')")
    for i, s in enumerate(["", "ab", "abc", "a b c", "Ēdward ſ ⁊ ñ\n\nx"], 1):
        c.execute("INSERT INTO t(rowid, x) VALUES (?, ?)", (i, s))
        sz = c.execute("SELECT sz FROM t_docsize WHERE id=?", (i,)).fetchone()[0]
        assert sz[0] == max(0, len(s) - 2), (s, sz)


def test_a_read_only_connection_warns_and_advises_no_rebuild(tmp_path):
    """Gates are often asked of the served file opened mode=ro; FTS5's check
    is an INSERT and cannot run there. That is no reason to rebuild."""
    _db(tmp_path).close()
    ro = sqlite3.connect(f"file:{tmp_path / 'c.db'}?mode=ro", uri=True)
    res = _run(ro)
    for t in ("entries_fts", "entries_trgm"):
        status, detail = res[f"{t} holds the text each entry holds now"]
        assert status == verify.WARN and "Rebuild" not in detail, detail
    assert res["every entry's trigram size is its text's"][0] == verify.PASS


def test_a_callers_open_work_survives_the_gate(tmp_path):
    c = _db(tmp_path)
    c.execute("INSERT INTO entries (entry_text) VALUES ('Writ of aid to Hugh.')")
    assert c.in_transaction
    res = _run(c)
    assert {s for s, _ in res.values()} == {verify.PASS}, res
    assert c.in_transaction
    assert c.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 6
    c.commit()
    assert c.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 6


def test_a_trimmed_index_warns(tmp_path):
    """etl.slim_db clears the trigram index for a cold-start host; a gate
    asked of that build says so rather than failing it."""
    c = _db(tmp_path)
    c.execute("INSERT INTO entries_trgm(entries_trgm) VALUES('delete-all')")
    c.commit()
    res = _run(c)
    assert res["entries_trgm holds the text each entry holds now"][0] == verify.WARN
    assert res["every entry's trigram size is its text's"][0] == verify.WARN
    assert res["entries_fts holds the text each entry holds now"][0] == verify.PASS
