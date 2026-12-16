"""`/families/d` opened on eight unreadable strings before a real name.

    D'cnom  D'dioaes  D'HOOE  D'IUOR  D'libaXe  D'libaZ  D'tdmoot
    D'uwenavic   ... then Daalun

They led the page because the sort was `LOWER(label)` and the apostrophe
is 39 where "a" is 97, so EVERY apostrophe form sorted ahead of its
letter. That is a sorting artifact, not a verdict about which strings
are OCR noise -- the separate and much harder question of which of
100,204 surname groups are names at all is untouched by this, and
`DaAvE` is still second because it genuinely sorts there.

The order is set in two places that must agree: the cached Python sort
in `_label_rows` and the SQL fallback in `_shard_sql` used while that
cache builds. Both now key on `fold_name`, registered once on the
connection in `web/db.py`, with the raw label as tie-break.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl.textnorm import fold_name


OBSERVED = ["D'cnom", "D'dioaes", "D'HOOE", "D'IUOR", "D'libaXe",
            "D'libaZ", "D'tdmoot", "D'uwenavic", "Daalun", "DaAvE",
            "Dabbel", "D'Arcy", "Dabernoun"]


def _python_key(label):
    """The key `_label_rows` uses."""
    return (fold_name(label or ""), (label or "").lower(), "")


def test_an_apostrophe_no_longer_leads_its_letter():
    ordered = sorted(OBSERVED, key=_python_key)
    assert ordered[0] == "Daalun", f"page still opens on {ordered[0]!r}"
    assert not ordered[0].startswith("D'")


def test_the_old_sort_is_what_produced_the_bug():
    """Proves the diagnosis rather than asserting it: under the ORIGINAL
    key the eight apostrophe forms really do take the first eight places.
    If this ever stops being true the explanation above is wrong."""
    old = sorted(OBSERVED, key=lambda s: s.lower())
    assert all(n.startswith("D'") for n in old[:8]), old[:8]
    assert old[0] == "D'Arcy"


def test_a_real_name_is_filed_where_a_printed_index_puts_it():
    """D'Arcy folds to `darcy`, so it belongs after the Dab-s and before
    anything folding to `dc`-- which is where a printed index puts it, and
    not at the head of the letter where ASCII put it."""
    ordered = sorted(OBSERVED, key=_python_key)
    i = ordered.index("D'Arcy")
    before = [fold_name(n) for n in ordered[:i]]
    after = [fold_name(n) for n in ordered[i + 1:]]
    assert all(f < "darcy" for f in before), before
    assert all(f > "darcy" for f in after), after
    assert "dabernoun" in before, "should sit after the Dab-s"
    assert "dcnom" in after, "should sit before the D'c-s"


def test_both_sort_paths_agree():
    """The SQL fallback and the cached Python sort must order identically,
    or a reader sees one order with a warm cache and another with a cold
    one. One definition is registered on the connection for this reason."""
    conn = sqlite3.connect(":memory:")
    conn.create_function("fold_name", 1, lambda s: fold_name(s or ""),
                         deterministic=True)
    conn.execute("CREATE TABLE f (label TEXT, surname_key TEXT)")
    conn.executemany("INSERT INTO f VALUES (?, '')",
                     [(n,) for n in OBSERVED])
    sql = [r[0] for r in conn.execute(
        "SELECT label FROM f ORDER BY fold_name(label), LOWER(label),"
        " surname_key")]
    py = sorted(OBSERVED, key=_python_key)
    assert sql == py, f"\n sql={sql}\n  py={py}"


def test_the_connection_really_registers_fold_name(tmp_path):
    """web/db.py must install it, or the SQL fallback raises 'no such
    function' the first time a COLD worker serves a shard -- the one path
    no warm test exercises.

    This calls connect() and runs the function, rather than reading the
    source for `create_function`. An earlier version of this test did the
    latter, which passes against a file that mentions the name in a
    comment and fails against a correct one that registers it elsewhere.
    """
    from web.db import connect
    empty = tmp_path / "x.db"
    sqlite3.connect(empty).close()
    conn = connect(str(empty))
    try:
        assert conn.execute("SELECT fold_name(?)", ("D'Arcy",)).fetchone()[0] \
            == "darcy"
        got = [r[0] for r in conn.execute(
            "SELECT label FROM (SELECT ? AS label UNION ALL SELECT ?"
            " UNION ALL SELECT ?) ORDER BY fold_name(label), LOWER(label)",
            ("D'cnom", "Daalun", "D'Arcy"))]
        assert got == ["Daalun", "D'Arcy", "D'cnom"], got
    finally:
        conn.close()


@pytest.mark.parametrize("a,b", [
    ("D'Arcy", "Darcy"),          # same name, two spellings
    ("De la Pole", "Delapole"),
])
def test_punctuation_and_spacing_do_not_separate_one_name(a, b):
    assert fold_name(a) == fold_name(b)
