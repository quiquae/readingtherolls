"""The same href must not be offered twice, in two wordings, on one page."""
import collections
import re
import sqlite3

from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET

HREF_RE = re.compile(r'href="([^"]+)"')
MAIN_RE = re.compile(r"<main\b.*?</main>", re.S)
ANCHOR_RE = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', re.S)
TAG_RE = re.compile(r"<[^>]+>")


NAV_RE = re.compile(r"<nav\b.*?</nav>", re.S)


def main_links(html: str) -> list[tuple[str, str]]:
    """Every (href, link text) inside <main>, chrome, footer and NAV excluded.

    A tab strip is named after where it goes, which is the most informative
    text a tab could carry, and it sits inside <main> on a person page. So the
    "connections" tab and the "Every connection, with its evidence" link at
    the foot of the preview above it were counted as one destination worded
    two ways. They are a tab and a see-all, and both are right.

    The same exemption was made in scripts/complaints.py for
    a_link_says_where_it_goes, which had been reporting the site's own tab
    strip on /coverage as a link naming no destination. One rule, both places:
    navigation is not prose.
    """
    main = MAIN_RE.search(html)
    body = NAV_RE.sub(" ", main.group(0) if main else "")
    return [(href, re.sub(r"\s+", " ", TAG_RE.sub("", inner)).strip())
            for href, inner in ANCHOR_RE.findall(body)]


def two_worded(html: str) -> dict[str, set[str]]:
    """Destinations the page words in more than one way, the thing to avoid."""
    wordings: dict[str, set[str]] = collections.defaultdict(set)
    for href, text in main_links(html):
        wordings[href].add(text)
    return {h: t for h, t in wordings.items() if len(t) > 1}


def _client(db, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def _client_with_mentions(tmp_path, monkeypatch):
    db = tmp_path / "place.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    # more mentions than the section prints, so the "see all" line renders too
    conn.executemany(
        "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
        " source_url, entry_date, entry_text, entry_order) VALUES"
        " (?, ?, 1, 1, 1, 'https://example.test/x', ?, 'Of Canterbury.', ?)",
        [(i, f"extra-{i}", f"1280-01-{i:02d}", i) for i in range(6, 18)])
    conn.executemany(
        "INSERT INTO entry_places (entry_id, location_id, confidence, method)"
        " VALUES (?, 2, 0.9, 'printed-index')", [(i,) for i in range(1, 18)])
    conn.commit()
    conn.close()
    return _client(db, monkeypatch)


def _client_with_one_sounding_family(tmp_path, monkeypatch, index_label=None):
    """Two people whose surnames are not one name but share a phonetic key."""
    db = tmp_path / "people.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        "INSERT INTO persons (id, slug, canonical_name, display_name, forename,"
        " surname, surname_key, status, entry_count) VALUES"
        " (70,'john-de-barton','John de Barton','John de Barton','John',"
        "  'Barton','bartn','candidate',40),"
        " (71,'hugh-de-burgherssh','Hugh de Burgherssh','Hugh de Burgherssh',"
        "  'Hugh','Burgherssh','bartn','candidate',9),"
        " (72,'adam-de-burton','Adam de Burton','Adam de Burton','Adam',"
        "  'Burton','bartn','candidate',5);")
    if index_label:
        conn.execute("INSERT INTO family_labels (surname_key, label, votes,"
                     " source) VALUES ('bartn', ?, 12, 'printed-index')",
                     (index_label,))
    conn.commit()
    conn.close()
    return _client(db, monkeypatch)


def test_a_place_offers_its_mentions_search_once(tmp_path, monkeypatch):
    with _client_with_mentions(tmp_path, monkeypatch) as c:
        body = c.get("/place/canterbury").text
        search = [h for h in HREF_RE.findall(body)
                  if h == "/search?mentions=canterbury"]
        assert len(search) == 1


def test_a_family_reads_under_one_name_however_many_rows_it_has(
        tmp_path, monkeypatch):
    with _client_with_one_sounding_family(tmp_path, monkeypatch) as c:
        body = c.get("/people").text
        cells = re.findall(r'href="/family/bartn"[^>]*>([^<]+)</a>', body)
        assert len(cells) == 3                    # one per person listed
        assert set(cells) == {"Barton →"}         # best attested, not whichever


def test_a_surname_that_is_not_a_spelling_of_the_label_is_named(
        tmp_path, monkeypatch):
    with _client_with_one_sounding_family(tmp_path, monkeypatch) as c:
        body = c.get("/people").text
        assert "as Burgherssh" in body            # a different name, said so
        # Burton IS a spelling of Barton, so flagging it would be noise
        assert "as Burton" not in body


def test_the_printed_index_names_the_family_when_it_has_spoken(
        tmp_path, monkeypatch):
    with _client_with_one_sounding_family(tmp_path, monkeypatch,
                                          index_label="Burghersh") as c:
        cells = re.findall(r'href="/family/bartn"[^>]*>([^<]+)</a>',
                           c.get("/people").text)
        assert set(cells) == {"Burghersh →"}      # the editors outrank counts


def test_an_office_prints_each_holder_once(tmp_path, monkeypatch):
    """The office page set the same holders out twice running, first as a
    dated roster and then as the succession list, with the same years and the
    same counts in both. The roster's own row link went to an anchor on the
    list a few inches below it, which is two doors into one room with a wall
    between them. One list now, dated, with one link on the row."""
    from web.tests.test_office_page import _client_with_office
    with _client_with_office(tmp_path, monkeypatch) as c:
        body = c.get("/office/dean-of-lincoln").text
        assert 'class="roster-when"' in body            # the dated list rendered
        assert 'class="span-name"' not in body          # no second setting-out
        dests = [h for h, _ in main_links(body) if h.startswith("/person/")]
        dupes = [h for h, n in collections.Counter(dests).items() if n > 1]
        assert not dupes, f"/office/dean-of-lincoln offers {dupes} twice"


def test_a_person_prints_each_office_once(tmp_path, monkeypatch):
    """The person page set the same offices out twice running, first as a
    linked list and then as a dated roster carrying the same years and the
    same counts, because each held a link the other did not. One list now,
    one link on the row, and the office is named once."""
    from web.tests.test_office_page import _client_with_office
    with _client_with_office(tmp_path, monkeypatch) as c:
        body = c.get("/person/oliver-de-sutton").text
        assert body.count("Dean of Lincoln") == 1
        assert 'class="span-name"' not in body          # no second setting-out
        dests = [h for h, _ in main_links(body) if h.startswith("/office/")]
        dupes = [h for h, n in collections.Counter(dests).items() if n > 1]
        assert not dupes, f"/person/oliver-de-sutton offers {dupes} twice"


def test_a_shared_name_offers_each_person_behind_it_once(tmp_path, monkeypatch):
    """The conflation warning and the split list were merged into one block;
    merging two lists is how a destination ends up worded twice."""
    from web.tests.test_person_reading import _with_a_shared_name
    with _with_a_shared_name(tmp_path, monkeypatch, confirmed=True) as c:
        bad = two_worded(c.get("/person/joan-sackville").text)
        assert not bad, f"/person/joan-sackville: {bad}"
    import web.people as people_mod
    people_mod._person_splits_at.cache_clear()


def test_the_coverage_page_words_each_destination_once(client):
    """The whole-corpus view links out to reigns and to the series pages; the
    same sweep, so a second wording cannot creep in as it grows."""
    body = client.get("/coverage").text
    bad = two_worded(body)
    assert not bad, f"/coverage: {bad}"


# Every page type the fixture corpus can render. The sweep was written for one
# page and then run over five; /kings was offering all twelve reigns twice (the
# name, and a "Summary →" cell going to the same URL) and nothing caught it,
# because nothing looked. A rule the site claims to keep is worth only the
# pages it is checked on, so this list is the whole site.
EVERY_PAGE = (
    "/", "/browse", "/search", "/search?q=pardon", "/kings", "/king/edw1",
    "/places", "/places?q=westminster", "/counties", "/county/middlesex",
    "/people", "/families", "/titles", "/titles?q=sheriff", "/coverage",
    "/document-types", "/topic", "/viz", "/volumes", "/volume/patent/edw1_vol1",
    "/entry/patent-edw1-vol1-1", "/help", "/about", "/cite", "/privacy",
    # The reader's own page. Its lists are written by the reader's browser, so
    # what the sweep sees here is the empty state and the explanation, which is
    # the part a server can get wrong.
    "/desk",
    # The two dimension pages the sweep was written for and then never ran on:
    # each ranks the same relation more than once and each carries a cut list
    # that has to offer the rest without wording one search twice.
    "/place/westminster", "/place/canterbury", "/person/joan-sackville",
)


def test_every_page_type_words_each_destination_once(client):
    """The whole-site sweep: on no page may one href carry two link texts."""
    bad = {}
    for path in EVERY_PAGE:
        r = client.get(path)
        if r.status_code != 200:
            continue                      # not every path exists in the fixture
        hits = two_worded(r.text)
        # Pagination is by design: page 2 is "2" in the numbers and "Next →"
        # at the end, and a reader reads those as one control, not two routes.
        hits = {h: t for h, t in hits.items() if "page=" not in h}
        if hits:
            bad[path] = hits
    assert not bad, f"destinations worded twice: {bad}"


def test_the_office_and_person_pages_word_each_destination_once(
        tmp_path, monkeypatch):
    """The whole-page sweep the chart fix was measured with: group the anchors
    in <main> by href, and no href may carry two different link texts."""
    from web.tests.test_office_page import _client_with_office
    with _client_with_office(tmp_path, monkeypatch) as c:
        for path in ("/office/dean-of-lincoln", "/person/oliver-de-sutton"):
            bad = two_worded(c.get(path).text)
            assert not bad, f"{path}: {bad}"
