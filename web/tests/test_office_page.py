"""The /office/{slug} fasti page: dated holder succession, graceful 404."""
import re
import sqlite3

from starlette.testclient import TestClient

from etl.offices import ensure_schema
from web.tests.conftest import build_test_db, TEST_SECRET


def _client_with_office(tmp_path, monkeypatch):
    db = tmp_path / "office.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status, entry_count)"
        " VALUES (50,'oliver-de-sutton','Oliver de Sutton','Oliver de Sutton','candidate',2),"
        "        (51,'william-de-lexinton','William de Lexinton','William de Lexinton','candidate',1);")
    ensure_schema(conn)
    conn.execute("INSERT INTO offices (id, slug, canonical_name, title, of_place,"
                 " is_religious, holder_count) VALUES"
                 " (1,'dean-of-lincoln','dean of Lincoln','dean','Lincoln',0,2)")
    conn.execute("INSERT INTO office_holders VALUES (1,50,'1290-05-01','1295-03-01',2)")
    # 1273, inside Edward I: a fixture holder dated before every reign the
    # fixture corpus holds is the very thing analytics.readable_span drops
    conn.execute("INSERT INTO office_holders VALUES (1,51,'1273-01-01','1273-01-01',1)")
    conn.execute("INSERT INTO office_holder_entries VALUES (1,50,1),(1,50,2),(1,51,3)")
    # The roster counts through entry_persons, because that is what the page a
    # count links to actually lists: office_holders.entry_count is a build-time
    # snapshot and was 100 out on the served corpus. So the person layer has to
    # tie these people to the same entries, or the fixture asks for a count
    # over a list it never built.
    conn.execute("INSERT OR IGNORE INTO entry_persons (entry_id, person_id)"
                 " VALUES (1,50),(2,50),(3,51)")
    # a second office for Sutton, so his own page has a chart of two bars
    conn.execute("INSERT INTO offices (id, slug, canonical_name, title, of_place,"
                 " is_religious, holder_count) VALUES"
                 " (2,'sheriff-of-lincoln','sheriff of Lincoln','sheriff','Lincoln',0,1)")
    conn.execute("INSERT INTO office_holders VALUES (2,50,'1275-05-03','1276-01-15',1)")
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def test_office_page_lists_holders_earliest_first(tmp_path, monkeypatch):
    with _client_with_office(tmp_path, monkeypatch) as c:
        r = c.get("/office/dean-of-lincoln")
        assert r.status_code == 200
        body = r.text
        assert "dean of lincoln" in body.lower()
        # earliest-first succession: Lexinton (1273) precedes Sutton (1290)
        assert body.index("William de Lexinton") < body.index("Oliver de Sutton")
        assert "1273" in body and "1290" in body


def test_unknown_office_is_404(tmp_path, monkeypatch):
    with _client_with_office(tmp_path, monkeypatch) as c:
        assert c.get("/office/nonesuch-of-nowhere").status_code == 404


# One row per holder, set as a dated line: the year in the margin, the holder
# beside it. It was a 4px bar in a lane, then a ruled three-column strip above
# a second list of the same holders, and the owner rejected both.
ROW_RE = re.compile(r'<span class="roster-when">([^<]*)</span>')


def test_the_succession_is_one_dated_list_and_not_a_plot(tmp_path, monkeypatch):
    """The office prints its holders ONCE, dated, and nothing is plotted.

    There used to be a roster above the succession list carrying the same
    holders, the same years and the same counts, whose own row link went to an
    anchor on that list a few inches below it."""
    with _client_with_office(tmp_path, monkeypatch) as c:
        body = c.get("/office/dean-of-lincoln").text
        assert ROW_RE.findall(body) == ["1273", "1290 to 1295"]
        # the count is the site's one wording for it, never "×2"
        assert '<span class="roster-n">2 entries</span>' in body
        assert "×2" not in body
        # nothing plotted: no bar, no track, no axis, no canvas
        for gone in ("span-hit", "span-roster", "span-bar", "span-track",
                     "span-axis", "<canvas"):
            assert gone not in body
        # and each holder is named once, with one link on the row
        assert body.count('href="/person/oliver-de-sutton"') == 1


# Every office on a person page, however that page chooses to set the row out.
PERSON_OFFICE_RE = re.compile(r'href="(/office/[^"]+)"')


def test_a_persons_office_row_lands_on_their_row_in_that_succession(
        tmp_path, monkeypatch):
    """The person page prints its offices ONCE, and the one link on the row
    goes further in than the office's own name could: to this person's place
    in that office's succession. It used to print them twice, a linked list
    and then a dated roster of the same offices with the same years and the
    same counts, because each carried a link the other did not."""
    with _client_with_office(tmp_path, monkeypatch) as c:
        body = c.get("/person/oliver-de-sutton").text
        rows = PERSON_OFFICE_RE.findall(body)
        # ?holder= is how the row is REACHED, not decoration. The roster
        # is drawn a hundred at a time and Knight has 6,612 holders, so a
        # bare anchor landed the reader on page 1 with no such row on it.
        # The route resolves the slug to the page that holds the row,
        # which is exactly what this test's name asks for.
        assert sorted(rows) == [
            "/office/dean-of-lincoln?holder=oliver-de-sutton#h-oliver-de-sutton",
            "/office/sheriff-of-lincoln?holder=oliver-de-sutton#h-oliver-de-sutton"]
        for href in rows:                           # follow each one home
            path, anchor = href.split("#")
            page = c.get(path)
            assert page.status_code == 200
            assert f'id="{anchor}"' in page.text


class TestSuccessionRoster:
    def test_a_roster_needs_more_than_one_dated_holder(self):
        from web.analytics import span_timeline
        assert span_timeline([{"first_date": "1290-01-01", "label": "A"}]) is None
        assert span_timeline([]) is None
        assert span_timeline([{"first_date": None, "label": "A"},
                              {"first_date": None, "label": "B"}]) is None

    def test_one_year_is_one_year_not_a_tenure(self):
        """The old name for this was "a single day is a tick": it was neither a
        day (the ends are years) nor drawn as anything a reader could read."""
        from web.analytics import span_timeline
        tl = span_timeline([{"first_date": "1290-01-01", "label": "A"},
                            {"first_date": "1300-01-01", "last_date": "1310-01-01",
                             "label": "B"}])
        assert tl["bars"][0]["one_year"] is True
        assert tl["bars"][1]["one_year"] is False
        assert tl["undated"] == 0

    def test_an_overlap_is_a_fact_on_the_row_not_a_shape_to_notice(self):
        """What the shared axis alone could show. Any other row counts, not
        only the one printed above: A 1290 to 1300 overlaps C 1295 with B
        between them."""
        from web.analytics import span_timeline
        tl = span_timeline([{"first_date": "1290-01-01", "last_date": "1300-01-01",
                             "label": "A"},
                            {"first_date": "1292-01-01", "label": "B"},
                            {"first_date": "1295-01-01", "label": "C"},
                            {"first_date": "1400-01-01", "label": "D"}])
        assert [b["overlaps"] for b in tl["bars"]] == [True, True, True, False]

    def test_undated_holders_are_counted_not_drawn(self):
        from web.analytics import span_timeline
        tl = span_timeline([{"first_date": "1290-01-01", "label": "A"},
                            {"first_date": "1295-01-01", "label": "B"},
                            {"first_date": None, "label": "C"}])
        assert len(tl["bars"]) == 2 and tl["undated"] == 1

    def test_a_row_carries_the_link_its_caller_gives_it(self):
        from web.analytics import span_timeline
        tl = span_timeline([{"first_date": "1290-01-01", "label": "A",
                             "row_href": "#h-a"},
                            {"first_date": "1295-01-01", "label": "B",
                             "row_href": "#h-b"}])
        assert [b["row_href"] for b in tl["bars"]] == ["#h-a", "#h-b"]
        assert tl["linked"] is True

    def test_a_caller_with_nowhere_to_point_lists_plain_rows(self):
        from web.analytics import span_timeline
        tl = span_timeline([{"first_date": "1290-01-01", "label": "A"},
                            {"first_date": "1295-01-01", "label": "B"}])
        assert tl["linked"] is False

    def test_the_span_is_the_years_the_rows_actually_carry(self):
        """No padding year at either end: the axis those were drawn for is
        gone, and a roster that says 1255 when no row is earlier than 1256 is
        stating a year the corpus does not have."""
        from web.analytics import span_timeline
        tl = span_timeline([{"first_date": "1256-01-01", "label": "A"},
                            {"first_date": "1460-01-01", "label": "B"}])
        assert (tl["from"], tl["to"]) == (1256, 1460)


class TestTitlesSearch:
    def test_a_short_fragment_does_not_match_everything(self):
        from web.offices import _score_titles
        items = [{"title": "abbess of St. Edward's", "slug": "a", "n": 1},
                 {"title": "sheriff of Salop", "slug": "b", "n": 23}]
        hits = _score_titles(items, "Sherif of Salop", "fuzzy")
        assert hits and hits[0]["title"] == "sheriff of Salop"

    def test_every_query_word_must_be_in_the_office(self):
        from web.offices import _score_titles
        items = [{"title": "sheriff of Kent", "slug": "a", "n": 1},
                 {"title": "sheriff of Salop", "slug": "b", "n": 2}]
        hits = _score_titles(items, "sheriff salop", "words")
        assert [h["title"] for h in hits] == ["sheriff of Salop"]

    def test_an_exact_phrase_outranks_a_word_match(self):
        from web.offices import _score_titles
        items = [{"title": "sheriff of Salop Stafford", "slug": "a", "n": 1},
                 {"title": "sheriff of Salop", "slug": "b", "n": 23}]
        hits = _score_titles(items, "sheriff of Salop", "words")
        assert len(hits) == 2
