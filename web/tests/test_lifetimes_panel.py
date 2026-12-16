"""ON /connections FROM 2026-09-17. The life chart -- every dated fact about
one person on the record's own years, one row per marriage, death bound and
office -- was the largest block on the profile page, and every row on it is a
RELATIONSHIP. Stage 4 moved it to the page about relationships and these
tests followed it there; nothing else in them changed.

The person page shows the lives a pooled record can hold, with their sources.

The owner asked for it twice: "can we do lifetimes with suggested death/marriage
events? somehow or display in a disaggregating way?", and then "if we know
laurence is dead by X date and this one has XX parents, this one doesn't -- how
can we portray that?"

The lives are pre-computed now (etl.personconflation writes the person_lives
table) and the page reads them through web.spine._lives, showing them
de-emphasised in a "reconstructed lives" disclosure: one row per life, its span,
the death the rolls bound it by (linked to the entry that states it), the heir
or widow it names, and a link that opens the window onto that life's own entries.

These tests hold that display to the rules that make a disaggregation usable:
every life reaches the entries it was read from, every number is a measurement
and never a score, a death is stated once and linked to its source, and the
several men one name may hold are told apart. The timebar tests below hold the
one surviving strip.
"""
import json
import pathlib
import re
import sqlite3

from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET


def _db(tmp_path, clauses, name="lives.db"):
    """The fixture, with Joan Sackville given entries and life clauses.

    Person 1 in the fixture; the clauses are (date, role, related_name,
    event_type) exactly as etl.people writes them out of a calendar clause.
    Kept for the timebar tests, which need only that the record carries dated
    entries over a span the one strip can draw.
    """
    db = tmp_path / name
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS person_relationships ("
        " id INTEGER PRIMARY KEY, person_id INTEGER, role TEXT,"
        " related_name TEXT, related_person_id INTEGER, entry_id INTEGER,"
        " event_type TEXT, confidence REAL, uncertain INTEGER DEFAULT 0,"
        " inferred INTEGER DEFAULT 1);")
    dates = sorted({c[0] for c in clauses} | {"1280-05-01", "1340-05-01"})
    for i, d in enumerate(dates, start=200):
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
            " source_url, entry_date, year, date_confidence, entry_text,"
            " entry_order) VALUES (?,?,1,1,1,'https://example.test/x',?,?,"
            " 'exact','Grant to Joan Sackville of the manor.',?)",
            (i, f"life-{d}", d, int(d[:4]), i))
        conn.execute("INSERT INTO entry_persons (entry_id, person_id,"
                     " confidence, method) VALUES (?, 1, 0.9, 'exact_string')",
                     (i,))
    at = {d: i for i, d in enumerate(dates, start=200)}
    for d, role, nm, ev in clauses:
        conn.execute("INSERT INTO person_relationships (person_id, role,"
                     " related_name, entry_id, event_type)"
                     " VALUES (1,?,?,?,?)", (role, nm, at[d], ev))
    n = conn.execute("SELECT COUNT(*) FROM entry_persons WHERE person_id=1"
                     ).fetchone()[0]
    conn.execute("UPDATE persons SET entry_count = ?, date_min = ?,"
                 " date_max = ? WHERE id = 1", (n, dates[0], dates[-1]))
    conn.commit()
    conn.close()
    return db


def _client(db, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


TWO_MEN = [("1296-05-30", "husband", "Isabel Sackville", "death"),
           ("1314-07-10", "husband", "Eleanor Sackville", "marriage"),
           ("1326-12-06", "husband", "Eleanor Sackville", "death")]


# ── the reconstructed lives: the pre-computed disaggregation the spine reads ──
#
# The old on-the-fly splitter is retired. A record that reconstructs into
# several men is written to person_lives, and the page reads it through
# web.spine._lives into the "reconstructed lives" disclosure. These fixtures
# populate person_lives directly, the way the ETL does, so the tests hold the
# DISPLAY of the lives, not the splitter that made them.

# Two men under one name: two deaths, two wives, so two reconstructed lives --
# the disaggregation the owner asked for. Each life given an office so its label
# is a word, and a death the rolls bound it by.
TWO_LIVES = [
    dict(seq=0, y0=1275, y1=1296, death="1296-05-30", widow="Isabel Sackville",
         offices=[{"name": "Knight", "office_slug": "knight", "n": 1}]),
    dict(seq=1, y0=1314, y1=1326, death="1326-12-06", widow="Eleanor Sackville",
         offices=[{"name": "Steward", "office_slug": "steward", "n": 1}]),
]


def _lives_db(tmp_path, lives, name="lives.db"):
    """The fixture with Joan Sackville (person 1) given reconstructed LIVES in
    the person_lives table -- the pre-computed disaggregation the spine reads.

    A real dated entry is written for every year a life spans or is bound to a
    death in, so a life's window link opens onto real entries and every
    death_slug resolves to a real page. `n_entries` is MEASURED off those
    entries (the count the window actually returns), never a number typed in.

    Each `life` is a dict: seq, y0, y1, and optionally death (a YYYY-MM-DD the
    rolls bound it by), widow, heir, offices (each {name, office_slug, n}).
    """
    db = tmp_path / name
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    # person_lives does not ride the test schema; create it as the served
    # corpus carries it (etl.personconflation), so the spine reads a real shape.
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS person_lives ("
        " person_id INTEGER NOT NULL, seq INTEGER NOT NULL,"
        " date_from TEXT, date_to TEXT, y0 INTEGER, y1 INTEGER,"
        " n_entries INTEGER NOT NULL DEFAULT 0, death_date TEXT,"
        " death_slug TEXT, widow TEXT, band TEXT NOT NULL DEFAULT '{}',"
        " PRIMARY KEY (person_id, seq));")
    years = set()
    for L in lives:
        years.add(L["y0"])
        years.add(L["y1"])
        if L.get("death"):
            years.add(int(L["death"][:4]))
    eid = 400
    for y in sorted(years):
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
            " source_url, entry_date, year, date_confidence, entry_text,"
            " entry_order) VALUES (?,?,1,1,1,'https://example.test/x',?,?,"
            " 'exact','Grant to Joan Sackville of the manor.',?)",
            (eid, f"life-{y}", f"{y}-05-01", y, eid))
        conn.execute("INSERT INTO entry_persons (entry_id, person_id,"
                     " confidence, method) VALUES (?, 1, 0.9, 'exact_string')",
                     (eid,))
        eid += 1
    for L in lives:
        # the number a life advertises is the number its own window returns
        n = conn.execute(
            "SELECT COUNT(DISTINCT ep.entry_id) FROM entry_persons ep"
            " JOIN entries e ON e.id = ep.entry_id"
            " WHERE ep.person_id = 1 AND e.year >= ? AND e.year <= ?",
            (L["y0"], L["y1"])).fetchone()[0]
        death = L.get("death")
        band = {"offices": L.get("offices") or []}
        if L.get("widow"):
            band["widow"] = L["widow"]
        if L.get("heir"):
            band["heir_who"] = L["heir"]
        conn.execute(
            "INSERT INTO person_lives (person_id, seq, date_from, date_to, y0,"
            " y1, n_entries, death_date, death_slug, widow, band)"
            " VALUES (1,?,?,?,?,?,?,?,?,?,?)",
            (L["seq"], f'{L["y0"]}-01-01', f'{L["y1"]}-12-31', L["y0"], L["y1"],
             n, death, (f"life-{death[:4]}" if death else None),
             L.get("widow"), json.dumps(band)))
    lo, hi = min(years), max(years)
    tot = conn.execute("SELECT COUNT(*) FROM entry_persons WHERE person_id=1"
                       ).fetchone()[0]
    conn.execute("UPDATE persons SET entry_count = ?, date_min = ?,"
                 " date_max = ? WHERE id = 1", (tot, f"{lo}-01-01", f"{hi}-12-31"))
    conn.commit()
    conn.close()
    return db


def _lives_block(body):
    """The reconstructed-lives disclosure and its per-life rows.

    The lives sit de-emphasised in a disclosure now: <summary>reconstructed
    lives</summary>, then <ul class="p2rel"> (one <li> per reconstructed life),
    then the apparatus note. Scoped to THAT disclosure -- the family and office
    lists above are p2rel too -- and returned as (block, rows), the whole
    <details> and the list of <li> bodies, so a test can read one life or the
    note around them.
    """
    m = re.search(r'<ul class="roster lifetime-bands tree-cards">.*?</ul>', body, re.S)
    assert m, "the reconstructed-lives disclosure is not on the page"
    block = m.group(0)
    rows = re.findall(r'<li class="tcard band-card"[^>]*>(.*?)</li>', block, re.S)
    return block, rows


def test_a_pooled_record_is_cut_into_the_men_it_can_hold(tmp_path, monkeypatch):
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        _, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        assert len(rows) == 2, "two deaths with two different wives, two lives"
        assert "Dead by 1296" in rows[0] and "Dead by 1326" in rows[1]


def test_every_death_bound_reaches_the_entry_that_states_it(tmp_path, monkeypatch):
    """A bound that names a date and no entry is a bound a reader cannot check,
    and that is the thing this display replaces: every life that carries a death
    bound reaches, in one click, the entry that states it."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        _, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        for row in rows:
            assert re.search(r"Dead by \d{4}", row), row
            assert re.search(r'href="/entry/[^"]+"', row), row


def test_the_bands_add_up_to_the_record(tmp_path, monkeypatch):
    """Every number is a measurement, not a score. The count a life advertises
    is the count its own window opens onto -- read the one, follow the other,
    and they are the same integer -- and nothing on the display is a percent."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        block, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        assert "%" not in re.sub(r"<[^>]+>", "", block), "a life is scored, not counted"
        for row in rows:
            n = int(re.search(r"([\d,]+) entries</a>", row
                              ).group(1).replace(",", ""))
            href = re.search(r'href="(/person/joan-sackville\?date_from=[^"]+)"',
                             row).group(1)
            window = c.get(href.replace("&amp;", "&"))
            total = int(re.search(r"<b>([\d,]+)</b>\s*entries in these years", window.text
                                  ).group(1).replace(",", ""))
            assert n == total, f"a life advertises {n} entries, its window opens {total}"


def test_a_band_reaches_its_own_entries(tmp_path, monkeypatch):
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        _, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        href = re.search(r'href="(/person/joan-sackville\?date_from=[^"]+)"',
                         rows[0])
        assert href, "a life that cannot be opened is a number a reader cannot check"
        window = c.get(href.group(1).replace("&amp;", "&"))
        assert window.status_code == 200
        assert "in these years" in window.text


def test_the_three_words_and_no_fourth(tmp_path, monkeypatch):
    """The lives are named in words -- a death, an heir, a widow -- and counted
    in whole entries. No score, no percentage: the disclosure grades nothing on
    a number, so there is never a fourth thing to read past the three words."""
    lives = [
        dict(seq=0, y0=1240, y1=1245, heir="Edmund Sackville",
             offices=[{"name": "Heir", "office_slug": "heir", "n": 1}]),
        dict(seq=1, y0=1246, y1=1260, death="1260-03-01",
             offices=[{"name": "Knight", "office_slug": "knight", "n": 1}]),
    ]
    with _client(_lives_db(tmp_path, lives, "inferred.db"), monkeypatch) as c:
        block, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        assert "heir Edmund Sackville" in rows[0], rows[0]
        flat = re.sub(r"<[^>]+>", "", block)
        assert "%" not in flat, "a life is scored as a percentage"


def test_the_same_wife_after_a_death_is_not_a_second_man(tmp_path, monkeypatch):
    """A holding written in the present tense after the man is buried is his
    estate, not a second life. When the record reconstructs to ONE life the page
    invents no disaggregation: the "reconstructed lives" disclosure is for the
    records that truly hold several men, and this one does not get it."""
    same = [dict(seq=0, y0=1307, y1=1309, death="1307-06-01",
                 widow="Isabel Sackville",
                 offices=[{"name": "Knight", "office_slug": "knight", "n": 1}])]
    with _client(_lives_db(tmp_path, same, "estate.db"), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
        assert "reconstructed lives" not in body, \
            "one life is split into a phantom second"
        # the entry list stayed on the profile when the chart moved here
        assert 'id="entries"' in c.get("/person/joan-sackville").text, \
            "the one record is not even listed"


def test_a_woman_named_only_through_a_husband_gets_her_one_date(tmp_path, monkeypatch):
    """Her record is one clause: "Joan, late the wife of John de Vesey". The
    life names the man she was widow to and reaches her own entries, and it is
    NOT turned into a death of hers."""
    lives = [
        dict(seq=0, y0=1289, y1=1289, widow="John de Vesey",
             offices=[{"name": "Widow", "office_slug": "widow", "n": 1}]),
        dict(seq=1, y0=1300, y1=1305, death="1305-02-02",
             offices=[{"name": "Knight", "office_slug": "knight", "n": 1}]),
    ]
    with _client(_lives_db(tmp_path, lives, "widow.db"), monkeypatch) as c:
        _, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        widow = rows[0]
        assert "widow John de Vesey" in widow, widow
        assert "Dead by" not in widow, "a widowing is stated as her own death"
        assert re.search(r'href="/person/joan-sackville\?date_from=', widow), \
            "the widow's life does not reach her entries"


def test_a_record_the_rolls_anchor_at_nothing_shows_no_roster(tmp_path, monkeypatch):
    """The warning above already says the name is pooled; a roster of one band
    holding no fact repeats it in a second wording."""
    with _client(_db(tmp_path, [], "bare.db"), monkeypatch) as c:
        assert ">Lifetimes<" not in c.get("/person/joan-sackville/connections").text


def test_an_unsourced_bound_gives_way_to_a_sourced_one(tmp_path, monkeypatch):
    """Two death dates for one man is worse than one. The conflation apparatus
    flags the record; the reconstructed lives carry the SOURCED bounds, each
    linked to the entry that states it, so the reader checks the source rather
    than a stored guess."""
    from etl.personsplit import ensure_schema
    db = _lives_db(tmp_path, TWO_LIVES, "both.db")
    conn = sqlite3.connect(str(db))
    ensure_schema(conn)
    conn.execute("INSERT INTO person_split_candidates (person_id,"
                 " canonical_name, n_entries, year_min, year_max, span,"
                 " n_offices, n_relations, evidence) VALUES"
                 " (1,'Joan Sackville',40,1240,1330,90,0,0,?)",
                 (json.dumps({"decades": {}, "death_bound": "1300-01-01"}),))
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
        # the conflation apparatus is the flag chip on the PROFILE; the sourced
        # bounds are the chart's rows, which are here
        assert "May combine several people" in c.get("/person/joan-sackville").text
        _, rows = _lives_block(body)
        assert len(rows) == 2
        for row in rows:
            assert re.search(r'href="/entry/[^"]+"[^>]*>(?:<span>)?Dead by \d{4}', row), row


def test_a_record_the_rolls_anchor_at_nothing_is_still_drawn(tmp_path, monkeypatch):
    """"i wanted a little life timeline like the family ones we used to have
    for the individuals!!! NOT just writing out the year".

    Most people here carry no death clause, so `lives` is None and the page
    drew them NOTHING: their years were written under the name and that was
    all. 62% of this corpus is named in three entries or fewer, so the record
    with no anchor is the common one, and it was the one with no picture."""
    with _client(_db(tmp_path, [], "plain.db"), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
        assert ">Lifetimes<" not in body, "no bands to compare, so no roster"
        assert 'class="timebar-plot"' in body, \
            "the years are written and not drawn"
        # The plot draws a tick only for a year that holds something, on a
        # continuous axis, so the record's years are inked and its silences
        # are empty strip.
        assert re.search(r'class="timebar-tick" data-year="\d{4}"', body), \
            "an empty strip is not a timeline"


def test_the_timeline_carries_a_named_axis(tmp_path, monkeypatch):
    """A strip with no numbers is a bar. The timebar names its endpoints on
    the scale line and every tick names its own year."""
    with _client(_db(tmp_path, TWO_MEN), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
    scale = re.search(r'<p class="timebar-scale"[^>]*><span>(\d{4})</span><span>(\d{4})</span>', body)
    assert scale, "the axis endpoints are not named"
    assert int(scale.group(1)) < int(scale.group(2))
    ticks = re.findall(r'class="timebar-tick" data-year="(\d{4})"', body)
    assert ticks, "the plot carries no years"


def test_a_bound_is_never_stated_as_a_moment(tmp_path, monkeypatch):
    """"Dead by 1326" is a writ of 1326 speaking of him as dead, so the death
    is at or before the line and never on it. The word "by" carries that; a
    bare year would read as the day it happened."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        _, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
    bounds = [r for r in rows if "Dead by" in r]
    assert bounds, "no bound on a record with two deaths in it"
    for b in bounds:
        assert re.search(r"Dead by \d{4}", b), \
            "a bound printed as a plain year reads as the day it happened"


def test_every_mark_reaches_the_entry_it_was_read_from(tmp_path, monkeypatch):
    """A claim with no source is the thing this display exists to avoid: every
    death bound reaches the entry it was read from."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        _, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        assert rows, "nothing is drawn"
        for row in rows:
            if "Dead by" in row:
                assert re.search(r'href="/entry/[^"]+"[^>]*>(?:<span>)?Dead by', row), \
                    "a death that names a date and offers no way to check it"


def test_every_event_is_named_in_words(tmp_path, monkeypatch):
    """No legend to memorise: the life says what it is, in words -- a label and
    the plain phrase that names the link it opens."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        _, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        assert rows, "the disclosure draws no lives"
        for row in rows:
            label = re.search(r'class="band-years">(.*?)</span>', row, re.S)
            assert label and re.sub(r"<[^>]+>", "", label.group(1)).strip(), \
                "an unnamed life: a row you must open to identify"
            assert re.search(r"\d+ entries</a>", row), \
                "the life does not name what its link opens"


def test_every_event_can_be_clicked_and_reaches_its_source(tmp_path, monkeypatch):
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        block, rows = _lives_block(c.get("/person/joan-sackville/connections").text)
        assert rows
        for row in rows:
            assert re.search(r'<a [^>]*href="[^"]+"', row), \
                "a life that goes nowhere"
        # and they are real links, not mouse-only ones: the retired strip was
        # role="img" with every anchor tabindex="-1" and aria-hidden="true"
        assert 'tabindex="-1"' not in block


def test_a_death_is_stated_once_and_not_twice(tmp_path, monkeypatch):
    """"we repeat the offices and death stuff for no particular reason."

    The reconstructed lives state every death bound WITH the entry it was read
    from. Giving each a section in a chart as well said it a second time, in a
    second wording, which is the fault this project keeps catching. Both halves
    are asserted: the death is still on the page (dropping it would be worse
    than repeating it), and the retired event chart is not back to say it twice."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
    _, rows = _lives_block(body)
    assert any("Dead by" in r for r in rows), "the death bound has gone"
    # the lives carry the bounds, so the chart's rows are the kin and the
    # offices: a death is never drawn a second time as a bound row
    assert 'data-kind="bound"' not in body, "the death is repeated as a chart row"


def test_nothing_is_dropped_from_the_chart(tmp_path, monkeypatch):
    """The old kin list showed eight and folded the rest; a fold that DROPS
    instead of bounding deletes readings off the page. Every reconstructed life
    is listed, the disclosure's own count is the number actually drawn (it can
    never promise a life it does not show), and they stand in date order so none
    is appended out of place when the disclosure opens."""
    lives = [dict(seq=i, y0=1200 + i * 10, y1=1205 + i * 10,
                  death=f"{1205 + i * 10}-01-01",
                  offices=[{"name": f"Office {i}", "office_slug": f"o{i}", "n": 1}])
             for i in range(8)]
    with _client(_lives_db(tmp_path, lives, "many-lives.db"), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
    block, rows = _lives_block(body)
    assert len(rows) == 8, f"only {len(rows)} of 8 lives drawn"
    # The count it must agree with is the one the CHART itself prints, on its
    # own cards: "life 3 of 8". The deck that used to say "a record that may
    # hold N people" is gone -- the profile states the doubt once, in the flag
    # chip -- so the promise checked here is the one still being made.
    declared = {int(n) for n in re.findall(r"life \d+ of (\d+)", body)}
    assert declared == {len(rows)}, \
        f"the chart promises {declared or 'no'} lives and draws {len(rows)}"
    years = [int(re.search(r'class="band-years">(\d{4})', r).group(1)) for r in rows]
    assert years == sorted(years), f"the lives are out of date order: {years}"


def test_more_parents_than_a_person_can_have_is_shown_as_evidence(
        tmp_path, monkeypatch):
    """"but also fyi parent events are also different? like you can't have 10
    parents haha" -- a count no single person can own is not a fact about a man,
    it is the receipt for the conflation warning. The reconstructed-lives
    disclosure frames the several men as OUR reconstruction (apparatus, not
    biography) and points back to the whole record, which stays reachable."""
    lives = [dict(seq=i, y0=1200 + i * 10, y1=1205 + i * 10,
                  death=f"{1205 + i * 10}-01-01",
                  offices=[{"name": f"Office {i}", "office_slug": f"o{i}", "n": 1}])
             for i in range(8)]
    with _client(_lives_db(tmp_path, lives, "many-men.db"), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
        block, rows = _lives_block(body)
    assert len(rows) == 8, "eight reconstructed men, none folded away"
    note = re.search(r'<p class="note lifetimes-note">(.*?)</p>', body, re.S)
    assert note, "the disaggregation passes without an apparatus note"
    text = " ".join(re.sub(r"<[^>]+>", " ", note.group(1)).split())
    assert "several men" in text, text
    assert "the whole list stays reachable" in text, \
        "the evidence does not point back to the reachable whole record"
    assert "%" not in text, "the count is scored, not counted"


# ── the timeline as the index to the entries ─────────────────────────────────
#
# "can we make it not blue? why do we have a blue overlay on the people pages?"
# and "i also want the ability to click on an entry on hover from the timeline
# / maybe have it highlighted below -- some kind of interactivity".

def test_the_timeline_is_not_painted_in_the_link_blue(tmp_path, monkeypatch):
    """`var(--link)` on the parent and child kinds painted 38 of Hugh le
    Despenser's 55 event rows in the colour that means "clickable" everywhere
    else on this site."""
    css = (pathlib.Path(__file__).resolve().parents[2]
           / "web" / "static" / "css" / "site.css").read_text()
    for rule in re.findall(r"\.lifemark-[a-z]+[^{]*\{[^}]*\}", css):
        assert "var(--link)" not in rule, rule.strip()[:110]


def test_every_mark_names_the_year_it_stands_for(tmp_path, monkeypatch):
    """The coupling is server-rendered: the year is in the HTML -- on the
    timebar ticks, on the entry rows, and on each reconstructed life -- so the
    picture indexes the list without fetching anything and without building an
    index in the browser."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
        profile = c.get("/person/joan-sackville").text
    ink = re.findall(r'class="timebar-tick" data-year="(\d{4})"', body)
    # the entries are on the profile, and its rail carries the same years
    ent = re.findall(r'class="entry-when">(\d{4})', profile)
    _, rows = _lives_block(body)
    lives = [re.search(r'class="band-years">(\d{4})', r).group(1) for r in rows]
    assert ink, "the strip carries no years"
    assert ent, "the entries carry no years"
    assert lives, "the lives carry no years"
    # and they are the same vocabulary, or nothing would ever light up
    assert set(ink) & set(ent), \
        f"strip years {sorted(set(ink))[:5]} never meet entry years {sorted(set(ent))[:5]}"


def test_the_axis_is_continuous_so_silences_show(tmp_path, monkeypatch):
    """Ticks sit at a percent of a fixed axis, one per year that holds
    anything, so a twenty-year silence is twenty years of empty strip --
    without an element per empty year."""
    with _client(_db(tmp_path, TWO_MEN), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
    ticks = re.findall(r'class="timebar-tick" data-year="(\d{4})"[^>]*style="left:([0-9.]+)%', body)
    assert ticks, "no ticks on the plot"
    years = [int(y) for y, _ in ticks]
    lefts = [float(x) for _, x in ticks]
    assert years == sorted(years) and lefts == sorted(lefts)
    assert len(set(years)) == len(years), "a year drawn twice"


def test_a_row_can_light_its_own_years_on_the_one_strip(tmp_path, monkeypatch):
    """A life states its years; the plot's ticks state theirs; script only
    couples them. A life's anchor year is an entry's year by construction, so
    it must exist as a tick."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
    strip = set(re.findall(r'class="timebar-tick" data-year="(\d{4})"', body))
    _, rows = _lives_block(body)
    assert strip and rows
    for row in rows:
        y = re.search(r'class="band-years">(\d{4})', row)
        assert y, "a life names no year, so it can light nothing"
        assert y.group(1) in strip, \
            f"a life points at {y.group(1)}, which the plot does not draw"


def test_it_still_reads_with_no_script(tmp_path, monkeypatch):
    """The site's rule, and the reason this is built on `data-` attributes the
    server writes: with JavaScript off the page is what it always was -- the
    entry list and the reconstructed lives, both in the served HTML."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
        profile = c.get("/person/joan-sackville").text
    assert 'id="entries"' in profile
    assert len(re.findall(r'<li class="entry-row"', profile)) > 0, \
        "the entries are not in the served HTML"
    # the disclosure is a native <details>: closed, but its content is in the
    # document, not held back by a script and a "hidden" attribute
    block, _ = _lives_block(body)
    assert "hidden" not in block[:120], \
        "the reconstructed lives start hidden and wait for script"


def test_a_death_bound_is_stated_somewhere_on_every_record_that_has_one(
        tmp_path, monkeypatch):
    """"you quasi-deleted the death sections i guess?" -- and that was true.

    THE RULE THIS PINS, which is the general one: a bound the corpus holds is
    on the page exactly once -- never twice, and never nowhere. Each
    reconstructed life that carries a death states it a single time, linked to
    the entry it was read from; both halves are asserted, because fixing either
    alone is how this went wrong."""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
    _, rows = _lives_block(body)
    assert rows, "the record carries deaths and the page draws no lives"
    for row in rows:
        said = len(re.findall(r"Dead by \d{4}", row))
        assert said == 1, f"the bound is stated {said} times; once is the rule"
        assert re.search(r'href="/entry/[^"]+"[^>]*>(?:<span>)?Dead by', row), \
            "the death is stated but reaches no entry"


def test_the_timeline_is_inside_the_element_that_pins(tmp_path, monkeypatch):
    """There is exactly one timeline, and it sits in the person body above the
    entries it filters -- checked by position. (The sticky red header the old
    design pinned it to is gone; the strip lives in the page's own flow now.)"""
    with _client(_lives_db(tmp_path, TWO_LIVES), monkeypatch) as c:
        body = c.get("/person/joan-sackville/connections").text
        profile = c.get("/person/joan-sackville").text
    # THE CONNECTIONS PAGE keeps the drag timebar over its ring; the PROFILE
    # has the cluster rail over its entries. One timeline each, and on the
    # profile it stands above the list it filters -- checked by position.
    assert body.count('class="timebar"') == 1, "more than one timeline"
    assert profile.count('class="rail-list"') == 1, "more than one rail"
    art = profile.find('<article class="ms person2 page">')
    rail = profile.find('class="rail"')
    entries = profile.find('id="entries"')
    assert art >= 0, "the page has no person body"
    assert art < rail < entries, \
        "the timeline is not in the person body above its entries"
