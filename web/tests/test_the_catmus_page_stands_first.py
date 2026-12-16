"""The page CATMuS read stands first on an entry's page, and the scan's own
text stays beneath it, unchanged.

The owner's decision of 1 December 2026: "keep both but put CATMUS first as
visible as possible". `etl.catmuspages` places each entry of six Latin record
editions on the page CATMuS read again; this pins what a reader then meets:
that page, whole, under its own heading, before the scan's own text, which is
still all there. An entry placed on no page, and a corpus built before the
layer, render as they did.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest

import etl.catmuspages as cp

PLACED = "close-ia_catmusvol-00001"        # anchored on one page
TURNING = "close-ia_catmusvol-00002"       # between pins, across two pages
UNPLACED = "close-ia_catmusvol-00003"      # refused: no page
CONFIRMED = "close-ia_catmusvol-00004"     # a person checked it on the scan
STORED = "Rex R. Vié de Abizun 4€. Mandam? vob rogantes qd delibari faciatis"
PAGE_ONE = "REX R. Viẽ de Abizun te. Mandamꝯ vob\nrogantes qd delibari faciatis <b>Matth̃m</b>"
PAGE_TWO = "Teste me ipo apud Westm̃\n\n  \nxxiiij die Maii. quous\ue8bf"


@pytest.fixture(scope="module")
def catmus_db(db_path, tmp_path_factory):
    p = tmp_path_factory.mktemp("catmusdb") / "catmus.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    for eid, slug in ((920, PLACED), (921, TURNING), (922, UNPLACED), (923, CONFIRMED)):
        con.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id,"
            " monarch_id, membrane, source, source_url, raw_date_text,"
            " entry_date, date_confidence, year, month, regnal_year,"
            " location_id, raw_location_text, entry_text, entry_order)"
            " VALUES (?, ?, 2, 2, 2, '12', 'ia',"
            "  'https://archive.org/details/catmusvol',"
            "  '', NULL, 'uncertain', NULL, NULL, NULL, NULL,"
            "  '', ?, ?)", (eid, slug, STORED, eid))
    con.executescript(cp.SCHEMA)
    con.execute("INSERT INTO catmus_pages VALUES (2, 136, ?, ?)", (PAGE_ONE, cp.MODEL))
    con.execute("INSERT INTO catmus_pages VALUES (2, 137, ?, ?)", (PAGE_TWO, cp.MODEL))
    con.execute("INSERT INTO entry_catmus_pages VALUES (920, 2, 136, 'anchored')")
    con.execute("INSERT INTO entry_catmus_pages VALUES (921, 2, 136, 'between, a page turn')")
    con.execute("INSERT INTO entry_catmus_pages VALUES (921, 2, 137, 'between, a page turn')")
    con.execute("INSERT INTO entry_catmus_pages VALUES (923, 2, 137, 'confirmed')")
    con.commit()
    con.close()
    return p


def _client(path, monkeypatch, restricted=False):
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(path))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-catmus-checks-only")
    if restricted:
        monkeypatch.setenv("TEXT_RESTRICTED", "1")
    else:
        monkeypatch.delenv("TEXT_RESTRICTED", raising=False)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


@pytest.fixture()
def client(catmus_db, monkeypatch):
    with _client(catmus_db, monkeypatch) as c:
        yield c


def _section(html: str) -> str:
    m = re.search(r'<section class="catmus".*?</section>', html, re.S)
    return m.group(0) if m else ""


def test_the_page_catmus_read_comes_before_the_scans_own_text(client):
    page = client.get(f"/entry/{PLACED}")
    assert page.status_code == 200
    body = page.text[page.text.index('class="entry__body"'):]
    assert "This page, read by CATMuS" in _section(body)
    assert (body.index('<section class="catmus"') < body.index("Mandamꝯ")
            < body.index("</section>") < body.index("<h2>The scan's own text</h2>")
            < body.index("Mandam? vob rogantes"))


def test_both_readings_are_kept_whole(client):
    html = client.get(f"/entry/{PLACED}").text
    assert "Rex R. Vié de Abizun 4€. Mandam? vob rogantes qd delibari faciatis" in html
    section = _section(html)
    assert "Viẽ de Abizun te. Mandamꝯ vob\nrogantes qd delibari faciatis" in section
    assert "&lt;b&gt;Matth̃m&lt;/b&gt;" in section and "<b>Matth" not in section


def test_the_page_keeps_its_printed_lines_and_says_it_is_latin(client):
    section = _section(client.get(f"/entry/{PLACED}").text)
    assert re.search(r'<div class="e2text" lang="la"><p class="catmus-text">', section)


def test_the_page_says_how_the_entry_was_placed_and_who_read_it(client):
    section = _section(client.get(f"/entry/{PLACED}").text)
    assert "This entry's own words place it on this page." in section
    assert "it can read across them; the scan settles the order." in section
    assert 'href="https://doi.org/10.5281/zenodo.10592716"' in section
    assert "CATMuS-Print Large (Simon Gabay, Université de Genève)" in section


def test_an_entry_across_a_page_turn_shows_both_pages_in_order(client):
    section = _section(client.get(f"/entry/{TURNING}").text)
    assert "These pages, read by CATMuS" in section
    assert "across these two pages" in section
    assert section.index("Mandamꝯ") < section.index("<hr>") < section.index("xxiiij die Maii.")


def test_the_label_says_the_page_was_read_again(client):
    html = client.get(f"/entry/{PLACED}").text
    assert "the scan's own text, read again by CATMuS" in html
    assert "not re-read" not in html


def test_an_entry_placed_on_no_page_renders_as_before(client):
    html = client.get(f"/entry/{UNPLACED}").text
    assert 'class="catmus"' not in html and "read by CATMuS" not in html
    assert "own text</h2>" not in html
    assert "not re-read" in html
    assert "Mandam? vob rogantes" in html


def test_one_h1_and_no_heading_level_skipped(client):
    html = client.get(f"/entry/{TURNING}").text
    levels = [int(h) for h in re.findall(r"<h([1-6])\b", html)]
    assert levels.count(1) == 1
    assert all(b - a <= 1 for a, b in zip(levels, levels[1:])), levels


def test_a_corpus_without_the_layer_renders_the_entry_as_before(db_path, monkeypatch, tmp_path):
    p = tmp_path / "plain.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    slug = con.execute("SELECT slug FROM entries ORDER BY id LIMIT 1").fetchone()[0]
    con.close()
    with _client(p, monkeypatch) as c:
        page = c.get(f"/entry/{slug}")
    assert page.status_code == 200 and 'class="catmus"' not in page.text


def test_a_restricted_text_shows_no_page(catmus_db, monkeypatch):
    with _client(catmus_db, monkeypatch, restricted=True) as c:
        html = c.get(f"/entry/{PLACED}").text
    assert "Mandamꝯ" not in html and 'class="catmus"' not in html


def test_each_page_links_the_scan_of_the_leaf_catmus_read_above_any_fold(client):
    one = _section(client.get(f"/entry/{PLACED}").text)
    assert re.findall(r'href="([^"]+)"[^>]*>See this page on the scan<', one) == [
        "https://archive.org/details/catmusvol/page/leaf136/mode/1up"]
    two = _section(client.get(f"/entry/{TURNING}").text)
    assert re.findall(r'href="([^"]+)"[^>]*>the (?:first page|second)<', two) == [
        "https://archive.org/details/catmusvol/page/leaf136/mode/1up",
        "https://archive.org/details/catmusvol/page/leaf137/mode/1up"]
    assert two.index("See them on the scan") < two.index('<div class="reading')


def test_the_blank_lines_between_text_regions_are_not_printed(client):
    section = _section(client.get(f"/entry/{TURNING}").text)
    assert "Teste me ipo apud Westm̃\nxxiiij die Maii." in section


def test_the_membrane_calendared_in_full_is_still_linked_beside_the_new_label(client, monkeypatch):
    """The review of 2 December: the new label stood in front of the branch
    holding this link, and 1,916 placed Fine Roll entries lost it."""
    import web.reading
    monkeypatch.setattr(web.reading, "membrane_elsewhere", lambda slug: {
        "url": "https://finerollshenry3.org.uk/content/calendar/roll_008.html",
        "tna": "C 60/8", "membrane": "1"})
    html = client.get(f"/entry/{PLACED}").text
    assert "the scan's own text, read again by CATMuS" in html
    assert "C 60/8, m. 1 calendared in full" in html


def test_the_que_sign_no_font_draws_is_shown_in_its_standard_spelling(client):
    section = _section(client.get(f"/entry/{TURNING}").text)
    assert "quousq\ua76b" in section and "\ue8bf" not in section


def test_a_page_a_person_confirmed_says_so(client):
    section = _section(client.get(f"/entry/{CONFIRMED}").text)
    assert "Checked by hand against the scan." in section
    assert "xxiiij die Maii." in section


def test_the_about_page_counts_what_catmus_read(client):
    html = re.sub(r"\s+", " ", client.get("/about").text)
    assert "<strong>Read again.</strong> 1 volume printed in the clerks' abbreviated Latin (2 pages) was read a second time" in html
    assert "On 3 of their entries the CATMuS reading is shown first" in html


def test_the_about_page_says_nothing_of_catmus_without_the_layer(db_path, monkeypatch, tmp_path):
    p = tmp_path / "plain.db"
    shutil.copy(db_path, p)
    with _client(p, monkeypatch) as c:
        html = c.get("/about").text
    assert "Read again." not in html and "CATMuS" not in html
