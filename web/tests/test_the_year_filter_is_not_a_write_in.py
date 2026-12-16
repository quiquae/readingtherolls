"""The one filter on a list of entries is a picture you act on, never a pair
of boxes to type years into.

Two spellings of it now. A range you DRAG, on every list of entries that is
not about one person or one family; and from 2026-09-17, on those two, a set
of WINDOWS YOU CLICK -- the clusters the entries themselves make. The file was
called test_the_filter_is_a_drag until then, and the rename is the honest part:
what the owner ruled out was the write-in, and both spellings satisfy that.

Three rounds were spent on this control. It was deleted by a sweep, asked back
("i said to KEEP the time bar line for filtering"), rebuilt as a decade plot
sitting on top of two From/To boxes, and asked back a third time in words that
name the thing rather than its label:

    "i wanted the timeline thing with the dots you could move and decide your
     interval NOT a write-in"

Every check that existed asked whether a time filter was PRESENT, and a form
with a picture over it passes that. These ask what kind of control it is, and
what happens to the whole list when it is used.
"""
import re

from web.tests.test_lifetimes_panel import _db, _client, TWO_MEN


def _timebar(body):
    m = re.search(r'<form[^>]*class="timebar".*?</form>', body, re.S)
    assert m, "the page offers no time filter"
    return m.group(0)


def _date_fields(form):
    return [t for t in re.findall(r"<input\b[^>]*>", form)
            if re.search(r'name="date_(?:from|to)"', t)]


# WHICH PAGE. The drag was the one filter on every list of entries until
# 2026-09-17, when Stage 4 replaced it ON THE PERSON AND FAMILY PAGES with the
# cluster rail -- the entries' own buckets, each a link, because "a decade
# doesn't say anything about how we group events" and a drag for a man with
# two entries is apparatus. It is unchanged everywhere else, so the control is
# asked of a page that still offers it, and the person page's replacement is
# asked the one question that was ever the point: not a write-in.
PLACE = "/place/westminster"
PERSON = "/person/joan-sackville"


def test_both_ends_of_the_interval_are_dragged_not_typed(client):
    fields = _date_fields(_timebar(client.get(PLACE).text))
    assert len(fields) == 2, "an interval has two ends"
    for f in fields:
        assert 'type="range"' in f, f"a write-in, not a handle: {f}"


def test_no_text_box_asks_for_a_year(client):
    """The specific regression: `type="number"` fields named date_from/date_to
    under a drawn plot, which looked like the picture that was asked for."""
    form = _timebar(client.get(PLACE).text)
    assert not re.search(r'type="(?:text|number|search)"', form), form


def test_the_handles_carry_the_window_in_force(client):
    """A control that forgets where it was set cannot be adjusted, only
    re-set. The server renders the handle positions, so this is true with no
    JavaScript."""
    form = _timebar(client.get(PLACE + "?date_from=1300&date_to=1320").text)
    assert re.search(r'value="1300"', form), form
    assert re.search(r'value="1320"', form), form


def test_it_filters_the_whole_list_not_the_rendered_rows(client):
    """The fault in the controls this replaced: they filtered the 500 rows the
    page had already drawn, of 190,000, and said so nowhere. This submits to
    the route, so the counts move with it."""
    form = _timebar(client.get(PLACE).text)
    assert 'method="get"' in form
    assert f'action="{PLACE}"' in form
    narrow = client.get(PLACE + "?date_from=1300&date_to=1320")
    assert narrow.status_code == 200
    assert "date_from=1300" in narrow.text or "value=\"1300\"" in narrow.text


def test_the_two_ends_cannot_be_crossed_without_javascript(client):
    """The handles refuse to cross, but only where script runs. A window
    submitted backwards is not an empty record, it is the same window."""
    back = client.get(PLACE + "?date_from=1330&date_to=1290")
    assert back.status_code == 200
    fwd = client.get(PLACE + "?date_from=1290&date_to=1330")
    assert _date_fields(_timebar(back.text)) == _date_fields(_timebar(fwd.text))


# ---- the plot behind the handles
#
# "and get rid of the weird decade bar things?? i'd rather just have lines for
# the entries so i could see how thick it was or something not the weird decade
# bar chart thing".

def test_the_plot_is_the_entries_not_a_decade_histogram(client):
    form = _timebar(client.get(PLACE).text)
    assert 'class="timebar-col"' not in form, "the decade columns are back"
    assert 'class="timebar-tick"' in form, "the plot draws no entries"


def test_a_line_stands_at_the_year_it_belongs_to(client):
    """A decade column could only say "somewhere in these ten years". Each line
    is at its own year, and says which year and how many."""
    form = _timebar(client.get(PLACE).text)
    ticks = re.findall(
        r'class="timebar-tick" data-year="\d{4}"\s+style="left:([\d.]+)%;opacity:([\d.]+)"'
        r'[^>]*title="(\d{4}), ([^"]+)"', form)
    assert ticks, form
    for left, ink, year, count in ticks:
        assert 0.0 <= float(left) <= 100.0, left
        assert 0.0 < float(ink) <= 1.0, ink
        assert count.endswith("entry") or count.endswith("entries"), count
    years = [int(y) for _, _, y, _ in ticks]
    assert years == sorted(years), "the lines are not in year order"


# ---- the person page's replacement
#
# The rejected thing was a WRITE-IN: "i wanted the timeline thing with the dots
# you could move and decide your interval NOT a write-in". The cluster rail is
# not one either -- it is a set of windows the entries themselves define, each
# a link -- so what was actually ruled out is what these ask about. The loss is
# real and recorded in scripts/houserules KEPT: an arbitrary range is set in
# the search now, which the tab row links.

def test_the_person_page_filter_is_a_window_you_click(client):
    body = client.get(PERSON).text
    rail = re.search(r'<nav class="rail".*?</nav>', body, re.S)
    assert rail, "the person page offers no time filter at all"
    rail = rail.group(0)
    typed = [t for t in re.findall(r"<input\b[^>]*>", rail)
             if re.search(r'name="date_(?:from|to)"', t)]
    assert not typed, f"the year range is a write-in again: {typed}"
    assert 'class="rail-tick"' in rail, \
        "the windows are written out and not drawn"


def test_every_window_is_a_real_link_to_a_real_narrowing(client):
    body = client.get(PERSON).text
    rail = re.search(r'<nav class="rail".*?</nav>', body, re.S).group(0)
    hrefs = re.findall(r'class="rail-row[^"]*"\s*\n?\s*href="([^"]+)"', rail)
    assert hrefs, rail[:400]
    for href in hrefs:
        href = href.replace("&amp;", "&")
        r = client.get(href)
        assert r.status_code == 200, href
        assert "in these years" in r.text, \
            f"a window that narrows nothing: {href}"


def test_the_marks_on_the_rail_are_bounded_by_the_axis(client, tmp_path):
    """One element per YEAR a cluster holds anything in, never one per entry,
    so a record of twenty entries and one of 183,000 emit the same order of
    marks. A bound, not a cap: no entry has a mark of its own to be dropped
    from, which is why nothing here needs sampling."""
    body = client.get(PERSON).text
    rail = re.search(r'<nav class="rail".*?</nav>', body, re.S).group(0)
    marks = len(re.findall(r'class="rail-tick"', rail))
    years = {m for m in re.findall(r'class="rail-when">(\d{4})', rail)}
    assert marks, "the rail draws no entries at all"
    assert marks < 400, f"{marks} marks: this scales with the record"
    assert years, rail[:300]


def test_the_way_out_is_the_search_and_there_is_only_one(client):
    body = client.get(PERSON).text
    assert "/search?" in body, "no way out to the search"
    # one control, not two: no chip run came back beside the rail
    assert 'class="ways-in"' not in body


# ---- the search page
#
# The one page that is nothing BUT a list of entries was the one page without
# this control. Its only way to ask "when" was a pair of write-in year boxes
# folded away behind "More filters", which is both halves of what was ruled
# out: a write-in, and hidden. Added 13 September 2026.
#
# These use the shared `client` fixture, whose corpus runs 1275 to 1354, so
# "the" matches across the span and gives the plot something to draw.

SEARCH = "/search?q=the"


def test_the_search_page_carries_the_same_control(client):
    form = _timebar(client.get(SEARCH).text)
    fields = _date_fields(form)
    assert len(fields) == 2, "an interval has two ends"
    for f in fields:
        assert 'type="range"' in f, f"a write-in, not a handle: {f}"


def test_dragging_the_years_keeps_the_query(client):
    """The trap this page has and a person page does not: a GET form submits
    its own fields and NOTHING else, and the query string on the action is
    discarded by the browser. Without hidden fields, narrowing the years
    would drop `q` and silently widen the search to the whole corpus."""
    form = _timebar(client.get(SEARCH + "&king=edw1").text)
    hidden = dict(re.findall(
        r'<input type="hidden" name="([^"]+)" value="([^"]*)">', form))
    assert hidden.get("q") == "the", f"the query is not carried: {hidden}"
    assert hidden.get("king") == "edw1", f"a filter is not carried: {hidden}"
    # and not the pair the handles themselves submit, or it goes twice
    assert "date_from" not in hidden and "date_to" not in hidden, hidden


def test_the_window_is_not_carried_as_a_hidden_field(client):
    """Belt and braces on the above: with a window already in force, the
    handles carry it and the hidden fields must not, or the route is handed
    two values for one filter."""
    form = _timebar(client.get(SEARCH + "&date_from=1280&date_to=1300").text)
    hidden = re.findall(r'<input type="hidden" name="(date_[^"]+)"', form)
    assert not hidden, f"the window is submitted twice: {hidden}"


def test_the_page_is_dropped_when_the_years_are_narrowed(client):
    """Page 14 of a list that no longer has fourteen pages is an empty page."""
    form = _timebar(client.get(SEARCH + "&page=2").text)
    assert 'name="page"' not in form, "narrowing the years keeps the page number"


def test_the_axis_spans_the_query_not_the_window(client):
    """The documented trap, on the page where it bites hardest. An axis
    counted inside its own window collapses to the window on every submit,
    and the handles that would widen it again are drawn on that axis. So the
    plot is counted with the year filter skipped."""
    wide = _timebar(client.get(SEARCH).text)
    narrow = _timebar(client.get(SEARCH + "&date_from=1300&date_to=1310").text)
    bounds = lambda f: re.search(  # noqa: E731
        r'name="date_from"[^>]*min="(\d+)" max="(\d+)"', f).groups()
    assert bounds(wide) == bounds(narrow), (
        f"the axis rescaled to the window: {bounds(wide)} became "
        f"{bounds(narrow)}, so there is no dragging back out")


def test_the_way_back_keeps_the_query_too(client):
    """"Whole record" on a person page is that person's page. On search it
    cannot be bare /search, which would throw away the reader's query along
    with their years."""
    form = _timebar(client.get(SEARCH + "&date_from=1300&date_to=1310").text)
    back = re.search(r'<a class="link-quiet" href="([^"]*)">Whole record</a>',
                     form)
    assert back, "a window is in force and there is no way out of it"
    href = back.group(1).replace("&amp;", "&")
    assert "q=the" in href, f"the way out drops the query: {href}"
    assert "date_from" not in href and "date_to" not in href, href


def test_search_offers_no_link_to_itself(client):
    """The macro's second half is a link into /search pre-filled on this
    record. On search that is a link to the page you are on."""
    form = _timebar(client.get(SEARCH).text)
    assert "timebar-more" not in form, "search offers a way into search"


def test_a_window_holding_nothing_still_shows_where_the_answers_are(client):
    """The case the facets are skipped on and this must not be. A search
    returning nothing BETWEEN THESE YEARS still has answers in others, and
    the handles that reach them are drawn on this series. Skipping it strands
    a reader on an empty page whose only way out is the address bar."""
    body = client.get(SEARCH + "&date_from=1290&date_to=1291").text
    form = _timebar(body)
    assert 'class="timebar-tick"' in form, \
        "an empty window hides the years that are not empty"
