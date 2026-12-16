"""The second axis of wayfinding: where the READER has been.

The site could always say where a page sits (crumbs, tabs). It could not say
where the reader had been, so the only way back to a half-read search was the
browser's back button, which dies with the tab. Two things were added:

  the desk     /desk, the reader's trail and their searches, kept by their
               own browser and never sent here
  the cursor   a record opened from a result set says which result it is, and
               offers the way back and the way on

Each has a promise attached, and each promise is a test here. The desk's is
that nothing on it reaches this server. The cursor's is that it changes no
address a footnote could cite.
"""
import html
import re

from web import searchlib
from web.tests.conftest import TEST_SECRET

# ------------------------------------------------------------------- the desk


def test_the_desk_has_a_page_and_it_is_empty_as_served(client):
    """The server has never seen the reader's trail, so it renders the empty
    state and says why, rather than a page waiting to be filled in."""
    r = client.get("/desk")
    assert r.status_code == 200
    assert 'data-desk="trail"' in r.text
    assert 'data-desk="searches"' in r.text
    # the page is complete with scripting off: each list explains itself
    assert "Nothing here yet" in r.text
    assert "No searches yet" in r.text


def test_the_desk_is_not_offered_to_an_index(client):
    """Every reader is served the identical page and it says nothing about the
    corpus, so there is nothing here to index. Links are still followed."""
    assert 'content="noindex, follow"' in client.get("/desk").text


def test_the_desk_is_the_same_page_for_every_reader(client):
    """The proof that no reader state lives on this side: two requests, one
    body. If the desk ever grew a server-side half, this is what would fail
    and the privacy page would need rewriting.

    The CSP nonce is per request by design, so it is the one thing allowed to
    differ and is taken out before the comparison."""
    denonce = lambda s: re.sub(r'nonce="[^"]*"', 'nonce=""', s)
    assert denonce(client.get("/desk").text) == denonce(client.get("/desk").text)


def test_every_page_offers_the_desk_from_the_masthead(client):
    """Its whole job is re-entry, so it is a masthead door rather than a
    footer link: coming back to a half-finished thread should not mean
    scrolling to the bottom of a page first. One door, on every page.

    Scoped to the header because the rule is about the masthead. /privacy
    also links the desk in its own prose, which is a different sentence doing
    a different job, and is exactly what R-49's one-wording rule permits."""
    for path in ("/", "/browse", "/search?q=the", "/coverage", "/privacy",
                 "/entry/patent-edw1-vol1-1"):
        head = re.search(r"<header class=\"site-header\".*?</header>",
                         client.get(path).text, re.S)
        assert head, path
        assert head.group(0).count('href="/desk"') == 1, path


def test_nothing_on_the_desk_is_ever_sent_to_this_site():
    """/privacy promises the trail "travels with no request". This is that
    promise as a lint: the one file that reads the reader's storage must hold
    no way to transmit it. A future beacon, fetch or form post added to
    desk.js fails here, next to the sentence it would have made false."""
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1]
          / "static" / "js" / "desk.js").read_text()
    for way_out in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket",
                    "EventSource", "navigator.connection", ".submit(",
                    "new Image", "import("):
        assert way_out not in js, f"desk.js can transmit: {way_out}"


def test_a_life_section_is_remembered_however_it_was_toggled():
    """site.js toggles a `.lifesec` from a click, from Enter and from Space,
    so the memory watches the `data-closed` attribute rather than the click.
    A click listener would have remembered what a mouse did and quietly
    forgotten what a keyboard did, which is worse than remembering nothing.

    This is a lint and not a browser check on purpose: the fixture corpus has
    one person and no pooled lives, so no fixture page renders a `.lifesec`
    for `scripts/check_the_desk_in_a_browser.py` to drive. The attribute is
    the only thing all three routes have in common, so watching it is the
    thing worth pinning.
    """
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1]
          / "static" / "js" / "desk.js").read_text()
    # the .lifesec block alone: past it, the desk page's own clear button is
    # a click listener and a legitimate one
    lifesec = js.split('querySelectorAll(".lifesec")')[1].split("the /desk")[0]
    assert "MutationObserver" in lifesec
    assert 'attributeFilter: ["data-closed"]' in lifesec
    assert 'addEventListener("click"' not in lifesec


def test_the_desk_is_the_only_file_that_writes_to_storage():
    """One file owns reader-local state, so there is one place to look when
    /privacy has to be checked against the code. The comparison basket on
    /people predates this and is named as the one exception."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    offenders = {}
    for path in sorted(list((root / "static" / "js").rglob("*.js"))
                       + list((root / "templates").rglob("*.html"))):
        if path.name in ("desk.js", "dim_people.html"):
            continue
        text = path.read_text()
        if "localStorage" in text:
            offenders[path.name] = "localStorage"
    assert not offenders, offenders


# ---------------------------------------------------------------- the cursor


def _first_result_href(client, q="the"):
    body = client.get(f"/search?q={q}").text
    hrefs = re.findall(r'class="result-h" href="([^"]+)"', body)
    assert hrefs, "the fixture corpus returned no results to walk"
    return html.unescape(hrefs[0]), body


def _cursor_params(href: str) -> dict:
    """The cursor as the route will read it, decoded.

    Asserting on the decoded value rather than the raw one on purpose: the
    list address is encoded by Jinja's urlencode on a search page and by
    Python's on the /search/at hop, and those two disagree about whether "/"
    needs escaping. Both decode to the same address, which is the thing that
    has to be true.

    Parse first, THEN read the decoded values: unquoting the whole address up
    front turns the list address's own "?" and "&" into separators, so `in`
    comes back truncated at its first parameter. parse_qs decodes each value
    for us, which is the only order that survives a query string nested in a
    query string.
    """
    from urllib.parse import parse_qs
    return {k: v[0] for k, v in parse_qs(href.partition("?")[2]).items()}


def test_a_result_carries_its_set_into_the_record(client):
    href, _ = _first_result_href(client)
    p = _cursor_params(href)
    assert p["in"] == "/search?q=the"   # the list's own address, kept whole
    assert p["n"] == "1"               # counted over the set, not the page
    assert "of" in p
    assert p["q"] == "the"             # and the highlight term is still there


def test_the_result_number_is_counted_over_the_whole_set(client):
    """The <ol> marker and the cursor must agree. The template used to
    hardcode 20 for the marker while the page size is a setting, so the two
    would have parted company the day it changed."""
    body = client.get("/search?q=the").text
    start = int(re.search(r'class="results result-list" start="(\d+)"',
                          body).group(1))
    firsts = re.findall(r'class="result-h" href="[^"]*?n=(\d+)', body)
    assert int(firsts[0]) == start


def test_the_record_says_which_result_it_is(client):
    href, _ = _first_result_href(client)
    body = client.get(href).text
    nav = re.search(r'<nav class="result-cursor".*?</nav>', body, re.S)
    assert nav, "no cursor on a record opened from a result set"
    line = re.sub(r"\s+", " ", nav.group(0))
    assert "Result 1 of" in line
    assert "All results" in line
    assert "Next" in line
    assert "Previous" not in line       # there is nothing before the first


def test_a_record_reached_any_other_way_has_no_cursor(client):
    """Most records are opened by permalink, crumb or footnote, and those
    pages must look exactly as they did before this existed."""
    r = client.get("/entry/patent-edw1-vol1-1")
    assert r.status_code == 200
    assert "result-cursor" not in r.text


def test_the_cursor_changes_no_citable_address(client):
    """R-67. The cursor is state in the URL (R-55) and must stay additive:
    rel=canonical, and so the address a published footnote carries, is the
    bare permalink with none of it."""
    href, _ = _first_result_href(client)
    body = client.get(href).text
    canonical = re.search(r'<link rel="canonical" href="([^"]+)"',
                          body).group(1)
    assert "in=" not in canonical and "n=" not in canonical
    assert canonical.endswith("/entry/" + href.split("?")[0].split("/")[-1])


def test_one_step_along_the_set_lands_on_the_next_record(client):
    r = client.get("/search/at?q=the&n=2", follow_redirects=False)
    assert r.status_code == 302
    dest = r.headers["location"]
    assert dest.startswith("/entry/")
    p = _cursor_params(dest)
    assert p["n"] == "2"
    assert p["in"] == "/search?q=the"
    # the set is re-counted here rather than taken on trust from the address
    assert "of" in p


def test_a_step_off_the_end_of_the_set_returns_the_reader_to_it(client):
    """Off the end, a set that changed underneath them, or a position past the
    last page this site serves: the results they asked for are the honest
    answer in every case, and the place they were heading anyway."""
    for bad in ("n=99999", "n=abc", "n=0", "n=-3", "n="):
        r = client.get(f"/search/at?q=the&{bad}", follow_redirects=False)
        assert r.status_code == 302, bad
        assert r.headers["location"].startswith("/search?"), bad


def test_walking_onto_the_next_page_moves_the_page_the_search_carries(
        db_path, monkeypatch):
    """Stepping from the last result of one page to the first of the next has
    to move the `page` the search carries with it. Without that, a reader
    standing on the first record of page 2 would find "All results" sending
    them back to page 1, which is the nearest thing to losing their place
    that this feature could have done.

    Two results to a page, so the five in the fixture make three pages.
    """
    from starlette.testclient import TestClient
    from web.config import Settings

    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    app = create_app(settings=Settings(page_size=2))
    with TestClient(app, raise_server_exceptions=False) as c:
        # result 3 is the first on page 2
        r = c.get("/search/at?q=the&n=3", follow_redirects=False)
        assert r.status_code == 302
        dest = r.headers["location"]
        assert _cursor_params(dest)["in"] == "/search?q=the&page=2", dest

        # and the record it lands on offers a way back to page 2, not page 1,
        # and to result 3 on it (`#r3`), the row the reader left
        body = c.get(html.unescape(dest)).text
        nav = re.search(r'<nav class="result-cursor".*?</nav>', body, re.S)
        assert nav and 'href="/search?q=the&amp;page=2#r3"' in nav.group(0)

        # the first page carries no page number, so its links stay clean
        first = c.get("/search/at?q=the&n=1", follow_redirects=False)
        assert "page" not in first.headers["location"]


# ------------------------------------- the cursor on a person's or place's list


def test_a_persons_entry_list_carries_its_place_into_the_record(client):
    """The worst place on this site to lose your position is not a search, it
    is a heavily-recorded person: Hugh le Despenser holds 3,188 entries, which
    at sixty to a page is fifty-four pages. The desk's trail gets a reader back
    to the person; this gets them back to the page of his entries they were
    reading."""
    body = client.get("/person/joan-sackville").text
    # The entry row became a composed line in Stage 4 -- year, act, place,
    # first clause -- and the link that carries the reader's place in the list
    # is `entry-link`. It used to be the anchor inside `result-body snippet`.
    hrefs = re.findall(r'class="entry-link" href="([^"]+)"', body)
    assert hrefs, "the fixture person page listed no entries"
    p = _cursor_params(html.unescape(hrefs[0]))
    assert p["in"].startswith("/person/joan-sackville?")
    assert p["n"] == "1"
    assert "of" in p
    assert p["person"] == "joan-sackville"     # the existing param is untouched


def test_a_record_opened_from_a_person_says_so_and_offers_the_way_back(client):
    body = client.get("/person/joan-sackville").text
    # The entry row became a composed line in Stage 4 -- year, act, place,
    # first clause -- and the link that carries the reader's place in the list
    # is `entry-link`. It used to be the anchor inside `result-body snippet`.
    hrefs = re.findall(r'class="entry-link" href="([^"]+)"', body)
    nav = re.search(r'<nav class="result-cursor".*?</nav>',
                    client.get(html.unescape(hrefs[0])).text, re.S)
    assert nav, "no cursor on a record opened from a person's entries"
    # unescaped because Jinja writes the apostrophe as &#39;
    line = html.unescape(re.sub(r"\s+", " ", nav.group(0)))
    assert "in this person's entries" in line
    assert "All entries" in line
    # No stepping along this kind of list: a resolver would have to walk
    # provably the same set, and this list's filters are parsed in its own
    # route. The way back is offered and the way on is not, rather than a
    # Next that might land somewhere else.
    assert "Previous" not in line and "Next" not in line


def test_a_place_entry_list_carries_its_place_too(client):
    body = client.get("/place/westminster").text
    # The entry row became a composed line in Stage 4 -- year, act, place,
    # first clause -- and the link that carries the reader's place in the list
    # is `entry-link`. It used to be the anchor inside `result-body snippet`.
    hrefs = re.findall(r'class="entry-link" href="([^"]+)"', body)
    if not hrefs:
        return                        # fixture place may list nothing
    p = _cursor_params(html.unescape(hrefs[0]))
    assert p["in"].startswith("/place/westminster?")
    nav = re.search(r'<nav class="result-cursor".*?</nav>',
                    client.get(html.unescape(hrefs[0])).text, re.S)
    assert nav and "this place's entries" in html.unescape(nav.group(0))


def test_a_cursor_may_only_point_back_at_a_list_this_site_has():
    """`in` arrives in an address the reader can edit, so the path is matched
    against web.searchlib._CURSOR_LISTS and anything else is not a cursor.
    Without that, "All results" would render whatever address it was handed.
    """
    for hostile in ("/admin", "/admin/flags", "//evil.test/", "/desk",
                    "/entry/x", "not-a-path", "/person/", "/people",
                    "/person/a/b/c", "/search/at"):
        assert searchlib.result_cursor(
            {"in": hostile, "n": "1"}) is None, hostile


def test_the_lists_a_cursor_knows_say_what_to_call_them():
    """One component, three lists, and each says which list it means rather
    than a vague "the list you came from"."""
    seen = {}
    for addr, expect in (("/search?q=x", "your search"),
                         ("/person/joan-sackville", "this person's entries"),
                         ("/person/joan-sackville/entries",
                          "this person's entries"),
                         ("/place/westminster", "this place's entries")):
        c = searchlib.result_cursor({"in": addr, "n": "1"})
        assert c, addr
        assert c["label"] == expect, addr
        seen[expect] = c["back"]
    # a search returns results, an entry list returns entries: different
    # destinations, so different wordings, which R-49 permits
    assert seen["your search"] == "All results"
    assert seen["this person's entries"] == "All entries"


def test_only_a_search_offers_a_way_onward():
    search = searchlib.result_cursor({"in": "/search?q=x", "n": "2", "of": "9"})
    assert search["prev_url"] and search["next_url"]
    person = searchlib.result_cursor(
        {"in": "/person/joan-sackville?sort=year&page=3", "n": "2", "of": "9"})
    assert person["prev_url"] is None and person["next_url"] is None
    # but the way back keeps the page the reader was on
    assert person["all_url"] == "/person/joan-sackville?sort=year&page=3"


# -------------------------------------------------- the cursor, read directly


def test_no_cursor_without_a_set_to_be_in():
    assert searchlib.result_cursor({}) is None
    assert searchlib.result_cursor({"n": "7"}) is None          # no set
    assert searchlib.result_cursor({"in": "/search?q=x"}) is None       # no position
    assert searchlib.result_cursor({"in": "", "n": "7"}) is None
    assert searchlib.result_cursor({"in": "/search?q=x", "n": "junk"}) is None
    assert searchlib.result_cursor({"in": "/search?q=x", "n": "0"}) is None


def test_the_set_is_rebuilt_and_not_passed_through():
    """The value arrives in an address the reader can edit, so every link the
    page renders is composed here rather than handed over. A cursor cannot
    nest inside itself, and a position cannot smuggle itself into the search.
    """
    c = searchlib.result_cursor(
        {"in": "/search?q=x&n=99&of=99&in=q%3Dy&page=3", "n": "1", "of": "10"})
    assert c["all_url"] == "/search?q=x&page=3"
    assert "in=" not in c["all_url"]
    assert c["next_url"] == "/search/at?q=x&page=3&n=2"


def test_a_search_carrying_its_own_separators_survives_the_round_trip():
    """The set is a query string carried inside a query string, so a term
    holding "&" or "=" is encoded twice and has to come back once. Searching
    for "a&b" must not arrive as a search for "a" with a stray filter "b".
    """
    c = searchlib.result_cursor({"in": "/search?q=a%26b&mode=fuzzy", "n": "1"})
    assert c["all_url"] == "/search?q=a%26b&mode=fuzzy"
    assert c["next_url"] == "/search/at?q=a%26b&mode=fuzzy&n=2"


def test_a_search_carrying_its_own_separators_still_finds_the_record(client):
    """The same, end to end: the template encodes it, the route decodes it,
    and the record that comes back is the one the list pointed at."""
    body = client.get("/search?q=the%26x&mode=fuzzy").text
    hrefs = re.findall(r'class="result-h" href="([^"]+)"', body)
    if not hrefs:                      # the fixture may match nothing; the
        return                         # unit test above is the real guard
    r = client.get(html.unescape(hrefs[0]))
    assert r.status_code == 200
    nav = re.search(r'<nav class="result-cursor".*?</nav>', r.text, re.S)
    assert nav and "All results" in nav.group(0)


def test_a_total_the_reader_could_have_typed_is_not_believed():
    """`of` is display only and self-reported, so it is clamped rather than
    trusted. A total below the position is nonsense, and the line then gives
    the position alone rather than printing "result 7 of 2"."""
    assert searchlib.result_cursor({"in": "/search?q=x", "n": "7", "of": "2"})["of"] == 0
    assert searchlib.result_cursor({"in": "/search?q=x", "n": "7",
                                    "of": "junk"})["of"] == 0
    huge = str(searchlib.CURSOR_MAX_TOTAL + 1)
    assert searchlib.result_cursor({"in": "/search?q=x", "n": "7", "of": huge})["of"] == 0
    assert searchlib.result_cursor({"in": "/search?q=x", "n": "7", "of": "412"})["of"] == 412


def test_the_last_result_offers_no_next():
    c = searchlib.result_cursor({"in": "/search?q=x", "n": "412", "of": "412"})
    assert c["next_url"] is None
    assert c["prev_url"] == "/search/at?q=x&n=411"


def test_an_unknown_total_still_offers_a_next():
    """With no usable total there is always a way onward: /search/at sends a
    reader who has run off the end back to their results, which beats a dead
    end on a record halfway through a set."""
    c = searchlib.result_cursor({"in": "/search?q=x", "n": "7"})
    assert c["of"] == 0
    assert c["next_url"] == "/search/at?q=x&n=8"


def test_the_page_holding_a_result_is_counted_once():
    assert searchlib.cursor_page(1, 20) == (1, 0)
    assert searchlib.cursor_page(20, 20) == (1, 19)
    assert searchlib.cursor_page(21, 20) == (2, 0)
    assert searchlib.cursor_page(412, 20) == (21, 11)


# ----------------------------------------------------------- the two shortcuts


def _site_js():
    from pathlib import Path
    return (Path(__file__).resolve().parents[1]
            / "static" / "js" / "site.js").read_text()


def test_the_shortcuts_do_nothing_while_the_reader_is_typing():
    """A page that swallows "/" in the middle of a word is worse than a page
    with no shortcut. Both handlers must bail on a focused field and on any
    modifier, so a reader typing a date or hitting a browser shortcut is never
    intercepted."""
    js = _site_js()
    for hook in ('e.key !== "/"', 'KEYS[e.key]'):
        assert hook in js
    # one guard per handler, and both present
    assert js.count("isContentEditable") == 2
    assert js.count("e.metaKey || e.ctrlKey || e.altKey") == 2


def test_the_result_keys_only_follow_links_that_are_already_there():
    """[ and ] can only go where a pointer could go: they click the cursor's
    own links, so they cannot reach a record the page did not offer, and on a
    record with no cursor they do nothing."""
    js = _site_js()
    assert '.result-cursor [data-rc="' in js
    assert "link.click()" in js
