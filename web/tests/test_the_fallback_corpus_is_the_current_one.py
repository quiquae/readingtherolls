"""With ROLLS_DB unset, the site must open the corpus the origin serves.

On this machine `data/rolls.db` is a 0.68 GB build from August holding
127,894 persons; `data/rolls_current.db` points at the 5.5 GB corpus the
origin serves, 285,423. `resolve_db_path` preferred the first of those,
so a plain `uvicorn web.app:app` came up two months stale and said
nothing about it.

On 2026-09-26 that cost half an hour: a fix to the Mortimer family page
was verified against the stale corpus, where the bug being fixed CANNOT
APPEAR -- its `mort` bucket holds 31 people where production holds 59,
and it has no index cross-reference to `markh` at all. The page looked
right because the data could not be wrong.

CLAUDE.md had described the correct order since somebody created the
`rolls_current.db` pointer. The documentation was right and the code had
never been changed, which is why this test pins the ORDER and not just
the existence of a fallback.
"""
from __future__ import annotations

from pathlib import Path

from web.config import CORPUS_NAMES, REPO_ROOT, resolve_db_path


def test_the_current_corpus_is_preferred_over_the_old_name():
    assert CORPUS_NAMES.index("rolls_current.db") < CORPUS_NAMES.index("rolls.db"), (
        "data/rolls.db is the August build; preferring it is how a dev"
        " server comes up two months stale and says nothing")


def test_the_env_var_still_wins(monkeypatch, tmp_path):
    db = tmp_path / "elsewhere.db"
    db.write_bytes(b"")
    monkeypatch.setenv("ROLLS_DB", str(db))
    assert resolve_db_path() == db


def test_a_relative_env_var_is_read_from_the_repo_root(monkeypatch):
    monkeypatch.setenv("ROLLS_DB", "data/fixture.db")
    assert resolve_db_path() == REPO_ROOT / "data" / "fixture.db"


def test_the_first_name_that_exists_is_chosen(monkeypatch, tmp_path):
    """Order, not presence. Both names exist here, as they do in the real
    checkout, and the current one must win."""
    monkeypatch.delenv("ROLLS_DB", raising=False)
    root = tmp_path
    (root / "data").mkdir()
    for name in CORPUS_NAMES:
        (root / "data" / name).write_bytes(b"")
    monkeypatch.setattr("web.config.REPO_ROOT", root)
    assert resolve_db_path().name == CORPUS_NAMES[0]


def test_the_older_name_still_starts_an_older_checkout(monkeypatch, tmp_path):
    """A checkout that predates the rolls_current.db pointer must still
    find a corpus rather than silently dropping to the fixture."""
    monkeypatch.delenv("ROLLS_DB", raising=False)
    root = tmp_path
    (root / "data").mkdir()
    (root / "data" / "rolls.db").write_bytes(b"")
    monkeypatch.setattr("web.config.REPO_ROOT", root)
    assert resolve_db_path().name == "rolls.db"


def test_with_no_corpus_at_all_it_falls_to_the_fixture(monkeypatch, tmp_path):
    monkeypatch.delenv("ROLLS_DB", raising=False)
    (tmp_path / "data").mkdir()
    monkeypatch.setattr("web.config.REPO_ROOT", tmp_path)
    assert resolve_db_path().name == "fixture.db"


def test_this_checkout_opens_the_corpus_the_origin_serves(monkeypatch):
    """The real one, not a tmp_path. Skips where neither name is present."""
    monkeypatch.delenv("ROLLS_DB", raising=False)
    import sqlite3
    import pytest
    p = resolve_db_path()
    if not p.exists() or p.name == "fixture.db":
        pytest.skip("no corpus in this checkout")
    n = sqlite3.connect(f"file:{p}?mode=ro", uri=True).execute(
        "SELECT COUNT(*) FROM persons").fetchone()[0]
    assert n > 200_000, (
        f"{p.name} holds {n:,} persons. The August build holds 127,894 and"
        " the served corpus 285,423, so this is the stale one.")
