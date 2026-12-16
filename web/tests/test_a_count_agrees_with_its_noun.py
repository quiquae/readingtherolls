"""A page's title and description say what they are, in good English.

SEO audit, 10 December 2026: "1 entries" in 129 of 210 sampled person
descriptions and on family, office and subject pages; 19,864 counted
entries titled "Undated entry"; every subject described as of "the Patent
and Close Rolls, 1199 to 1509", whatever its series or years.
"""
from __future__ import annotations

import re
import sqlite3

from web.seo import count_of, entry_title

DESCRIPTION = re.compile(r'<meta name="description" content="([^"]*)"')
DISAGREES = re.compile(r"\b1 (entries|people|persons|holders)\b")


def _descriptions(client, paths):
    seen = []
    for path in paths:
        r = client.get(path)
        if r.status_code == 200:
            m = DESCRIPTION.search(r.text)
            if m:
                seen.append((path, m.group(1)))
    return seen


def test_no_description_says_1_entries(client, db_path):
    con = sqlite3.connect(db_path)
    paths = [f"/person/{s}" for (s,) in con.execute(
        "SELECT slug FROM persons WHERE slug IS NOT NULL")]
    paths += [f"/family/{k}" for (k,) in con.execute(
        "SELECT DISTINCT surname_key FROM persons WHERE surname_key <> ''")]
    con.close()
    seen = _descriptions(client, paths)
    assert len(seen) >= 2, f"only {len(seen)} pages described"
    assert any(re.search(r"\b1 (entry|person)\b", d) for _, d in seen), \
        "no page here has a count of one, so this proves nothing"
    bad = [(p, d) for p, d in seen if DISAGREES.search(d)]
    assert not bad, bad


def test_a_subject_is_described_by_its_own_count(subjects_client):
    # beta holds one reading (its second scan does not count)
    (path, d), = _descriptions(subjects_client, ["/tag/beta"])
    assert d.startswith("1 entry filed under beta"), d
    assert "Patent and Close Rolls, 1199 to 1509" not in d


def test_count_of():
    assert count_of(1, "entry", "entries") == "1 entry"
    assert count_of(2_345, "entry", "entries") == "2,345 entries"
    assert count_of(0, "person", "people") == "0 people"


def test_an_entry_with_no_act_date_or_place_is_named_by_its_opening():
    text = "Thomas Wylforth, rector of Whytechurch, of the diocese of Lichfield."
    assert entry_title(opening=text) == "“Thomas Wylforth, rector of Whytechurch, of the…”"
    assert entry_title() == "Undated entry"
    assert entry_title("Pardon", opening=text) == "Pardon"


HUBS = ("/", "/browse", "/counties", "/kings", "/people", "/places", "/years",
        "/families")
PAGE = re.compile(r'href="(/(?:person|place|county|king|volume|year|family)/[^"?#]+)"')
SHOWN_DISAGREES = re.compile(
    r"\b1 (entries|people|ways|volumes|counties|places|spellings)\b"
    r"|\b1 of them carry\b")
# a stat tile: the number and its label are two spans, so read them as such
TILE_DISAGREES = re.compile(
    r'<span class="count-num">1</span>\s*<span class="count-label">'
    r'(Entries|Volumes|Counties|Places|People)</span>')


def _shown(html: str) -> str:
    main = re.search(r"(?is)<main\b.*?</main>", html)
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ",
                  main.group(0) if main else html)
    return " ".join(re.sub(r"<[^>]+>", " ", body).split())


def test_no_page_shows_1_entries(client):
    """Every page the hubs link, read as a reader reads it (SEO audit item
    19 and the text review of 12 December: "1 entries across the whole
    record", "Spelt 1 ways", "1 Volumes", "1 of them carry no date")."""
    paths = set(HUBS)
    for hub in HUBS:
        paths |= set(PAGE.findall(client.get(hub).text))
    pages = {p: client.get(p).text for p in sorted(paths)}
    seen = {p: _shown(h) for p, h in pages.items()}
    tiles = {p: TILE_DISAGREES.search(h).group(1) for p, h in pages.items()
             if TILE_DISAGREES.search(h)}
    assert not tiles, tiles
    kinds = {p.split("/")[1] for p in seen if p.count("/") > 1}
    assert {"person", "place", "king", "volume", "year"} <= kinds, kinds
    assert any(re.search(r"\b1 (entry|volume|county|person|way)\b", t, re.I)
               for t in seen.values()), "no count of one was shown"
    bad = {p: SHOWN_DISAGREES.search(t).group(0) for p, t in seen.items()
           if SHOWN_DISAGREES.search(t)}
    assert not bad, bad
