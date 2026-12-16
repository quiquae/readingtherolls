"""A sitemap must not offer a page that tells a crawler not to file it.

WHY. A sitemap is a request: index these. A `noindex` on the page is a
refusal. A site that does both for the same URL is spending crawl on a page
it does not want indexed, and this site cannot afford that -- 982,009 URLs
discovered, 6,711 indexed, 0.68%.

WHAT WAS WRONG ON 23 SEPTEMBER 2026, in both directions at once:

  All 6,121 taxonomy nodes said "index, follow", including the ~4,000 with
  almost nothing on them, and not one /tag/ address was in any sitemap. Only
  tag.html linked to a tag at all, so the taxonomy was reachable only from
  inside itself: the site invited indexing of its stubs and hid its good
  subject pages.

  /name/<headword> and /family/<key> render the same page -- 135,244 bytes
  each, four differing lines out of 1,086, and all four of them the
  canonical and og:url -- and each declared itself canonical. 100,204
  surnames, so 100,204 duplicate pairs.

THE TWO FLOORS HAVE TO BE ONE FLOOR. The page decides `thin` on the subtree
rollup and the sitemap once filtered on taxonomy.n_entries, which disagree:
`writ` records 10 of its own and rolls up 14,453, `homicide-pardon` records
3,565 and rolls up 0. One would have been left out of the sitemap and the
other offered as an empty page. This test is what keeps them one number.

AND ONE COUNT. The page counts the readings the edition holds
(`spine.entries_by_tag`, through `canonical_sql`); the sitemap counted every
scan, so a subject whose second scans carried it over the floor was offered
and answered noindex: 575 of the 2,128 subjects offered (SEO audit, 10
December 2026). Counted as the page counts, the sitemap offers 1,553, the
pages that index themselves. The shared corpus holds no subjects, so the
sampled check below never reached one; `subjects_client` (conftest) gives
it some.
"""
from __future__ import annotations

import re

import pytest

LOC = re.compile(r"<loc>([^<]+)</loc>")
ROBOTS = re.compile(r'<meta name="robots" content="([^"]*)"')
CANON = re.compile(r'<link rel="canonical" href="([^"]+)"')


@pytest.fixture(scope="module")
def alias_db(db_path, tmp_path_factory):
    """A copy of the fixture corpus that can answer /name/<headword>.

    The alias route reads name_groups, which the shared fixture has no rows
    in, so the check below skipped -- and a guard that skips is not a guard.
    Built on a COPY, because writing to the session-scoped corpus leaks into
    every other test in the run; that was tried once and broke nine.
    """
    import shutil
    import sqlite3
    p = tmp_path_factory.mktemp("aliasdb") / "alias.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    key = con.execute(
        "SELECT surname_key FROM persons WHERE surname_key IS NOT NULL"
        " AND surname_key <> '' LIMIT 1").fetchone()
    if not key:
        con.execute("UPDATE persons SET surname_key = 'sakvl',"
                    " surname = 'Sackville' WHERE id = 1")
        key = ("sakvl",)
    con.execute("CREATE TABLE IF NOT EXISTS name_groups"
                " (name_slug TEXT, surname_keys TEXT)")
    con.execute("DELETE FROM name_groups WHERE name_slug = 'sackville'")
    con.execute("INSERT INTO name_groups VALUES ('sackville', ?)", (key[0],))
    con.commit()
    con.close()
    return p, key[0]


@pytest.fixture()
def alias_client(alias_db, monkeypatch):
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(alias_db[0]))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-sitemap-checks")
    monkeypatch.setenv("SHOW_CITATIONS", "1")
    monkeypatch.setenv("ADMIN_TOKEN", "test-admin-token")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c, alias_db[1]


def _locs(client, path: str) -> list:
    r = client.get(path)
    assert r.status_code == 200, (path, r.status_code)
    return LOC.findall(r.text)


def _path_of(url: str) -> str:
    return "/" + url.split("//", 1)[-1].split("/", 1)[1] if "//" in url else url


def test_every_sitemap_child_is_listed_with_a_lastmod(client):
    """A crawler decides which children to re-fetch on the index's lastmod."""
    r = client.get("/sitemap.xml")
    assert r.status_code == 200
    kids = LOC.findall(r.text)
    assert kids, "the sitemap index lists no children"
    assert r.text.count("<lastmod>") == len(kids), (
        f"{len(kids)} children and {r.text.count('<lastmod>')} lastmod "
        "elements; without one a crawler cannot tell which have changed")


def test_no_sitemap_offers_a_noindex_page(client):
    """The invariant, sampled across every child the index names."""
    offenders = []
    for child in _locs(client, "/sitemap.xml"):
        urls = _locs(client, _path_of(child))
        for url in urls[:8]:          # a sample per child, not 982,009 fetches
            path = _path_of(url)
            page = client.get(path)
            if page.status_code != 200:
                continue
            m = ROBOTS.search(page.text)
            if m and "noindex" in m.group(1):
                offenders.append(f"{path} is in {_path_of(child)} and says "
                                 f"{m.group(1)!r}")
    assert not offenders, (
        "a sitemap asks a crawler to index pages that refuse to be "
        "indexed:\n  " + "\n  ".join(offenders[:10]))


def test_no_sitemap_offers_a_page_canonical_to_somewhere_else(client):
    """An alias in a sitemap spends crawl to be told to go elsewhere."""
    offenders = []
    for child in _locs(client, "/sitemap.xml"):
        for url in _locs(client, _path_of(child))[:8]:
            path = _path_of(url)
            page = client.get(path)
            if page.status_code != 200:
                continue
            m = CANON.search(page.text)
            if m and _path_of(m.group(1)) != path:
                offenders.append(f"{path} is in a sitemap and points its "
                                 f"canonical at {_path_of(m.group(1))}")
    assert not offenders, "\n  ".join([""] + offenders[:10])


def test_the_alias_route_points_at_the_page_it_copies(alias_client):
    """/name/<headword> serves the family page; it must say so.

    Not a style point. The two are the same bytes -- measured 135,244 each,
    four differing lines out of 1,086, and all four of them the canonical and
    og:url -- so two self-canonical copies is duplicate content 100,204 times
    over on the real corpus."""
    client, key = alias_client
    fam = client.get(f"/family/{key}")
    name = client.get("/name/sackville")
    assert fam.status_code == 200, f"/family/{key} -> {fam.status_code}"
    assert name.status_code == 200, f"/name/sackville -> {name.status_code}"
    a, b = CANON.search(fam.text), CANON.search(name.text)
    assert a and b, "one of the two pages has no canonical at all"
    assert _path_of(a.group(1)) == _path_of(b.group(1)), (
        f"/family/{key} says {_path_of(a.group(1))} and /name/sackville says "
        f"{_path_of(b.group(1))}; they serve the same page and only one of "
        "them can be the original")


def test_the_subjects_sitemap_counts_a_reading_once(subjects_client):
    """A subject over the floor only by its second scans is not offered."""
    offered = [_path_of(u) for u in _locs(subjects_client, "/sitemap-tags.xml")]
    assert "/tag/alpha" in offered, "the control is missing, so this proves nothing"
    assert "/tag/beta" not in offered
    for path in offered + ["/tag/beta"]:
        m = ROBOTS.search(subjects_client.get(path).text)
        refused = bool(m and "noindex" in m.group(1))
        assert refused == (path not in offered), (path, m and m.group(1))
