"""The relationship map: one edge per pair, and the right person's death.

Two defects are what this page was built to fix, and they are what is pinned
here, because both of them read as correct code and only look wrong on a page.

ONE ROW PER ENTRY IS NOT ONE RELATIONSHIP. `person_relationships` writes a row
for every entry a clause is read out of, so Joan de Sakeville's single marriage
is twenty rows, and 44,676 of the corpus's 44,969 pairs carry more than one.
The old page drew a line per row.

A WIFE'S `death` IS HER HUSBAND'S. "late the wife of X" is filed under both
parties with `event_type='death'`, and it is X who died: 17,597 wife rows
against 17,851 husband rows, one clause counted from both ends. So no edge on
this page is labelled with an event at all.

AND TWO MORE, ADDED WHEN THE MAP WAS MADE MOVABLE.

A RELATIONSHIP HAS A SPAN, NOT A COUNT. "wife of, 18" says how much evidence
there is and nothing about the marriage; "wife of, 1316 to 1349" is a marriage
of thirty years. The year is the year of the ENTRY that attests the tie, so it
is a date the tie was true BY, never the date it began.

A RECORD IS CUT WHERE THE ROLLS BURY A MAN. `etl.life_events.lifetimes` does
that, and this page is not allowed to do it a second way: the bands it returns
become a strip of year windows under the drawing. What is pinned here is that
taking a band takes the man -- Roger le Poer's two wives are one each side of
his death, never both at once -- and that nothing is deleted by it: the whole
record stays one click away and both men keep their entries.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from web import circle as circlelib
from web.tests.conftest import TEST_SECRET

REPO = Path(__file__).resolve().parents[2]
SCHEMA = REPO / "db" / "schema_sqlite.sql"

JOAN, ANDREW, HUGH, ALINE, ALONE, ELEANOR = 1, 2, 3, 4, 5, 6
# A man the rolls bury and then name alive with a DIFFERENT wife: two men under
# one record, and the only thing that separates them is her name.
ROGER, ALICE, BEATRICE = 7, 8, 9
DIED, REMARRIED = 900, 901          # the two entries that cut him, and their ids
# More stated relatives than the ring can label, so the overflow is exercised.
CROWD = circlelib.CAPACITY + 6


def build_corpus(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(SCHEMA.read_text())
    from etl.people import ensure_schema
    ensure_schema(conn)
    c = conn.cursor()
    c.execute("INSERT INTO monarchs (id, short_code, name, reign_start,"
              " reign_end) VALUES (1, 'edw2', 'Edward II', 1307, 1327)")
    c.execute("INSERT INTO roll_types (id, code, name)"
              " VALUES (1, 'patent', 'Patent Rolls')")
    c.execute("INSERT INTO volumes (id, roll_type_id, monarch_id, volume_code,"
              " title) VALUES (1, 1, 1, 'patent/vol1', 'Calendar, vol. I')")
    n_entries = 40 + CROWD
    for eid in range(1, n_entries + 1):
        c.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id,"
            " monarch_id, source, source_url, entry_date, date_confidence,"
            " year, month, entry_text, entry_order, primary_type) VALUES"
            " (?, ?, 1, 1, 1, 'ref', ?, ?, 'exact', ?, 3, ?, ?, 'grant')",
            (eid, f"patent-e{eid}", f"https://example.invalid/e{eid}",
             f"{1300 + (eid % 20)}-03-04", 1300 + (eid % 20),
             "Joan late the wife of Andrew de Sakevill.", eid))

    def person(pid, slug, name, forename, surname, n=4):
        c.execute("INSERT INTO persons (id, slug, canonical_name, display_name,"
                  " status, entry_count, forename, surname, surname_key)"
                  " VALUES (?, ?, ?, ?, 'candidate', ?, ?, ?, ?)",
                  (pid, slug, name, name, n, forename, surname,
                   (surname or "").lower()))

    person(JOAN, "joan-de-sakeville", "Joan de Sakeville", "Joan", "Sakeville")
    person(ANDREW, "andrew-de-sackville", "Andrew de Sackville", "Andrew",
           "Sackville")
    person(HUGH, "hugh-le-despenser", "Hugh le Despenser", "Hugh", "Despenser",
           n=CROWD)
    person(ALINE, "aline-basset", "Aline Basset", "Aline", "Basset")
    # Named in an entry, related to nobody: the empty map has to be composed.
    person(ALONE, "reginald-de-suff", "Reginald de Suff", "Reginald", "Suff", 1)
    c.execute("INSERT INTO entry_persons (entry_id, person_id, confidence,"
              " method) VALUES (1, ?, 0.9, 'exact_string')", (ALONE,))

    def rel(pid, role, other, name, eid, event=None, unc=0):
        c.execute("INSERT INTO person_relationships (person_id, role,"
                  " related_name, related_person_id, entry_id, event_type,"
                  " confidence, uncertain, inferred)"
                  " VALUES (?, ?, ?, ?, ?, ?, 0.7, ?, 0)",
                  (pid, role, name, other, eid, event, unc))

    # ONE marriage, twelve entries of it, recorded from both ends, and the
    # 'death' on it is Andrew's. Plus two entries misread as a parentage: kept,
    # because a second reading is evidence about the extraction and deleting it
    # would hide it from the only people who could correct it.
    for eid in range(1, 13):
        rel(JOAN, "wife", ANDREW, "Andrew de Sakevill", eid, "death")
        rel(ANDREW, "husband", JOAN, "Joan de Sakevill", eid, "death")
    for eid in (13, 14):
        rel(JOAN, "wife", ANDREW, "Andrew de Sakevill", eid, "marriage")
        rel(ANDREW, "husband", JOAN, "Joan de Sakevill", eid, "marriage")
    for eid in (15, 16):
        rel(JOAN, "father", ANDREW, "Andrew Sakevylle", eid, "inheritance")
        rel(ANDREW, "son", JOAN, "Joan Sakevylle", eid, "inheritance")
    # The bands of a record are buckets of its own DATED entries, so the two of
    # them have to be in the entries that name them.
    for eid in range(1, 17):
        for pid in (JOAN, ANDREW):
            c.execute("INSERT INTO entry_persons (entry_id, person_id,"
                      " confidence, method) VALUES (?, ?, 0.9, 'exact_string')",
                      (eid, pid))
    # A woman the mirror writer calls her son's "father": the trap that this
    # page must not print. Hugh's own row is the one the rolls state.
    rel(HUGH, "son", ALINE, "Aline Basset", 17)
    rel(ALINE, "father", HUGH, "Hugh le Despenser", 17)
    # A marriage as well, so the page has two kinds to tell apart.
    person(ELEANOR, "eleanor-le-despenser", "Eleanor le Despenser", "Eleanor",
           "Despenser")
    rel(HUGH, "husband", ELEANOR, "Eleanor le Despenser", 17, "marriage")
    # ...and more children than the ring can hold.
    for i in range(CROWD):
        kid = 100 + i
        person(kid, f"kid-{i}", f"Child {i} le Despenser", f"Child{i}",
               "Despenser", 1)
        rel(HUGH, "father", kid, f"Child {i} le Despenser", 18 + i,
            "inheritance", unc=1 if i % 2 else 0)
    # ONE RECORD, TWO MEN. Roger is buried in 1305 with Alice his widow, and
    # named alive in 1320 with Beatrice his wife. A man attested dead is not
    # marrying fifteen years later, so that pair is two men -- and it is the
    # WOMAN'S NAME that says so: the same clause with Alice on both sides would
    # be his estate being wound up, which cuts nothing.
    for eid, when in ((DIED, "1305-06-01"), (REMARRIED, "1320-06-01")):
        c.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id,"
            " monarch_id, source, source_url, entry_date, date_confidence,"
            " year, month, entry_text, entry_order, primary_type) VALUES"
            " (?, ?, 1, 1, 1, 'ref', ?, ?, 'exact', ?, 6, ?, ?, 'grant')",
            (eid, f"patent-e{eid}", f"https://example.invalid/e{eid}", when,
             int(when[:4]), "Roger le Poer.", eid))
    person(ROGER, "roger-le-poer", "Roger le Poer", "Roger", "Poer", 2)
    person(ALICE, "alice-le-poer", "Alice le Poer", "Alice", "Poer")
    person(BEATRICE, "beatrice-le-poer", "Beatrice le Poer", "Beatrice", "Poer")
    rel(ROGER, "husband", ALICE, "Alice le Poer", DIED, "death")
    rel(ALICE, "wife", ROGER, "Roger le Poer", DIED, "death")
    rel(ROGER, "husband", BEATRICE, "Beatrice le Poer", REMARRIED, "marriage")
    rel(BEATRICE, "wife", ROGER, "Roger le Poer", REMARRIED, "marriage")
    # The bands are buckets of the record's own dated entries, so it must have
    # some on each side of the cut.
    for eid in (DIED, REMARRIED):
        c.execute("INSERT INTO entry_persons (entry_id, person_id, confidence,"
                  " method) VALUES (?, ?, 0.9, 'exact_string')", (eid, ROGER))
    for k, v in (("build_date", "2026-08-11"), ("corpus", "fixture")):
        c.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (k, v))
    conn.commit()
    conn.close()


@pytest.fixture(scope="module")
def corpus(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("circle") / "corpus.db"
    build_corpus(p)
    return p


@pytest.fixture()
def client(corpus, monkeypatch, tmp_path):
    monkeypatch.setenv("ROLLS_DB", str(corpus))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    # No edge set: the stated half of the map must stand on its own, which is
    # the case the old page got wrong (Joan's read "0 connections" while the
    # rolls named her husband twenty times).
    monkeypatch.setenv("NETWORK_DB", str(tmp_path / "absent.db"))
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def nodes(html: str) -> list[str]:
    """The name on every node drawn. Not the centre, which is not a node."""
    return re.findall(r'class="tcard-name" href="/person/[^"]+/connections"'
                      r'[^>]*>([^<]+)</a>', html)


def notes(html: str) -> list[str]:
    """The evidence line on every card: years and the count behind the tie."""
    out = re.findall(r'class="tcard-src" href="/person/[^"]+/entries[^"]*"'
                     r'[^>]*>(.*?)</a>', html, re.S)
    return [re.sub(r"<[^>]+>|\s+", " ", x).strip() for x in out]

def bands(html: str) -> list[tuple[str, str]]:
    """(href, hover) for every band of a record's life on the strip."""
    return [(m[0].replace("&amp;", "&"), m[1]) for m in re.findall(
        r'<a class="cm-band[^"]*" href="([^"]+)" title="([^"]+)"', html)]


# ------------------------------------------------------------------ the trap

def test_twelve_rows_of_one_marriage_draw_one_edge(client):
    body = client.get("/person/joan-de-sakeville/connections").text
    drawn = [n for n in nodes(body) if "Andrew" in n]
    assert len(drawn) == 1, f"one marriage, one card, got {drawn}"


def test_the_edge_carries_its_years_and_how_many_entries_are_behind_it(client):
    """The rows do not vanish, they become the evidence: 14 entries state the
    marriage (12 from "late the wife of", 2 from a marriage clause), and they
    run from 1301 to 1314.

    THE SPAN IS THE FACT, not a first attestation. The owner: "we need YEARS
    not just # entries". A span is what shows a marriage lasting thirty years
    and what tells two men of one name apart; a single date would show
    neither, and printed on its own would read as a wedding date, which is
    what no entry in this corpus records."""
    body = client.get("/person/joan-de-sakeville/connections").text
    # The card splits the claim from its evidence: the word on one line, the
    # span and the count on the line that opens the entries behind them.
    assert "wife of" in body
    assert any("1301 to 1314" in n and "14 entries" in n for n in notes(body)), \
        notes(body)


def test_no_edge_is_labelled_with_a_death(client):
    """"late the wife of Andrew" is Andrew's death. The map labels the
    relationship and leaves the event to the pages that can say whose it is."""
    body = client.get("/person/joan-de-sakeville/connections").text
    # SCOPED TO THE MAP. The life chart moved onto this page on 2026-09-17 and
    # it names deaths on purpose -- "Dead by 1296", against the entry that
    # states it, which is the one place on the site that can say whose death
    # it is. The rule was always about what an EDGE is labelled with.
    tree = re.sub(r'<section class="lives.*?</section>', "", body, flags=re.S)
    assert "death" not in tree.lower()
    assert "wife of" in tree


def test_a_second_reading_is_kept_and_links_to_its_entry(client):
    body = client.get("/person/joan-de-sakeville/connections").text
    assert re.search(r'Also read as.*?<a href="/entry/patent-e1[56]">'
                     r'father of Andrew', body, re.S), \
        "the misreading is kept, and it names the entry it was read out of"


# ------------------------------------------------------- direction and words

def test_the_word_is_the_one_this_person_own_row_uses(client):
    """Hugh's row says he is the SON of Aline Basset. The mirror row under her
    calls her his "father", because etl.people writes reciprocals with
    _RECIP.get(role, role) and that map sends son to father whatever the sex.
    Reversing is how a woman ends up labelled somebody's father."""
    body = client.get("/person/hugh-le-despenser/connections?kind=family").text
    assert "son of" in body
    assert "father of Aline" not in body
    # The card reads as the clause: the word, then the name completing it.
    aline = re.search(r'class="tcard-word">([^<]+)</span>\s*'
                      r'<a class="tcard-name"[^>]*>Aline Basset</a>', body)
    assert aline and aline.group(1).strip().startswith("son of"), aline


def test_no_confidence_number_ever_reaches_the_page(client):
    """`person_relationships.confidence` is a float. Three words, no scores."""
    for url in ("/person/joan-de-sakeville/connections",
                "/person/hugh-le-despenser/connections",
                "/people/connections"):
        body = client.get(url).text
        main = re.search(r"<main.*?</main>", body, re.S).group(0)
        # The words a reader can see, with the geometry stripped out: SVG is
        # full of honest decimals and none of them is a confidence.
        seen = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", main))
        assert not re.search(r"\b0\.\d+\b", seen), (url, seen[:400])
        for fourth in ("low confidence", "likely", "probable",
                       "possible match", "probably"):
            assert fourth not in seen.lower(), (url, fourth)


def test_a_doubtful_reading_says_so_in_the_projects_word(client):
    """A tie whose reading was flagged carries the third word ON the card, as
    the badge every other doubtful claim on the site wears."""
    body = client.get("/person/hugh-le-despenser/connections?kind=family").text
    cards = re.findall(r'<li class="tcard[^"]*is-uncertain[^"]*">(.*?)</li>',
                       body, re.S)
    assert cards, "no card carries the uncertain mark"
    assert any("badge-uncertain" in c for c in cards)


def test_the_kinds_are_separable_and_each_chip_counts_its_own(client):
    body = client.get("/person/joan-de-sakeville/connections").text
    assert "?kind=marriage" not in body, \
        "one kind is not a choice, so no chips are offered"
    hugh = client.get("/person/hugh-le-despenser/connections").text
    # A GENERATION IS NOT A HEAP. "different kinds of connections at the very
    # least should be organized differently eg. parent of/child of/wisfe -->
    # different categories of relationship!!!!" -- one "Family" chip put this
    # man's father, his sons and his brother-in-law behind the same word,
    # while `etl.kinwords` had already decided which side of him each role
    # sits on and the page threw that away.
    assert "?kind=parents" in hugh and "?kind=children" in hugh
    assert "?kind=family" not in hugh, "the old one-heap chip is still offered"
    only = client.get("/person/hugh-le-despenser/connections?kind=marriage").text
    assert nodes(only) == ["Eleanor le Despenser"]


def test_the_stated_chips_partition_the_stated_ties(client):
    """Cutting one chip into three must not lose or double-count anybody.

    Married + parents + children + other kin has to come to exactly the number
    of stated ties, or somebody is behind two chips, or behind none -- and a
    person reachable through no chip is the silent-truncation fault wearing a
    different hat."""
    import sqlite3
    from web import circle as C
    conn = sqlite3.connect(str(client.app.state.settings.db_path))
    conn.row_factory = sqlite3.Row
    pid = conn.execute("SELECT id FROM persons WHERE slug='hugh-le-despenser'"
                       ).fetchone()["id"]
    d = C.circle(conn, None, pid)
    stated_chips = sum(d["counts"][k] for k in (C.MARRIAGE, C.PARENTS,
                                                C.CHILDREN, C.KIN))
    assert stated_chips == d["stated"], (
        f"{stated_chips} across the chips against {d['stated']} stated ties")
    conn.close()


def test_an_old_family_link_still_answers_with_the_family(client):
    """?kind=family is bookmarked and linked. It is no longer a chip, but a
    link that used to show the kin must not silently start showing everyone.

    Asserted against the three chips it was cut into rather than against the
    unfiltered page, because that page is capped by the ring's capacity and so
    is a different question."""
    import sqlite3
    from web import circle as C
    conn = sqlite3.connect(str(client.app.state.settings.db_path))
    conn.row_factory = sqlite3.Row
    pid = conn.execute("SELECT id FROM persons WHERE slug='hugh-le-despenser'"
                       ).fetchone()["id"]
    fam = C.circle(conn, None, pid, kind=C.FAMILY)
    d = C.circle(conn, None, pid)
    conn.close()
    assert fam["held"] == sum(d["counts"][k] for k in (C.PARENTS, C.CHILDREN,
                                                       C.KIN)), \
        "the old family link no longer answers with the same people"
    assert client.get(
        "/person/hugh-le-despenser/connections?kind=family").status_code == 200


def test_a_person_with_nobody_still_draws_a_composed_page(client):
    r = client.get("/person/reginald-de-suff/connections")
    assert r.status_code == 200
    assert "No other person is named with this one." in r.text
    # The page still names the person in its own heading, so it is a page
    # about nobody's kin rather than a blank where a picture goes.
    assert re.search(r"<h1>[^<]*Reginald", r.text)
    assert nodes(r.text) == []


def test_labels_never_sit_on_top_of_one_another(client):
    """The ring bunches at its sides, so the labels are slid apart. Two names
    9px apart is what a hairball is made of."""
    body = client.get("/person/hugh-le-despenser/connections").text
    for anchor in ("start", "end"):
        ys = sorted(float(m) for m in re.findall(
            rf'x="[-\d.]+" y="([-\d.]+)"\s*\n?\s*text-anchor="{anchor}"'
            rf' class="cm-name"', body))
        gaps = [b - a for a, b in zip(ys, ys[1:])]
        assert all(g >= circlelib.LABEL_PITCH - 0.5 for g in gaps), gaps


# ------------------------------------------------------------- the way in

def test_the_corpus_page_leads_to_the_maps(client):
    body = client.get("/people/connections").text
    assert 'href="/person/hugh-le-despenser/connections"' in body
    assert 'action="/people/connections"' in body, "a type-in, not a dropdown"


# --------------------------------------- the lives one record can hold

def test_a_death_cuts_the_record_and_the_bands_become_the_control(client):
    """Roger is buried in 1305 and named alive in 1320 with another woman, so
    the record holds two men and the strip offers one band each."""
    body = client.get("/person/roger-le-poer/connections").text
    got = bands(body)
    assert len(got) == 2, got
    assert "dead by 1305" in got[0][1]
    assert "2 men of this name" in re.sub(r"\s+", " ", body)


def test_taking_a_band_takes_the_man_who_lived_in_it(client):
    """The owner's own reasoning: "it's unlikely that a marriage is with the
    dead guy". A wife attested fifteen years after the burial belongs to the
    second man, and each band draws only its own."""
    body = client.get("/person/roger-le-poer/connections").text
    assert set(nodes(body)) == {"Alice le Poer", "Beatrice le Poer"}
    first, second = [href for href, _ in bands(body)]
    assert nodes(client.get(first).text) == ["Alice le Poer"]
    assert nodes(client.get(second).text) == ["Beatrice le Poer"]


def test_a_split_is_never_a_deletion(client):
    """"having a husband and son with the same name is OK": when the record is
    cut, both men stay visible and both keep their entries. The way back to the
    whole record is on the band that narrowed it."""
    narrowed = client.get(bands(
        client.get("/person/roger-le-poer/connections").text)[0][0]).text
    assert ('class="link-quiet" href="/person/roger-le-poer/connections">'
            "whole record</a>") in narrowed
    # and the person the band leaves out is still one click away, with hers
    assert "/person/roger-le-poer/entries?with=alice-le-poer" in narrowed


def test_a_death_that_cut_nothing_is_a_mark_and_not_a_cut(client):
    """A death date is an UPPER bound, so only a crossing is evidence. Joan's
    marriage is enrolled as "late the wife of Andrew" twelve times and then as
    a marriage twice, and it is the SAME woman on both sides: his estate being
    wound up, not a second Andrew. Andrew keeps one band, and the death is
    drawn on it as a bound rather than cutting him in two."""
    body = client.get("/person/andrew-de-sackville/connections").text
    assert len(bands(body)) == 1
    assert "cm-cut cm-bound" in body
    assert "men of this name" not in body


def test_a_record_with_nothing_to_choose_is_offered_no_control(client):
    """Joan is never buried and her record holds one band: a strip whose only
    setting is the one already showing is worse than no strip."""
    body = client.get("/person/joan-de-sakeville/connections").text
    assert bands(body) == []
    assert 'class="cm-span" hidden' in body


# ------------------------------------------ interactive, and honest without JS

def test_every_control_on_the_page_is_a_link(client):
    """Chips, names and evidence lines are real anchors: the page is whole
    with scripting off, which is trivially true now -- there is no script;
    the drawing IS the document."""
    body = client.get("/person/hugh-le-despenser/connections").text
    assert "<svg" not in body and "cytoscape" not in body
    cards = re.findall(r'<li class="tcard[^"]*">(.*?)</li>', body, re.S)
    assert cards
    for c in cards:
        assert 'href="/person/' in c, "a card with nobody to open"
        assert "/entries?with=" in c, "a card whose evidence cannot be opened"


def test_there_is_one_drawing_and_it_cannot_clip(client):
    """The ring's faults were inherent: a fixed viewBox clips its own labels,
    and a canvas twin can drift from the SVG. The tree is one server-rendered
    document in normal flow: no viewBox, no canvas, nothing to clip."""
    body = client.get("/person/hugh-le-despenser/connections").text
    for gone in ("<svg", "viewBox", "cm-cy", "circle.js", "cytoscape"):
        assert gone not in body, f"{gone} is back on the connections page"
    assert body.count("<h1>") == 1


def test_the_json_carries_the_apparatus_of_whoever_is_in_the_middle(client):
    """Centring on somebody redraws their bands and their second readings too.
    A map that redrew the ring and left the strip belonging to the last person
    would be stating one man's life under another's name."""
    data = client.get("/api/person-circle/roger-le-poer").json()
    assert data["spans"] and len(data["spans"]["bands"]) == 2
    assert client.get("/api/person-circle/joan-de-sakeville").json()["spans"] \
        is None


def test_the_tree_needs_no_width_hint(client):
    """The ring re-laid itself per screen width (?w=); a grid reflows on its
    own, so the width hint must no longer change who is drawn."""
    a = client.get("/person/hugh-le-despenser/connections").text
    b = client.get("/person/hugh-le-despenser/connections?w=390").text
    assert nodes(a) == nodes(b)


def test_a_record_with_no_surname_is_not_offered_a_map(client, corpus):
    """Every unnamed "Joan" in a marriage clause is filed as one person, and
    that record came top of this list with 152 relatives who are not each
    other's. It is the rule /people already applies."""
    conn = sqlite3.connect(f"file:{corpus}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = 1")
    conn.row_factory = sqlite3.Row
    try:
        rows = circlelib.biggest(conn, "", "")
    finally:
        conn.close()
    assert rows and all(r["slug"] for r in rows)
    assert "hugh-le-despenser" in {r["slug"] for r in rows}
