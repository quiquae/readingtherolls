"""A subject page's numbers and definition hold when a reader checks them.

1. Its narrower subjects counted every scan while each page counts the
   readings the edition holds: /tag/admin offered "chancery instrument
   47,402" onto a page of 39,452.
2. It published the Wikidata description of each machine-matched concept,
   never reviewed: mercer "Private university in Macon, Georgia", outlawry
   "1933 radio series produced by John Pickard" (SEO audit, 10 December
   2026). Only the project's own definitions (etl.taxonomy.NODE_DEF) show.
"""
from __future__ import annotations

import re

from etl.taxonomy import NODE_DEF

CHIP = re.compile(r'<a class="chip" href="(/tag/[^"]+)">[^<]*<span class="n">(\d+)</span>')
DECK = re.compile(r'<p class="deck"><span class="mono">([\d,]+)</span> entries')


def test_a_narrower_subject_promises_what_its_page_holds(subjects_client):
    chips = CHIP.findall(subjects_client.get("/tag/tenure").text)
    assert {p for p, _ in chips} == {"/tag/landholding", "/tag/beta"}, chips
    for path, n in chips:
        page = DECK.search(subjects_client.get(path).text)
        assert page and page.group(1).replace(",", "") == n, (path, n, page)


def test_a_wikidata_description_is_not_published(subjects_client):
    page = subjects_client.get("/tag/alpha").text
    assert "Macon" not in page
    assert "wikidata.org" not in page


def test_the_projects_own_definition_still_shows(subjects_client):
    own = NODE_DEF["landholding"]
    page = subjects_client.get("/tag/landholding").text
    assert f'<p class="def">{own}</p>' in page
    assert f'<meta name="description" content="{own}">' in page
