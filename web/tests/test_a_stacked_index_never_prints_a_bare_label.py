"""On a phone the index tables stack, and a stacked cell carries its own name.

The name comes from `data-label` and CSS `attr()`, because "54" and
"1221 to 1427" alone on a line say nothing. Two ways that goes wrong, and
NEITHER is visible on the page the developer is looking at, because both
only appear below 52rem:

1. A cell with nothing to say prints its label and stops: "Status:" and then
   the row ends. CSS hides it with `:empty`, and `:empty` is exact -- a cell
   holding one newline between two `{% if %}` branches is not empty. Four of
   the sixty rows of `/people` did precisely that.

2. A column gains a cell and nobody adds `data-label`, so one figure in the
   stack is unlabelled while its neighbours are named.

Both are caught here by rendering the page and reading the cells, rather
than by reading the template, because the whitespace that breaks (1) is
invisible in the template and obvious in the output.
"""
from __future__ import annotations

import re

import pytest

# every index table that stacks; `/counties` and `/kings` are here because
# the register's rule is that these pages must not answer the same question
# three different ways. `/families/s` (the fixture holds Sackville) and
# `/people/connections` were not, and on 2 November 2026 both kept five
# columns side by side at 390px, 38% of each table off a phone's screen.
STACKING = ["/people", "/places", "/families", "/glossary", "/counties",
            "/kings", "/families/s", "/people/connections"]

CELL = re.compile(r"<td\b([^>]*)>(.*?)</td>", re.S)
LABEL = re.compile(r'data-label="([^"]*)"')


def _rows(html):
    """The cells of the stacking table, as (attrs, inner) pairs."""
    m = re.search(r'<table[^>]*class="[^"]*index-stack[^"]*"[^>]*>(.*?)</table>',
                  html, re.S)
    if not m:
        return None
    body = re.search(r"<tbody.*?>(.*)</tbody>", m.group(1), re.S)
    return CELL.findall(body.group(1) if body else m.group(1))


@pytest.mark.parametrize("path", STACKING)
def test_the_table_stacks_at_all(client, path):
    r = client.get(path)
    assert r.status_code == 200, f"{path} answered {r.status_code}"
    assert _rows(r.text) is not None, (
        f"{path} has no table marked index-stack, so on a phone its columns"
        " scroll sideways and the Entries column is off screen")


@pytest.mark.parametrize("path", STACKING)
def test_no_cell_prints_a_label_with_nothing_after_it(client, path):
    cells = _rows(client.get(path).text)
    if not cells:
        pytest.skip(f"{path} has no stacking table on this corpus")
    bad = []
    for attrs, inner in cells:
        lab = LABEL.search(attrs)
        if not lab or inner == "":
            continue                       # unlabelled, or hidden by :empty
        if not inner.strip():
            bad.append(lab.group(1))
    assert not bad, (
        f"{path}: {len(bad)} cells hold only whitespace, so CSS `:empty`"
        f" cannot hide them and each prints a bare label and stops: "
        + ", ".join(sorted(set(bad))))


@pytest.mark.parametrize("path", STACKING)
def test_every_cell_that_stacks_is_named(client, path):
    """A cell with no `data-label` stacks as a bare value. The exception is
    a cell carrying prose, which is marked `stack-prose` and reads as a
    sentence under the heading without needing a name."""
    cells = _rows(client.get(path).text)
    if not cells:
        pytest.skip(f"{path} has no stacking table on this corpus")
    unnamed = [inner[:40] for attrs, inner in cells
               if not LABEL.search(attrs)
               and "stack-prose" not in attrs
               and "cmp-col" not in attrs
               and inner.strip()]
    assert not unnamed, (
        f"{path}: {len(unnamed)} cells stack with no name on them, so a"
        f" reader sees the value and not what it is: {unnamed[:3]}")


def test_the_stacking_rules_are_shared_and_not_per_page():
    """The register's rule, as a guard. There were two answers to this --
    /glossary stacked, the rest scrolled -- and the fix was one treatment,
    not a third."""
    import os
    css = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
        __file__))), "static", "css", "site.css")
    with open(css, encoding="utf-8") as f:
        text = f.read()
    assert ".index-stack" in text, "the shared stacking rules are gone"
    # A page may keep its own COLOURS on .data-table; what it must not have
    # is its own stacking, which is what `display: block` on a table part
    # means. Looking for the declaration and not for the selector, because
    # the selectors legitimately exist (paper colour, rule colour).
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", text)
    private = []
    for sel, body in rules:
        if "display" not in body.replace(" ", ""):
            continue
        if not re.search(r"display:\s*block", body):
            continue
        if ".data-table" not in sel or ".index-stack" in sel:
            continue
        if re.search(r"\.[a-z0-9-]+\d?\s+\.data-table", sel):
            private.append(sel.strip().split("{")[0][:70])
    assert not private, (
        "a page has its own stacking rules again, so two pages can answer"
        " the same question two ways: " + "; ".join(sorted(set(private))))

# ---------------------------------------------------------------------------
# The guard above reads whatever rows the fixture corpus happens to have, and
# its one person carries a "single mention" badge, so its Status cell is
# never blank and the whitespace fault cannot appear. A check that cannot see
# the fault it is for is worse than no check. This builds the row that has
# nothing to say.

def _db_with_a_person_who_has_no_status(tmp_path):
    import sqlite3
    from web.tests.conftest import build_test_db
    db = tmp_path / "status.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    # not inferred, not confirmed, more than one entry, not pooled: every
    # branch of the Status cell is false, so it renders nothing at all
    conn.execute(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count, forename, surname, surname_key, n_entries)"
        " VALUES (2, 'walter-plain', 'Walter Plain', 'Walter Plain',"
        " 'candidate', 7, 'Walter', 'Plain', 'plain', 7)")
    conn.commit()
    conn.close()
    return db


def test_a_row_with_nothing_to_say_says_nothing(tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from web.tests.conftest import TEST_SECRET
    monkeypatch.setenv("ROLLS_DB", str(_db_with_a_person_who_has_no_status(tmp_path)))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        html = c.get("/people").text

    assert "Walter Plain" in html, (
        "the fixture person is not listed, so this proves nothing")
    cells = _rows(html)
    assert cells, "/people has no stacking table"
    status = [inner for attrs, inner in cells
              if 'data-label="Status"' in attrs]
    assert status, "no Status cell was rendered at all"
    blank_but_not_empty = [c for c in status if c != "" and not c.strip()]
    assert not blank_but_not_empty, (
        "a Status cell holds only whitespace, so CSS `:empty` cannot hide it"
        " and on a phone the row prints a bare \"Status:\" and stops:"
        f" {blank_but_not_empty!r}")
    assert any(c == "" for c in status), (
        "no Status cell came out empty, so this test is not exercising the"
        " case it exists for")
