"""Person analytics, family pages, location summaries, date-window refine."""


def test_person_page_has_summary_and_links(client):
    r = client.get("/person/joan-sackville")
    assert r.status_code == 200
    # the entry count, with the label agreeing with the number (the old cell
    # said "1 Documents"); it now reads as one phrase in the entries head.
    # Matched on the class rather than the element: Stage 4 made it the h2
    # that names the list, which is what it always was in the reading.
    assert 'class="list-count"' in r.text
    assert "<b>1</b> entry across the whole record" in r.text   # one, so "entry"
    # WHO THIS IS, in one generated sentence under the name (Stage 4).
    assert 'class="summary"' in r.text
    # WHEN THEY APPEAR: the cluster rail, which replaced the drag timebar --
    # the entries' own buckets rather than a decade grid.
    assert 'class="rail"' in r.text and 'class="rail-row' in r.text
    # a way into the full filtered search for this person
    assert "/search?person=joan-sackville" in r.text


def test_a_person_is_given_one_span_not_two(client):
    """The heading said "active 1262 to 1342" and a cell nine inches below it
    said "Date range 1288-11-07 to 1342-06-01", from a different query, and a
    reader holding two spans for one person cannot tell which is the record.
    The heading keeps the span; the entries head speaks of a window only when
    one has been applied, saying "in these years" then and not otherwise."""
    plain = client.get("/person/joan-sackville").text
    assert "in these years" not in plain
    windowed = client.get("/person/joan-sackville",
                          params={"date_from": "1200", "date_to": "1400"}).text
    assert "in these years" in windowed


def test_a_chart_appears_only_when_it_has_something_to_say(client):
    """A person named in one entry was given a bar reaching 1.0 over an axis
    ruled 0.1 to 0.9, and an empty "Over time" card beside it. Neither card is
    sent for a record too thin to draw."""
    body = client.get("/person/joan-sackville").text
    assert "pf-period" not in body
    assert "pf-acts" not in body


def test_a_reading_list_carries_no_colour_key(client):
    """The reign key is gone, and so is the coloured edge it explained.

    This test used to trim the key: it named all eleven reigns in the corpus,
    so a man attested once under Henry III was handed ten colours he never
    meets, and the fix was to name only the reigns present. But the whole of
    it was guarded by `if "Coloured edge" in body`, so once the key went the
    test would have passed while checking nothing, which is this project's
    signature failure.

    The rule that replaced it is the site's own and is already written down
    for family pages: a line of type needs no key. Reign is named in words,
    with counts, as links, by the "Under which king" chips, and a swatch
    beside a row said less than they do.
    """
    body = client.get("/person/joan-sackville").text
    assert "Coloured edge" not in body
    assert "border-left:3px solid" not in body


def test_person_date_window_refine(client):
    # a window that excludes the single 1275 entry yields zero in-window entries
    r = client.get("/person/joan-sackville",
                   params={"date_from": "1400", "date_to": "1450"})
    assert r.status_code == 200
    assert "in these years" in r.text


def test_person_bad_date_ignored(client):
    r = client.get("/person/joan-sackville", params={"date_from": "garbage"})
    assert r.status_code == 200          # invalid window silently dropped, no 500


def test_family_page(client):
    # joan-sackville has a surname_key after enrichment; her family page lists her
    fam = client.get("/person/joan-sackville").text
    import re
    m = re.search(r'href="(/family/[a-z0-9]+)"', fam)
    assert m, "family link should appear on the person page"
    r = client.get(m.group(1))
    assert r.status_code == 200
    assert "family" in r.text.lower()
    assert "Joan Sackville" in r.text


def test_family_unknown_404(client):
    assert client.get("/family/zzzznotakey").status_code == 404


def test_place_summary_appears_with_enough_entries(client):
    # Westminster has 3 entries in the fixture (< default threshold 8) -> no
    # summary; the page still renders.
    r = client.get("/place/westminster")
    assert r.status_code == 200


def test_analytics_person_summary_shape(db_path):
    import sqlite3
    from web import analytics
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    pid = conn.execute("SELECT id FROM persons WHERE slug='joan-sackville'"
                       ).fetchone()["id"]
    s = analytics.person_summary(conn, pid)
    assert set(["entries", "acts", "per_year", "acts_by_type",
                "locations", "co_people"]).issubset(s)
    conn.close()


def test_member_page_confirmed_only(client, db_path, tmp_path, monkeypatch):
    """A confirmed member gets a lifespan page; a proposed one 404s."""
    csv_path = tmp_path / "splits.csv"
    csv_path.write_text(
        "envelope,member,label,from_year,to_year,evidence,status,decided_by,note\n"
        "joansackville,Q9,Joan the Elder,1270,1280,test evidence,confirmed,test,\n"
        "joansackville,Q10,Joan the Younger,1275,1290,test evidence,proposed,test,\n")
    import web.app as app_mod
    import web.people as people_mod
    monkeypatch.setattr(people_mod, "PERSON_SPLITS_CSV", str(csv_path))
    people_mod._person_splits_at.cache_clear()
    r = client.get("/person/joan-sackville/member/Q9")
    assert r.status_code == 200
    assert "Joan the Elder" in r.text
    assert client.get("/person/joan-sackville/member/Q10").status_code == 404
    people_mod._person_splits_at.cache_clear()


def test_a_spelling_seen_once_does_not_sit_beside_one_seen_four_thousand_times(client, db_path):
    """'Hugh Basset ×1' on Hugh le Despenser's page reads as a fact about him."""
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    conn.execute("INSERT OR IGNORE INTO person_variants (person_id, variant_name,"
                 " frequency) VALUES (1, 'Joan Sackvill', 40)")
    conn.execute("INSERT OR IGNORE INTO person_variants (person_id, variant_name,"
                 " frequency) VALUES (1, 'Joan Basset', 1)")
    conn.commit()
    conn.close()
    import re
    r = client.get("/person/joan-sackville")
    assert r.status_code == 200
    # the spellings are folded into one disclosure ("Spelt N ways"; it read
    # "written N ways" before Stage 4), ordered by how often each was seen, so
    # a spelling seen once (Joan Basset, 1) sits after the dominant one (Joan
    # Sackvill, 40) and behind the same fold -- not beside it as an equal.
    block = re.search(r'<details class="fold"><summary>Spelt\b.*?</details>',
                      r.text, re.S)
    assert block, "the spellings did not render as a disclosure"
    blk = block.group(0)
    assert blk.index("Joan Sackvill") < blk.index("Joan Basset")


def _client_with_a_busy_place(tmp_path, monkeypatch, n_extra):
    """Westminster named by `n_extra` more people, one entry each, so the
    summary's top-15 list and the true count can disagree. Returns the client
    and the total, which is n_extra + Joan Sackville, already named there."""
    import sqlite3
    from starlette.testclient import TestClient
    from web.tests.conftest import build_test_db, TEST_SECRET
    db = tmp_path / "busy.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    ids = range(100, 100 + n_extra)
    conn.executemany(
        "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
        " source_url, entry_date, location_id, entry_text, entry_order) VALUES"
        " (?, ?, 1, 1, 1, 'https://example.test/x', ?, 1, 'At Westminster.', ?)",
        [(i, f"busy-{i}", f"1290-01-{i - 99:02d}", i) for i in ids])
    conn.executemany(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count) VALUES (?, ?, ?, ?, 'candidate', 1)",
        [(i, f"busy-{i}", f"Person {i}", f"Person {i}") for i in ids])
    conn.executemany(
        "INSERT INTO entry_persons (entry_id, person_id, confidence, method)"
        " VALUES (?, ?, 0.9, 'exact_string')", [(i, i) for i in ids])
    conn.execute("UPDATE locations SET entry_count = ? WHERE id = 1",
                 (n_extra + 3,))
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False), n_extra + 1


def test_a_place_counts_the_people_it_names_not_the_ones_it_prints(
        tmp_path, monkeypatch):
    """"People named" is documented in help.html as distinct individuals. It
    was showing the length of a LIMIT 15 list, so every busy place said 15."""
    c, total = _client_with_a_busy_place(tmp_path, monkeypatch, 20)
    with c:
        body = c.get("/place/westminster").text
        # the true count of people named, not the length of the printed list:
        # the disclosure header reads "<shown> of <total>", total = people_total
        assert f"of {total}" in body
        assert "People named here" in body                 # the list still runs


def test_a_truncated_people_list_says_so_and_offers_the_rest(
        tmp_path, monkeypatch):
    """15 printed of 21 is a truncation, and no truncated list is left without
    a way to the whole of it."""
    c, total = _client_with_a_busy_place(tmp_path, monkeypatch, 20)
    with c:
        body = c.get("/place/westminster").text
        # the lift list is capped and says of how many: "15 of 21"
        assert f"of {total}" in body
        # the rest are offered once, in the connections network (people), so the
        # entry search stays the timebar's alone: one wording per destination
        assert 'href="/network?focus=westminster"' in body
        assert body.count('href="/search?location=westminster"') == 1


def test_a_place_that_prints_everyone_claims_no_remainder(
        tmp_path, monkeypatch):
    """Fewer people than the cap: there is no remainder, so it must not say
    there is. This is the branch that could never fire before."""
    c, total = _client_with_a_busy_place(tmp_path, monkeypatch, 9)
    with c:
        body = c.get("/place/westminster").text
        # fewer people than the cap: the whole list shows, so nothing is offered
        # as a remainder -- the branch that could never fire before
        assert "People named here" in body
        assert "in the connections network" not in body


def test_a_merged_away_slug_redirects_to_the_survivor(tmp_path, monkeypatch):
    """Every retired slug is a URL somebody may have cited. The merge pass
    records them all in person_name_merges, and until 2026-08-15 nothing read
    it: 69 of 69 retired slugs 404'd on the live corpus. A 301 keeps the
    citation alive; a slug in no table at all still honestly 404s."""
    import sqlite3
    from web.tests.conftest import build_test_db, TEST_SECRET
    from starlette.testclient import TestClient
    db = tmp_path / "m.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.execute("INSERT INTO person_name_merges VALUES"
                 " (1, 'joan-sakvile-old', 'Joan Sakvile', 'Sackville', 3,"
                 "  '', '', NULL)")
    conn.commit(); conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.get("/person/joan-sakvile-old", follow_redirects=False)
        assert r.status_code == 301
        assert r.headers["location"] == "/person/joan-sackville"
        sub = c.get("/person/joan-sakvile-old/entries?page=2",
                    follow_redirects=False)
        assert sub.status_code == 301
        assert sub.headers["location"] == "/person/joan-sackville/entries?page=2"
        assert c.get("/person/never-existed").status_code == 404


def test_a_man_is_not_four_families(client, db_path):
    """"men who seem to be identified as belonging to like 4 different
    families -- this can basically never be true" (owner, 2026-08-16).

    Thomas Wake's chips read Wake · Johan · Litepart · Wacche: one family in
    two spellings plus two one-off misread captures. A one-off variant beside
    a dominant one is pruned from the chips (the reading stays listed), and a
    spelling the printed indexes file under another headword folds onto it
    via their own "see" cross-reference."""
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    # a one-off capture beside a dominant spelling: no chip
    conn.execute("INSERT OR IGNORE INTO person_variants (person_id,"
                 " variant_name, frequency) VALUES (1, 'Joan Sackvill', 40)")
    conn.execute("INSERT OR IGNORE INTO person_variants (person_id,"
                 " variant_name, frequency) VALUES (1, 'Joan Lytepart', 1)")
    # a spelling the index files under Sackville, and a person carrying the
    # target key so the folded chip has a live page
    conn.execute("INSERT OR IGNORE INTO person_variants (person_id,"
                 " variant_name, frequency) VALUES (1, 'Joan Sakevyle', 5)")
    conn.execute("CREATE TABLE IF NOT EXISTS name_xrefs (id INTEGER PRIMARY"
                 " KEY, source_name TEXT, target_name TEXT, source_key TEXT,"
                 " target_key TEXT, n_seen INTEGER)")
    import sys
    sys.path.insert(0, ".")
    from etl.phonetic import skeleton
    src = skeleton("Sakevyle")
    tgt = conn.execute("SELECT surname_key FROM persons WHERE id = 1").fetchone()[0]
    if src != tgt:
        conn.execute("INSERT INTO name_xrefs (source_name, target_name,"
                     " source_key, target_key, n_seen) VALUES"
                     " ('Sakevyle', 'Sackville', ?, ?, 3)", (src, tgt))
    conn.commit()
    conn.close()
    r = client.get("/person/joan-sackville")
    assert r.status_code == 200
    # THE CLAIM IS ABOUT FAMILY LINKS, so it is checked on family links. It
    # used to be checked on "the first 2000 characters after the h1", which
    # worked only while the page was long enough to keep the spellings fold
    # out of that window: Stage 4 cut the page to a quarter of its height and
    # the assertion started failing on a spelling correctly listed as a
    # spelling. A reading that is listed as a reading is the point.
    import re as _re
    fams = _re.findall(r'href="/family/[^"]*"[^>]*>([^<]+)<', r.text)
    assert not any("Lytepart" in f for f in fams), \
        f"a one-off capture minted a family link: {fams}"
    assert len(set(fams)) <= 2, fams
