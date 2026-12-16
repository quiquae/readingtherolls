"""/subjects links every theme's subjects that index themselves.

SEO audit, 10 December 2026: 0 of 19 hub pages linked any subject page,
so the 2,128 subject pages in the sitemap had no door but each other and
the entries. /subjects lists the themes and their subjects at the floor
(`spine.subjects_that_index`, the count the sitemap reads), and /browse
and the core sitemap point at it. The volume editors' index headings are
left out until the tag repair sorts names and misreadings from subjects.
"""
from __future__ import annotations

import re

TAG_LINK = re.compile(r'href="(/tag/[^"#?]+)"')
ROBOTS = re.compile(r'<meta name="robots" content="([^"]*)"')


def test_the_page_lists_the_theme_subjects_at_the_floor(subjects_client):
    r = subjects_client.get("/subjects")
    assert r.status_code == 200
    linked = set(TAG_LINK.findall(r.text))
    assert linked == {"/tag/tenure", "/tag/landholding", "/tag/alpha"}, linked


def test_every_subject_it_links_indexes_itself(subjects_client):
    linked = set(TAG_LINK.findall(subjects_client.get("/subjects").text))
    assert linked, "the page linked no subject, so this proves nothing"
    for path in sorted(linked):
        m = ROBOTS.search(subjects_client.get(path).text)
        assert not (m and "noindex" in m.group(1)), (path, m.group(1))


def test_browse_and_the_core_sitemap_point_at_it(subjects_client):
    assert 'href="/subjects"' in subjects_client.get("/browse").text
    assert "/subjects</loc>" in subjects_client.get("/sitemap-core.xml").text
