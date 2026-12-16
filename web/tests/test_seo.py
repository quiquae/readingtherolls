"""Canonical addresses, crawl directives and structured data."""
import json
import pathlib
import re

from web import seo


def test_canonical_drops_view_params_and_names_the_page_served():
    b = "https://example.org"
    assert seo.canonical_url(b, "/people", {}) == b + "/people"
    assert seo.canonical_url(b, "/people", {"q": "nevill"}) == b + "/people"
    # THE PAGE COMES FROM THE ROUTE, NEVER FROM THE QUERY STRING. A route
    # that paginates declares the page it served; nine page types that do
    # not paginate at all used to accept ?page=N off the query and mint a
    # fresh self-canonical address for every N.
    assert seo.canonical_url(b, "/counties", {"page": "7"}) == b + "/counties"
    assert seo.canonical_url(b, "/people", {"page": "7"}, served_page=1) == b + "/people"
    assert seo.canonical_url(b, "/people", {"page": "7"}, served_page=7) == b + "/people?page=7"
    # a route that clamped 99999 to its last page says so, and the canonical
    # follows the route, not the reader
    assert seo.canonical_url(b, "/people", {"page": "99999"}, served_page=200) \
        == b + "/people?page=200"
    assert seo.canonical_url(b, "/people", {}, served_page="x") == b + "/people"


def test_filtered_and_thin_views_are_not_indexed():
    assert seo.crawl_directive({}) == "index, follow"
    assert seo.crawl_directive({"page": "3"}) == "index, follow"
    for p in ({"q": "pardon"}, {"tag": "Household"}, {"with": "nevl"},
              {"date_from": "1327"}):
        assert seo.crawl_directive(p) == "noindex, follow"
    assert seo.crawl_directive({}, thin=True) == "noindex, follow"


def test_person_structured_data_claims_identity_only_when_resolved():
    per = {"display_name": "John de Nevill", "canonical_name": "John de Nevill'",
           "slug": "john-de-nevill", "date_min": "1327-01-01",
           "date_max": "1377-06-21"}
    d = seo.person_jsonld("https://example.org", per, 2779,
                          same_as=(None, None))
    assert d["@type"] == "Person" and "sameAs" not in d
    assert d["alternateName"] == "John de Nevill'"      # the roll's spelling
    d2 = seo.person_jsonld("https://example.org", per, 2779,
                           same_as=("https://www.wikidata.org/wiki/Q1", None))
    assert d2["sameAs"] == ["https://www.wikidata.org/wiki/Q1"]


def test_home_page_serves_website_and_dataset_blocks(client):
    r = client.get("/")
    assert 'rel="canonical"' in r.text
    blocks = re.findall(
        r'<script type="application/ld\+json"[^>]*>(.*?)</script>',
        r.text, re.S)
    assert blocks, "home page carries no structured data"
    types = {b.get("@type") for b in json.loads(blocks[0])}
    assert {"WebSite", "Dataset"} <= types


def test_search_results_are_marked_noindex(client):
    r = client.get("/search", params={"q": "pardon"})
    assert 'content="noindex, follow"' in r.text
    home = client.get("/")
    assert 'content="index, follow"' in home.text


def test_papal_entries_are_not_presented_as_royal_acts():
    from etl.itemtypes import issued_by_crown
    assert issued_by_crown("patent") and issued_by_crown("close")
    assert issued_by_crown("ipm") and issued_by_crown(None)
    assert not issued_by_crown("papal")


def test_api_catalog_describes_only_endpoints_that_exist(client):
    r = client.get("/.well-known/api-catalog")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/linkset+json")
    body = r.json()["linkset"][0]
    assert body["anchor"].endswith("/api/search")
    # nothing about authentication: there is none to discover
    assert "authservers" not in body and "oauth" not in r.text.lower()
    assert client.get("/healthz").status_code == 200      # the status link works


def test_home_page_advertises_typed_links(client):
    link = client.get("/").headers.get("link", "")
    for rel in ('rel="api-catalog"', 'rel="service-doc"', 'rel="sitemap"'):
        assert rel in link
    assert "link" not in client.get("/about").headers   # only where it applies


def test_licensed_source_is_never_named_unconditionally(client):
    """Naming the reference edition is correct where its text is served, and
    those mentions are gated on the corpus. These two were not gated, so they
    named it on a public-domain-only site as well: a volume page's meta
    description, and the CSS classes wrapping the source link on every entry.
    """
    import re
    vol_page = client.get("/browse").text
    for markup in ("ref-btn", "ref-line"):
        assert markup not in vol_page

    # THE RENDERED PAGE, not the line of Python that builds it. This read
    # app.py for a literal `"meta_description": f"Entries from`, so rewording
    # the description broke the test without changing what it guards, and the
    # guard itself never saw the served page.
    vol = client.get("/volume/patent/edw1_vol1").text
    desc = re.search(r'<meta name="description" content="([^"]*)"', vol)
    assert desc, "volume page serves no meta description"
    assert "REF" not in desc.group(1) and "reference edition" not in desc.group(1)

    css = (pathlib.Path(__file__).resolve().parents[1]
           / "static" / "css" / "site.css").read_text()
    assert ".ref-" not in css


def test_auto_built_searches_state_their_filters(client):
    """A reader arriving by 'see all entries naming this place' must be told
    on the page what is being searched; results alone look like a broken page."""
    from web.searchlib import SearchParams, describe_filters
    p = SearchParams()
    p.mentions, p.kings, p.etype = "westminster", ["edw3"], "pardon"
    bits = describe_filters(p, {"edw3": "Edward III"})
    assert "naming westminster" in bits and "under Edward III" in bits
    body = client.get("/search", params={"etype": "pardon"}).text
    assert "Showing" in body and "pardon acts" in body


def test_mentions_filter_is_distinct_from_issued_at(client, db_path):
    """'Dated at X' and 'named in the text' are different questions."""
    import sqlite3
    from web.searchlib import SearchParams, build_filters
    conn = sqlite3.connect(str(db_path))
    at, men = SearchParams(), SearchParams()
    at.location, men.mentions = "westminster", "westminster"
    assert "l.slug = ?" in " ".join(build_filters(conn, at)[0])
    assert "entry_places" in " ".join(build_filters(conn, men)[0])
    assert client.get("/search", params={"mentions": "westminster"}).status_code == 200


# --------------------------------------------------- the long tail is the point


def _head(html, name):
    m = re.search(rf'<meta name="{name}" content="([^"]*)"', html)
    return m.group(1) if m else ""


def test_a_person_named_once_is_still_indexed(client):
    """157,218 of 285,428 person pages carried `noindex`, because a rule read
    `entry_count < 2` as "too thin to be a search result".

    It is the opposite. One obscure name, in one dated act, at one place, is
    unique text that exists nowhere else in searchable form, and the surname
    a genealogist types is the only query this site can win outright. Thin
    means a page with nothing of its own. This page has a record.
    """
    r = client.get("/person/joan-sackville")       # entry_count == 1
    assert r.status_code == 200
    assert 'content="index, follow"' in r.text
    assert "noindex" not in r.text


def test_templated_pages_do_not_all_say_the_same_thing(client):
    """What makes 285,428 indexable person pages safe rather than 285,428
    near-duplicates: every title and description is built from that record's
    own years, counts and acts. These read "<name>: entries" and "Calendar
    entries naming <name>." on every one of them."""
    person = client.get("/person/joan-sackville").text
    entry = client.get("/entry/patent-edw1-vol1-1").text
    place = client.get("/place/westminster").text
    for page in (person, entry, place):
        d = _head(page, "description")
        assert d and "entries naming" not in d
        # a real count or a real year, not a sentence that fits anything
        assert re.search(r"\d", d), d

    # The person's title carries WHEN, which is the whole of what separates
    # one John de Nevill from another in a list of ten results, and says the
    # years are when they are NAMED: a person record is a conflation
    # envelope, so a bare span would read as a lifespan it cannot be.
    title = re.search(r"<title>([^<]*)</title>", person).group(1)
    assert "Joan Sackville, named 1275" in title

    # the entry's carries WHAT ACT, where and what year, in the words a
    # reader types: it said "1275-05-03 at Westminster, Patent Rolls"
    etitle = re.search(r"<title>([^<]*)</title>", entry).group(1)
    assert "Grant, 3 May 1275, Westminster" in etitle
    assert "1275-05-03" not in etitle


def test_a_description_is_never_cut_through_a_word(client):
    """The entry description was the first 155 characters of the record's
    text, so pages ended "for th". It also opened on the chancery formula
    thousands of entries share, which described thousands of pages
    identically."""
    d = _head(client.get("/entry/close-edw3-vol10-1").text, "description")
    assert d.startswith("Close Rolls, 3 February 1354")
    assert not d.endswith("..") or d.endswith("...")
    body = d.split(". ", 1)[-1]
    assert not body.rstrip(".").endswith(" ")


def test_person_dates_are_measured_off_that_persons_entries():
    """`persons.date_min`/`date_max` is a wider envelope than the entries:
    4,771 people named in exactly one entry carry a span their entry's date
    sits outside. Taking the column said "named in 1 entries ... 1264 to
    1367" of a man the rolls name once, in 1367."""
    per = {"display_name": "Reginald de Suff", "canonical_name": "Reginald de Suff'",
           "slug": "reginald-de-suff", "date_min": "1264-01-15",
           "date_max": "1367-09-23"}
    d = seo.person_jsonld("https://example.org", per, 1,
                          date_min="1367-09-23", date_max="1367-09-23")
    assert d["description"] == ("Named in 1 entry of the English royal record "
                                "calendars, 1367.")


def test_the_axes_of_a_person_page_are_views_not_pages():
    """/person/x/entries?place=westminster is a filter on one person's
    entries. `office`, `decade`, `place`, `kind` and `w` were all missing
    from the view-parameter list, so five endless filter spaces asked to be
    indexed as pages of their own."""
    for k in ("office", "decade", "place", "kind", "w"):
        assert seo.crawl_directive({k: "x"}) == "noindex, follow", k


def test_a_refusal_says_when_to_come_back(client):
    """A 429 with no Retry-After is read as a server fault, not a speed
    limit: a crawler meeting a run of them drops the address rather than
    fetching it more slowly.

    This used to be measured on /family/sackville, and the docstring named
    the danger exactly: "/family/ is rate-limited AND is 78,206 URLs in the
    sitemap, so this is the pairing that would have cost us pages." It did
    cost us pages. Search Console: 982,009 URLs discovered, 6,711 indexed,
    971,054 "Discovered - currently not indexed" - and Google's crawl-budget
    documentation names a rate-limiting signal such as 429 as something that
    lowers the crawl limit FOR THE WHOLE HOST, not just for the URL refused.
    A Retry-After made the refusal legible; it did not make it affordable.

    So /family/ left _EXPENSIVE_PREFIXES and the slowness is answered by the
    edge cache instead (web/caching.py). This test keeps the property it was
    always about - a refusal says when to come back - and measures it on a
    route that is still throttled AND still refused in robots.txt, which is
    the only combination that is safe. The stronger rule, that nothing in
    the sitemap is throttled at all, is held by
    test_a_crawler_meets_the_edge_not_the_laptop.
    """
    from web.config import Settings
    cap, window = Settings().rl_expensive
    last = None
    for _ in range(cap + 2):
        last = client.get("/viz")
        if last.status_code == 429:
            break
    assert last.status_code == 429, "the expensive throttle never fired"
    assert last.headers.get("retry-after") == str(window)


def test_the_crawler_is_not_invited_where_we_throttle(client):
    """The per-person connection network is 285,428 addresses of a graph
    built per request across two databases, and the app refuses it by IP.
    What the page shows is already stated on the person's own page."""
    text = client.get("/robots.txt").text
    assert "Disallow: /person/*/connections" in text
    # and the sitemap never offered one, which is the other half of the rule.
    # /people/connections, singular and corpus-wide, is a real nav
    # destination and stays: one throttled page is not a crawl budget.
    core = client.get("/sitemap-core.xml").text
    assert "/person/" not in core


def test_html_says_how_long_it_stays_true(client):
    """No Cache-Control at all meant every request reached a 5 GB SQLite file
    on one laptop, and the site 502'd. Slow pages are an SEO problem twice:
    Core Web Vitals, and a crawl rate that backs off a slow origin."""
    cc = client.get("/person/joan-sackville").headers["cache-control"]
    assert "s-maxage=" in cc and cc.startswith("public")
    # a shared cache must not outlive the entry page's signed flag token
    from web.config import Settings
    ttl = sum(int(p.split("=")[1]) for p in cc.split(", ") if "=" in p
              and p.split("=")[0] in ("s-maxage", "stale-while-revalidate"))
    assert ttl < Settings().flag_token_max_age
    assert client.get("/admin/flags").headers["cache-control"] == "no-store"
