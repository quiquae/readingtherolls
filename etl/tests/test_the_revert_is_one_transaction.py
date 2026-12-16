"""The revert of the lost pages' insert and its companions, ONE transaction.

The review of 2026-12-15, its finding 2: with one of the 63 acts written since
by a later pass (`date_confidence`, as `etl.sequence --only` marks a row),
`etl.rowledger revert` put back every companion row of it (its items, its
persons, its identity, its themes) and `etl.lostpages --revert` then left it:
an entry with no identity, items, persons or themes. `etl.lostpages --revert
--companions CSV` asks both in one transaction and commits only where the
lost pages' revert deletes every row it added and the row ledger leaves
nothing but what the revert order works out again (the stamps in `meta`, the
facet counts, the stored totals); else nothing is written and both ledgers
stand as they were.
"""
import shutil
import sqlite3

import pytest

from etl import lostpages as lp
from etl import rowledger
from etl.textnorm import text_hash


def _act(slug, order, text, **kw):
    act = {"leaf": 12, "page_number": 3, "raw_date_text": "Nov. 14",
           "entry_date": "1387-11-14", "date_confidence": "inferred",
           "year": 1387, "month": 11, "regnal_year": 11, "reign": "ric2",
           "membrane": "8", "source_url": "https://archive.org/details/vol/page/n11",
           "source_ref": "vol p. 3", "folio": None, "ocr_confidence": 91,
           "raw_location_text": "Westminster", "primary_type": "grant",
           "entry_order": order, "slug": slug, "entry_text": text}
    act.update(kw)
    return act


ACTS = [_act("patent-ia_vol-00001a", 1.01, "Grant to Gilbert Stakford, trumpour."),
        _act("patent-ia_vol-00001b", 1.02, "Pardon to John Commartyn.")]


def _result(acts):
    return {"refused_pages": [],
            "volumes": [{"identifier": "vol", "volume_id": 1,
                         "refused": False, "new": acts}]}


def _base(path):
    cols = ", ".join(f"{c} {'TEXT' if c in lp.TEXT_COLUMNS else 'INTEGER'}"
                     for c in lp.ROW_COLUMNS if c != "slug")
    c = sqlite3.connect(path)
    c.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (7, 'ric2'), (8, 'hen4');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " roll_type_id INTEGER, monarch_id INTEGER, entry_count INTEGER);"
        "INSERT INTO volumes VALUES (1, 'patent/ia_vol', 3, 7, 2);"
        f"CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE, {cols},"
        " is_canonical INTEGER, like_of_entry_id INTEGER, location_id INTEGER);"
        "CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INTEGER,"
        " item_text TEXT);"
        "CREATE TABLE entry_persons (entry_id INTEGER, person_id INTEGER);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, name TEXT,"
        " entry_count INTEGER);"
        "INSERT INTO persons VALUES (10, 'John de Sandale', 4);"
        "CREATE TABLE facet_counts (facet TEXT NOT NULL, value TEXT NOT NULL,"
        " label TEXT, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (facet, value));"
        "INSERT INTO facet_counts VALUES ('decade', '1380', '1380s', 2);"
        "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);"
        "CREATE TABLE person_folds (person_id INTEGER, fold TEXT,"
        " PRIMARY KEY (person_id, fold)) WITHOUT ROWID;"
        "CREATE TABLE attestations (id INTEGER PRIMARY KEY, uri TEXT,"
        " native_ref TEXT);"
        "INSERT INTO meta VALUES ('build_date', 'before'), ('entry_count', '2');")
    for i, (leaf, text) in enumerate([(11, "Grant to the prior of Montacute."),
                                       (13, "Licence to the abbot of Selby.")], 1):
        c.execute(
            "INSERT INTO entries (slug, volume_id, roll_type_id, monarch_id,"
            " source, source_url, entry_text, entry_order, leaf, text_hash,"
            " date_confidence, n_items, is_canonical) VALUES"
            " (?,1,3,7,'ia','u',?,?,?,?,'inferred',1,1)",
            (f"patent-ia_vol-{i:05d}", text, i, leaf, text_hash(text)))
    c.commit()
    return c


def _companions(c, ids):
    """What the chain does: a place and the canonical flag on each added row,
    an item and a person link for each, a held person's count raised, a facet
    count raised, a volume's stored total raised, the stamps rewritten by
    INSERT OR REPLACE (each a new rowid)."""
    for eid in ids.values():
        c.execute("UPDATE entries SET location_id = 5, is_canonical = 1"
                  " WHERE id = ?", (eid,))
        c.execute("INSERT INTO entry_items (entry_id, item_text) VALUES (?, 'x')",
                  (eid,))
        c.execute("INSERT INTO entry_persons VALUES (?, 10)", (eid,))
    c.execute("UPDATE persons SET entry_count = 6 WHERE id = 10")
    c.execute("INSERT INTO persons VALUES (12, 'Gilbert Stakford', 1)")
    c.execute("INSERT INTO person_folds VALUES (12, 'gilbert stakford')")
    c.execute("UPDATE facet_counts SET n = 4")
    c.execute("UPDATE volumes SET entry_count = 4")
    c.execute("INSERT OR REPLACE INTO meta VALUES ('build_date', 'after')")
    c.execute("INSERT OR REPLACE INTO meta VALUES ('entry_count', '4')")
    c.commit()


def _state(path):
    c = sqlite3.connect(path)
    out = {}
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'"
                          " AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        out[t] = sorted(c.execute(f'SELECT * FROM "{t}"').fetchall(), key=repr)
    c.close()
    return out


@pytest.fixture()
def written(tmp_path):
    """The corpus before the insert, the served file after the insert and its
    companions, the rows ledger and the companions' row ledger."""
    base = str(tmp_path / "base.db")
    served = str(tmp_path / "served.db")
    mid = str(tmp_path / "mid.db")
    _base(base).close()
    shutil.copy(base, served)
    rows = str(tmp_path / "rows.csv")
    c = sqlite3.connect(served)
    lp.apply_rows(c, lp.rows_to_add(c, _result(ACTS)), rows)
    ids = dict(c.execute("SELECT slug, id FROM entries WHERE slug IN (?, ?)",
                         (ACTS[0]["slug"], ACTS[1]["slug"])))
    c.close()
    shutil.copy(served, mid)
    c = sqlite3.connect(served)
    _companions(c, ids)
    c.close()
    companions = str(tmp_path / "companions.csv")
    rowledger.record(mid, served, companions)
    return {"base": base, "served": served, "rows": rows,
            "companions": companions, "ids": ids}


def _later(path, *sql):
    c = sqlite3.connect(path)
    for s in sql:
        c.execute(s[0], s[1:]) if isinstance(s, tuple) else c.execute(s)
    c.commit()
    c.close()


def _revert(w):
    c = sqlite3.connect(w["served"])
    try:
        return lp.revert_with_companions(c, w["rows"], w["companions"])
    finally:
        c.close()


def _bytes(*paths):
    return [open(p, "rb").read() for p in paths]


def test_the_insert_and_its_companions_go_back_together(written):
    got = _revert(written)
    assert got["committed"] and got["deleted"] == 2
    assert got["left"] == [] and got["companions_left"] == []
    assert _state(written["served"]) == _state(written["base"])
    assert {r["status"] for r in lp.read_csv(written["rows"], lp.ROW_FIELDS)} \
        == {"withdrawn"}
    assert {r["status"] for r in rowledger.read(written["companions"])} \
        == {"reverted"}


def test_a_row_a_later_pass_wrote_refuses_both_and_writes_nothing(written):
    """The review's case: the row ledger would put back the companions' rows
    of an act the insert's revert then leaves. Both are rolled back."""
    slug = ACTS[0]["slug"]
    _later(written["served"], ("UPDATE entries SET date_confidence ="
                               " 'uncertain' WHERE slug = ?", slug))
    before = _state(written["served"])
    ledgers = _bytes(written["rows"], written["companions"])
    got = _revert(written)
    assert not got["committed"] and got["deleted"] == 0
    assert dict(got["left"]) == {slug: "a later pass wrote date_confidence"}
    assert _state(written["served"]) == before
    assert _bytes(written["rows"], written["companions"]) == ledgers


def test_a_later_stamp_is_left_to_be_worked_out_again(written):
    """Every served write ends with a stamp, so after any later write the
    ledger's removed `meta` rows meet their keys held again: left, named, and
    worked out again by the revert order's `stamp_corpus`, never refusing."""
    _later(written["served"],
           "INSERT OR REPLACE INTO meta VALUES ('build_date', 'later')")
    got = _revert(written)
    assert got["committed"] and got["deleted"] == 2
    assert got["companions_left"] == []
    assert [(t, why.split(" (")[0]) for t, _, why in got["worked_out_again"]] \
        == [("meta", "its key is held again")]
    after, base = _state(written["served"]), _state(written["base"])
    assert ("build_date", "later") in after.pop("meta")
    base.pop("meta")
    assert after == base


def test_facet_counts_a_later_pass_rebuilt_are_worked_out_again(written):
    """`etl.precompute --only facets` rebuilds the facet counts by DELETE and
    INSERT, and every date write runs it; the revert order runs it again."""
    _later(written["served"], "DELETE FROM facet_counts",
           "INSERT INTO facet_counts VALUES ('decade', '1380', '1380s', 7)")
    got = _revert(written)
    assert got["committed"] and got["deleted"] == 2
    assert [t for t, _, _ in got["worked_out_again"]] == ["facet_counts"]


def test_a_stored_total_a_later_pass_moved_is_worked_out_again(written):
    _later(written["served"], "UPDATE volumes SET entry_count = 9")
    got = _revert(written)
    assert got["committed"]
    assert [(t, why) for t, _, why in got["worked_out_again"]] \
        == [("volumes", "entry_count moved since")]


def test_a_companion_row_a_later_pass_moved_refuses_both(written):
    """A held person's count is no stored total the revert order works out
    again: a later pass's write there is the companions' own row moved, and
    the revert waits for a person."""
    _later(written["served"], "UPDATE persons SET entry_count = 9 WHERE id = 10")
    before = _state(written["served"])
    ledgers = _bytes(written["rows"], written["companions"])
    got = _revert(written)
    assert not got["committed"] and got["deleted"] == 0
    assert got["left"] == []
    assert [(t, k, why) for t, k, why in got["companions_left"]] \
        == [("persons", "10", "entry_count moved since")]
    assert _state(written["served"]) == before
    assert _bytes(written["rows"], written["companions"]) == ledgers


def test_the_row_ledgers_revert_can_leave_its_transaction_open(written):
    c = sqlite3.connect(written["served"])
    ledger = _bytes(written["companions"])
    before = _state(written["served"])
    got = rowledger.revert(c, written["companions"], commit=False)
    assert c.in_transaction and got["restored"] > 0
    assert {r["status"] for r in got["rows"]} == {"reverted"}
    assert _bytes(written["companions"]) == ledger      # saved by its caller
    c.rollback()
    c.close()
    assert _state(written["served"]) == before


def test_a_revert_that_cannot_commit_keeps_both_ledgers(written):
    reader = sqlite3.connect(written["served"], timeout=0.2)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM entries").fetchone()
    before = _state(written["served"])
    ledgers = _bytes(written["rows"], written["companions"])
    c = sqlite3.connect(written["served"], timeout=0.2)
    with pytest.raises(sqlite3.OperationalError):
        lp.revert_with_companions(c, written["rows"], written["companions"])
    c.close()
    reader.rollback()
    reader.close()
    assert _state(written["served"]) == before
    assert _bytes(written["rows"], written["companions"]) == ledgers


def test_a_failure_between_the_two_reverts_writes_nothing(written, monkeypatch):
    def fails(conn, ledger):
        raise RuntimeError("the insert's revert fails")
    monkeypatch.setattr(lp, "_revert_loop", fails)
    before = _state(written["served"])
    ledgers = _bytes(written["rows"], written["companions"])
    with pytest.raises(RuntimeError):
        _revert(written)
    assert _state(written["served"]) == before
    assert _bytes(written["rows"], written["companions"]) == ledgers


def test_a_missing_companions_ledger_writes_nothing(written, tmp_path):
    before = _state(written["served"])
    c = sqlite3.connect(written["served"])
    with pytest.raises(lp.LostPagesError, match="no ledger"):
        lp.revert_with_companions(c, written["rows"], str(tmp_path / "none.csv"))
    c.close()
    assert _state(written["served"]) == before


def test_the_command_reverts_with_its_companions(written, capsys):
    assert lp.main([written["served"], "--revert", "--rows", written["rows"],
                    "--companions", written["companions"]]) == 0
    out = capsys.readouterr().out
    assert "deleted 2" in out and "then:" in out
    assert _state(written["served"]) == _state(written["base"])


def test_the_command_refuses_and_says_nothing_was_written(written, capsys):
    _later(written["served"], ("UPDATE entries SET date_confidence ="
                               " 'uncertain' WHERE slug = ?", ACTS[1]["slug"]))
    assert lp.main([written["served"], "--revert", "--rows", written["rows"],
                    "--companions", written["companions"]]) == 1
    out = capsys.readouterr().out
    assert "nothing written" in out
    assert ACTS[1]["slug"] in out and "date_confidence" in out


def test_companions_without_revert_is_refused(written, capsys):
    before = _state(written["served"])
    assert lp.main([written["served"], "--companions",
                    written["companions"]]) == 2
    assert "--companions goes with --revert" in capsys.readouterr().err
    assert _state(written["served"]) == before


def test_an_added_entry_gone_or_renamed_refuses_both(written):
    """The review of the one transaction, its finding 1: an added entry the
    loop finds by no slug is a later pass's write too (renamed, deleted); its
    companions' rows must not go back without it."""
    _later(written["served"], ("UPDATE entries SET slug = 'renamed' WHERE"
                               " slug = ?", ACTS[0]["slug"]))
    before = _state(written["served"])
    ledgers = _bytes(written["rows"], written["companions"])
    got = _revert(written)
    assert not got["committed"] and got["absent"] == [ACTS[0]["slug"]]
    assert _state(written["served"]) == before
    assert _bytes(written["rows"], written["companions"]) == ledgers


def test_a_companion_row_a_later_pass_replaced_refuses_both(written):
    """Its finding 2: a row the companions added that a later pass replaced
    (here a minted person's fold, rewritten by a later `--only folds`) is
    found neither at its key nor by its content. Counted "already gone", the
    revert deleted the person and left the later fold naming no one."""
    _later(written["served"], "DELETE FROM person_folds WHERE person_id = 12",
           "INSERT INTO person_folds VALUES (12, 'gilbert stakforde')")
    before = _state(written["served"])
    ledgers = _bytes(written["rows"], written["companions"])
    got = _revert(written)
    assert not got["committed"]
    assert [(t, why) for t, _, why in got["companions_left"]] \
        == [("person_folds", "the row is gone since")]
    assert _state(written["served"]) == before
    assert _bytes(written["rows"], written["companions"]) == ledgers


def test_an_attestation_naming_an_added_entry_refuses_its_delete(written):
    """`attestations.native_ref` names an entry by its id as text
    (`etl.federate`); one a later pass wrote keeps its entry."""
    eid = written["ids"][ACTS[1]["slug"]]
    _later(written["served"], ("INSERT INTO attestations (uri, native_ref)"
                               " VALUES ('patent-close:ep9', ?)", str(eid)))
    got = _revert(written)
    assert not got["committed"]
    assert dict(got["left"]) == {
        ACTS[1]["slug"]: "pointed at by attestations.native_ref"}


def test_the_rows_ledger_given_as_companions_writes_nothing(written, capsys):
    before = _state(written["served"])
    assert lp.main([written["served"], "--revert", "--rows", written["rows"],
                    "--companions", written["rows"]]) == 2
    assert "Nothing reverted" in capsys.readouterr().err
    assert _state(written["served"]) == before


def test_a_ledger_that_cannot_be_written_fails_before_the_commit(written):
    """Both ledgers are written before the commit and renamed after it: a
    ledger that cannot be written (a directory where its temporary file goes)
    fails the revert with nothing committed, not after it with one ledger
    saved and the other saying `acted` over rows put back."""
    import os
    os.mkdir(written["companions"] + ".tmp")
    before = _state(written["served"])
    ledgers = _bytes(written["rows"], written["companions"])
    with pytest.raises(OSError):
        _revert(written)
    assert _state(written["served"]) == before
    assert _bytes(written["rows"], written["companions"]) == ledgers
    assert not os.path.exists(written["rows"] + ".tmp")
