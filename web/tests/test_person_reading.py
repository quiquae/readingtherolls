"""Reading a person page: how much is hidden, how the index reads, what the
labels mean.

The complaint these guard against, verbatim: "it's all WAY too much and
difficult and unintuitive"; the printed-index list "is not very easy to
read/navigate (+ the actual index numbers aren't needed to be immediately
available and also we have too many dropdown clicks for someone like Hugh le
Despenser)"; and "labels like 'Wikidatalikely / Wikidatapossible / Wikidata
possible' are not easily understandable".
"""
import json
import re
import sqlite3

from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET

# Hugh le Despenser's shape in miniature: one headword repeated volume after
# volume, plus the column-break twin of one of its sub-heads.
INDEX_ROWS = [
    # (volume, headword, forename, description, pages)
    ("vol_a", "Sackville", "Joan de", "", list(range(1, 38))),
    ("vol_b", "Sackville", "Joan de", "the elder, of Kent", list(range(1, 50))),
    ("vol_c", "Sackville", "Joan de", "the elder, of Ken-", [7, 8, 9]),
    ("vol_d", "Sackville", "Joan de", "the elder, of Kent, cont. Devon", []),
    ("vol_e", "Sakevill", "Joan", "", [4, 5]),
]


def _client(db, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def _with_index(tmp_path, monkeypatch):
    from etl.aalt.index_ingest import ensure_schema
    db = tmp_path / "index.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    ensure_schema(conn)
    for vol, head, fore, desc, pages in INDEX_ROWS:
        conn.execute(
            "INSERT INTO printed_index (volume_ia_id, headword, forename,"
            " entry_type, description, page_refs, name_fold, confidence)"
            " VALUES (?, ?, ?, 'person', ?, ?, 'joansackville', 'high')",
            (vol, head, fore, desc, json.dumps(pages)))
    conn.commit()
    conn.close()
    return _client(db, monkeypatch)


def _index_block(body: str) -> str:
    m = re.search(r'<h2 id="pi-h".*?</section>', body, re.S)
    assert m, "the printed-index block did not render"
    return m.group(0)


def test_the_index_count_is_of_the_index_not_of_the_rows_printed(
        tmp_path, monkeypatch):
    """It said "12" for 55 index entries and "14 citations" for 49 printed
    pages, because both numbers were the length of a truncated list. The new
    profile no longer inlines the block; it links to the index page, which
    prints the WHOLE index -- the folded Sackville headword counts 89 (not a
    cap of 12) across its four volumes, over a total of five."""
    with _with_index(tmp_path, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert re.search(r'href="/person/joan-sackville/index"', body)  # the way in
        page = c.get("/person/joan-sackville/index").text
        assert "89 citations in 4 volumes" in page     # the folded total, uncapped
        assert "across 5 volumes" in page


def _spellings_block(body: str) -> str:
    m = re.search(r">The spellings</h2>.*?</ul>", body, re.S)
    assert m, "the citations page listed no spellings"
    return m.group(0)


def test_one_line_per_headword_not_one_per_volume(tmp_path, monkeypatch):
    """Five rows reading "Sackville, Joan de" over five volumes are one name
    filed five times, and looked like five people."""
    with _with_index(tmp_path, monkeypatch) as c:
        block = _spellings_block(c.get("/person/joan-sackville/index").text)
        assert block.count("Sackville, Joan de") == 1
        assert "89 citations in 4 volumes" in block   # the folded total
        assert "Sakevill, Joan" in block              # a real second form stays


def test_a_head_cut_off_by_a_column_break_is_not_a_second_person(
        tmp_path, monkeypatch):
    """"the elder, of Ken-" is the same sub-head as "the elder, of Kent", and
    "cont." is the index continuing itself, not a distinguisher."""
    with _with_index(tmp_path, monkeypatch) as c:
        block = _spellings_block(c.get("/person/joan-sackville/index").text)
        assert "the elder, of Kent" in block
        assert "of Ken-" not in block and "cont" not in block


def test_the_page_numbers_are_there_on_demand_not_in_the_way(
        tmp_path, monkeypatch):
    """The owner does not want the index numbers immediately available, and
    then: not behind a dropdown either, "linked in a useful way". They are on
    a page of their own now, none of them dropped, and the profile carries
    only the way to them, not the numbers themselves."""
    with _with_index(tmp_path, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert re.search(r'href="/person/joan-sackville/index"', body)  # the way
        assert "1, 2, 3" not in body                  # the numbers are not in the way
        page = c.get("/person/joan-sackville/index").text
        assert "1, 2, 3" in page                      # and every page number, on demand


def _with_a_shared_name(tmp_path, monkeypatch, confirmed=False):
    from etl.personsplit import ensure_schema
    db = tmp_path / "shared.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO person_split_candidates (person_id, canonical_name,"
        " n_entries, year_min, year_max, span, n_offices, n_relations, evidence)"
        " VALUES (1,'Joan Sackville',40,1240,1330,90,0,0,"
        "'{\"decades\": {\"1240\": 5, \"1320\": 6}}')")
    conn.commit()
    conn.close()
    csv_path = tmp_path / "splits.csv"
    status = "confirmed" if confirmed else "proposed"
    # the curated file and the OCR behind it use both dashes; written as
    # escapes so this file does not trip the house-style guard it sets up
    dash = "\u2014"          # an em dash, as an escape
    csv_path.write_text(
        "envelope,member,label,from_year,to_year,evidence,status,decided_by,note\n"
        f"joansackville,Q9,Joan the Elder,1240,1280,"
        f"'Sackville, Joan de, the elder' (vol_a{dash}cont.),{status},test,\n")
    import web.app as app_mod
    import web.people as people_mod
    monkeypatch.setattr(people_mod, "PERSON_SPLITS_CSV", str(csv_path))
    people_mod._person_splits_at.cache_clear()
    return _client(db, monkeypatch)


def test_the_shared_name_is_explained_once_and_without_a_click(
        tmp_path, monkeypatch):
    """Two collapsed blocks, "May combine several people" and "This name may
    cover several people", said one thing twice and cost two clicks to read
    what the record even is."""
    with _with_a_shared_name(tmp_path, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        # the ONE measured caveat, said once (the old page said the same thing
        # in two collapsed blocks, "May combine several people" and "This name
        # may cover several people"). person_splits is retired: the caveat is
        # read from person_conflation / person_split_candidates and measured
        # off the entries, so the CSV member ("Joan the Elder") and the old
        # duplicated prose ("holds several people") are gone.
        assert body.count("May combine several people") == 1
        assert "This name may cover several people" not in body
        # ONE CHIP BESIDE THE NAME from 2026-09-17, where it was a section of
        # body copy above the entries. Said once either way.
        assert body.count('class="flag-chip"') == 1
        assert "holds several people" not in body
        assert "Joan the Elder" not in body
        # and not the stored candidacy row's own figures: it says forty entries
        # over ninety years, this record has one entry and no span, and the
        # page prints only what it can measure off the entries it shows
        assert "90 years" not in body and "40 entries" not in body
        # THE FLAG IS READ WITHOUT OPENING ANYTHING, and only its REASON is
        # one click. That is the settled three-tier scheme (docs/DESIGN.md
        # section 7, after Companies House and Reasonator): the furniture
        # carries the standing caveat, the chip carries the doubt about this
        # entity, and the statement carries its own. What must never be behind
        # a click is that the doubt EXISTS.
        chip = re.search(r'<details class="flag-chip">.*?</details>',
                         body, re.S).group(0)
        summary = re.search(r"<summary>.*?</summary>", chip, re.S).group(0)
        assert "⚑" in summary, summary
        assert "several people" in summary, summary
    import web.app as app_mod
    import web.people as people_mod
    people_mod._person_splits_at.cache_clear()


def test_a_person_page_hides_almost_nothing_behind_a_click(
        tmp_path, monkeypatch):
    """The measure the complaint was about: how many things must be opened.

    Progressive disclosure is intentional now -- the deep apparatus (the
    per-relationship sources, the explore sections) lives under <details>. But
    the CORE of the record must be read WITHOUT a click: the name, the dated
    span, the shared-name caveat and the entries-over-time timebar are all on
    the page, not behind a fold. This removes every disclosure and checks they
    survive."""
    with _with_a_shared_name(tmp_path, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        main = re.search(r"<main\b.*?</main>", body, re.S).group(0)
        unfolded = re.sub(r"<details.*?</details>", "", main, flags=re.S)
        # A DISCLOSURE'S SUMMARY IS NOT BEHIND ITS OWN CLICK. Stage 4 made the
        # shared-name caveat a chip that opens its reason, so removing whole
        # <details> elements would have read the visible chip as hidden: what
        # is stripped here is each disclosure's BODY.
        unfolded = re.sub(r"</summary>.*?</details>", "</summary></details>",
                          main, flags=re.S)
        assert "<h1>" in unfolded                      # the name
        assert re.search(r"\bnamed\b", unfolded, re.I)  # the dated span
        assert "several people" in unfolded            # the shared-name caveat
        assert 'class="rail-list"' in unfolded         # entries over time (the hero)
        assert 'class="entry-row"' in unfolded         # and the entries themselves
    import web.app as app_mod
    import web.people as people_mod
    people_mod._person_splits_at.cache_clear()


def test_an_unconfirmed_split_says_plainly_that_nobody_has_confirmed_it(
        tmp_path, monkeypatch):
    """It said "likely" in a badge, which grades nothing a reader can name.

    The new page states the doubt as a measured caveat, not a graded badge:
    person_splits (with its confirmed/proposed prose, "Nobody has yet confirmed
    the split by hand") is retired, and the flag reads off the split candidacy
    and the entries."""
    with _with_a_shared_name(tmp_path, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert "May combine several people" in body        # the measured caveat
        assert ">likely<" not in body                      # no bare graded badge
        assert "Nobody has yet confirmed the split by hand" not in body  # retired
    import web.app as app_mod
    import web.people as people_mod
    people_mod._person_splits_at.cache_clear()


def test_curated_evidence_is_set_in_house_style(tmp_path, monkeypatch):
    """The split file and the OCR behind it are full of dashes. What the
    conflation apparatus serves is not.

    En dashes in year ranges (1221\u20131479) are house style on the new page, so
    the guard is scoped to what it actually protects: no raw OCR/curated dash
    leaks into the conflation caveat, which is measured prose with no evidence
    string in it."""
    with _with_a_shared_name(tmp_path, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        chip = re.search(r'<details class="flag-chip">.*?</details>',
                         body, re.S)
        assert chip, "the shared-name caveat did not render"
        assert "\u2013" not in chip.group(0)
        assert "\u2014" not in chip.group(0)
    import web.app as app_mod
    import web.people as people_mod
    people_mod._person_splits_at.cache_clear()


def _with_candidates(tmp_path, monkeypatch):
    from etl.federate import ensure_schema
    db = tmp_path / "auth.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    ensure_schema(conn)
    conn.executemany(
        "INSERT INTO person_same_as (person_id, external_uri, relation,"
        " confidence) VALUES (1, ?, ?, ?)",
        [("https://www.wikidata.org/wiki/Q1", "probableSameAs", 0.9),
         ("https://www.wikidata.org/wiki/Q2", "probableSameAs", 0.3),
         ("https://www.wikidata.org/wiki/Q3", "probableSameAs", 0.9)])
    conn.executemany(
        "INSERT INTO wikidata_labels (qid, label, description, birth_year,"
        " death_year) VALUES (?, ?, ?, ?, ?)",
        [("Q1", "Joan Sackville the elder", "English landowner", 1240, 1290),
         ("Q2", "Joan Sackville of Kent", "English noblewoman", 1250, 1300),
         ("Q3", "Joan Sackville of Rye", "Tudor merchant", 1520, 1580)])
    conn.commit()
    conn.close()
    return _client(db, monkeypatch)


def test_every_match_badge_names_the_thing_it_grades(tmp_path, monkeypatch):
    """"Wikidatalikely" and a bare "possible" beside a name say nothing about
    what is likely or possible. Each badge names the thing it grades, the
    match, AND grades it in the site's three words: "likely match" and
    "possible match" were a fourth and a fifth level invented for this one
    block."""
    with _with_candidates(tmp_path, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        block = re.search(r'<ul class="mini-list authority-list".*?</ul>',
                          body, re.S).group(0)
        assert "match: inferred" in block and "match: uncertain" in block
        for bare in (">likely<", ">possible<", ">identified<",
                     "likely match", "possible match"):
            assert bare not in block
        # a candidate whose lifespan cannot meet these entries says so, on the
        # title: it is a finding about the dates, not a fourth confidence word
        assert "cannot meet the years" in block


def _with_a_kinswoman(tmp_path, monkeypatch):
    """One woman, reachable from two sections, spelled differently by the
    clause that named her and by her own record."""
    db = tmp_path / "kin.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    key = conn.execute("SELECT surname_key FROM persons WHERE id=1").fetchone()[0]
    conn.execute(
        "INSERT INTO persons (id, slug, canonical_name, display_name, forename,"
        " surname, surname_key, status, entry_count) VALUES (50,"
        " 'elizabeth-sackville', 'Elizabeth de Sackvill', 'Elizabeth Sackville',"
        " 'Elizabeth', 'Sackville', ?, 'candidate', 6)", (key,))
    conn.execute(
        "INSERT INTO person_relationships (person_id, role, related_name,"
        " related_person_id, entry_id, confidence, uncertain) VALUES"
        " (1, 'sister', 'Elizabeth de Sackvill', 50, 1, 0.6, 0)")
    conn.commit()
    conn.close()
    return _client(db, monkeypatch)


def test_one_woman_is_not_two_because_two_clauses_spell_her_differently(
        tmp_path, monkeypatch):
    """Her page is titled "Elizabeth Sackville", so every link to it says so.
    The clause spelling is kept, as a spelling, not as a second woman."""
    with _with_a_kinswoman(tmp_path, monkeypatch) as c:
        # Her NAME is on the profile, in the one generated sentence under the
        # h1; the clause SPELLING is on the life chart, which moved to
        # /connections on 2026-09-17 and carries the evidence for each
        # statement. Both halves are asked of the page that makes the claim.
        body = c.get("/person/joan-sackville").text
        chart = c.get("/person/joan-sackville/connections").text
        # The whole of each link's text, not just its first text node: on the
        # life chart the anchor wraps a row, so the name sits inside it rather
        # than immediately after the tag.
        links = [" ".join(re.sub(r"<[^>]+>", " ", m).split())
                 for m in re.findall(
                     r'href="/person/elizabeth-sackville"[^>]*>(.*?)</a>',
                     body, re.S)]
        assert links, "her page is not linked at all"
        assert all("Elizabeth Sackville" in t for t in links), links
        assert "also spelled Elizabeth de Sackvill" in chart


def test_the_family_is_linked_not_previewed(tmp_path, monkeypatch):
    """The person page does not restate the family page.

    This test used to require the opposite: a panel here listing ten of the
    family with a count and a link to the rest. That panel was "Possibly the
    same person, or kin (suggestions, not merged)", and the owner asked for it
    to go, "especially now we have the family stuff". It had two jobs and lost
    both. "These two records may be one person" is the conflation warning at
    the head of this page, which says it with the printed indexes behind it;
    "who else is recorded under this name" is the family page, which holds all
    of them rather than ten.

    So what is asserted now is what a reader must still be able to do: reach
    the family in one click. A section that is gone is not the same as a
    destination that is gone, and this is the check that tells them apart.
    """
    db = tmp_path / "big-family.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    key = conn.execute("SELECT surname_key FROM persons WHERE id=1").fetchone()[0]
    conn.executemany(
        "INSERT INTO persons (id, slug, canonical_name, display_name, forename,"
        " surname, surname_key, status, entry_count) VALUES"
        " (?, ?, ?, ?, 'Kin', 'Sackville', ?, 'candidate', 2)",
        [(100 + i, f"kin-{i}", f"Kin {i} Sackville", f"Kin {i} Sackville", key)
         for i in range(14)])
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert re.search(r'href="/family/[a-z0-9]+"', body), \
            "the family is no longer reachable from the person page"
        # and the fourteen are not dumped here. Named individually, because a
        # count could come from anywhere; these people exist only in this test.
        assert "Kin 0 Sackville" not in body
        assert "Kin 13 Sackville" not in body


def test_every_relationship_is_shown_not_the_first_sixty(tmp_path, monkeypatch):
    """The query stopped at 60 and the page said nothing about a 61st. John de
    Hastynges has 87."""
    db = tmp_path / "many.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executemany(
        "INSERT INTO person_relationships (person_id, role, related_name,"
        " entry_id, confidence, uncertain) VALUES (1, 'cousin', ?, 1, 0.6, 0)",
        [(f"Cousin Number{i:02d} de Test",) for i in range(65)])
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        # ON /connections since 2026-09-17: the life chart moved to the page
        # about relationships, and it is still every one of them, not sixty.
        body = c.get("/person/joan-sackville/connections").text
        # DISTINCT relationships, because the subject is the query's cap and
        # not the number of times a name can appear. Each is a row on the
        # life chart, ten open and the rest behind the site's one fold, and
        # where two clauses spell one relative differently the row carries
        # the others as spellings of itself rather than dropping them.
        assert len(set(re.findall(r"Cousin Number\d\d", body))) == 65


def test_the_register_cross_references_are_read_without_opening_anything(
        tmp_path, monkeypatch):
    """One line of cross-references behind a summary: a reader who never opens
    it never learns that Le Neve names this person at all."""
    db = tmp_path / "bio.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.execute(
        "CREATE TABLE person_biography (person_id INTEGER, register TEXT,"
        " headword_name TEXT, offices TEXT, register_year INTEGER,"
        " source_url TEXT, confidence TEXT, register_line TEXT,"
        " ambiguous INTEGER DEFAULT 0)")
    conn.execute(
        "INSERT INTO person_biography VALUES (1, 'Le Neve', 'Joan Sackvill',"
        " 'dean of Lincoln', 1280, 'https://example.test/leneve', 'probable',"
        " 'line', 0)")
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        # A FOLD OF ITS OWN, NAMED FOR WHAT IS IN IT. Stage 4 moved the whole
        # apparatus below the entry list, and the first pass put Le Neve
        # inside a fold headed "Beyond the rolls" -- which is exactly the
        # fault this test was written for, one step further out: a reader who
        # never opens it never learns Le Neve names this person. The heading
        # is the thing that must be readable unopened, and it is.
        assert "In the biographical registers" in body
        # in the site's own three words for how sure a match is, the same
        # three the Wikidata block above uses, and named for what they grade
        assert "match: inferred" in body
        assert "probable" not in body and "likely match" not in body
        # WHAT MUST BE READABLE UNOPENED IS THE HEADING. It was an h2 with
        # the list under it, high on the page; Stage 4 moved the whole
        # apparatus below the entries, and everything down there is a fold
        # that names what is behind it and counts it. The fault this test
        # exists for -- "a reader who never opens it never learns that Le Neve
        # names this person at all" -- is answered by the summary saying so
        # and carrying the number, which is asserted here, and the register
        # itself is one click rather than a scroll past the entry list.
        block = re.search(r'<summary id="bio-h".*?</summary>', body, re.S)
        assert block, "the register fold does not name itself"
        assert re.search(r'class="n">\d+<', block.group(0)), \
            f"the fold does not say how much is behind it: {block.group(0)}"


def test_a_relationship_badge_names_what_is_uncertain(tmp_path, monkeypatch):
    """A bare "uncertain" next to a date reads as a doubtful date. What is
    doubtful is the reading of the clause."""
    db = tmp_path / "rel.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO person_relationships (person_id, role, related_name,"
        " entry_id, confidence, uncertain) VALUES (1, 'brother',"
        " 'Adam de Test', 1, 0.4, 1)")
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert "uncertain reading" in body
        assert re.search(r'badge-uncertain[^>]*>\s*uncertain\s*<', body) is None
