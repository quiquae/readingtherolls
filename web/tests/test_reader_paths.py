"""Ways in that were named but not reachable, and sentences that named the
wrong authority.

Each of these was a place where the page knew something and did not let the
reader act on it: a reign with a count and no way to see the entries behind it,
a relationship naming a person with no link to them, a record the evidence says
holds two people with nothing said about it on the page where a reader compares
generations, and a count of attesting entries beside a link to one of them.
"""
from __future__ import annotations

import re
import sqlite3

import pytest
from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET


def _client(db, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


# --- the reign table on /coverage -------------------------------------------

def test_a_reign_row_leads_to_the_entries_it_counts(client):
    """The year bands above this table are the same destination narrowed, and
    at a pixel a year some of them cannot be aimed at."""
    body = client.get("/coverage").text
    assert 'href="/search?roll=patent&amp;king=edw1"' in body, \
        "the Edward I row of the Patent Rolls table leads nowhere"
    assert 'href="/search?roll=close&amp;king=edw3"' in body


def test_the_reign_and_its_count_are_not_two_links_to_one_place(client):
    """One destination, one link: the name is the target because it is the
    widest thing in the row, and the count stays plain text."""
    body = client.get("/coverage").text
    for href in ("/search?roll=patent&amp;king=edw1",
                 "/search?roll=close&amp;king=edw3"):
        assert body.count(f'href="{href}"') == 1, href


def test_a_reign_with_nothing_in_this_series_leads_nowhere(client):
    """A link to an empty result set is a promise the corpus cannot keep."""
    body = client.get("/coverage").text
    # the fixture holds no Close Rolls for Edward I and no Patent for Edward III
    assert 'href="/search?roll=close&amp;king=edw1"' not in body
    assert 'href="/search?roll=patent&amp;king=edw3"' not in body


# --- relationships on /compare ----------------------------------------------

def _with_related_person(tmp_path, monkeypatch):
    db = tmp_path / "cmp.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        "INSERT INTO persons (id, slug, canonical_name, display_name, surname,"
        " surname_key, status, entry_count) VALUES"
        " (80,'isabel-de-test','Isabel de Test','Isabel de Test','Test',"
        "  'tst','candidate',3);"
        # the relationship names her, and knows which record she is
        "INSERT INTO person_relationships (person_id, role, related_name,"
        " related_person_id, entry_id, confidence, uncertain)"
        " VALUES (1, 'wife', 'Isabell de Teste', 80, 1, 0.6, 0);")
    conn.commit()
    conn.close()
    return _client(db, monkeypatch)


def test_a_named_relative_on_compare_is_a_link(tmp_path, monkeypatch):
    with _with_related_person(tmp_path, monkeypatch) as c:
        body = c.get("/compare?people=joan-sackville").text
        assert "Relationships" in body
        assert 'href="/person/isabel-de-test"' in body


def test_the_relative_is_named_as_her_record_names_her(tmp_path, monkeypatch):
    """The clause spelled her 'Isabell de Teste'. Linking that spelling would
    offer one destination under a name the rest of the page does not use."""
    with _with_related_person(tmp_path, monkeypatch) as c:
        body = c.get("/compare?people=joan-sackville").text
        assert re.search(r'href="/person/isabel-de-test"[^>]*>\s*Isabel de Test',
                         body)


def test_two_spellings_of_one_relative_read_as_one_person(tmp_path, monkeypatch):
    """Both clauses resolve to the same record, so linking each of them offered
    one destination twice and read as two sons."""
    db = tmp_path / "cmp3.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count) VALUES (81,'warin-de-test','Warin de Test',"
        " 'Warin de Test','candidate',2);"
        "INSERT INTO person_relationships (person_id, role, related_name,"
        " related_person_id, entry_id, confidence, uncertain) VALUES"
        " (1,'son','Warin de Test',81,1,0.6,0),"
        " (1,'son','Warin de Teste',81,2,0.6,0);")
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        body = c.get("/compare?people=joan-sackville").text
        assert body.count('href="/person/warin-de-test"') == 1
        assert "Warin de Teste" not in body      # the clause spelling, not his name
        block = re.search(r"<h3>Relationships</h3>.*?</ul>", body, re.S).group(0)
        assert ">2<" in block                    # both entries, counted once each


def test_a_relative_with_no_record_is_still_named(tmp_path, monkeypatch):
    """No link is not the same as no name: an unresolved relative must not
    vanish from the card."""
    db = tmp_path / "cmp2.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO person_relationships (person_id, role, related_name,"
        " related_person_id, entry_id, confidence, uncertain)"
        " VALUES (1, 'brother', 'Ralph Unknown', NULL, 1, 0.6, 0)")
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        body = c.get("/compare?people=joan-sackville").text
        assert "Ralph Unknown" in body


# --- the entries a relationship was read from -------------------------------

def _with_two_sources(tmp_path, monkeypatch):
    db = tmp_path / "src.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count) VALUES (90,'hugh-two','Hugh Two','Hugh Two','candidate',3);"
        "INSERT INTO person_relationships (person_id, role, related_name,"
        " entry_id, confidence, uncertain) VALUES"
        " (90,'father','Ewell',1,0.5,0),"
        " (90,'father','Ewell',2,0.5,0),"
        " (90,'father','Ewell',3,0.5,0);")
    conn.commit()
    conn.close()
    return _client(db, monkeypatch)


def test_the_count_of_attesting_entries_opens_onto_all_of_them(
        tmp_path, monkeypatch):
    """It used to say '3 entries' in plain text beside a link to the earliest,
    naming a number with no way to reach it."""
    with _with_two_sources(tmp_path, monkeypatch) as c:
        # The relationships and their sources moved to the connections
        # tab. The page still does exactly what this test was written to
        # check -- /person/hugh-two/connections carries "3 entries" and
        # all three entry links -- it is the URL that moved, so the test
        # follows it rather than the page being changed back.
        body = c.get("/person/hugh-two/connections").text
        assert "3 entries" in body
        for slug in ("patent-edw1-vol1-1", "patent-edw1-vol1-2",
                     "patent-edw1-vol1-3"):
            assert f'href="/entry/{slug}"' in body, slug


def test_the_list_is_all_of_them_and_not_a_first_few(tmp_path, monkeypatch):
    """A count beside a truncated list is a count that lies."""
    with _with_two_sources(tmp_path, monkeypatch) as c:
        # The relationships and their sources moved to the connections
        # tab. The page still does exactly what this test was written to
        # check -- /person/hugh-two/connections carries "3 entries" and
        # all three entry links -- it is the URL that moved, so the test
        # follows it rather than the page being changed back.
        body = c.get("/person/hugh-two/connections").text
        block = re.search(r'<details class="rel-src">.*?</details>', body, re.S)
        assert block, "the sources did not render as a disclosure"
        assert len(re.findall(r'href="/entry/', block.group(0))) == 3


def test_one_attesting_entry_still_reads_as_one_link(tmp_path, monkeypatch):
    """A single source states no count and needs no disclosure."""
    db = tmp_path / "one.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count) VALUES (91,'hugh-one','Hugh One','Hugh One','candidate',1);"
        "INSERT INTO person_relationships (person_id, role, related_name,"
        " entry_id, confidence, uncertain) VALUES (91,'wife','Alice',1,0.5,0);")
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        # Same move as the two above: relationships and their sources are
        # on the connections tab now.
        body = c.get("/person/hugh-one/connections").text
        assert 'href="/entry/patent-edw1-vol1-1"' in body
        assert "entries</summary>" not in body


# --- who says this record holds two people ----------------------------------

SPLIT_ROWS = {
    "etl.kinship": [{"envelope": "joansackville", "member": "daughter of A",
                     "status": "proposed", "decided_by": "etl.kinship",
                     "evidence": "3 entries call this person the daughter of A",
                     "note": "probable that this record holds more than one"},
                    {"envelope": "joansackville", "member": "daughter of B",
                     "status": "proposed", "decided_by": "etl.kinship",
                     "evidence": "2 entries call this person the daughter of B",
                     "note": "probable that this record holds more than one"}],
    "index": [{"envelope": "joansackville", "member": "the elder",
               "status": "proposed", "decided_by": "claude-fable-5",
               "evidence": "'Sackville, Joan, the elder'",
               "note": "the editors index both generations under this name"}],
    "lead": [{"envelope": "joansackville", "member": "Q123",
              "status": "proposed", "decided_by": "claude-fable-5",
              "evidence": "wikidata Q123",
              "note": "reconciliation lead (name+date match); verify"}],
}


@pytest.fixture()
def split_client(db_path, monkeypatch):
    """The person page with a proposed split whose source the test chooses."""
    def build(which):
        import web.app as app_mod
        import web.routes.family as family_routes
        import web.routes.person as person_routes
        from etl.textnorm import fold_name
        # patched where the pages look it up: each router binds the name
        for m in (person_routes, family_routes):
            monkeypatch.setattr(
                m, "person_splits",
                lambda: {fold_name("Joan Sackville"): SPLIT_ROWS[which]})
        monkeypatch.setenv("ROLLS_DB", str(db_path))
        monkeypatch.setenv("APP_SECRET", TEST_SECRET)
        return TestClient(app_mod.create_app(), raise_server_exceptions=False)
    return build


# The person page no longer narrates the person_splits CSV. The doubt that a
# record holds several people is stated as one MEASURED caveat, read from
# person_conflation / person_split_candidates and the entries themselves (see
# test_person_reading and test_conflation_badge), not as per-source prose from
# the splits file. So the split file's own wordings -- which credited the
# volume editors for a reading taken from dates, or graded a match "likely" --
# are retired, and these guard that they stay gone.

def test_a_split_read_from_dates_does_not_credit_the_editors(split_client):
    """Saying the editors distinguish these people over a kinship row credited
    a printed index for a reading taken from parentage and dates. The page
    reads no person_splits prose at all now, so none of it is credited."""
    with split_client("etl.kinship") as c:
        body = c.get("/person/joan-sackville").text
        assert "volume editors" not in body
        assert "more than one parent" not in body
        assert "too far apart for one lifetime" not in body


def test_a_split_the_editors_really_did_make_says_so(split_client):
    """The per-source prose is retired: an index-sourced split is no longer
    narrated in the splits file's own words on the person page."""
    with split_client("index") as c:
        body = c.get("/person/joan-sackville").text
        assert "The volume editors distinguish these people in their own indexes." \
            not in body


def test_an_authority_match_is_called_a_lead_not_a_finding(split_client):
    """A reconciliation lead is not narrated as a split, and never credits the
    editors: the authority (Wikidata) block is where a lead is called a lead."""
    with split_client("lead") as c:
        body = c.get("/person/joan-sackville").text
        assert "volume editors" not in body
        assert "reconciliation lead" not in body


def test_the_family_page_marks_a_record_that_holds_two_people(split_client):
    """A family page is where a reader compares generations, and it was the
    one page that never said which records are more than one person."""
    with split_client("etl.kinship") as c:
        body = c.get("/family/sakvl").text
        assert "may be 2 people" in body
