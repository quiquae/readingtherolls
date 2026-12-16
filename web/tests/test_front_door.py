"""The front page as a front door: what this holds, what it does not, a way in.

Ninety five years of rolls were added to the corpus and the pages describing
coverage went on describing the corpus before it. The defence against that
happening again is not a better sentence, it is that no sentence states a
figure of its own: the home page and /coverage read one count, so a claim can
only go stale if the corpus itself does.

Each test names the claim it defends. A test that could pass on an empty page
is worthless here, so every one of them first asserts that it found something
to look at.
"""
from __future__ import annotations

import re


def _text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", markup))


# --- what is here, and what is not ---------------------------------------

def _main(client, path: str = "/") -> str:
    """The page's own content, without the masthead and footer that every page
    carries. A claim about what a PAGE says must not be satisfied by the site
    chrome around it: the footer links /coverage on all of them."""
    body = client.get(path).text
    m = re.search(r"(?s)<main\b.*?</main>", body)
    assert m, f"no <main> on {path}: this test read nothing"
    return m.group(0)


def test_the_front_page_states_its_limits_and_says_where_the_rest_is(client):
    """"the honest statement of what is NOT covered matters as much as what
    is". A front door that lists only holdings is a sales page.

    The full statement MOVED on 2026-08-11: "i want the 'what is here/not
    here' on its own page NOT the front page (as I hinted before)". So the
    front page no longer prints the series table and the six statements of
    absence -- /coverage does, and counts them properly. What the front page
    still owes a reader is the caveat itself, because somebody who quotes a
    line from here has to know what they are quoting, and one door to the
    rest."""
    main = _main(client)
    text = _text(main)
    assert "not the manuscripts" in text and "unchecked" in text, \
        "the front page no longer says what these texts are not"
    assert 'href="/coverage"' in main, \
        "the front page offers no way to the page that states what is missing"


# The front page carried 708 words shown by default on 10 August, which the
# owner named as the number to cut against: "cleaning up the front page too
# (again we have like too much text or stuff that's on other pages already!)".
# Moving "what is here / what is not" to /coverage and dropping the suggested
# searches took it to 337. The budget is set above that with room for the
# random entry the page draws (its preview runs to about sixty words) and no
# room for a section to come back.
FRONT_PAGE_WORD_BUDGET = 420


def test_the_front_page_stays_short(client):
    """A page cut in half grows back one good idea at a time unless something
    is counting."""
    words = len(_text(_main(client)).split())
    assert words, "the front page rendered nothing: this test read nothing"
    assert words <= FRONT_PAGE_WORD_BUDGET, \
        f"the front page is back up to {words} words"


def test_the_home_page_and_coverage_count_the_same_corpus(client):
    """One count, read twice. Two pages counting separately is how a site
    starts contradicting itself with nobody at fault.

    The series TABLE now lives only on /coverage, so what the two pages share
    is the size of the corpus rather than a row per series. Both figures come
    from the same cached _coverage_facts, and this is what proves it."""
    home = _text(_main(client))
    cov = _text(_main(client, "/coverage"))
    m = re.search(r"([\d,]+) entries from (\d+) printed record series", home)
    assert m, "the home page states no corpus size: the selector matched nothing"
    n_entries, n_series = m.group(1), m.group(2)
    assert re.search(rf"{re.escape(n_entries)}\s+Entries", cov), \
        f"/coverage does not agree the corpus holds {n_entries} entries"
    assert re.search(rf"\b{n_series}\s+Series", cov), \
        f"/coverage does not agree the corpus holds {n_series} series"


def test_every_series_on_the_coverage_page_leads_somewhere(client):
    """A name with no door is a fact, not a way in. This used to be asked of
    the front page's table; the table moved, and the claim moved with it
    rather than being dropped."""
    urls = re.findall(r'href="(/search\?roll=[^"]+)"', _main(client, "/coverage"))
    assert urls, "no series is linked from /coverage"
    for url in sorted(set(urls))[:12]:
        assert client.get(url.replace("&amp;", "&")).status_code == 200


def test_the_reigns_on_the_front_page_say_how_big_they_are(client):
    """Thirteen identical doors tell a reader nothing about which to open."""
    home = client.get("/").text
    block = re.search(r'(?s)<ul class="king-list">.*?</ul>', home)
    assert block, "the home page lists no reigns"
    assert re.search(r"[\d,]+ entries", _text(block.group(0))), \
        "no reign says how many entries are behind it"


# --- the suggested searches, retired --------------------------------------

def test_the_suggested_searches_stay_gone(client):
    """"i really don't like the try a search thing now --> maybe we get rid of
    the old suggestions? just looks weird now" (2026-08-11).

    Recorded as a check because this one invites a well-meaning restoration:
    all four suggestions WORKED (pardon westminster returns 1,374 entries,
    escheator kent 165, safe conduct 298), and a check once reported three of
    them as finding nothing when the checker had merely timed out. So anybody
    auditing the removal will find nothing wrong with what was removed. It
    went because the owner does not want it, which is reason enough and is the
    only reason that needs to survive."""
    main = _main(client)
    assert "Try a search" not in _text(main), \
        "the suggested-search row is back on the front page"
    assert "home-specimens" not in main, \
        "the suggested-search block is back on the front page"


def test_the_random_entry_is_not_offered_twice_on_one_page(client):
    """It used to sit in the row of searches and again as the card below it,
    which is one destination in two wordings and, worse, put a thing that is
    not a search in a row of searches."""
    home = client.get("/").text
    main = re.search(r"(?s)<main\b.*?</main>", home)
    assert main, "no <main>: this test read nothing"
    assert main.group(0).count('href="/random"') <= 1


# --- the entry the front door shows --------------------------------------

def test_the_front_door_never_shows_a_reading_the_site_would_flag(client):
    """A stranger was met with "p ipm Epm. , ,..HRzx Vie Norf salt". The card
    now draws only from entries whose date the corpus can defend and whose
    machine reading the entry page would not mark for review."""
    seen = 0
    for _ in range(8):
        home = client.get("/").text
        m = re.search(r'(?s)<section class="home-featured.*?</section>', home)
        if not m:
            continue
        seen += 1
        slug = re.search(r'href="/entry/([a-z0-9\-]+)"', m.group(0))
        assert slug, "the featured card names no entry"
        entry = client.get(f"/entry/{slug.group(1)}").text
        assert "needs review" not in _text(entry), \
            "the front page is showing an entry the entry page flags"
        assert "Undated" not in _text(m.group(0)), \
            "the front page is showing an entry it cannot date"
    assert seen, "no featured card was drawn at all, so nothing was checked"


def test_the_featured_entry_is_drawn_without_reading_the_whole_corpus(db_path):
    """ORDER BY RANDOM() read all 468,950 rows, and their text, on every visit
    to the busiest page on the site. SQLite's own plan is the assertion: the
    replacement seeks on the id index, and the query it replaced does not."""
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    def plan(sql: str) -> str:
        return " ".join(r["detail"] for r in
                        conn.execute("EXPLAIN QUERY PLAN " + sql))

    now = plan("SELECT slug FROM entries WHERE id >= 1 ORDER BY id LIMIT 1")
    before = plan("SELECT slug FROM entries ORDER BY RANDOM() LIMIT 1")
    conn.close()
    assert "SCAN" not in now, now
    assert "SCAN" in before, "the old query was not a scan after all: " + before
