"""A number beside a filter must be the number you get when you choose it.

The search page offers counts in two places, and they were measured against
each other before anything here was changed:

  the Refine sidebar   every facet count matched what clicking it returned
  the Filters form     every count was corpus wide, not query scoped, so on a
                       search for "pardon" (18,834 entries) the roll menu
                       offered "Papal Registers (21,492)" and choosing it
                       returned 15

The sweep below is the instrument that measured it: read every count the page
puts beside a choice, choose it, and compare. Anything that offers a count is
covered by adding it to `offered_counts`.
"""
from __future__ import annotations

import re
import sqlite3

from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET

TOTAL_RE = re.compile(r"<span>([\d,]+) (?:entry|entries)")
ALL_RE = re.compile(r"All ([\d,]+) entries")
FACET_A_RE = re.compile(
    r'<a\b[^>]*\bhref="([^"]+)"[^>]*>\s*<span>(.*?)</span>\s*'
    r'<span class="facet-n">([\d,]+)</span>', re.S)
GROUP_RE = re.compile(r'<section class="facet-group">(.*?)</section>', re.S)
ASIDE_RE = re.compile(r'<aside class="facets".*?</aside>', re.S)
TAG_RE = re.compile(r"<[^>]+>")


def result_total(html: str) -> int:
    """The entry count the results header states."""
    m = TOTAL_RE.search(html) or ALL_RE.search(html)
    assert m, "no result count on the page"
    return int(m.group(1).replace(",", ""))


def sidebar_counts(html: str) -> list[tuple[str, str, int, str]]:
    """(group, label, count, url) for every facet the sidebar offers.

    An already-applied facet is skipped: its link removes it, so its count is
    not a promise about what clicking returns.
    """
    aside = ASIDE_RE.search(html)
    out = []
    for grp in GROUP_RE.finditer(aside.group(0) if aside else ""):
        body = grp.group(1)
        title = TAG_RE.sub("", re.search(r"<h3>(.*?)</h3>", body, re.S).group(1))
        for url, label, n in FACET_A_RE.findall(body):
            label = TAG_RE.sub("", label).strip()
            if "×" in label:
                continue
            out.append((title.strip(), label, int(n.replace(",", "")),
                        url.replace("&amp;", "&")))
    return out


def menu_counts(html: str, name: str) -> list[tuple[str, str, int]]:
    """(value, label, count) for every counted option of one filter menu."""
    m = re.search(r'<select id="%s" name="%s">(.*?)</select>' % (name, name),
                  html, re.S)
    out = []
    for value, label in re.findall(
            r'<option value="([^"]*)"[^>]*>(.*?)</option>', m.group(1) if m else "",
            re.S):
        n = re.search(r"\(([\d,]+)\)\s*$", label.strip())
        if value and n:
            out.append((value, label.strip(), int(n.group(1).replace(",", ""))))
    return out


def removal_links(html: str) -> dict[str, str]:
    """{what the page says is filtering: the link that takes it off}."""
    return {TAG_RE.sub("", label).replace("×", "").strip(): url.replace("&amp;", "&")
            for url, label in re.findall(
                r'<a class="type-tag filter-chip" href="([^"]+)"[^>]*'
                r'title="Remove this filter">(.*?)</a>', html, re.S)}


def offered_counts(html: str, base: str) -> list[tuple[str, str, int, str]]:
    """Every (where, label, count, url) the page puts beside a choice."""
    out = list(sidebar_counts(html))
    for name in ("roll", "etype", "conf"):
        sep = "&" if "?" in base else "?"
        out += [(f"{name} menu", label, n, f"{base}{sep}{name}={value}")
                for value, label, n in menu_counts(html, name)]
    return out


def assert_counts_are_what_you_get(client, base: str) -> int:
    """Choose every counted filter the page offers, and compare. Returns how
    many counts were checked, so a test cannot pass by finding none."""
    html = client.get(base).text
    offered = offered_counts(html, base)
    wrong = []
    for where, label, shown, url in offered:
        got = result_total(client.get(url).text)
        if got != shown:
            wrong.append(f"{where}: {label} offers {shown}, returns {got} ({url})")
    assert not wrong, "\n".join(wrong)
    return len(offered)


def _client_naming_one_place(tmp_path, monkeypatch):
    """A corpus where a place is named in SOME entries, so a search on it is
    narrower than the corpus and losing it shows up as a changed count."""
    db = tmp_path / "mentions.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executemany(
        "INSERT INTO entry_places (entry_id, location_id, confidence, method)"
        " VALUES (?, 2, 0.9, 'text-scan')", [(3,), (4,)])
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


class TestEveryOfferedCountIsReal:
    def test_the_sidebar_counts_survive_being_clicked(self, client):
        n = assert_counts_are_what_you_get(client, "/search?q=order")
        assert n >= 4              # king, roll, act type, confidence at least

    def test_an_unnarrowed_search_offers_the_whole_corpus(self, client):
        assert assert_counts_are_what_you_get(client, "/search?advanced=1") >= 4

    def test_a_menu_counts_its_alternatives_not_the_whole_corpus(self, client):
        """With a king chosen, the roll menu offered every series in the corpus
        at its corpus-wide count, and choosing one returned something else."""
        assert assert_counts_are_what_you_get(
            client, "/search?advanced=1&king=edw1") >= 3

    def test_a_menu_still_offers_the_alternatives_to_its_own_choice(self, client):
        """Counting a group with its own filter left in place would leave the
        menu offering only the choice already made."""
        html = client.get("/search?advanced=1&roll=patent").text
        assert {v for v, _l, _n in menu_counts(html, "roll")} >= {"patent", "close"}
        assert assert_counts_are_what_you_get(
            client, "/search?advanced=1&roll=patent") >= 3

    def test_no_choice_is_offered_that_can_only_return_nothing(self, client):
        html = client.get("/search?advanced=1").text
        for value, label, n in menu_counts(html, "conf"):
            assert n > 0, f"{label} is offered and finds nothing"


class TestAFilterArrivingFromALinkIsKept:
    """A place page links to /search?mentions=<slug>. Every count, page and
    button the search page then builds must still be about that search."""

    def test_the_page_carries_it_through_form_links_and_counts(
            self, tmp_path, monkeypatch):
        with _client_naming_one_place(tmp_path, monkeypatch) as c:
            base = "/search?mentions=canterbury&advanced=1"
            body = c.get(base).text
            assert result_total(body) == 2          # narrower than the corpus
            assert 'name="mentions" value="Canterbury"' in body
            assert re.search(r'href="/topic\?[^"]*mentions=canterbury', body)
            assert assert_counts_are_what_you_get(c, base) >= 2

    def test_it_is_named_in_words_and_can_be_taken_off(
            self, tmp_path, monkeypatch):
        with _client_naming_one_place(tmp_path, monkeypatch) as c:
            body = c.get("/search?mentions=canterbury").text
            assert "naming Canterbury" in body      # the name, not the slug
            off = removal_links(body)["naming Canterbury"]
            assert "mentions" not in off
            assert result_total(c.get(off).text) == 5


class TestRemovingAFilterCostsOneClick:
    """Adding a filter is one link. Taking it off has to be one link too, and
    from wherever it was added: the form, the sidebar, or another page."""

    def test_every_filter_showing_offers_its_own_way_off(self, client):
        base = ("/search?q=order&king=edw3&roll=close&conf=inferred"
                "&county=Middlesex&date_from=1300")
        page = client.get(base).text
        off = removal_links(page)
        assert len(off) == 5, off        # the query is not a filter
        narrowed = result_total(page)
        for label, url in off.items():
            body = client.get(url).text
            assert label not in removal_links(body), f"{label} would not come off"
            assert result_total(body) >= narrowed, f"{label} narrowed on removal"

    def test_one_king_comes_off_without_taking_the_others(self, client):
        off = removal_links(
            client.get("/search?king=edw1&king=edw3&advanced=1").text)
        assert set(off) == {"under Edward I", "under Edward III"}
        left = removal_links(client.get(off["under Edward I"]).text)
        assert set(left) == {"under Edward III"}

    def test_both_ends_of_a_date_span_come_off_together(self, client):
        off = removal_links(
            client.get("/search?date_from=1275&date_to=1290").text)
        assert list(off) == ["1275 to 1290"]
        assert not removal_links(client.get(off["1275 to 1290"]).text)

    def test_clear_all_appears_only_when_there_is_more_than_one(self, client):
        many = client.get("/search?king=edw1&roll=patent").text
        assert ">Clear all</a>" in many
        # with one filter its own control already clears everything, and the
        # same destination must not be offered twice in two wordings
        assert ">Clear all</a>" not in client.get("/search?king=edw1").text


class TestTheSameSearchFromEitherDoor:
    """A place page asks two questions of the rolls, "issued here" and "naming
    this place", and a person page asks a third. All three were reachable only
    by following a link; the form could not express any of them."""

    def test_the_form_asks_all_three(self, client):
        body = client.get("/search?advanced=1").text
        for field in ("location", "mentions", "person"):
            assert f'name="{field}"' in body

    def test_a_name_typed_in_finds_what_the_link_finds(
            self, tmp_path, monkeypatch):
        with _client_naming_one_place(tmp_path, monkeypatch) as c:
            by_link = result_total(c.get("/search?mentions=canterbury").text)
            by_hand = result_total(c.get("/search?mentions=Canterbury").text)
            assert by_link == by_hand == 2

    def test_a_place_the_rolls_do_not_hold_says_so(self, client):
        body = client.get("/search?location=Atlantis").text
        assert "No place in the rolls is recorded as “Atlantis”" in \
            re.sub(r"\s+", " ", body)
        assert result_total(body) == 0

    def test_a_near_miss_is_offered_the_spelling_that_works(self, client):
        body = client.get("/search?location=Westminstre").text
        assert 'href="/search?location=westminster"' in body


class TestTheFiltersAreNamedInWords:
    def test_a_roll_type_reads_as_its_name(self, client):
        assert "Patent Rolls" in client.get("/search?roll=patent").text

    def test_a_person_filter_reads_as_the_person(self, client):
        body = client.get("/search?person=joan-sackville").text
        assert "linked to Joan Sackville" in body

    def test_every_page_a_built_search_lands_on_says_what_it_is_showing(
            self, client):
        """Search, topic and viz all take the same filters from the same URL,
        so all three have to account for them. Topic headed a filtered corpus
        "The whole corpus"."""
        for path in ("/search", "/topic", "/viz"):
            body = client.get(f"{path}?location=westminster&roll=patent").text
            assert "issued at Westminster" in body, path
            assert "Patent Rolls" in body, path
            assert "The whole corpus" not in body, path

    def test_no_search_page_words_one_destination_twice(self, client):
        """The Showing row and the Refine sidebar both know about an applied
        filter, so both offered a link that took it off, in two wordings. The
        sidebar now states an applied facet instead of offering it again."""
        from web.tests.test_one_link_per_destination import two_worded
        for path in ("/search?q=order&advanced=1", "/search?advanced=1",
                     "/search?king=edw1&roll=patent&advanced=1",
                     "/search?location=westminster&county=Middlesex",
                     "/topic?location=westminster", "/viz?q=order",
                     "/titles"):
            bad = two_worded(client.get(path).text)
            assert not bad, f"{path}: {bad}"

    def test_the_chart_filter_form_keeps_the_filters_it_was_given(self, client):
        body = client.get("/viz?location=westminster&county=Middlesex").text
        for pair in ('name="location" value="westminster"',
                     'name="county" value="Middlesex"'):
            assert pair in body
