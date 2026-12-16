"""/families browse + family-page autocombine toggle."""

import re


def test_families_page_renders_and_lists(client):
    r = client.get("/families")
    assert r.status_code == 200
    assert "Families of the rolls" in r.text
    # at least one family row links through to a family page
    m = re.search(r'href="(/family/[a-z0-9]+)"', r.text)
    assert m, "no family links on /families"
    assert client.get(m.group(1)).status_code == 200


def test_families_search_no_xrefs_table_ok(client):
    # fixture DB has no name_xrefs table, search must still work
    r = client.get("/families", params={"q": "sack"})
    assert r.status_code == 200


def test_family_combine_default_on_toggle_off(client):
    """Folding spellings into one identity is the default, and undoable.

    The control was a chip reading "Autocombine identities: on" with three
    sentences of explanation beside it, inside the second of the page's two
    member lists. Stage 4 kept ONE list, so the toggle became one link at its
    foot -- but it is still the only control that changes what a ROW MEANS
    (whether Bartholomeus and Bartholomew are one person or two), so it is
    still here and it still says which way round it is."""
    base = client.get("/families")
    key = re.search(r'href="/family/([a-z0-9]+)"', base.text).group(1)
    # combined is the default reading view, and the link offers the other one
    on = " ".join(client.get(f"/family/{key}").text.split())
    assert "Show every spelling separately" in on, on[:400]
    assert "combine=0" in on
    # granular separation on demand, and the way back
    off = client.get(f"/family/{key}", params={"combine": "0"})
    assert off.status_code == 200
    off_t = " ".join(off.text.split())
    assert "Fold the spellings the machine reads as one person" in off_t


def test_people_families_cross_linked(client):
    # The People and Families pages cross-link each other.
    #
    # The first assertion used to read /about, because the masthead carried
    # "People & families" and so appeared on every page of the site. It is
    # five items now (Search, Browse, Map, Help, About): eight was a list to
    # read rather than a choice to make, and the four that went are all pivots
    # on this one corpus, which is what /browse is.
    #
    # So the assertion moved to the two pages that now carry the door, rather
    # than being dropped. People is the corpus's largest layer and the page a
    # reader spends longest on; demoting it is fair, losing it is not.
    assert 'href="/people"' in client.get("/browse").text
    assert 'href="/people"' in client.get("/").text
    assert 'href="/families"' in client.get("/people").text
    assert 'href="/people"' in client.get("/families").text


# ---- the name block: designed for the common family, not the pathological one
#
# "i don't know, maybe delete all and rethiink? do a deep think about this
# stuff-- i just want it displayed in a nice, sensible way", on a family whose
# page rendered:
#
#     This family's name grouped by sound alone · 2 forms · your view, never the data
#     Mahermers
#     Mahermer x
#     ADD
#     Mahermers  "Mahermers"
#     Mahermer   "Mahermer"
#
# Measured over the served corpus: 52% of family pages show ONE form and 67%
# show one or two, of which 58% are one word and its own typo. 0.9% reach the
# 26-form case the block was built for.

def _spelling_rows(body):
    """The forms roster: (margin label, the forms quoted beside it)."""
    block = re.search(r'<ul class="roster fam-spellings">.*?</ul>', body, re.S)
    if not block:
        return []
    return [(re.sub(r"<[^>]+>", "", w).strip(),
             re.findall(r"“([^”]+)”", rest))
            for w, rest in re.findall(
                r'<span class="roster-when">(.*?)</span>.*?'
                r'<span class="roster-what">(.*?)</span>', block.group(0), re.S)]


def test_a_plain_family_carries_no_grouping_machinery(client):
    """One or two near-identical spellings is not something a reader needs
    shown how to take apart."""
    key = re.search(r'href="/family/([a-z0-9]+)"',
                    client.get("/families").text).group(1)
    body = client.get(f"/family/{key}").text
    chips = re.findall(r'class="chip chip-base"|class="chip" href="/family/[^"?]+\?drop=', body)
    forms = sum(len(f) for _, f in _spelling_rows(body))
    if len(chips) <= 2 and forms <= 2:
        assert 'class="fam-editor"' not in body, \
            "a family nobody would dispute is still offered the editor"
        assert 'name="add"' not in body, "an ADD control with nothing to add to"
        assert "grouped by sound alone" not in body, \
            "a method explained to a reader who has nothing to judge"


def test_a_group_never_quotes_its_own_name_back(client):
    """`Mahermers  "Mahermers"` -- the margin label and the only form beside it
    are the same word. What is worth reading is what the chip does not already
    say."""
    for key in re.findall(r'href="/family/([a-z0-9]+)"',
                          client.get("/families").text)[:6]:
        for label, forms in _spelling_rows(client.get(f"/family/{key}").text):
            assert forms, f"/family/{key}: a row of {label!r} with nothing in it"
            assert label not in forms, \
                f"/family/{key}: {label!r} is printed as its own spelling"


def test_the_two_honest_claims_survive(client):
    """A redesign may not quietly drop either: that the grouping is by SOUND,
    and that a reader's change is their VIEW.

    The second claim was printed as "Your view, never the data." beside the
    alternate-spellings editor. Stage 4 cut that editor -- it said the words
    and then changed nothing and told the owner nothing, which is why it was
    the largest single win on the page -- so the sentence has nowhere to be
    said and no control to be said about. What remains that a reader can
    change is the autocombine toggle, and the claim moves onto it: the test
    is that the page still tells a reader when they are looking at a VIEW
    rather than at the record."""
    key = re.search(r'href="/family/([a-z0-9]+)"',
                    client.get("/families").text).group(1)
    body = " ".join(client.get(f"/family/{key}").text.split())
    # THE CLAIM, NOT ITS WORDING. This asked for the exact sentence "Grouped
    # by the sound of the surname", which was a separate note under the
    # summary. On 21 September the rule moved INTO the summary -- "177 people
    # filed here by the sound of the surname: Sutton, Sutton', Suttun and 17
    # other forms" -- because the summary had been calling every form a
    # "spelling", which is a claim the corpus cannot support for most of
    # them, and the note under it then had to contradict the line above.
    # What this test exists to protect is that the page says the grouping is
    # by SOUND. Both wordings say it.
    assert "by the sound of the surname" in body
    assert "A research aid, not a claim of kinship" in body
    assert "Your view, not the record" in body
    assert "spellings the machine reads as one person" in body.lower()


def test_a_family_of_one_is_not_described_in_the_plural(client):
    key = re.search(r'href="/family/([a-z0-9]+)"',
                    client.get("/families").text).group(1)
    # `deck` became `summary` in Stage 4: one generated sentence under the
    # name, on the Reasonator pattern, in place of a deck plus three boxes.
    lead = re.search(r'<p class="summary">(.*?)</p>',
                     client.get(f"/family/{key}").text, re.S).group(1)
    lead = " ".join(re.sub(r"<[^>]+>", "", lead).split())
    assert "1 named individuals" not in lead, lead
    assert "1 entries" not in lead, lead


# ---- the family timeline, asked for three times
#
# "i did actually like the timeline thing for families. you just made a worse
# version instead", then "and we still didn't bring back the timelines on the
# family pages!". The KEPT entry that guards it was passing the whole time,
# because scripts.houserules._drawn matched any class containing "bar" and the
# page carries `search-bar` and `cmp-bar`.

def _family_with_members(tmp_path, monkeypatch):
    """A family the members roster will actually render for: it lists people
    named in TWO OR MORE entries, and the shared fixture's one Sackville has
    one, so a test written against `client` would assert over an empty page
    and pass by matching nothing."""
    import sqlite3
    from starlette.testclient import TestClient
    from web.tests.conftest import build_test_db, TEST_SECRET
    db = tmp_path / "fam.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    # Years INSIDE the fixture's reign span (Edward I and III, 1272-1377).
    # The strip is scaled to the corpus and clamps anything outside it, which
    # is deliberate -- a misread numeral must not set the scale -- so a fixture
    # dated in the 1240s draws a band and no ink, and would have tested the
    # clamp rather than the feature.
    for n, (pid, slug, name) in enumerate(
            [(40, "john-sackville", "John Sackville"),
             (41, "maud-sackville", "Maud Sackville")]):
        y0 = 1280 + n * 20
        conn.execute(
            "INSERT INTO persons (id, slug, canonical_name, display_name,"
            " surname, surname_key, entry_count, date_min, date_max)"
            " VALUES (?,?,?,?,'Sackville','sakvl',2,?,?)",
            (pid, slug, name, name, f"{y0}-01-01", f"{y0 + 10}-01-01"))
        for j in range(2):
            eid = pid * 10 + j
            year = y0 + j * 10
            conn.execute(
                "INSERT INTO entries (id, slug, volume_id, roll_type_id,"
                " monarch_id, source_url, entry_date, year, date_confidence,"
                " entry_text, entry_order) VALUES (?,?,1,1,1,"
                "'https://example.test/x',?,?,'exact','Grant.',?)",
                (eid, f"fam-{eid}", f"{year}-01-01", year, eid))
            conn.execute("INSERT INTO entry_persons (entry_id, person_id,"
                         " confidence, method) VALUES (?,?,0.9,'exact_string')",
                         (eid, pid))
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def test_a_family_draws_its_members_on_a_timeline(tmp_path, monkeypatch):
    with _family_with_members(tmp_path, monkeypatch) as c:
        body = c.get("/family/sakvl").text
    # ONE TABLE from Stage 4, sortable by every column, date order its
    # default -- the page listed the same people twice before, and the second
    # grouping emitted 89 headings on Mortimer with OCR damage as peers. The
    # strips survived the move as a column, which is what this guards.
    tl = re.search(r'<table class="fam-table">(.*?)</table>', body, re.S)
    assert tl, "the members table did not render, so this checked nothing"
    rows = re.findall(r"<tr>", tl.group(1))
    bars = re.findall(r'class="fam-strip"', tl.group(1))
    assert bars, "the member rows are written, not drawn"
    # one head row carries no strip, and an undated member cannot carry one
    assert len(bars) <= len(rows) - 1, \
        f"{len(rows)} rows and {len(bars)} strips"


def test_the_family_timeline_shares_one_axis(tmp_path, monkeypatch):
    """One scale under the whole column, not one per row -- and it is the
    corpus scale, the same one the person page uses, so a member's row here
    and their own page's bar are the same length."""
    with _family_with_members(tmp_path, monkeypatch) as c:
        body = c.get("/family/sakvl").text
    # THE CLUSTER RAIL IS THE PAGE'S ONE SCALE from Stage 4, and the member
    # strips are drawn on it. They were on the CORPUS span before, to match a
    # member's own page -- but that page's picture is now its own record's
    # rail, so the corpus scale matched nothing and squeezed every strip into
    # a fifth of its column.
    axes = re.findall(r'class="rail-scale"', body)
    assert len(axes) == 1, f"{len(axes)} axes on one page"


def test_the_families_index_says_its_years(client):
    """"for families the 'active' thing when sorting should say a date? not
    sure why its a bar lol".

    This column was drawn as a bar for a while, and the owner is right that it
    should not be: it sits in a sortable table beside Members, Spellings and
    Entries, every one of them a value a reader can read and compare, and it
    alone answered with a picture. The timeline stays inside a family page,
    where the rows share a scale and comparing them is the point."""
    body = client.get("/families").text
    assert 'class="fam-years"' in body, "the index has no years column"
    # NOT `class="fam-years">`: that requires class to be the LAST attribute
    # on the cell, and this test broke the day the cell gained a data-label
    # for the phone stacking, reporting "the years column is empty" about a
    # column that was there and full. A guard that fails on the attribute
    # ORDER is a guard that will be edited out rather than believed.
    cells = re.findall(r'<td[^>]*\bclass="[^"]*\bfam-years\b[^"]*"[^>]*>(.*?)</td>',
                       body, re.S)
    assert cells, "the years column is empty"
    assert any(re.search(r"\d{4}", c) for c in cells), \
        "no year is written in the years column"
    assert not any("lifebar" in c for c in cells), \
        "the years column is still drawing a bar there is no value to read"


def test_the_drawn_check_cannot_pass_on_a_search_box():
    """The guard that let this sit missing: `_drawn` counted any class with
    "bar" in it, so a form control and a page banner read as pictures."""
    from scripts.houserules import _drawn
    assert _drawn('<div class="search-bar"><input></div>') == 0
    assert _drawn('<div class="cmp-bar"></div>') == 0
    assert _drawn('<div class="wip-banner"></div>') == 0
    assert _drawn('<span class="lifebar-seg"></span>') == 1
    assert _drawn("<svg></svg>") == 1


def test_a_member_row_shows_where_its_entries_fall(tmp_path, monkeypatch):
    """"i want to see the entry marks on the timelines!"

    A band alone says only "somewhere between 1221 and 1479". The ink says
    where the writs actually are, how thick each stretch is, and where they
    stop -- which is the shape of the record and the thing that was liked."""
    with _family_with_members(tmp_path, monkeypatch) as c:
        body = c.get("/family/sakvl").text
    tl = re.search(r'<table class="fam-table">(.*?)</table>', body, re.S)
    assert tl, "no members table"
    strips = re.findall(r'<span class="fam-strip".*?</span>\s*</td>',
                        tl.group(1), re.S)
    assert strips, "the member rows draw no strip at all"
    ink = sum(len(re.findall(r'class="rail-tick"', s_)) for s_ in strips)
    assert ink, "the member rows draw an empty strip and no entries"
    # the years and the count are WRITTEN on the row beside the strip, so the
    # strip itself carries no title to read and is hidden from assistive tech
    assert all('aria-hidden="true"' in s_ for s_ in strips)
    assert re.search(r"\b1[0-5]\d\d\b", _years_said(tl.group(1))), \
        "the row draws its years and does not write them"



def _years_said(markup: str) -> str:
    """What a `col-years` cell SAYS, tags stripped.

    Both assertions below used to ask for four digits immediately after the
    cell opened. R-89 turned the cell into
    `<time datetime="1304-12-26">26 December 1304</time>`, so both broke at
    once on markup that states the years perfectly well. The rule is that
    the row says WHEN, not that it says it as a bare numeral, and one reader
    here means the two cannot disagree about it again.
    """
    import re as _re
    out = []
    for m in _re.finditer(r'class="col-years"[^>]*>(.*?)</td>', markup, _re.S):
        out.append(_re.sub(r"<[^>]+>", " ", m.group(1)))
    return " ".join(out)

def test_the_entry_marks_are_not_click_targets(tmp_path, monkeypatch):
    """The reason the ticks were dropped: each was a 1.5px link where WCAG
    asks for 24px. Drawing them was never the problem. The row is the target
    and it is full height; the marks are decoration inside a role="img"."""
    with _family_with_members(tmp_path, monkeypatch) as c:
        body = c.get("/family/sakvl").text
    # The strips are a column of the members table now; the ROW's name cell
    # carries the link, at full height, and the strip is decoration inside it.
    strips = re.findall(r'<span class="fam-strip".*?</span>\s*</td>', body, re.S)
    assert strips, "the member rows draw no strip"
    for bar in strips:
        assert "<a" not in bar, f"a 2px link is back inside the strip: {bar[:120]}"
        assert 'aria-hidden="true"' in bar, bar[:120]


def test_the_ink_is_bounded_by_the_axis_not_the_family(tmp_path, monkeypatch):
    """One element per YEAR a member holds anything in, never one per entry,
    so a family of 476 people cannot make this page emit an element per writ.
    A bound, not a cap: no entry has a mark of its own to be dropped from.

    Tested by ADDING entries and asserting the mark count does not move. A
    count that merely looked small could be a cap quietly dropping the rest;
    this can only pass if the marks track years."""
    import sqlite3

    def marks(client):
        body = client.get("/family/sakvl").text
        tl = re.search(r'<table class="fam-table">(.*?)</table>', body, re.S)
        assert tl, "no members table"
        return len(re.findall(r'class="rail-tick"', tl.group(1)))

    with _family_with_members(tmp_path, monkeypatch) as c:
        before = marks(c)
    assert before, "the member rows draw no entries at all"

    # forty more entries, all in years the family already holds
    db = tmp_path / "fam.db"
    conn = sqlite3.connect(str(db))
    # ONE year that this member already holds, so the only thing that can
    # change the mark count is a mark being drawn per ENTRY.
    y = conn.execute(
        "SELECT e.year FROM entries e JOIN entry_persons ep"
        " ON ep.entry_id = e.id WHERE ep.person_id = 40 AND e.year IS NOT NULL"
        " ORDER BY e.year LIMIT 1").fetchone()[0]
    for i in range(40):
        eid = 5000 + i
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
            " source_url, entry_date, year, date_confidence, entry_text,"
            " entry_order) VALUES (?,?,1,1,1,'https://example.test/x',?,?,"
            "'exact','Grant.',?)", (eid, f"extra-{i}", f"{y}-06-01", y, eid))
        conn.execute("INSERT INTO entry_persons (entry_id, person_id,"
                     " confidence, method) VALUES (?,40,0.9,'exact_string')",
                     (eid,))
    conn.commit()
    conn.close()
    with _family_with_members.__wrapped__(tmp_path, monkeypatch) \
            if hasattr(_family_with_members, "__wrapped__") \
            else _reopen(tmp_path, monkeypatch) as c:
        after = marks(c)
    assert after == before, \
        f"{before} marks became {after} when 40 entries were added to one " \
        f"year the member already held: the marks track entries, not years"


def _reopen(tmp_path, monkeypatch):
    """The same app over the DB `_family_with_members` already built."""
    from starlette.testclient import TestClient
    from web.tests.conftest import TEST_SECRET
    monkeypatch.setenv("ROLLS_DB", str(tmp_path / "fam.db"))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def test_a_strip_with_no_ink_keeps_a_solid_band(tmp_path, monkeypatch):
    """A band is only faded where the entries are drawn OVER it.

    Asked of a family PAGE now. The rule has not changed -- a strip that fades
    its band and then draws no density is a strip that fades to nothing -- but
    the families index no longer draws bars at all ("for families the 'active'
    thing when sorting should say a date? not sure why its a bar lol"), so the
    page that still stacks members on one scale is where it has to hold.

    Gating the fade on the ink is also what lets this land in two halves: the
    stylesheet is served fresh while app.py waits for a restart, and a page
    whose series has not arrived keeps a readable band."""
    with _family_with_members(tmp_path, monkeypatch) as c:
        key = re.search(r'href="/family/([^"]+)"', c.get("/families").text)
        assert key, "the index links no family"
        page = c.get("/family/" + key.group(1)).text
    # THE RULE IS THE SAME AND THE STRIP NO LONGER FADES ANYTHING: Stage 4
    # replaced the band-plus-ink strip with ticks alone, so there is no faded
    # band left to fade to nothing. What has to hold instead is the reason the
    # band was there -- a member whose per-year series never arrived must
    # still say when they appear -- and the Years cell says it in words.
    assert re.search(r'class="fam-table"', page), "the family page has no members table"
    body = re.search(r"<tbody>(.*?)</tbody>", page, re.S)
    assert body, "the members table has no rows"
    for row in re.findall(r"<tr>(.*?)</tr>", body.group(1), re.S):
        if 'class="fam-strip"' in row and 'class="rail-tick"' not in row:
            assert False, "a strip drawn with nothing in it"
        said = _years_said(row)
        assert re.search(r"\b1[0-5]\d\d\b", said) or "undated" in said, \
            f"a member row that does not say when they appear: {row[:160]}"


def test_a_family_typed_by_name_reaches_the_family(client):
    """/family/wake, typed by a human, was Page not found; the route speaks
    phonetic keys. The name now resolves through the skeleton and redirects;
    a name that names nobody still 404s."""
    import sqlite3 as _sq
    r = client.get("/families")
    import re as _re
    m = _re.search(r'href="/family/([a-z0-9]+)"', r.text)
    assert m, "no family links to derive a live key from"
    live_key = m.group(1)
    import sys
    sys.path.insert(0, ".")
    from etl.phonetic import skeleton
    # find a NAME whose skeleton is that key, from the page's own label
    lbl = _re.search(r'href="/family/%s">([^<]+)</a>' % live_key, r.text)
    assert lbl
    name = lbl.group(1).split()[-1]
    if skeleton(name) == live_key and name.lower() != live_key:
        rr = client.get(f"/family/{name.lower()}", follow_redirects=False)
        assert rr.status_code == 301
        assert rr.headers["location"].endswith(f"/family/{live_key}")
    assert client.get("/family/zzzqqqxyzzy").status_code == 404
