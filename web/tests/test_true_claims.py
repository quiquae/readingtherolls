"""What the site states must be true of the corpus it is serving.

One file for the class of defect where a page asserts something the data does
not support: a regnal year no reign reached, a surname that is half a Latin
compound, a filter offered over a column that is empty. Each test names the
claim and the evidence, so a failure says which sentence stopped being true.
"""
from __future__ import annotations

import sqlite3

from web.context import regnal_as_read
from web.people import whole_names


# --- a regnal year the reign never reached -------------------------------

def test_impossible_regnal_year_is_not_offered_as_a_reading():
    # Henry III reigned 57 years; the corpus carries figures up to 99
    assert regnal_as_read("hen3", 99) is None
    assert regnal_as_read("hen3", 57) == 57
    # every reign, not only the long one: Edward V reigned months
    assert regnal_as_read("edw5", 28) is None
    assert regnal_as_read("edw5", 1) == 1
    assert regnal_as_read("ric3", 8) is None


def test_a_readable_regnal_year_is_left_alone():
    assert regnal_as_read("edw2", 12) == 12
    assert regnal_as_read("edw3", 40) == 40
    # nothing to judge
    assert regnal_as_read("edw1", None) is None
    assert regnal_as_read(None, 5) == 5


def test_entry_page_says_the_figure_was_not_read(client, db_path):
    conn = sqlite3.connect(str(db_path))
    before = conn.execute("SELECT regnal_year FROM entries WHERE id = 1").fetchone()[0]
    conn.execute("UPDATE entries SET regnal_year = 88 WHERE id = 1")
    conn.commit()
    try:
        body = client.get("/entry/patent-edw1-vol1-1").text
        assert "Regnal year 88" not in body
        assert "Regnal year not read" in body
    finally:
        conn.execute("UPDATE entries SET regnal_year = ? WHERE id = 1", (before,))
        conn.commit()
        conn.close()



def test_a_regnal_year_counted_from_the_date_says_so(client, db_path):
    # etl.regnalfromdate writes the year a confident date falls in where the
    # record states none, and marks it: the page must not print it as read
    conn = sqlite3.connect(str(db_path))
    before = conn.execute("SELECT regnal_year, regnal_year_from_date"
                          " FROM entries WHERE id = 1").fetchone()
    try:
        conn.execute("UPDATE entries SET regnal_year = 5,"
                     " regnal_year_from_date = 1 WHERE id = 1")
        conn.commit()
        body = client.get("/entry/patent-edw1-vol1-1").text
        assert "regnal year 5, from the date</div>" in body
        conn.execute("UPDATE entries SET regnal_year_from_date = NULL"
                     " WHERE id = 1")
        conn.commit()
        body = client.get("/entry/patent-edw1-vol1-1").text
        assert "regnal year 5</div>" in body
        assert ", from the date</div>" not in body
    finally:
        conn.execute("UPDATE entries SET regnal_year = ?,"
                     " regnal_year_from_date = ? WHERE id = 1", before)
        conn.commit()
        conn.close()

def test_a_regnal_year_from_the_entries_either_side_says_so(client, db_path):
    # etl.regnalbetween writes the year the rows printed either side state,
    # for an entry with no date, marked 2: never "from the date"
    conn = sqlite3.connect(str(db_path))
    before = conn.execute("SELECT regnal_year, regnal_year_from_date"
                          " FROM entries WHERE id = 1").fetchone()
    try:
        conn.execute("UPDATE entries SET regnal_year = 5,"
                     " regnal_year_from_date = 2 WHERE id = 1")
        conn.commit()
        body = client.get("/entry/patent-edw1-vol1-1").text
        assert "regnal year 5, from the entries either side</div>" in body
        assert ", from the date</div>" not in body
    finally:
        conn.execute("UPDATE entries SET regnal_year = ?,"
                     " regnal_year_from_date = ? WHERE id = 1", before)
        conn.commit()
        conn.close()


def test_a_year_from_either_side_beside_an_uncertain_date_says_so(client,
                                                                  db_path):
    # since 2026-12-10 the between pass also asks a row whose full date is
    # graded uncertain: its tooltip must not say no date was read
    conn = sqlite3.connect(str(db_path))
    before = conn.execute("SELECT regnal_year, regnal_year_from_date,"
                          " entry_date, date_confidence"
                          " FROM entries WHERE id = 1").fetchone()
    try:
        conn.execute("UPDATE entries SET regnal_year = 5,"
                     " regnal_year_from_date = 2, entry_date = '1277-03-01',"
                     " date_confidence = 'uncertain' WHERE id = 1")
        conn.commit()
        body = client.get("/entry/patent-edw1-vol1-1").text
        assert "regnal year 5, from the entries either side</div>" in body
        assert "The date above is marked uncertain" in body
        assert "no full date of the record&#39;s own" not in body
        assert "no full date of the record's own" not in body
    finally:
        conn.execute("UPDATE entries SET regnal_year = ?,"
                     " regnal_year_from_date = ?, entry_date = ?,"
                     " date_confidence = ? WHERE id = 1", before)
        conn.commit()
        conn.close()


def test_csv_export_withholds_an_impossible_figure(client, db_path):
    conn = sqlite3.connect(str(db_path))
    before = conn.execute("SELECT regnal_year FROM entries WHERE id = 1").fetchone()[0]
    conn.execute("UPDATE entries SET regnal_year = 88 WHERE id = 1")
    conn.commit()
    try:
        rows = client.get("/search/export.csv?q=protection").text.splitlines()
        assert not any(",88," in r for r in rows)
    finally:
        conn.execute("UPDATE entries SET regnal_year = ? WHERE id = 1", (before,))
        conn.commit()
        conn.close()


# --- half a Latin compound is not a surname ------------------------------

def _fixture_with_a_half_named_man(path):
    """Roger, enrolled without the tail of his compound, as the corpus has him."""
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("INSERT INTO persons (id, slug, canonical_name, display_name,"
                 " status, entry_count, forename, surname, surname_key)"
                 " VALUES (900, 'roger-de-mortuo', 'Roger de Mortuo',"
                 " 'Roger de Mortuo', 'candidate', 40, 'Roger', 'Mortuo', 'mort')")
    conn.execute("INSERT INTO persons (id, slug, canonical_name, display_name,"
                 " status, entry_count, forename, surname, surname_key)"
                 " VALUES (901, 'joan-de-mortuo-mari', 'Joan de Mortuo Mari',"
                 " 'Joan de Mortimer', 'candidate', 9, 'Joan', 'Mortuo Mari',"
                 " 'mortmr')")
    # a man of another name whom a family label had restyled in Latin
    conn.execute("INSERT INTO persons (id, slug, canonical_name, display_name,"
                 " status, entry_count, forename, surname, surname_key)"
                 " VALUES (902, 'geoffrey-mouryate', 'Geoffrey Mouryate',"
                 " 'Geoffrey Mortuo', 'candidate', 1, 'Geoffrey', 'Mouryate',"
                 " 'mort')")
    conn.executemany("INSERT INTO person_variants (person_id, variant_name,"
                     " frequency) VALUES (?, ?, ?)",
                     [(900, "Roger de Mortuo Mari", 350), (900, "Roger de Mortuo", 10),
                      (901, "Joan de Mortuo Mari", 9),
                      (902, "Geoffrey Mouryate", 1)])
    conn.execute("CREATE TABLE IF NOT EXISTS family_labels (surname_key TEXT"
                 " PRIMARY KEY, label TEXT NOT NULL, votes INTEGER NOT NULL,"
                 " source TEXT NOT NULL)")
    conn.executemany("INSERT OR REPLACE INTO family_labels VALUES (?,?,?,?)",
                     [("mort", "Mortuo", 26, "printed-index"),
                      ("mortmr", "Mortimer", 70, "printed-index")])
    conn.commit()
    return conn


def test_a_bare_latin_head_is_not_shown_as_a_surname(db_path, tmp_path):
    import shutil
    p = tmp_path / "names.db"
    shutil.copy(db_path, p)
    conn = _fixture_with_a_half_named_man(p)
    try:
        w = whole_names(conn)
        # the whole compound is in his own spellings, and it keys to the family
        # the printed indexes call Mortimer
        assert w["people"][900] == "Roger de Mortimer"
        assert w["families"]["mort"] == "Mortimer"
        # a man whose spellings never write the compound keeps his own name
        assert w["people"][902] == "Geoffrey Mouryate"
        assert w["names"]["Roger de Mortuo"] == "Roger de Mortimer"
    finally:
        conn.close()


def test_a_whole_name_is_left_alone(db_path, tmp_path):
    import shutil
    p = tmp_path / "names2.db"
    shutil.copy(db_path, p)
    conn = _fixture_with_a_half_named_man(p)
    try:
        w = whole_names(conn)
        assert 901 not in w["people"], "Joan already reads as the editors write her"
        assert "Joan de Mortimer" not in w["names"]
    finally:
        conn.close()


# --- a control that can match nothing -------------------------------------

def test_a_dead_filter_says_so_instead_of_blaming_the_query(client):
    """The fixture holds patent and close rolls only. Live, the standing case
    is conf=exact: every date in the served corpus is reconstructed, and the
    value survives in links and bookmarks after the menu stopped offering it."""
    body = client.get("/search?roll=fine&q=protection").text
    assert "matches nothing here" in body
    assert "Try fewer words" not in body
    assert "patent" in body                       # what the corpus does hold


def test_a_live_filter_still_filters(client):
    body = client.get("/search?roll=patent").text
    assert "matches nothing here" not in body


def test_an_ordinary_empty_search_still_offers_the_usual_advice(client):
    body = client.get("/search?q=zzzznotaword").text
    assert "Try fewer words" in body


def test_the_verified_badge_is_advertised_by_a_real_count(client, db_path):
    conn = sqlite3.connect(str(db_path))
    n = conn.execute("SELECT COUNT(*) FROM persons WHERE status='confirmed'"
                     ).fetchone()[0]
    conn.close()
    body = client.get("/people").text
    assert ("none has yet been checked by hand" in body) == (n == 0)


# --- the editors' own duplicate markers -----------------------------------

def test_a_marked_entry_says_what_the_editors_said(client, db_path):
    conn = sqlite3.connect(str(db_path))
    before = conn.execute("SELECT entry_text FROM entries WHERE id = 2"
                          ).fetchone()[0]
    conn.execute("UPDATE entries SET entry_text = ? WHERE id = 2",
                 (before + " Vacated because otherwise below.",))
    conn.commit()
    try:
        body = client.get("/entry/patent-edw1-vol1-2").text
        assert "Editors" in body and "vacated because otherwise" in body
        assert "again on this roll" in body
    finally:
        conn.execute("UPDATE entries SET entry_text = ? WHERE id = 2", (before,))
        conn.commit()
        conn.close()


def test_a_note_segmented_alone_is_not_shown_as_an_act(client, db_path):
    conn = sqlite3.connect(str(db_path))
    before = conn.execute("SELECT entry_text FROM entries WHERE id = 2"
                          ).fetchone()[0]
    conn.execute("UPDATE entries SET entry_text = 'Vacated because otherwise"
                 " below.' WHERE id = 2")
    conn.commit()
    try:
        body = client.get("/entry/patent-edw1-vol1-2").text
        assert "not an act of the chancery" in body
        assert 'href="/entry/patent-edw1-vol1-1"' in body
    finally:
        conn.execute("UPDATE entries SET entry_text = ? WHERE id = 2", (before,))
        conn.commit()
        conn.close()


# --- a date no reign here could have enrolled -----------------------------

def test_a_misread_end_is_dropped_not_printed():
    from web.analytics import readable_span
    span = (1216, 1509)
    assert readable_span("1025-07-02", "1330-08-08", span) == (None, "1330-08-08", 1)
    assert readable_span("1290-01-01", "1295-01-01", span) == \
        ("1290-01-01", "1295-01-01", 0)
    assert readable_span("1025-01-01", "1597-01-01", span) == (None, None, 2)
    # no reigns to measure against: nothing is dropped on a guess
    assert readable_span("1025-01-01", None, None) == ("1025-01-01", None, 0)


def test_a_decade_run_adds_up_to_the_record():
    """A reader who adds the decades up must reach the total on the page.

    The person page's decade index used to be read off the person-splitter's
    stored evidence, which aged with the corpus: Hugh le Despenser's run summed
    to 3,733 above a counts bar reading 3,032. Nothing is dropped to make it
    balance either, so the two residues are named and counted.
    """
    from web.analytics import decade_index
    series = [{"key": 1290, "n": 5}, {"key": 1300, "n": 12}, {"key": 1320, "n": 3}]
    ix = decade_index(series, total=25, span=(1199, 1509))
    assert [r["decade"] for r in ix["rows"]] == [1290, 1300, 1320]
    assert ix["dated"] == 20 and ix["unreadable"] == 0 and ix["undated"] == 5
    assert ix["dated"] + ix["unreadable"] + ix["undated"] == ix["total"] == 25


def test_a_misread_year_is_not_set_in_the_run_of_decades():
    """A year outside every reign in the corpus is an OCR slip, not a decade a
    man lived in, and "1050s" among his decades is that slip made into a claim
    about him. It is counted and named instead of deleted: this project marks a
    doubtful reading, it does not drop one."""
    from web.analytics import decade_index
    series = [{"key": 1050, "n": 1}, {"key": 1300, "n": 8}, {"key": 1520, "n": 2}]
    ix = decade_index(series, total=11, span=(1199, 1509))
    assert [r["decade"] for r in ix["rows"]] == [1300]
    assert ix["unreadable"] == 3 and ix["undated"] == 0
    assert ix["dated"] + ix["unreadable"] + ix["undated"] == ix["total"]
    # the 1190s hold 1199, which IS inside the first reign, so that decade
    # stands even though most of it falls before the corpus begins
    edge = decade_index([{"key": 1190, "n": 4}], total=4, span=(1199, 1509))
    assert [r["decade"] for r in edge["rows"]] == [1190]
    # with no reigns to measure against, nothing is judged unreadable
    blind = decade_index(series, total=11, span=None)
    assert blind["unreadable"] == 0 and len(blind["rows"]) == 3


def test_the_silence_is_measured_over_the_decades_that_are_shown():
    """The gap the old histogram was drawn to show, in words, over the same
    rows the page sets: a decade dropped as unreadable cannot open or close
    a silence it was never part of."""
    from web.analytics import decade_index
    ix = decade_index([{"key": 1250, "n": 2}, {"key": 1330, "n": 3}],
                      total=5, span=(1199, 1509))
    assert ix["silence"] == {"from": 1250, "to": 1330, "years": 80}
    # two adjacent decades are not a silence
    near = decade_index([{"key": 1250, "n": 2}, {"key": 1260, "n": 3}],
                        total=5, span=(1199, 1509))
    assert near["silence"] is None
    # a misread 1050 does not become the far side of an imaginary 250-year gap
    slip = decade_index([{"key": 1050, "n": 1}, {"key": 1300, "n": 4}],
                        total=5, span=(1199, 1509))
    assert slip["silence"] is None


def test_reign_span_comes_from_the_reigns(client, db_path):
    from web.analytics import reign_span
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        lo, hi = reign_span(conn)
        rows = conn.execute("SELECT MIN(reign_start) a, MAX(reign_end) b"
                            " FROM monarchs").fetchone()
        assert (lo, hi) == (int(rows["a"][:4]), int(rows["b"][:4]))
    finally:
        conn.close()


def test_the_corpus_counts_what_it_serves_beyond_what_it_quotes(db_path, tmp_path):
    """The quoted span is the defensible one; the corpus hands out more than
    that, and saying nothing about the difference was its own untruth."""
    import shutil
    from web.context import _served_span
    p = tmp_path / "served.db"
    shutil.copy(db_path, p)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    try:
        assert _served_span(conn)["n_outside_reign"] == 0
        # one entry dated centuries before the reign it is filed under
        conn.execute("UPDATE entries SET entry_date = '1025-07-02',"
                     " date_confidence = 'uncertain' WHERE id = 3")
        conn.commit()
        got = _served_span(conn)
        assert got["n_outside_reign"] == 1
        assert got["date_min_served"][:4] == "1025"
        assert got["outside_by_series"][0]["n"] == 1
    finally:
        conn.close()


def test_the_coverage_page_shows_that_count(client):
    body = client.get("/coverage").text
    # the fixture holds no out-of-reign date, so the block has nothing to say
    assert "could not have enrolled" not in body


# --- two rows of chips that are not the same kind of claim -----------------
# The site shows an entry a row of Themes and a row of printed index headings.
# They look alike and they are made two different ways: a theme is eleven
# hand written word lists run over the entry text, and a printed heading is
# the editors' own, attached to every entry standing on a page they cited.
# Neither had a marker of any kind, in a project whose design direction says
# every probabilistic claim carries one of three.

def test_the_keyword_buckets_are_gone_from_an_entry(client):
    """The eight themes were ours, not a source's, and the chip restated its
    own label ("Land & property - lands"). They remain a search filter; they
    are no longer offered as what an entry is about."""
    page = client.get("/entry/patent-edw1-vol1-3").text
    assert "/search?theme=" not in page
    for label in ("Land & property", "Church & religion", "Crime & violence"):
        assert label not in page


def test_an_entry_tag_is_the_editors_own_word(client):
    """Specificity is the point: the reader gets the headword the volume's
    editor wrote, not a bucket we chose."""
    page = client.get("/entry/patent-edw1-vol1-3").text
    if "The editors filed this under" in page:
        assert "/search?tag=" in page
        assert "Every entry the editors filed under" in page


def test_a_row_of_index_tags_carries_no_badge_at_all(client):
    """"what do some of these wordy tags mean eg. their page, this entry?" ...
    "get rid of them".

    The row used to carry one evidence badge reading "their page, this entry"
    or "filed by the page" -- five words of apparatus about a citation,
    standing in front of the headings it qualified, that the owner could not
    read. The distinction it drew is real and is kept on the tooltip of the
    label it was qualifying; what must not come back is a badge competing with
    the chips."""
    page = client.get("/entry/patent-edw1-vol1-3").text
    if "The editors filed this under" in page:
        near = page[page.index("The editors filed this under"):][:400]
        assert "badge-" not in near, "the evidence badge is back on the tag row"
        for gone in ("filed by the page", "their page, this entry"):
            assert gone not in near, f"{gone!r} is back on the tag row"


def test_the_printed_index_claim_is_about_a_page_not_an_entry(client):
    """The editors filed a PAGE, and a printed page carries several entries,
    so a heading on an entry may have been earned by its neighbour. Saying
    the editors filed the entry credits them with a precision they never
    claimed.

    The claim moved off a badge and onto the label's tooltip, so what is
    checked is that the SITE still says it -- on /help in prose, and on the
    entry page where a reader meets the headings."""
    page = client.get("/help").text
    assert "may have been earned by its neighbour" in page
    entry = client.get("/entry/patent-edw1-vol1-3").text
    if "The editors filed this under" in entry:
        assert "earned by a neighbour" in entry or "holds one entry" in entry, \
            "the entry page no longer says whose page the heading was filed on"
    about = client.get("/about").text
    assert "They indexed a page, not an entry" in about
    # and the old overclaim is gone from both
    for text in (page, about):
        assert "the entries the editors filed under them" not in text


def test_help_does_not_run_the_two_layers_together(client):
    """They were one bullet, and being one bullet is what made them look like
    one thing."""
    page = client.get("/help").text
    assert "Themes</strong> are this site's own reading, not the editors'" \
        in page
    assert "Printed index headings</strong> are the editors' own subject" in page
    assert "Neither of these has been read by a person" in page


def test_the_whole_compound_is_replaced_by_the_family_name(db_path, tmp_path):
    """etl.people's restorer leaves "Roger de Mortuo Mari", which is the form
    the owner has asked about three times. The compound keys where the
    vernacular keys, so the family's own printed-index name is available."""
    import shutil
    p = tmp_path / "names3.db"
    shutil.copy(db_path, p)
    conn = _fixture_with_a_half_named_man(p)
    try:
        conn.execute("UPDATE persons SET display_name = 'Roger de Mortuo Mari'"
                     " WHERE id = 900")
        conn.commit()
        w = whole_names(conn)
        assert w["people"][900] == "Roger de Mortimer"
        assert w["names"]["Roger de Mortuo Mari"] == "Roger de Mortimer"
    finally:
        conn.close()
