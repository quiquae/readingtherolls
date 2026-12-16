"""Sitemap, robots, healthz, dimension pages, viz, accessibility basics."""
import xml.etree.ElementTree as ET

NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def _locs(client, path):
    r = client.get(path)
    assert r.status_code == 200
    root = ET.fromstring(r.text)
    assert root.tag == f"{NS}urlset"
    return [u.find(f"{NS}loc").text for u in root.findall(f"{NS}url")]


def test_sitemap_is_a_paginated_index(client):
    # /sitemap.xml is a sitemap INDEX (the person list alone exceeds the 50k
    # per-file limit); children are urlsets.
    r = client.get("/sitemap.xml")
    assert r.status_code == 200
    root = ET.fromstring(r.text)
    assert root.tag == f"{NS}sitemapindex"
    children = [s.find(f"{NS}loc").text for s in root.findall(f"{NS}sitemap")]
    assert any(c.endswith("/sitemap-core.xml") for c in children)
    assert any(c.endswith("/sitemap-people-1.xml") for c in children)

    assert any(c.endswith("/sitemap-entries-1.xml") for c in children)

    assert any(l.endswith("/kings") for l in _locs(client, "/sitemap-core.xml"))
    assert any("/entry/patent-edw1-vol1-1" in l
               for l in _locs(client, "/sitemap-entries-1.xml"))
    assert any("/place/westminster" in l
               for l in _locs(client, "/sitemap-places.xml"))
    assert any("/person/joan-sackville" in l
               for l in _locs(client, "/sitemap-people-1.xml"))
    # the single-file address search engines already hold still resolves
    assert client.get("/sitemap-entries.xml", follow_redirects=False
                      ).status_code == 301


def test_the_sitemap_offers_every_entry(client):
    """It offered 10,000 of 577,718, chosen by how busy their place was.

    A sitemap is how a corpus this size is discovered at all, and 98% of the
    one thing here that exists nowhere else was never in it. Nothing said so:
    a truncated list looks exactly like a complete one (see
    etl/tests/test_caps_are_backstops.py).
    """
    import sqlite3
    from web.config import Settings
    assert not Settings().sitemap_entry_cap, "a cap here drops entries silently"

    root = ET.fromstring(client.get("/sitemap.xml").text)
    children = [s.find(f"{NS}loc").text for s in root.findall(f"{NS}sitemap")]
    offered = set()
    for c in children:
        if "/sitemap-entries-" in c:
            offered |= {l.rsplit("/entry/", 1)[1] for l in
                        _locs(client, "/" + c.split("/")[-1])}

    conn = sqlite3.connect(str(Settings().db_path))
    held = {r[0] for r in conn.execute("SELECT slug FROM entries")}
    conn.close()
    assert held and held == offered, sorted(held - offered)[:5]


def test_no_single_sitemap_file_exceeds_the_limit(client):
    """sitemaps.org allows 50,000 URLs in one file. sitemap-core held the
    static pages, every king, volume and county, 8,471 offices AND 45,000 of
    78,206 families: 53,828 URLs, over the limit, with 33,206 families cut to
    get there. Each layer that can grow now has its own paginated child."""
    root = ET.fromstring(client.get("/sitemap.xml").text)
    children = [s.find(f"{NS}loc").text for s in root.findall(f"{NS}sitemap")]
    assert any("/sitemap-families-1.xml" in c for c in children)
    assert any("/sitemap-offices.xml" in c for c in children)
    for c in children:
        assert len(_locs(client, "/" + c.split("/")[-1])) <= 50000, c


def test_the_sitemap_never_offers_a_path_robots_refuses(client):
    """Submitting a URL robots.txt disallows is an error against the whole
    sitemap in Search Console. /search and /topic were in both files."""
    refused = [l.split("Disallow:")[1].strip()
               for l in client.get("/robots.txt").text.splitlines()
               if l.startswith("Disallow:")]
    assert "/search" in refused                      # the guard has something to catch
    for loc in _locs(client, "/sitemap-core.xml"):
        path = loc.split("://", 1)[1].split("/", 1)[1]
        assert not any(("/" + path).startswith(d) for d in refused if d != "/"), loc


def test_robots(client):
    r = client.get("/robots.txt")
    assert r.status_code == 200
    assert "Sitemap:" in r.text
    assert "Disallow: /admin" in r.text


def test_robots_names_the_crawlers_that_are_actually_here(client):
    """A directive in a second `User-agent: *` group may never be read.

    Cloudflare injects its own managed block above ours, opening with its own
    `User-agent: *` / `Allow: /`. Crawlers should merge groups sharing a
    token and not all do. Applebot and Meta were 55% of 39,694 requests while
    the site timed out, and Cloudflare's block refuses only their AI-training
    variants (`Applebot-Extended`, `meta-externalagent`), never the search
    crawlers actually here. So each is named in its own group, which no
    merging rule can drop."""
    text = client.get("/robots.txt").text
    for agent in ("Applebot", "facebookexternalhit"):
        assert f"User-agent: {agent}\n" in text
        # its own group carries the rules, not just the name
        group = text.split(f"User-agent: {agent}\n", 1)[1].split("\n\n", 1)[0]
        assert "Crawl-delay:" in group
        assert "Disallow: /search" in group
    # the query endpoints have no bottom: every distinct query is a new URL
    for endpoint in ("/search", "/topic", "/compare"):
        assert f"Disallow: {endpoint}\n" in text


def test_healthz(client):
    r = client.get("/healthz")
    data = r.json()
    assert data["status"] == "ok"
    assert data["entry_count"] == 5
    assert data["build_date"] == "2026-06-01"
    assert "db_path" not in data          # internal path must not be disclosed


def test_home(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "skip-link" in r.text  # a11y skip link
    assert "Advanced search" in r.text
    assert "/cite" in r.text and "/help" in r.text  # citation + help nav present
    # The footer says the build in the words a reader uses. The exact stamp is
    # still on the element, for anyone who needs the instant, and in /healthz.
    assert "Corpus built 1 June 2026" in r.text
    assert 'title="Built 2026-06-01' in r.text


def test_dimension_pages(client):
    for path, needle in [
        ("/browse", "Browse the corpus"),
        ("/kings", "Edward I"),
        ("/king/edw1", "Calendar of Patent Rolls, Edward I"),
        ("/places", "Westminster"),
        ("/place/westminster", "Westm"),
        ("/people", "Joan Sackville"),
        ("/person/joan-sackville", "machine-extracted"),
        # the standalone /volumes index was retired (redirects to /kings); the
        # per-volume pages remain and per-reign volume counts are on king pages
        ("/volume/patent/edw1_vol1", "Browse all entries in this volume"),
        ("/cite", "How to cite"),
        ("/about", "the reference edition"),
        ("/privacy", "tracking"),
    ]:
        r = client.get(path)
        assert r.status_code == 200, path
        assert needle in r.text, path


def test_viz_page_and_noscript_tables(client):
    r = client.get("/viz")
    assert r.status_code == 200
    assert 'id="viz-data"' in r.text
    assert "<noscript>" in r.text
    assert "Entries per year" in r.text


def test_api_stats(client):
    r = client.get("/api/stats", params={"king": "edw1"})
    data = r.json()
    assert data["total"] == 3
    years = {row["year"] for row in data["per_year"]}
    assert years == {1275, 1276}


def test_api_places(client):
    r = client.get("/api/places.json")
    data = r.json()
    names = [p["canonical_name"] for p in data["places"]]
    assert "Westminster" in names
    # only geocoded places are returned
    assert "Canterbury" not in names


def test_titles_and_meta_description(client):
    r = client.get("/entry/patent-edw1-vol1-1")
    # The title tells a searcher WHAT ACT, where and when. It ended on the
    # roll name, which every entry in a volume shares, and led on an ISO
    # date, which nobody types; both now sit in the description, where there
    # is room for them and no competition for the first few words.
    title = r.text.split("<title>", 1)[1].split("</title>", 1)[0]
    assert title.startswith("Grant, 3 May 1275, Westminster")
    assert "Patent Rolls" in r.text.split('name="description" content="', 1
                                          )[1].split('"', 1)[0]
    assert 'rel="canonical"' in r.text
