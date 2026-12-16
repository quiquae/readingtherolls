"""Ways in, and the built people network behind the sharpest of them.

Two things are under test and they are the same feature seen twice.

A heavily-recorded person's entries have to be organisable, because a hundred
things in date order is not something a reader can use, and because a pooled
record holds several men: organising the entries and separating the people are
one problem. So a filter has to give a real count, the count on the chip has to
be the length of the list the chip opens, and turning a page must not quietly
drop the filter.

And the network (etl.network) has to be shown where it is shipped and to keep
quiet where it is not. The corpus it was measured on is not always the corpus
being served, so the module refuses an edge set built for a different build
rather than printing another person's name beside this one.

The corpus here is built for these tests rather than borrowed from conftest:
the shared fixture holds five entries, and everything below is about what
happens at a hundred.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from web import network as peoplenet
from web.tests.conftest import TEST_SECRET, build_test_db

REPO = Path(__file__).resolve().parents[2]
SCHEMA = REPO / "db" / "schema_sqlite.sql"

# One person, named in enough entries that a flat list stops working.
BIG, FRIEND, STRANGER = 1, 2, 3
N_EDW1, N_EDW3 = 30, 12


def build_corpus(path: Path) -> None:
    """A corpus with one over-recorded name in it, and everything a way in
    needs: two reigns, two places, two act types, an office, a companion and a
    kinship the editors state."""
    conn = sqlite3.connect(str(path))
    conn.executescript(SCHEMA.read_text())
    # The person layer's own columns and tables, from the one owner of that
    # DDL, so this corpus has the shape a built one has without paying for a
    # build. Restating them here is how two schemas drift apart.
    from etl.people import ensure_schema
    ensure_schema(conn)
    from etl.offices import ensure_schema as ensure_offices
    ensure_offices(conn)
    c = conn.cursor()
    c.execute("INSERT INTO monarchs (id, short_code, name, reign_start, reign_end)"
              " VALUES (1, 'edw1', 'Edward I', 1272, 1307)")
    c.execute("INSERT INTO monarchs (id, short_code, name, reign_start, reign_end)"
              " VALUES (2, 'edw3', 'Edward III', 1327, 1377)")
    c.execute("INSERT INTO roll_types (id, code, name) VALUES (1, 'patent', 'Patent Rolls')")
    for i, mon in ((1, 1), (2, 2)):
        c.execute("INSERT INTO volumes (id, roll_type_id, monarch_id, volume_code,"
                  " title) VALUES (?, 1, ?, ?, ?)",
                  (i, mon, f"patent/vol{i}", f"Calendar of Patent Rolls, vol. {i}"))
    c.execute("INSERT INTO locations (id, slug, canonical_name, county, entry_count)"
              " VALUES (1, 'westminster', 'Westminster', 'Middlesex', 0)")
    c.execute("INSERT INTO locations (id, slug, canonical_name, county, entry_count)"
              " VALUES (2, 'york', 'York', 'Yorkshire', 0)")
    for n in range(N_EDW1 + N_EDW3):
        edw1 = n < N_EDW1
        eid = n + 1
        year = 1280 + n if edw1 else 1340 + (n - N_EDW1)
        c.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
            " source, source_url, entry_date, date_confidence, year, month,"
            " location_id, entry_text, entry_order, primary_type) VALUES"
            " (?, ?, ?, 1, ?, 'ref', ?, ?, 'exact', ?, 3, ?, ?, ?, ?)",
            (eid, f"patent-e{eid}", 1 if edw1 else 2, 1 if edw1 else 2,
             f"https://example.invalid/e{eid}", f"{year}-03-04", year,
             1 if edw1 else 2,
             "Grant to Hugh Testere of the manor of Bergham.", eid,
             "grant" if edw1 else "writ"))
        c.execute("INSERT INTO entry_items (entry_id, item_order, item_type,"
                  " type_source, char_start, char_end, item_text)"
                  " VALUES (?, 1, ?, 'formula', 0, 5, 'Grant')",
                  (eid, "grant" if edw1 else "writ"))
        c.execute("INSERT INTO entry_persons (entry_id, person_id, confidence,"
                  " method) VALUES (?, ?, 0.9, 'exact_string')", (eid, BIG))
        if n % 3 == 0:                            # the companion, in a third
            c.execute("INSERT INTO entry_persons (entry_id, person_id,"
                      " confidence, method) VALUES (?, ?, 0.9, 'exact_string')",
                      (eid, FRIEND))
        if n in (0, 1):                           # a stranger, twice
            c.execute("INSERT INTO entry_persons (entry_id, person_id,"
                      " confidence, method) VALUES (?, ?, 0.9, 'exact_string')",
                      (eid, STRANGER))
    people = ((BIG, "hugh-testere", "Hugh Testere", N_EDW1 + N_EDW3),
              (FRIEND, "agnes-testere", "Agnes Testere", 14),
              (STRANGER, "walter-fitz", "Walter Fitz", 2))
    for pid, slug, name, n in people:
        c.execute("INSERT INTO persons (id, slug, canonical_name, display_name,"
                  " status, entry_count, surname, surname_key, forename)"
                  " VALUES (?, ?, ?, ?, 'candidate', ?, ?, ?, ?)",
                  (pid, slug, name, name, n, name.split()[-1],
                   name.split()[-1].lower(), name.split()[0]))
    c.execute("INSERT INTO person_relationships (person_id, role, related_name,"
              " related_person_id, entry_id, confidence, uncertain, inferred)"
              " VALUES (?, 'husband', 'Agnes Testere', ?, 1, 0.9, 0, 0)",
              (BIG, FRIEND))
    c.execute("INSERT INTO offices (id, slug, canonical_name, holder_count)"
              " VALUES (1, 'sheriff-of-kent', 'Sheriff of Kent', 1)")
    c.execute("INSERT INTO office_holders (office_id, person_id, first_date,"
              " last_date, entry_count) VALUES (1, ?, '1280-03-04',"
              " '1289-03-04', 10)", (BIG,))
    for eid in range(1, 11):
        c.execute("INSERT INTO office_holder_entries (office_id, person_id,"
                  " entry_id) VALUES (1, ?, ?)", (BIG, eid))
    for k, v in (("build_date", "2026-08-08"), ("corpus", "fixture"),
                 ("entry_count", str(N_EDW1 + N_EDW3))):
        c.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (k, v))
    conn.commit()
    conn.close()


def build_network(path: Path, corpus: Path) -> None:
    """An edge set of the shape etl.network writes, built for that corpus."""
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE TABLE person_edges (a_id INTEGER, b_id INTEGER, a_slug TEXT,"
        " b_slug TEXT, a_name TEXT, b_name TEXT, a_family TEXT, b_family TEXT,"
        " a_life TEXT, b_life TEXT, entries INTEGER, mass REAL, expected REAL,"
        " band_threshold REAL, basis TEXT, confidence TEXT, first_year INTEGER,"
        " last_year INTEGER, window_first INTEGER, window_last INTEGER,"
        " window_entries INTEGER, narrowed INTEGER, evidence TEXT,"
        " evidence_n INTEGER, PRIMARY KEY (a_id, b_id))")
    conn.execute("CREATE TABLE network_meta (key TEXT PRIMARY KEY, value TEXT)")
    rows = [
        # a_id, b_id, slugs, names, entries, mass, basis, confidence, years
        (BIG, FRIEND, "hugh-testere", "agnes-testere", "Hugh Testere",
         "Agnes Testere", 14, 9.0, "stated", "exact", 1280, 1351),
        (BIG, STRANGER, "hugh-testere", "walter-fitz", "Hugh Testere",
         "Walter Fitz", 2, 2.0, "co-occurrence", "uncertain", 1280, 1281),
    ]
    for (a, b, asl, bsl, an, bn, n, mass, basis, conf, y0, y1) in rows:
        conn.execute(
            "INSERT INTO person_edges (a_id, b_id, a_slug, b_slug, a_name,"
            " b_name, entries, mass, expected, band_threshold, basis,"
            " confidence, first_year, last_year, window_first, window_last,"
            " window_entries, narrowed, evidence, evidence_n)"
            " VALUES (?,?,?,?,?,?,?,?,0.1,1.0,?,?,?,?,?,?,?,0,'',?)",
            (a, b, asl, bsl, an, bn, n, mass, basis, conf, y0, y1, y0, y1, n, n))
    conn.commit()
    conn.close()


@pytest.fixture(scope="module")
def corpus(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("net") / "corpus.db"
    build_corpus(p)
    build_network(p.parent / "rolls_network.db", p)   # beside it, as on deploy
    return p


@pytest.fixture()
def client(corpus, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(corpus))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    monkeypatch.delenv("NETWORK_DB", raising=False)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture()
def client_no_network(corpus, monkeypatch, tmp_path):
    """The same site on a deploy that did not ship the edge set."""
    monkeypatch.setenv("ROLLS_DB", str(corpus))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    monkeypatch.setenv("NETWORK_DB", str(tmp_path / "absent.db"))
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


# ---------------------------------------------------------------- the guard

def test_an_edge_set_built_for_another_corpus_is_refused(tmp_path, monkeypatch):
    """The silent failure this guards against: person ids line up by accident,
    every query runs, and the page prints somebody else's name."""
    other = tmp_path / "other.db"
    build_test_db(other)                      # conftest's corpus, different ids
    net = tmp_path / "rolls_network.db"
    build_network(net, other)                 # slugs from OUR corpus, not that one
    monkeypatch.setenv("NETWORK_DB", str(net))
    assert peoplenet.open_network(other) is None


def test_an_edge_set_built_for_this_corpus_is_accepted(corpus, monkeypatch):
    monkeypatch.delenv("NETWORK_DB", raising=False)
    net = peoplenet.open_network(corpus)
    assert net is not None
    try:
        assert peoplenet.degree(net, BIG) == 2
    finally:
        net.close()


def test_a_missing_file_is_not_an_error(tmp_path, corpus, monkeypatch):
    monkeypatch.setenv("NETWORK_DB", str(tmp_path / "nowhere.db"))
    assert peoplenet.open_network(corpus) is None


# ------------------------------------------------------- counts and filters

def _total_on(client, url: str) -> int:
    """What a filtered page says it holds, read off the page a reader gets."""
    import re
    body = client.get(url).text
    m = re.search(r'<p class="deck"><b>([\d,]+)</b> of', body)
    assert m, f"no total printed on {url}"
    return int(m.group(1).replace(",", ""))


def test_every_chip_count_is_the_length_of_the_list_it_opens(client):
    """A count must be a real count. Here it must also be the RIGHT count: the
    number on the chip and the total on the page behind it are one number seen
    twice, and they used to be free to disagree."""
    import re
    body = client.get("/person/hugh-testere/entries").text
    chips = re.findall(
        r'<a class="chip[^"]*" href="(/person/hugh-testere/entries\?[^"]+)"'
        r'[^>]*>([^<]*)<span class="freq">([\d,]+)</span>', body)
    assert len(chips) >= 6, f"the ways in offered nothing to check: {chips}"
    for href, label, n in chips:
        assert _total_on(client, href.replace("&amp;", "&")) \
            == int(n.replace(",", "")), f"{label} on {href}"


def test_the_ways_in_cover_period_place_type_office_and_company(client):
    """Time is the time bar now, not a row of chips: the "Under which king" and
    decade axes were deliberately removed (they were the calendar restated),
    so the ways in are the four that are EVIDENCE about which man this is --
    the company kept, the office held, where it was issued, what kind of act --
    and every one of them is marked as evidence."""
    body = client.get("/person/hugh-testere/entries").text
    for expected in ("Beside another person", "Holding an office",
                     "Issued at", "What kind of act"):
        assert expected in body, expected
    assert "Under which king" not in body        # the reign is the time bar now
    assert ">evidence<" in body                   # each way names what it grades


def test_only_one_way_in_applies_at_a_time(client):
    """Two filters would make every count in the panel an intersection with the
    other, so the numbers a reader reads would stop being the ones they get."""
    both = client.get("/person/hugh-testere/entries"
                      "?with=agnes-testere&king=edw1")
    assert both.status_code == 200
    assert _total_on(client, "/person/hugh-testere/entries"
                             "?with=agnes-testere&king=edw1") \
        == _total_on(client, "/person/hugh-testere/entries?with=agnes-testere")


def test_a_page_two_keeps_the_way_in(client):
    """Page 2 of "with Agnes" used to be page 2 of everything."""
    body = client.get("/person/hugh-testere/entries?king=edw1").text
    assert "king=edw1&amp;page=2" in body or "king=edw1&page=2" in body


def test_an_unknown_filter_value_is_not_silently_ignored(client):
    for bad in ("with=nobody", "office=no-such-office", "king=xyz",
                "place=nowhere", "type=nonsense"):
        r = client.get(f"/person/hugh-testere/entries?{bad}")
        assert r.status_code == 404, bad


def test_the_pair_page_carries_the_claim_and_its_source(client):
    """Maximum traceability: a relationship shown is a relationship the reader
    can get back to the entry for."""
    body = client.get("/person/hugh-testere/entries?with=agnes-testere").text
    assert "husband of" in body
    assert "/entry/patent-e1" in body, "the entry the clause was read from"


# ---------------------------------------------------------------- the pages

def test_the_profile_shows_who_they_stand_beside_with_a_way_to_the_entries(client):
    """Who they stand beside is the co-occurrence disclosure ("appears with")
    and the family they are stated to have; each co-occurrence carries a way
    to the shared entries, and the full network is one link on."""
    body = client.get("/person/hugh-testere").text
    # "Named alongside" since Stage 4; it read "appears with", which named the
    # reader's experience of the page rather than what the rolls did.
    assert "Named alongside" in body                     # the co-occurrence fold
    assert "Agnes Testere" in body                       # the person they stand beside
    assert "/person/hugh-testere/entries?with=agnes-testere" in body
    assert "/person/hugh-testere/connections" in body


def test_the_number_on_a_chip_is_the_number_of_people_behind_it(client):
    """A count over a drawing has to be the drawing's, or the ring reads as a
    complete answer when it is a capped one. Hugh's map holds his wife and the
    one stranger he stands with, and says two."""
    import re
    body = client.get("/person/hugh-testere/connections").text
    everyone = re.search(r'>Everyone<span class="freq">([\d,]+)<', body)
    assert everyone, "the map offers no total"
    # The drawing is the card tree; a drawn person is a card name.
    drawn = len(re.findall(
        r'class="tcard-name" href="/person/[^"]+/connections"', body))
    assert drawn == int(everyone.group(1).replace(",", ""))


def test_no_destination_is_offered_in_two_wordings(client):
    """The house rule, applied to the pages this feature adds.

    The pager is exempt and is the one honest exception: naming the next page
    both "2" and "Next" is a single control with two grips, not two offers of
    the same thing under two names, and it is the shared macro every paged page
    on this site already uses.
    """
    import re
    from web.tests.test_one_link_per_destination import main_links
    pager = re.compile(r"^(\d+|← Previous|Next →|…)$")
    for url in ("/person/hugh-testere/entries",
                "/person/hugh-testere/entries?with=agnes-testere",
                "/person/hugh-testere/connections", "/people/connections"):
        wordings: dict[str, set[str]] = {}
        for href, text in main_links(client.get(url).text):
            if pager.match(text):
                continue
            wordings.setdefault(href, set()).add(text)
        assert not {h: t for h, t in wordings.items() if len(t) > 1}, url


def test_the_corpus_wide_page_is_a_way_into_the_maps(client):
    """It used to be 123,259 edges paged 25 at a time under four paragraphs of
    method. The question a reader arrives with is about one person, so this
    page's whole job is to reach that person's map."""
    body = client.get("/people/connections").text
    assert 'href="/person/hugh-testere/connections"' in body
    assert 'action="/people/connections"' in body, "a type-in, not a dropdown"
    assert 'href="/people/connections"' in client.get("/people").text, \
        "the maps have to be reachable from the people index"


def test_doubt_is_three_words_and_never_a_score(client):
    """Honest uncertainty in words, not numbers: the pass's mass and its
    thresholds decide the word, and the word is all a reader sees. On the map
    the word is written only where there IS doubt, which is why "exact" is not
    asserted here: a relationship the editors state plainly carries its name
    and its count and no adjective."""
    import re
    for url in ("/person/hugh-testere", "/person/hugh-testere/connections",
                "/people/connections"):
        body = client.get(url).text
        seen = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.search(
            r"<main.*?</main>", body, re.S).group(0))).lower()
        # no bare lift/percentage/p-value leaking out of the measurement
        assert not re.search(r"\b\d+(\.\d+)?\s*(×|x|%)\s*(the )?(corpus|chance|rate)",
                             body), url
        for fourth in ("low confidence", "possible match", "probable"):
            assert fourth not in seen, (url, fourth)


def test_without_the_edge_set_nothing_breaks(client_no_network):
    """A deploy that has not shipped the file still serves every page; the
    network is simply absent and says so where it would have been."""
    assert client_no_network.get("/person/hugh-testere").status_code == 200
    assert client_no_network.get("/person/hugh-testere/entries").status_code == 200
    # The map's stated half does not need the edge set at all, and this is
    # the bug that made it: the old page told Joan de Sakeville she had "0
    # connections" while the rolls named her husband in twenty entries.
    body = client_no_network.get("/person/hugh-testere/connections").text
    assert "husband of" in body
    assert client_no_network.get("/people/connections").status_code == 200
    # the ways in that do not need it are still there (the reign is the time
    # bar now, not a chip row, so the surviving ways are the evidence ones:
    # the office held and where the entry was issued)
    entries = client_no_network.get("/person/hugh-testere/entries").text
    assert "Holding an office" in entries and "Issued at" in entries


def test_a_small_record_gets_no_panel(client):
    """On a person named twice, a panel of ways in is scaffolding around a
    two-line list."""
    body = client.get("/person/walter-fitz").text
    assert "Ways in" not in body
