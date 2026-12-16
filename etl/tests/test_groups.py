"""The collective actors, one string at a time.

Every case is a real formula out of the calendars: a rule that breaks here
broke on the rolls first.
"""
import sqlite3

from etl.groups import (COLLECTIVES, COMPOUNDS, build_rows, ensure_schema,
                        group_key, group_mentions, group_slug, link_places,
                        phrase, write_tables, Group)


def phrases(text):
    return [phrase(m) for m in group_mentions(text)]


def kinds(text):
    return {phrase(m): m["kind"] for m in group_mentions(text)}


# ---------------------------------------------------------------------------
# What counts as a collective
# ---------------------------------------------------------------------------
def test_the_plainest_forms():
    assert phrases("Grant to the men of Kent of a market.") == \
        ["the men of Kent"]
    assert phrases("Protection for the burgesses of Bristol.") == \
        ["the burgesses of Bristol"]
    assert phrases("safe conduct for the merchants of Gascony") == \
        ["the merchants of Gascony"]


def test_the_clause_after_the_subject_is_not_part_of_it():
    # the same IGNORECASE trap as the houses pass: a case-folded pattern
    # reads "Kent of a market" as the subject
    assert phrases("the men of Kent of a market") == ["the men of Kent"]


def test_the_rolls_container_words_are_seen_through():
    assert phrases("the good men of the town of Southampton") == \
        ["the good men of Southampton"]
    assert phrases("the men of the county of Norfolk") == \
        ["the men of Norfolk"]
    assert phrases("the tenants of the manor of Stourton") == \
        ["the tenants of Stourton"]


def test_the_town_corporation_needs_its_commons():
    # one officer is a person and belongs to the office layer
    assert phrases("the bailiff of Bristol shall answer") == []
    assert phrases("the bailiffs and good men of Bristol") == \
        ["the bailiffs and good men of Bristol"]


def test_a_court_of_government_is_not_a_community():
    assert phrases("the barons of the exchequer are ordered to allow") == []
    assert phrases("the justices of the bench") == []
    # but the Portsmen are
    assert phrases("the barons of the Cinque Ports") == \
        ["the barons of Cinque Ports"]


def test_a_religious_house_is_left_to_the_houses_pass():
    assert phrases("the brethren of the hospital of St. John of Jerusalem") \
        == []


def test_the_political_nation_has_no_place():
    got = group_mentions("a petition of the community of the realm")
    assert [phrase(m) for m in got] == ["the community of the realm"]
    assert got[0]["kind"] == "realm"
    assert phrases("granted by the commons of the land") == \
        ["the commons of the land"]


def test_two_collectives_in_one_sentence_stay_two():
    assert phrases("the merchants of Gascony and the merchants of Lucca") == \
        ["the merchants of Gascony", "the merchants of Lucca"]


def test_the_kind_follows_the_rolls_own_container_word():
    assert kinds("the men of the town of Winchester") == \
        {"the men of Winchester": "townspeople"}
    assert kinds("the men of the county of Norfolk") == \
        {"the men of Norfolk": "countryfolk"}
    assert kinds("the merchants of the society of the Bardi") == \
        {"the merchants of Bardi": "trade"}


def test_a_shire_name_never_overrides_the_collective_noun():
    # Southampton and Stafford are shire names as well as town names, and the
    # shire list answers to both; burgesses stay townspeople regardless
    assert kinds("the burgesses of Southampton") == \
        {"the burgesses of Southampton": "townspeople"}
    assert kinds("the burgesses of Stafford") == \
        {"the burgesses of Stafford": "townspeople"}
    assert kinds("the merchants of Kent") == {"the merchants of Kent": "trade"}


def test_where_the_roll_does_not_say_town_or_shire_neither_is_claimed():
    # "the men of Bristol" names no borough and no county, so the kind says
    # only that they are the people of a place; a shire name still promotes
    assert kinds("the men of Bristol") == {"the men of Bristol": "community"}
    assert kinds("the men of Kent") == {"the men of Kent": "countryfolk"}


def test_the_vocabulary_is_a_measured_closed_set():
    # Every collective carries a default kind. "countryfolk" is deliberately
    # NOT one of them: nothing is a shire community by default, only by the
    # roll's own county word or a name the shire list knows.
    kinds_seen = set(COLLECTIVES.values()) | set(COMPOUNDS.values())
    assert kinds_seen == {"townspeople", "community", "realm", "trade",
                          "seafaring", "learning", "estate", "church"}
    assert "countryfolk" not in kinds_seen
    assert kinds("the men of Kent")["the men of Kent"] == "countryfolk"


def test_one_group_however_the_sentence_ran():
    a = group_mentions("the men of Kent")[0]
    b = group_mentions("The Men of Kent, and others")[0]
    assert group_key(a) == group_key(b)


# ---------------------------------------------------------------------------
# Rows and places
# ---------------------------------------------------------------------------
def _group(collective, subject, kind, n=40):
    rec = Group(group_key({"collective": collective, "subject": subject}),
                collective)
    rec.subjects[subject] = n
    rec.kinds[kind] = n
    rec.mentions = n
    rec.entries = set(range(n))
    return rec


def _places_db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY,"
                 " canonical_name TEXT, county TEXT, slug TEXT)")
    conn.execute("CREATE TABLE location_variants (location_id INTEGER,"
                 " variant_name TEXT)")
    conn.executemany("INSERT INTO locations VALUES (?,?,?,?)", [
        (1, "Bristol", "Gloucestershire", "bristol"),
        (2, "St. Andrews", "Fife", "st-andrews"),
    ])
    # the corpus really does record this, and it is wrong
    conn.execute("INSERT INTO location_variants VALUES (2, 'Scotland')")
    return conn


def test_a_place_is_linked_by_its_own_name_never_by_a_variant():
    conn = _places_db()
    groups = {}
    for collective, subject, kind in (("burgesses", "Bristol", "townspeople"),
                                      ("men", "Scotland", "community")):
        rec = _group(collective, subject, kind)
        groups[rec.key] = rec
    got = link_places(conn, groups, quiet=True)
    linked = {k: v[1] for k, v in got.items()}
    assert "Bristol" in linked.values()
    # "the men of Scotland" must not come out standing in Fife
    assert "St. Andrews" not in linked.values()


def test_a_county_is_only_taken_when_the_shire_list_is_certain():
    rec = _group("merchants", "Bardi", "trade")
    row = build_rows({rec.key: rec}, {})[0]
    assert row["county"] == ""        # not Cardiganshire
    rec = _group("men", "Kent", "countryfolk")
    assert build_rows({rec.key: rec}, {})[0]["county"] == "Kent"


def test_a_foreign_subject_keeps_its_realm():
    rec = _group("merchants", "Flanders", "trade")
    assert build_rows({rec.key: rec}, {})[0]["region"] == "Low Countries"


def test_thin_evidence_earns_no_row():
    rec = _group("men", "Nowhere", "community", n=2)
    assert build_rows({rec.key: rec}, {}) == []


def test_only_a_confirmed_collective_reaches_the_corpus():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT)")
    conn.execute("INSERT INTO locations VALUES (3, 'bristol')")
    ensure_schema(conn)
    n = write_tables(conn, [
        {"name": "the burgesses of Bristol", "collective": "burgesses",
         "subject": "Bristol", "kind": "townspeople", "county": "Gloucestershire",
         "place_slug": "bristol", "mentions": 40, "entries": 40,
         "first_year": 1250, "last_year": 1370, "confidence": "exact",
         "evidence": "x", "status": "confirmed"},
        {"name": "the men of Kent", "collective": "men", "subject": "Kent",
         "kind": "countryfolk", "county": "Kent", "place_slug": "",
         "mentions": 90, "entries": 88, "first_year": "", "last_year": "",
         "confidence": "exact", "evidence": "y", "status": "proposed"}],
        quiet=True)
    got = conn.execute("SELECT slug, location_id FROM collective_actors"
                       ).fetchall()
    assert n == 1
    assert got == [("burgesses-of-bristol", 3)]


def test_the_slug_reads_like_the_phrase():
    assert group_slug({"collective": "men", "subject": "Kent"}) == "men-of-kent"
