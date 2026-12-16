"""An entry of several acts links the offices and places its acts name.

An entry recording more than one act renders as its list of acts, never
through reading.mark_reading, so the links #498 gave the reading reached none
of its 29,893 counted such entries. The links are found over the whole
reading and split by the acts' offsets, with the reading's furniture and
corrections; each destination is linked once, at its first act clear of
them. A page reached from a search marks the searched words instead. And the
reading of an entry of one act chooses its links the same way.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest

from web.tests.test_one_link_per_destination import two_worded

SLUG = "close-edw3-vol10-1"
ACT1 = "Concurrent mandate to the prior of Dunstaple touching lands at Lincoln."
ACT2 = "Order to the sheriff to deliver the said lands at Lincoln to the prior."
ITEMS = re.compile(r'<ol class="e2items">(.*?)</ol>', re.S)
READING = re.compile(r'<div class="e2text">(.*?)</div>', re.S)


@pytest.fixture()
def acts_db(db_path, tmp_path):
    return _acts_db(db_path, tmp_path, [ACT1, ACT2])


def _acts_db(db_path, tmp_path, acts, furniture=()):
    """The entry's text is its acts joined by a space; each act its item.
    `furniture`: literals marked as the printed page's, at their first place."""
    from etl import offices, titlelinks
    from etl.db import ensure_entry_furniture
    p = tmp_path / "acts.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    offices.ensure_schema(con)
    titlelinks.ensure_schema(con)
    ensure_entry_furniture(con)
    eid = con.execute("SELECT id FROM entries WHERE slug=?", (SLUG,)).fetchone()[0]
    text = " ".join(acts)
    con.execute("UPDATE entries SET entry_text=? WHERE id=?", (text, eid))
    con.execute("DELETE FROM entry_items WHERE entry_id=?", (eid,))
    at = 0
    for n, act in enumerate(acts, 1):
        con.execute("INSERT INTO entry_items (entry_id, item_order, item_type, type_source,"
                    " char_start, char_end, item_text) VALUES (?, ?, 'order', 'formula', ?, ?, ?)",
                    (eid, n, at, at + len(act), act))
        at += len(act) + 1
    for lit in furniture:
        i = text.index(lit)
        con.execute("INSERT INTO entry_furniture (entry_slug, span_start, span_end, kind,"
                    " span_text) VALUES (?, ?, ?, 'margin', ?)", (SLUG, i, i + len(lit), lit))
    con.execute("INSERT INTO locations (id, slug, canonical_name, county, latitude,"
                " longitude) VALUES (11, 'lincoln', 'Lincoln', 'Lincolnshire', 53.23, -0.54)")
    con.execute("INSERT INTO entry_places (entry_id, location_id) VALUES (?, 11)", (eid,))
    con.execute("INSERT INTO offices (id, slug, canonical_name, title, of_place)"
                " VALUES (1, 'prior-of-dunstaple', 'Prior of Dunstaple', 'Prior', 'Dunstaple')")
    con.execute("INSERT INTO entry_title_holders (entry_id, title, office_id,"
                " n_candidates, reason, confidence)"
                " VALUES (?, 'prior of Dunstaple', 1, 0, 'no holder', 'exact')", (eid,))
    con.commit()
    con.close()
    return p


def _page(path, monkeypatch, url=f"/entry/{SLUG}", index=None, corrections=None):
    """`index`: the literals list snippets fold by (reading.furniture_index);
    `corrections`: the confirmed rereads (reading.corrections_for)."""
    from starlette.testclient import TestClient
    import web.reading
    monkeypatch.setattr(web.reading, "furniture_index",
                        lambda conn=None: {SLUG: index} if index else {})
    if corrections is not None:
        monkeypatch.setattr(web.reading, "corrections_for", lambda slug: corrections)
    monkeypatch.setenv("ROLLS_DB", str(path))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-act-links")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        return c.get(url).text


def _acts(page: str) -> str:
    m = ITEMS.search(page)
    assert m, "the entry did not render as its list of acts"
    return m.group(1)


def test_each_act_links_what_it_names(acts_db, monkeypatch):
    acts = _acts(_page(acts_db, monkeypatch))
    assert '<a href="/office/prior-of-dunstaple">prior of Dunstaple</a>' in acts
    assert '<a href="/place/lincoln">Lincoln</a>' in acts


def test_a_destination_is_linked_once_on_the_page(acts_db, monkeypatch):
    page = _page(acts_db, monkeypatch)
    acts = _acts(page)
    assert acts.count('href="/place/lincoln"') == 1
    first, second = acts.split("</li>")[:2]
    assert 'href="/place/lincoln"' in first and 'href="/place/lincoln"' not in second
    assert not two_worded(page)


def test_a_link_never_lands_inside_the_furniture(db_path, tmp_path, monkeypatch):
    p = _acts_db(db_path, tmp_path, [ACT1, ACT2], furniture=["Dunstaple"])
    acts = _acts(_page(p, monkeypatch))
    assert "/office/prior-of-dunstaple" not in acts
    assert 'class="pf"' in acts
    assert '<a href="/place/lincoln">Lincoln</a>' in acts


def test_a_later_act_keeps_the_link_the_furniture_took(db_path, tmp_path, monkeypatch):
    """Act 1's "at Lincoln." is furniture; act 2's Lincoln is the link."""
    p = _acts_db(db_path, tmp_path, [ACT1, ACT2], furniture=["at Lincoln."])
    acts = _acts(_page(p, monkeypatch))
    first, second = acts.split("</li>")[:2]
    assert 'class="pf"' in first and 'href="/place/lincoln"' not in first
    assert '<a href="/place/lincoln">Lincoln</a>' in second


def test_an_act_shows_a_confirmed_correction_and_no_link_on_it(acts_db, monkeypatch):
    """A word placed beyond doubt (it occurs once) is shown corrected, and
    the link that would have covered it is not drawn."""
    acts = _acts(_page(acts_db, monkeypatch, corrections=[
        {"was": "Dunstaple", "now": "Dunstable", "line_before": ""}]))
    first = acts.split("</li>")[0]
    assert 'class="fix"' in first and "Dunstable" in first
    assert "/office/prior-of-dunstaple" not in first
    assert '<a href="/place/lincoln">Lincoln</a>' in first


def test_an_act_is_read_in_the_readings_context(db_path, tmp_path, monkeypatch):
    """An act opening "Lincoln to Thomas" after "Axiholme co." names the
    county, as the whole reading reads it."""
    p = _acts_db(db_path, tmp_path, ["Grant to John Berner of the isle of Axiholme co.",
                                     "Lincoln to Thomas de Ingelby, knight, of lands at Lincoln."])
    acts = _acts(_page(p, monkeypatch))
    assert '<a href="/place/lincoln">Lincoln</a> to Thomas' not in acts
    assert 'lands at <a href="/place/lincoln">Lincoln</a>' in acts


def test_a_links_address_is_never_folded(acts_db, monkeypatch):
    """A list snippet's fold replaces a literal in markup; an act is folded
    and linked by offset, in its text alone."""
    acts = _acts(_page(acts_db, monkeypatch, index=[{"span_text": "prior-of-dunstaple"}]))
    assert '<a href="/office/prior-of-dunstaple">prior of Dunstaple</a>' in acts


def test_a_page_from_a_search_marks_the_words_instead(acts_db, monkeypatch):
    acts = _acts(_page(acts_db, monkeypatch, url=f"/entry/{SLUG}?q=Lincoln"))
    assert "<mark>Lincoln</mark>" in acts
    assert "/place/lincoln" not in acts


def test_a_reading_links_past_its_furniture(db_path, tmp_path, monkeypatch):
    """An entry of one act: its first "Lincoln" is furniture, so the link is
    its next. The first was chosen and then dropped, and the page had none
    (22 of 10,817 such entries with furniture, 12 December 2026)."""
    p = _acts_db(db_path, tmp_path, [ACT1 + " " + ACT2], furniture=["at Lincoln."])
    reading = READING.search(_page(p, monkeypatch)).group(1)
    assert 'class="pf"' in reading
    assert '<a href="/place/lincoln">Lincoln</a> to the prior' in reading


def test_the_page_looks_for_its_links_once(acts_db, monkeypatch):
    """The acts and the reading share one search: on a 597,297-character
    entry of 4 acts each took 1.7 s, and the reading's was never shown."""
    import web.routes.entry as route
    calls = []
    real = route.inline_candidates

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)
    monkeypatch.setattr(route, "inline_candidates", counted)
    assert '<a href="/place/lincoln">Lincoln</a>' in _acts(_page(acts_db, monkeypatch))
    assert len(calls) == 1
