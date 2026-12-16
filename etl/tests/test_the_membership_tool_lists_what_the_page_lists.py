"""The membership tool lists the people the family page lists.

Until 2026-11-09 `scripts/family_membership_diff.py` restated the family
route's sequence "deliberately rather than importing it", and missed one
step: the page keeps an imported key's members only where their surname
matches the name the printed index cross-referenced
(`web.routes.family.matches_index_name`), and the tool kept them all. On
2026-11-08 it counted 193 people on /family/sanktdmnd where the page, on
the same file, listed 160, and phase 1's "0 of 21,833 families moved"
rests on this tool.

So the sequence is `web.routes.family.family_members`, the page calls it,
and the tool calls it. These tests plant the shape the mirror got wrong:
Mortimer imports the key `mort` because the index prints "Mortuo", and
`mort` also holds a Morte the index never named.
"""
from __future__ import annotations

import sqlite3
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import family_membership_diff as tool                      # noqa: E402
from etl import familymerge                                # noqa: E402
from web import analytics                                  # noqa: E402
from web.routes import family as route                     # noqa: E402


def _corpus() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT,
            canonical_name TEXT, display_name TEXT, forename TEXT,
            surname TEXT, surname_key TEXT, status TEXT,
            name_inferred INTEGER DEFAULT 0, date_min TEXT, date_max TEXT,
            entry_count INTEGER, titles TEXT);
        INSERT INTO persons (slug, canonical_name, forename, surname,
                             surname_key, entry_count) VALUES
            ('roger-de-mortimer', 'Roger de Mortimer', 'Roger',
             'Mortimer', 'mortmr', 40),
            ('edmund-de-mortuo', 'Edmund de Mortuo', 'Edmund',
             'Mortuo', 'mort', 12),
            ('culpabilis-de-morte', 'Culpabilis de Morte', 'Culpabilis',
             'Morte', 'mort', 3);
    """)
    return conn


@pytest.fixture
def mortimer(monkeypatch):
    """The index offers `mort` to Mortimer by the name "Mortuo", and the
    verdict merges it. Both are patched on their modules, which is where
    the page and the tool (old and new) look them up."""
    monkeypatch.setattr(tool, "_INDEX", {})
    monkeypatch.setattr(analytics, "family_label_index", lambda conn: [])

    def similar(conn, key, label, index=None, **kw):
        if key != "mortmr":
            return []
        return [{"key": "mort", "label": "Morte", "index_name": "Mortuo"}]

    monkeypatch.setattr(analytics, "similar_families", similar)
    monkeypatch.setattr(
        familymerge, "verdict",
        lambda base, f, **kw: familymerge.Verdict(
            "merge", "index", "the printed index cross-references it",
            "test"))
    return _corpus()


def _slugs(rows):
    return sorted(r["slug"] for r in rows)


def test_the_tool_leaves_out_whom_the_page_leaves_out(mortimer):
    """Morte is filed under `mort` and the index never printed it: the page
    lists Mortimer and Mortuo, and so must the tool. The mirror listed all
    three."""
    assert _slugs(tool.members_of(mortimer, "mortmr")) == [
        "edmund-de-mortuo", "roger-de-mortimer"]


def test_the_tool_and_the_page_agree(mortimer):
    page = route.family_members(mortimer, "mortmr", ["mortmr"],
                                family_index=lambda conn: [])
    assert page.keys == ["mortmr", "mort"]
    assert page.pulled_labels == {"mort": "Mortuo"}
    assert _slugs(tool.members_of(mortimer, "mortmr")) == _slugs(page.members)


def test_the_tool_asks_the_page_sequence(mortimer, monkeypatch):
    """Delegation, not a third copy: whatever the page's sequence answers
    is what the tool answers, and nobody is the answer to nobody."""
    calls = []
    planted = [{"slug": "planted"}]

    def spy(conn, key, keys, *, family_index, **kw):
        calls.append((key, keys, family_index))
        return types.SimpleNamespace(members=planted)

    monkeypatch.setattr(route, "family_members", spy)
    assert tool.members_of(mortimer, "mortmr") is planted
    assert calls == [("mortmr", ["mortmr"], tool._index)]
    monkeypatch.setattr(route, "family_members", lambda *a, **k: None)
    assert tool.members_of(mortimer, "mortmr") == []


def test_a_family_nobody_carries_holds_nobody(mortimer):
    assert tool.members_of(mortimer, "zzqqzz") == []
