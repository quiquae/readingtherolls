"""A place a person names as another is folded, where no rule can see it.

"Westminste" is Westminster with its last letter lost: 34 text links and 18
entries issued there, every one Westminster on the page. It has no
coordinate and does not fold to Westminster's letters, so neither finder of
etl.placefold sees it. The owner said so on 13 December 2026, and a
confirmed row of `place_fold_named.csv` folds it; a proposed row does not.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import placefold, verify
from etl.placefold import fold_verdicts, write_marks

WESTMINSTER = (51.50098, -0.126143)
ROW = {"variant_slug": "westminste", "head_slug": "westminster", "status": "confirmed",
       "decided_by": "owner", "decided_on": "2026-12-13", "note": "cut short"}


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT NOT NULL, county TEXT, latitude REAL,"
        " longitude REAL, entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY, headword TEXT,"
        " entry_type TEXT, county TEXT, see TEXT);")
    c.executemany("INSERT INTO locations (slug, canonical_name, county, latitude,"
                  " longitude, entry_count) VALUES (?,?,?,?,?,?)",
                  [("westminster", "Westminster", "Middlesex", *WESTMINSTER, 182931),
                   ("westminister", "Westminister", None, *WESTMINSTER, 82),
                   ("westminste", "Westminste", None, None, None, 18),
                   ("york", "York", "Yorkshire", 53.96, -1.08, 4000)])
    c.executemany("INSERT INTO printed_index (headword, entry_type, county)"
                  " VALUES (?,'place',?)", [("Westminster", "Middlesex")] * 12)
    c.commit()
    return c


def folded(conn, rows, **kw):
    folds, refused = fold_verdicts(conn, named=rows, **kw)
    return ({f["variant_slug"]: f["head_slug"] for f in folds},
            {r["variant_slug"]: r.get("why") for r in refused if r.get("rule") == "named"})


def test_no_rule_folds_it_alone(conn):
    assert "westminste" not in folded(conn, [])[0]


def test_a_confirmed_row_folds_it(conn):
    assert folded(conn, [ROW])[0]["westminste"] == "westminster"


def test_only_a_confirmed_row_acts(conn, tmp_path):
    path = tmp_path / "named.csv"
    # saved by a spreadsheet: a byte-order mark before the first key
    path.write_text("﻿variant_slug,head_slug,status,decided_by,decided_on,note\n"
                    "westminste,westminster,proposed,,,\n"
                    "york,westminster,rejected,,,\n", encoding="utf-8")
    assert placefold.named_decisions(str(path)) == []
    with open(path, "a", encoding="utf-8") as f:
        f.write("westminste,westminster,confirmed,owner,2026-12-13,cut short\n")
    rows = placefold.named_decisions(str(path))
    assert [(r["variant_slug"], r["status"]) for r in rows] == [("westminste", "confirmed")]
    assert folded(conn, rows)[0]["westminste"] == "westminster"


@pytest.mark.parametrize("row, why", [
    (dict(ROW, variant_slug="nowhere"), "a slug this corpus does not hold"),
    (dict(ROW, head_slug="westminste"), "a record folded into itself"),
])
def test_a_row_that_cannot_stand_is_refused(conn, row, why):
    folds, refused = fold_verdicts(conn, named=[row])
    assert not [f for f in folds if f.get("rule") == "named"]
    assert {r["variant_slug"]: r["why"] for r in refused
            if r.get("rule") == "named"}[row["variant_slug"]] == why


def test_a_person_folds_a_pair_a_finder_would_fold_too(conn):
    folds, _ = fold_verdicts(conn, named=[dict(ROW, variant_slug="westminister")])
    rules = {f["variant_slug"]: f["rule"] for f in folds}
    assert rules["westminister"] == "named"


def test_no_finder_folds_into_a_persons_reading(conn):
    # "Westminste." is Westminste's letters, so the second finder would make
    # Westminste its head: a chain under the person's fold
    conn.execute("INSERT INTO locations (slug, canonical_name, entry_count)"
                 " VALUES ('westminste-2', 'Westminste.', 2)")
    folds, refused = fold_verdicts(conn, named=[ROW])
    assert {f["variant_slug"]: f["head_slug"] for f in folds}["westminste"] == "westminster"
    assert not [f for f in folds if f["head_slug"] == "westminste"]


def test_a_chain_or_loop_among_a_persons_rows_is_refused(conn):
    conn.execute("INSERT INTO locations (slug, canonical_name, entry_count)"
                 " VALUES ('wstminste', 'Wstminste', 1)")
    chain = [dict(ROW, variant_slug="wstminste", head_slug="westminste"), ROW]
    loop = [dict(ROW, variant_slug="wstminste", head_slug="westminste"),
            dict(ROW, variant_slug="westminste", head_slug="wstminste")]
    for rows in (chain, loop):
        folds, why = folded(conn, rows)
        assert "wstminste" not in folds and "westminste" not in folds
        assert why["wstminste"].startswith("a chain")
        assert why["westminste"].startswith("a chain")


def test_a_reading_named_twice_folds_once(conn):
    folds, why = folded(conn, [ROW, dict(ROW, head_slug="york")])
    assert folds["westminste"] == "westminster"
    assert why["westminste"] == "this reading is named twice"


def test_a_mark_a_person_now_holds_says_so(conn):
    write_marks(conn, fold_verdicts(conn, named=[])[0])
    write_marks(conn, fold_verdicts(conn, named=[dict(ROW, variant_slug="westminister")])[0])
    m = conn.execute("SELECT li.verdict, li.decided_by FROM location_identity li"
                     " JOIN locations v ON v.id = li.location_id"
                     " WHERE v.slug = 'westminister'").fetchone()
    assert (m["verdict"], m["decided_by"]) == ("named", "owner")


def test_a_curators_veto_refuses_it(conn):
    folds, refused = folded(conn, [ROW], vetoed={("westminste", "westminster")})
    assert "westminste" not in folds and refused["westminste"] == "a curator's veto"


def test_the_mark_names_the_person(conn):
    folds, _ = fold_verdicts(conn, named=[ROW])
    write_marks(conn, folds)
    m = conn.execute("SELECT li.verdict, li.decided_by, li.basis FROM location_identity li"
                     " JOIN locations v ON v.id = li.location_id"
                     " WHERE v.slug = 'westminste'").fetchone()
    assert m["verdict"] == "named" and m["decided_by"] == "owner"
    assert "named by owner on 2026-12-13" in m["basis"]


def test_the_gate_holds_it_while_its_row_stands(conn, monkeypatch):
    folds, _ = fold_verdicts(conn, named=[ROW])
    write_marks(conn, folds)

    def gate():
        ck = verify.Checks()
        verify.check_a_folded_place_still_points_at_a_place(conn, ck)
        return ck.results[-1][0]
    monkeypatch.setattr(placefold, "named_decisions", lambda path=None: [ROW])
    assert gate() == verify.PASS
    monkeypatch.setattr(placefold, "named_decisions", lambda path=None: [])
    assert gate() == verify.FAIL


def test_the_gate_fails_a_persons_fold_that_does_not_act(conn, monkeypatch):
    write_marks(conn, fold_verdicts(conn, named=[])[0])

    def gate(rows):
        monkeypatch.setattr(placefold, "named_decisions", lambda path=None: rows)
        ck = verify.Checks()
        verify.check_a_folded_place_still_points_at_a_place(conn, ck)
        return ck.results[-1]
    status, _name, detail = gate([ROW])[:3]
    assert status == verify.FAIL and "1 of a person's confirmed folds not acting" in detail
    assert gate([dict(ROW, variant_slug="Westminste")])[0] == verify.FAIL   # a typed capital
    assert gate([dict(ROW, variant_slug="nowhere-here")])[0] == verify.PASS  # nothing to fold
