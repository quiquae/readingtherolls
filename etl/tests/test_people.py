"""Name parsing, family keys, and relationship/inferred-women extraction."""
import sqlite3

from etl import people
from etl.phonetic import skeleton


def test_parse_name_particle_and_plain():
    a = people.parse_name("Andrew de Sackville")
    assert a["forename"] == "Andrew" and a["particle"] == "de"
    assert a["surname"] == "Sackville"
    b = people.parse_name("William Trussel")
    assert b["forename"] == "William" and b["surname"] == "Trussel"
    c = people.parse_name("Roger de Mortuo Mari")
    assert c["surname"] == "Mortuo Mari"


def test_family_key_clusters_variants_not_unrelated():
    keys = {people.parse_name(n)["surname_key"]
            for n in ("Joan de Sackville", "Matilda de Sakeville",
                      "Ermetrude de Saukevill")}
    assert len(keys) == 1                      # one family
    assert people.parse_name("John de Bello Campo")["surname_key"] != \
        people.parse_name("John de Balliolo")["surname_key"]   # not merged


def _mini_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE entries(id INTEGER PRIMARY KEY, entry_text TEXT,"
        " entry_date TEXT, year INT, date_confidence TEXT);"
        "CREATE TABLE entry_items(id INTEGER PRIMARY KEY, entry_id INT,"
        " item_type TEXT, item_text TEXT);"
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT, display_name TEXT, status TEXT, notes TEXT,"
        " entry_count INT DEFAULT 0);"
        "CREATE TABLE person_variants(id INTEGER PRIMARY KEY, person_id INT,"
        " variant_name TEXT, frequency INT, UNIQUE(person_id, variant_name));"
        "CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INT,"
        " person_id INT, confidence REAL, method TEXT,"
        " UNIQUE(entry_id, person_id));")
    # a known Sackville man, and an entry naming his late wife
    conn.execute("INSERT INTO persons(id,slug,canonical_name,display_name,status)"
                 " VALUES (1,'andrew-de-sackville','Andrew de Sackville',"
                 "'Andrew de Sackville','candidate')")
    conn.execute("INSERT INTO entries(id,entry_text,entry_date,year) VALUES"
                 " (1,'Grant to Andrew de Sackville of the manor.','1300-01-01',1300)")
    conn.execute("INSERT INTO entry_persons(entry_id,person_id,confidence,method)"
                 " VALUES (1,1,0.6,'exact_string')")
    conn.execute("INSERT INTO entries(id,entry_text,entry_date,year) VALUES"
                 " (2,'Joan, late the wife of Andrew de Sakeville, has letters.',"
                 "'1318-02-09',1318)")
    conn.commit()
    return conn


def test_inferred_wife_joins_family():
    conn = _mini_db()
    people.enrich_people(conn, overrides=None, quiet=True)
    joan = conn.execute(
        "SELECT * FROM persons WHERE name_inferred=1").fetchone()
    assert joan is not None
    assert joan["forename"] == "Joan"
    # she takes the husband's (family) surname key
    andrew_key = conn.execute(
        "SELECT surname_key FROM persons WHERE slug='andrew-de-sackville'"
    ).fetchone()["surname_key"]
    assert joan["surname_key"] == andrew_key
    # and is linked to the entry that named her
    n = conn.execute("SELECT COUNT(*) AS n FROM entry_persons WHERE person_id=?"
                     " AND method='inferred_wife'", (joan["id"],)).fetchone()["n"]
    assert n == 1


def _merge_db(people_rows):
    """Minimal schema for merge_fragments + _merge_person. people_rows is a list
    of (forename, surname, entry_count, date_min, date_max)."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, slug TEXT, forename TEXT,"
        " surname TEXT, surname_key TEXT, canonical_name TEXT, status TEXT,"
        " entry_count INT, date_min TEXT, date_max TEXT);"
        "CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INT,"
        " person_id INT, confidence REAL, method TEXT, UNIQUE(entry_id, person_id));"
        "CREATE TABLE person_variants(id INTEGER PRIMARY KEY, person_id INT,"
        " variant_name TEXT, frequency INT, UNIQUE(person_id, variant_name));"
        "CREATE TABLE person_relationships(id INTEGER PRIMARY KEY, person_id INT);")
    for i, (fore, sur, ec, dmin, dmax) in enumerate(people_rows, start=1):
        p = people.parse_name(f"{fore} de {sur}" if " " not in sur else f"{fore} {sur}")
        conn.execute("INSERT INTO persons(id,slug,forename,surname,surname_key,"
                     "canonical_name,status,entry_count,date_min,date_max)"
                     " VALUES (?,?,?,?,?,?, 'candidate', ?,?,?)",
                     (i, f"p{i}", fore, sur, p["surname_key"],
                      f"{fore} de {sur}", ec, dmin, dmax))
        conn.execute("INSERT INTO entry_persons(entry_id,person_id,confidence,method)"
                     " VALUES (?,?,0.6,'exact_string')", (i, i))
    conn.commit()
    return conn


def _names(conn):
    return sorted(r["canonical_name"] for r in
                  conn.execute("SELECT canonical_name FROM persons"))


def test_merge_folds_latin_forename_variants():
    # Humfrido/Humphrey over an identical surname is one man.
    conn = _merge_db([("Humphrey", "Bohun", 50, "1300-01-01", "1320-01-01"),
                      ("Humfrido", "Bohun", 5, "1305-01-01", "1315-01-01")])
    people.merge_fragments(conn, quiet=True)
    assert len(_names(conn)) == 1


def test_merge_blocks_sex_mismatch():
    # forename_key folds Thomasia->thomas, but a woman must NOT merge into a man.
    conn = _merge_db([("Thomas", "Weston", 20, "1300-01-01", "1320-01-01"),
                      ("Thomasia", "Weston", 1, "1305-01-01", "1305-01-01")])
    people.merge_fragments(conn, quiet=True)
    assert len(_names(conn)) == 2
    # Nicholas / Nicholaa likewise
    conn2 = _merge_db([("Nicholas", "Crioll", 40, "1250-01-01", "1270-01-01"),
                       ("Nicholaa", "Crioll", 1, "1255-01-01", "1255-01-01")])
    people.merge_fragments(conn2, quiet=True)
    assert len(_names(conn2)) == 2


def test_merge_keeps_skeleton_colliding_families_apart():
    # de Valence vs de Valoignes share a phonetic skeleton but are distinct
    # families; the strict surname-similarity bar must keep them split.
    conn = _merge_db([("William", "Valencia", 100, "1290-01-01", "1310-01-01"),
                      ("William", "Valoynes", 7, "1290-01-01", "1310-01-01")])
    assert conn.execute("SELECT COUNT(DISTINCT surname_key) FROM persons"
                        ).fetchone()[0] == 1   # same group
    people.merge_fragments(conn, quiet=True)
    assert len(_names(conn)) == 2               # but not merged


def test_overrides_merge(tmp_path):
    import json
    conn = _mini_db()
    people.enrich_people(conn, overrides=None, quiet=True)
    # add a second Sackville to merge away
    conn.execute("INSERT INTO persons(id,slug,canonical_name,display_name,status,"
                 "surname_key) VALUES (99,'a-sackville-alt','Andrew Sakvyle',"
                 "'Andrew Sakvyle','candidate','sklul')")
    ov = tmp_path / "ov.json"
    ov.write_text(json.dumps({"a-sackville-alt": {
        "merge_into": "andrew-de-sackville",
        "description": "Test.", "odnb": "12345"}}), encoding="utf-8")
    res = people.apply_overrides(conn, str(ov))
    assert res["merged"] == 1
    assert conn.execute("SELECT 1 FROM persons WHERE slug='a-sackville-alt'"
                        ).fetchone() is None
    assert "oxforddnb.com" in conn.execute(
        "SELECT odnb_url FROM persons WHERE slug='andrew-de-sackville'"
    ).fetchone()[0]


def test_autocombine_spelling_variants_in_family():
    """'Hugh Martin' and 'Hugh Martine' (same forename, spelling-variant
    surname) auto-combine into one person via merge_fragments."""
    conn = _mini_db()
    for pid, slug, name in [(20, "hugh-martin", "Hugh Martin"),
                            (21, "hugh-martine", "Hugh Martine")]:
        conn.execute("INSERT INTO persons(id,slug,canonical_name,display_name,"
                     "status) VALUES (?,?,?,?, 'candidate')", (pid, slug, name, name))
    conn.execute("INSERT INTO entries(id,entry_text,entry_date,year) VALUES"
                 " (30,'Grant to Hugh Martin of land.','1300-01-01',1300)")
    conn.execute("INSERT INTO entries(id,entry_text,entry_date,year) VALUES"
                 " (31,'Pardon to Hugh Martine.','1305-01-01',1305)")
    conn.execute("INSERT INTO entry_persons(entry_id,person_id,confidence,method)"
                 " VALUES (30,20,0.6,'exact_string'),(31,21,0.6,'exact_string')")
    conn.commit()
    people.enrich_people(conn, overrides=None, quiet=True)
    rows = conn.execute("SELECT id FROM persons WHERE forename='Hugh'"
                        " AND surname_key=(SELECT surname_key FROM persons"
                        " WHERE canonical_name='Hugh Martin' OR"
                        " canonical_name='Hugh Martine' LIMIT 1)").fetchall()
    assert len(rows) == 1, "the two spellings should collapse to one person"
    # both source entries hang off the surviving person
    pid = rows[0][0]
    n = conn.execute("SELECT COUNT(DISTINCT entry_id) FROM entry_persons"
                     " WHERE person_id=?", (pid,)).fetchone()[0]
    assert n == 2


def test_child_clause_creates_parent_too():
    """'Walter, son and heir of John de Grey' must yield BOTH people."""
    conn = _mini_db()
    conn.execute("INSERT INTO entries(id,entry_text,entry_date,year) VALUES"
                 " (10,'Walter, son and heir of John de Grey, to have seisin"
                 " of the lands.','1320-03-01',1320)")
    conn.commit()
    people.enrich_people(conn, overrides=None, quiet=True)
    names = {r[0] for r in conn.execute("SELECT canonical_name FROM persons")}
    assert "Walter de Grey" in names      # child, surname inferred from parent
    assert "John de Grey" in names        # the parent — previously dropped
    # both linked to the entry
    n = conn.execute(
        "SELECT COUNT(DISTINCT person_id) FROM entry_persons WHERE entry_id=10"
    ).fetchone()[0]
    assert n >= 2
    # and a reciprocal relationship exists
    rel = conn.execute(
        "SELECT COUNT(*) FROM person_relationships pr JOIN persons p"
        " ON p.id = pr.person_id WHERE p.canonical_name='John de Grey'"
        " AND pr.role IN ('father','parent')").fetchone()[0]
    assert rel >= 1


def test_a_womans_son_does_not_make_her_a_father():
    """Joan Sakevylle, on the served corpus: "Andrew, son and heir of Joan
    Sakevylle" used to write role='father' on Joan's own record. The
    clause states Andrew's sex, not hers; her own forename does. A fresh
    connection, not `_mini_db()`, which pre-seeds an Andrew de Sackville of
    its own for a different test and would make this one about identity
    resolution instead of the role word."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE entries(id INTEGER PRIMARY KEY, entry_text TEXT,"
        " entry_date TEXT, year INT, date_confidence TEXT);"
        "CREATE TABLE entry_items(id INTEGER PRIMARY KEY, entry_id INT,"
        " item_type TEXT, item_text TEXT);"
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT, display_name TEXT, status TEXT, notes TEXT,"
        " entry_count INT DEFAULT 0);"
        "CREATE TABLE person_variants(id INTEGER PRIMARY KEY, person_id INT,"
        " variant_name TEXT, frequency INT, UNIQUE(person_id, variant_name));"
        "CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INT,"
        " person_id INT, confidence REAL, method TEXT,"
        " UNIQUE(entry_id, person_id));")
    conn.execute("INSERT INTO entries(id,entry_text,entry_date,year) VALUES"
                 " (10,'Andrew, son and heir of Joan Sakevylle, to have"
                 " seisin of the lands.','1320-03-01',1320)")
    conn.commit()
    people.enrich_people(conn, overrides=None, quiet=True)
    role = conn.execute(
        "SELECT pr.role FROM person_relationships pr JOIN persons p"
        " ON p.id = pr.person_id WHERE p.canonical_name='Joan Sakevylle'"
        ).fetchone()
    assert role is not None and role[0] == "mother"
    assert not conn.execute(
        "SELECT 1 FROM person_relationships pr JOIN persons p"
        " ON p.id = pr.person_id WHERE p.canonical_name='Joan Sakevylle'"
        " AND pr.role = 'father'").fetchone()


def test_an_unplaced_sex_gets_parent_not_a_guessed_father():
    """"Walter, son and heir of John de Grey": John's own forename is a
    recognised man's, but this project does not reach for a positive
    "looks male" signal it does not have as rigorously as the female one --
    the safe default where the rolls have not said is 'parent', in both
    directions."""
    from etl.people import _reciprocal_role
    assert _reciprocal_role("son", "John de Grey") == "parent"
    assert _reciprocal_role("daughter", "John de Grey") == "parent"
    assert _reciprocal_role("son", "Some Unknownname") == "parent"


class TestReciprocalRole:
    def test_recognisably_female_forename_becomes_mother(self):
        from etl.people import _reciprocal_role
        for name in ("Joan Sakevylle", "Alice de Grey", "Margaret", "Agnes le Stronge"):
            assert _reciprocal_role("son", name) == "mother", name
            assert _reciprocal_role("daughter", name) == "mother", name

    def test_every_other_role_is_unchanged_from_recip(self):
        from etl.people import _reciprocal_role, _RECIP
        for role in ("wife", "husband", "child", "spouse", "parent"):
            assert _reciprocal_role(role, "irrelevant") == _RECIP[role]

    def test_masculine_a_ending_names_are_not_read_as_female(self):
        """`_looks_female`'s own guard: Latin names ending in -a that are
        men's (Andrea, Luca, Garcia) must not flip a "son of Andrea" into
        "mother of Andrea"."""
        from etl.people import _reciprocal_role
        assert _reciprocal_role("son", "Andrea de Grey") == "parent"
        assert _reciprocal_role("son", "Luca de Grey") == "parent"

    def test_father_and_mother_also_mirror_by_the_related_partys_sex(self):
        """The mirror image of the son/daughter bug, and a real one: on the
        served corpus "father" meets "father" 10,579 times and "mother"
        meets "mother" 584 -- a direct "X, father of Y" clause writing
        "father" straight back onto Y's own profile, because neither
        "father" nor "mother" was ever a `_RECIP` key at all."""
        from etl.people import _reciprocal_role
        assert _reciprocal_role("father", "Joan Sakevylle") == "daughter"
        assert _reciprocal_role("mother", "Joan Sakevylle") == "daughter"
        assert _reciprocal_role("father", "Andrew de Sackville") == "child"
        assert _reciprocal_role("mother", "Andrew de Sackville") == "child"

    def test_sibling_is_the_neutral_word_never_a_guessed_brother(self):
        """The owner's own word for the neutral case ("um IDK there? i think
        'sibling' is fine"), used exactly like parent/child: gendered only
        where the related party's forename reads female, "sibling" (never a
        guessed "brother") everywhere else. Real self-mirroring on the
        served corpus: brother/brother 6,426 of 8,166 rows, sister/sister
        1,114 of 1,521."""
        from etl.people import _reciprocal_role
        assert _reciprocal_role("brother", "Joan de Grey") == "sister"
        assert _reciprocal_role("sister", "Joan de Grey") == "sister"
        assert _reciprocal_role("brother", "John de Grey") == "sibling"
        assert _reciprocal_role("sister", "John de Grey") == "sibling"
        assert _reciprocal_role("brother", "Some Unknownname") == "sibling"

    def test_kinsman_kinswoman_mirrors_to_kin(self):
        """The owner's own call: "kin" is already ordinary English and is
        what the rolls mean, so it is the neutral word -- not a guessed
        "kinsman"."""
        from etl.people import _reciprocal_role
        assert _reciprocal_role("kinsman", "Joan de Grey") == "kinswoman"
        assert _reciprocal_role("kinswoman", "Joan de Grey") == "kinswoman"
        assert _reciprocal_role("kinsman", "John de Grey") == "kin"
        assert _reciprocal_role("kinswoman", "John de Grey") == "kin"

    def test_nephew_niece_uncle_aunt_use_a_plain_phrase_not_a_coinage(self):
        """English has no single ordinary word for "uncle-or-aunt" or
        "nephew-or-niece", and the owner was explicit: prefer a plain phrase
        over a coinage rather than invent one. So the neutral word is that
        phrase, and the gendered word is used only where the related party's
        forename reads female -- never a guessed "uncle" or "nephew"."""
        from etl.people import _reciprocal_role
        assert _reciprocal_role("nephew", "Joan de Grey") == "aunt"
        assert _reciprocal_role("niece", "Joan de Grey") == "aunt"
        assert _reciprocal_role("nephew", "John de Grey") == "uncle or aunt"
        assert _reciprocal_role("niece", "John de Grey") == "uncle or aunt"
        assert _reciprocal_role("uncle", "Joan de Grey") == "niece"
        assert _reciprocal_role("aunt", "Joan de Grey") == "niece"
        assert _reciprocal_role("uncle", "John de Grey") == "nephew or niece"
        assert _reciprocal_role("aunt", "John de Grey") == "nephew or niece"

    def test_cousin_is_untouched_because_it_is_already_symmetric(self):
        """Not in `_GENDERED_RECIP`: a cousin's cousin is a cousin in either
        direction, so the `_RECIP` fallback (role unchanged) was already
        correct and nothing was invented for it."""
        from etl.people import _reciprocal_role
        assert _reciprocal_role("cousin", "Joan de Grey") == "cousin"
        assert _reciprocal_role("cousin", "John de Grey") == "cousin"


def test_sibling_relationship_stays_linked_even_when_the_word_is_neutral():
    """The owner's "important half": whatever word is chosen, the two people
    must stay linked. A sibling clause between two full names creates BOTH
    people and links them in both directions -- gendered word when the
    related forename reads female, neutral "sibling" when it does not --
    and the relationship (person_id <-> related_person_id) is present either
    way, never dropped because the word could not be gendered."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE entries(id INTEGER PRIMARY KEY, entry_text TEXT,"
        " entry_date TEXT, year INT, date_confidence TEXT);"
        "CREATE TABLE entry_items(id INTEGER PRIMARY KEY, entry_id INT,"
        " item_type TEXT, item_text TEXT);"
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT, display_name TEXT, status TEXT, notes TEXT,"
        " entry_count INT DEFAULT 0);"
        "CREATE TABLE person_variants(id INTEGER PRIMARY KEY, person_id INT,"
        " variant_name TEXT, frequency INT, UNIQUE(person_id, variant_name));"
        "CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INT,"
        " person_id INT, confidence REAL, method TEXT,"
        " UNIQUE(entry_id, person_id));")
    conn.execute(
        "INSERT INTO entries(id,entry_text,entry_date,year) VALUES"
        " (10,'Richard le Spenser, brother and heir of Alice le Spenser, to"
        " have seisin of the lands.','1320-03-01',1320),"
        " (11,'Richard le Warde, brother and heir of John le Warde, to have"
        " seisin of the lands.','1321-03-01',1321)")
    conn.commit()
    people.enrich_people(conn, overrides=None, quiet=True)

    # gendered case: Alice's own profile reads "sister", not "brother"
    alice = conn.execute(
        "SELECT pr.role, pr.related_person_id, p2.id AS richard_id FROM"
        " person_relationships pr JOIN persons p ON p.id=pr.person_id"
        " JOIN persons p2 ON p2.canonical_name='Richard le Spenser'"
        " WHERE p.canonical_name='Alice le Spenser'").fetchone()
    assert alice is not None
    assert alice["role"] == "sister"
    assert alice["related_person_id"] == alice["richard_id"]   # link intact

    # neutral case: John's forename doesn't read female -> "sibling", never
    # a guessed "brother" -- but the LINK is still there either way
    john = conn.execute(
        "SELECT pr.role, pr.related_person_id, p2.id AS richard_id FROM"
        " person_relationships pr JOIN persons p ON p.id=pr.person_id"
        " JOIN persons p2 ON p2.canonical_name='Richard le Warde'"
        " WHERE p.canonical_name='John le Warde'").fetchone()
    assert john is not None
    assert john["role"] == "sibling"
    assert john["related_person_id"] == john["richard_id"]     # link intact


class TestIsUnidentifiedName:
    """The owner: "also this is an old problem but we can't show 1 name
    people !! 'joan' is not enough for a person". A bare forename, a name
    sheared to a dangling particle, a bare surname, or a title word sitting
    in the forename slot are all the same thing -- not an individual the
    rolls (or this project) can tell apart from every other one that shares
    the one word -- and `is_unidentified_name` is the one shared test for
    all four, so no display call site has to re-derive it (and risk missing
    a case the way the pre-existing `/people` and `web.circle.biggest()`
    ad hoc `surname <> ''` checks missed the sheared one)."""

    def test_bare_forename_is_unidentified(self):
        assert people.is_unidentified_name("Joan", None) is True
        assert people.is_unidentified_name("Joan", "") is True

    def test_normal_name_is_not_unidentified(self):
        assert people.is_unidentified_name("Andrew", "Sackville") is False

    def test_sheared_particle_surname_is_unidentified(self):
        """"John Fitz": whatever came after "fitz" was lost, and the surname
        field is left empty or holding only the connective -- the same
        bucket a bare forename is, by the same test."""
        assert people.is_unidentified_name("John", "") is True
        for particle in ("fitz", "Fitz", "de", "le", "atte", "of"):
            assert people.is_unidentified_name("Henry", particle) is True, particle

    def test_a_surname_that_merely_contains_a_particle_is_fine(self):
        """The particle check is the WHOLE surname field, not a substring:
        parse_name already strips a leading particle into its own slot, so a
        real surname is never "de la Pole" -- but the guard is exact-match
        on purpose, not "contains", so it cannot false-positive if one ever
        is."""
        assert people.is_unidentified_name("William", "de la Pole") is False

    def test_bare_surname_is_unidentified(self):
        assert people.is_unidentified_name(None, "Grey") is True
        assert people.is_unidentified_name("", "Grey") is True

    def test_title_word_as_forename_is_unidentified(self):
        """"Cardinal de Pel", "Serjeant Thomas" (surname="Thomas", itself a
        forename filed behind a title word): a mis-parse this function does
        not fix, but the record is exactly as far from a real individual as
        a bare "Joan" is, so it is flagged the same way."""
        assert people.is_unidentified_name("Cardinal", "Pel") is True
        assert people.is_unidentified_name("Serjeant", "Thomas") is True
        assert people.is_unidentified_name("cardinal", "Pel") is True  # case-insensitive

    def test_neither_name_at_all_is_unidentified(self):
        assert people.is_unidentified_name(None, None) is True
        assert people.is_unidentified_name("", "") is True


def _unidentified_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, display_name TEXT, forename TEXT,"
        " surname TEXT, titles TEXT, unidentified INT DEFAULT 0);"
        "CREATE TABLE person_relationships(id INTEGER PRIMARY KEY,"
        " person_id INT, related_person_id INT);"
        "CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INT,"
        " person_id INT);")
    return conn


def test_flag_unidentified_names_marks_but_never_deletes():
    """`flag_unidentified_names` writes the column; it must never touch the
    row count, `person_relationships`, or `entry_persons` -- NEVER DELETE A
    READING. A bare "Joan" and a sheared "John Fitz" get flagged; a normal
    name does not."""
    conn = _unidentified_db()
    rows = [
        (1, 'joan', 'Joan', 'Joan', None),
        (2, 'john-fitz', 'John Fitz', 'John', ''),
        (3, 'the-cardinal', 'Cardinal de Pel', 'Cardinal', 'Pel'),
        (4, 'de-grey', 'de Grey', '', 'de Grey'),
        (5, 'andrew-de-sackville', 'Andrew de Sackville', 'Andrew', 'Sackville'),
    ]
    conn.executemany(
        "INSERT INTO persons(id,slug,canonical_name,forename,surname)"
        " VALUES (?,?,?,?,?)", rows)
    conn.execute("INSERT INTO person_relationships(person_id,related_person_id)"
                 " VALUES (1,5)")
    conn.execute("INSERT INTO entry_persons(entry_id,person_id) VALUES (9,1)")
    conn.commit()

    n = people.flag_unidentified_names(conn, quiet=True)
    assert n == 4
    flagged = {r["slug"] for r in conn.execute(
        "SELECT slug FROM persons WHERE unidentified=1")}
    assert flagged == {"joan", "john-fitz", "the-cardinal", "de-grey"}
    andrew = conn.execute(
        "SELECT unidentified FROM persons WHERE slug='andrew-de-sackville'"
    ).fetchone()
    assert andrew["unidentified"] == 0
    # the row, the relationship, and the entry link are all untouched
    assert conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 5
    assert conn.execute(
        "SELECT COUNT(*) FROM person_relationships").fetchone()[0] == 1
    assert conn.execute(
        "SELECT COUNT(*) FROM entry_persons").fetchone()[0] == 1


class TestOfficeRescue:
    """The owner: "just 'constance' is not a person (maaaybe you could do
    Constant, abbess of XX but constance itself is not a useful identity
    name) -- same as the 'joan problem'". A bare forename plus a single
    office IS an identity; a bare forename plus SEVERAL is still a bucket
    of several different office-holders sharing the one word."""

    def test_a_single_office_rescues_a_bare_forename(self):
        conn = _unidentified_db()
        conn.execute(
            "INSERT INTO persons(id,slug,canonical_name,forename,surname,"
            " titles) VALUES (1,'john-fitz','John Fitz','John','',"
            " 'Goldsmith of London')")
        conn.commit()
        n = people.flag_unidentified_names(conn, quiet=True)
        assert n == 0
        row = conn.execute(
            "SELECT unidentified, display_name FROM persons WHERE id=1"
        ).fetchone()
        assert row["unidentified"] == 0
        assert row["display_name"] == "John Fitz, Goldsmith of London"

    def test_several_offices_on_one_bare_forename_stay_a_bucket(self):
        # "Constance", real data: an abbess, a countess of two counties and
        # a duchess -- several women, not one rescued identity
        conn = _unidentified_db()
        conn.execute(
            "INSERT INTO persons(id,slug,canonical_name,forename,surname,"
            " titles) VALUES (1,'constance','Constance','Constance','',"
            " 'Abbess of Wilton; Countess of Brittany; Duchess of Lancaster')")
        conn.commit()
        n = people.flag_unidentified_names(conn, quiet=True)
        assert n == 1
        row = conn.execute(
            "SELECT unidentified, display_name FROM persons WHERE id=1"
        ).fetchone()
        assert row["unidentified"] == 1
        assert row["display_name"] is None    # never touched: not rescued

    def test_a_title_word_in_the_forename_slot_is_never_rescued(self):
        # "Cardinal de Pel": a mis-parse, not a missing distinguisher -- an
        # unrelated title tag must not paper over a corrupted name
        conn = _unidentified_db()
        conn.execute(
            "INSERT INTO persons(id,slug,canonical_name,forename,surname,"
            " titles) VALUES (1,'the-cardinal','Cardinal de Pel','Cardinal',"
            " 'Pel', 'Chaplain of Something')")
        conn.commit()
        n = people.flag_unidentified_names(conn, quiet=True)
        assert n == 1
        row = conn.execute(
            "SELECT unidentified, display_name FROM persons WHERE id=1"
        ).fetchone()
        assert row["unidentified"] == 1
        assert row["display_name"] is None

    def test_a_normal_named_person_with_a_title_is_untouched(self):
        # display_name is only ever written for a RESCUE; a person who was
        # never a bucket keeps whatever display_name the earlier passes gave
        conn = _unidentified_db()
        conn.execute(
            "INSERT INTO persons(id,slug,canonical_name,display_name,"
            " forename,surname,titles) VALUES (1,'william-earl',"
            " 'William de Warenne','William de Warenne','William','Warenne',"
            " 'Earl of Surrey')")
        conn.commit()
        people.flag_unidentified_names(conn, quiet=True)
        row = conn.execute(
            "SELECT unidentified, display_name FROM persons WHERE id=1"
        ).fetchone()
        assert row["unidentified"] == 0
        assert row["display_name"] == "William de Warenne"

    def test_office_rescue_helper_directly(self):
        assert people._office_rescue("Goldsmith of London") == "Goldsmith of London"
        assert people._office_rescue(None) is None
        assert people._office_rescue("") is None
        assert people._office_rescue("Abbess; Abbess of Wilton") is None
        assert people._office_rescue(
            "Abbess of Wilton; Countess of Brittany") is None


class TestDedupRelatedClaims:
    """The owner, reading /person/john-de-mowbray, on a band listing eight
    parents: "but also fyi parent events are also different? like you can't
    have 10 parents haha". `_dedup_related_claims` is the collapsing step
    `etl.personsplit.propose_from_parentage` uses to turn that into evidence:
    distinct PEOPLE, not distinct strings or ids."""

    def test_bare_forename(self):
        assert people._bare_forename("Joan") is True
        assert people._bare_forename("Joan de Grey") is False
        assert people._bare_forename("") is False

    def test_two_distinct_full_names_do_not_collapse(self):
        groups = people._dedup_related_claims(
            [(None, "Roger de Moubray"), (None, "William Moubray")])
        assert len(groups) == 2

    def test_ocr_variant_collapses_into_the_core(self):
        # "Boger" is OCR for "Roger" -- the served corpus's own example
        groups = people._dedup_related_claims(
            [(197143, "Roger de Moubray"), (666033, "Boger de Moubray")])
        assert len(groups) == 1
        assert groups[0]["rep"] == "Roger de Moubray"

    def test_matching_bare_forenames_collapse_into_each_other(self):
        groups = people._dedup_related_claims(
            [(None, "John"), (None, "John"), (None, "John")])
        assert len(groups) == 1
        assert len(groups[0]["claims"]) == 3

    def test_a_bare_forename_does_not_presume_a_fuller_namesake(self):
        """"John" alone must not be folded into "John de Moubray" just
        because it shares the forename -- that would be guessing which of
        possibly several same-forename kin is meant. Under-collapsing keeps
        the resulting count a safe floor, never inflated by a false merge
        and never deflated by a presumptuous one either."""
        groups = people._dedup_related_claims(
            [(None, "John"), (23188, "John de Moubray")])
        assert len(groups) == 2

    def test_same_related_person_id_always_collapses(self):
        # different text, same resolved identity -- trivially one group
        groups = people._dedup_related_claims(
            [(5, "John de Grey"), (5, "John Grey")])
        assert len(groups) == 1
        assert len(groups[0]["claims"]) == 2


def test_clear_self_relations_nulls_identity_keeps_the_reading():
    """A self-relation ("Henry de Percy, son of Henry de Percy") is not a
    softer case of over-merge, it is an outright impossibility -- and NEVER
    DELETE A READING means the row, its role, related_name, entry_id and
    event_type all survive; only the false identity claim goes."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE person_relationships(id INTEGER PRIMARY KEY,"
        " person_id INT, role TEXT, related_name TEXT,"
        " related_person_id INT, entry_id INT, event_type TEXT);")
    conn.execute(
        "INSERT INTO person_relationships(person_id,role,related_name,"
        " related_person_id,entry_id,event_type) VALUES"
        " (15,'son','Henry de Percy',15,999,'inheritance')")   # self-relation
    conn.execute(
        "INSERT INTO person_relationships(person_id,role,related_name,"
        " related_person_id,entry_id,event_type) VALUES"
        " (15,'wife','Idonia de Percy',22,1000,'marriage')")   # a real one
    conn.commit()

    n = people.clear_self_relations(conn, quiet=True)
    assert n == 1

    self_row = conn.execute(
        "SELECT * FROM person_relationships WHERE entry_id=999").fetchone()
    assert self_row["related_person_id"] is None       # identity cleared
    assert self_row["role"] == "son"                    # reading kept
    assert self_row["related_name"] == "Henry de Percy"  # reading kept
    assert self_row["event_type"] == "inheritance"       # reading kept

    real_row = conn.execute(
        "SELECT * FROM person_relationships WHERE entry_id=1000").fetchone()
    assert real_row["related_person_id"] == 22           # untouched

    assert conn.execute(
        "SELECT COUNT(*) FROM person_relationships").fetchone()[0] == 2


def test_fold_duplicates_merge_and_confirmed_survives():
    """Fold-identical person rows are one envelope; a confirmed row wins."""
    import sqlite3
    from etl.people import merge_fold_duplicates
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " status TEXT DEFAULT 'candidate', entry_count INT);"
        "CREATE TABLE person_variants (person_id INT, variant_name TEXT,"
        " frequency INT, UNIQUE(person_id, variant_name));"
        "CREATE TABLE person_relationships (person_id INT, related_person_id INT);"
        "CREATE TABLE entry_persons (entry_id INT, person_id INT,"
        " confidence REAL, method TEXT, UNIQUE(entry_id, person_id));"
        "INSERT INTO persons VALUES (1, 'William de  Say', 'candidate', 9);"
        "INSERT INTO persons VALUES (2, 'William de Say', 'confirmed', 2);"
        "INSERT INTO persons VALUES (3, 'Thorpe Waterville', 'candidate', 1);"
        "INSERT INTO entry_persons VALUES (100, 1, 0.9, 'x');"
        "INSERT INTO entry_persons VALUES (101, 2, 0.9, 'x');")
    n = merge_fold_duplicates(conn, quiet=True)
    assert n == 1
    left = conn.execute("SELECT id, status FROM persons"
                        " WHERE canonical_name LIKE 'William%'").fetchall()
    assert len(left) == 1 and left[0]["status"] == "confirmed"
    # both entries now on the survivor
    assert conn.execute("SELECT COUNT(*) FROM entry_persons WHERE person_id=?",
                        (left[0]["id"],)).fetchone()[0] == 2


def test_index_variant_spellings_fold_person_rows():
    """A row whose full name folds onto another person's editor-attested
    spelling merges into that envelope (the Burghersh case)."""
    import sqlite3
    from etl.people import merge_from_index_variants
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " status TEXT DEFAULT 'candidate', entry_count INT);"
        "CREATE TABLE person_variants (person_id INT, variant_name TEXT,"
        " frequency INT, source TEXT, UNIQUE(person_id, variant_name));"
        "CREATE TABLE person_relationships (person_id INT, related_person_id INT);"
        "CREATE TABLE entry_persons (entry_id INT, person_id INT,"
        " confidence REAL, method TEXT, UNIQUE(entry_id, person_id));"
        "INSERT INTO persons VALUES (1, 'Robert de Burghersh', 'candidate', 340);"
        "INSERT INTO persons VALUES (2, 'Robert de Burghers', 'candidate', 6);"
        "INSERT INTO persons VALUES (3, 'Robert de Say', 'candidate', 4);"
        "INSERT INTO person_variants VALUES (1, 'Robert de Burghers', 1, 'printed-index');"
        "INSERT INTO entry_persons VALUES (100, 1, 0.9, 'x');"
        "INSERT INTO entry_persons VALUES (101, 2, 0.9, 'x');")
    n = merge_from_index_variants(conn, quiet=True)
    assert n == 1
    assert conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM entry_persons WHERE person_id=1"
                        ).fetchone()[0] == 2


class TestNumeralGarble:
    def test_mangled_numerals_are_flagged(self):
        from etl.persons import numeral_garble
        for t in ("ITI", "IIT", "VIL", "TIL", "JII", "IIl", "LIT", "1II"):
            assert numeral_garble(t), t

    def test_valid_numerals_and_real_names_are_not(self):
        from etl.persons import numeral_garble
        for t in ("XXII", "III", "XIII", "Till", "Smith", "Vaux", "IV"):
            assert not numeral_garble(t), t


class TestIndexFamilyLabels:
    def _conn(self):
        import sqlite3
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE printed_index (headword TEXT, entry_type TEXT)")
        c.execute("CREATE TABLE name_xrefs (source_name TEXT,"
                  " target_name TEXT, n_seen INTEGER)")
        return c

    def test_editors_choice_beats_corpus_frequency(self):
        from etl.people import build_family_labels, preferred_family_label
        c = self._conn()
        # the indexes file the family under Sandwico; one See-ref folds in
        c.executemany("INSERT INTO printed_index VALUES (?, 'person')",
                      [("Sandwico",)] * 5 + [("Sandwyco",)] * 2)
        c.execute("INSERT INTO name_xrefs VALUES ('Sandewyco', 'Sandwico', 3)")
        build_family_labels(c, quiet=True)
        members = [{"surname": "Sandwyco", "entry_count": 2145,
                    "canonical_name": "John de Sandwyco"}]
        from etl.phonetic import skeleton
        key = skeleton("Sandwico")
        assert preferred_family_label(c, members, [key]) == "Sandwico"

    def test_junk_headwords_and_cross_family_refs_are_ignored(self):
        from etl.people import build_family_labels
        c = self._conn()
        c.executemany(
            "INSERT INTO printed_index VALUES (?, 'person')",
            [("Sandwich and district",), ("John",), ("Sa",), ("Sandwich (",)])
        # a See-ref whose ends are different families must not vote
        c.execute("INSERT INTO name_xrefs VALUES ('Sandwich', 'Downs', 9)")
        assert build_family_labels(c, quiet=True) <= 1   # only 'Sandwich(' -> 'Sandwich'

    def test_silent_index_falls_back_to_corpus_label(self):
        from etl.people import build_family_labels, preferred_family_label
        c = self._conn()
        build_family_labels(c, quiet=True)
        members = [{"surname": "Nevill", "entry_count": 10,
                    "canonical_name": "Ralph de Nevill"}]
        assert preferred_family_label(c, members, ["nevl"]) == "Nevill"


class TestFragmentPurge:
    def _c(self):
        import sqlite3
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, surname TEXT,"
                  " canonical_name TEXT, entry_count INTEGER DEFAULT 0)")
        c.execute("CREATE TABLE entry_persons (entry_id INTEGER, person_id INTEGER)")
        c.execute("CREATE TABLE printed_index (headword TEXT)")
        c.execute("CREATE TABLE name_xrefs (source_name TEXT, target_name TEXT)")
        return c

    def test_page_damage_goes_but_index_attested_names_stay(self):
        from etl.people import purge_fragment_persons
        c = self._c()
        for n, s in (("John Wvght", "Wvght"), ("Ralph Scct", "Scct"),
                     ("Henry Eu", "Eu"), ("Ralph Nevill", "Nevill")):
            c.execute("INSERT INTO persons (surname, canonical_name)"
                      " VALUES (?,?)", (s, n))
        c.execute("INSERT INTO printed_index VALUES ('Eu, county of')")
        assert purge_fragment_persons(c, quiet=True) == 2
        left = {r[0] for r in c.execute("SELECT surname FROM persons")}
        assert left == {"Eu", "Nevill"}

    def test_idempotent(self):
        from etl.people import purge_fragment_persons
        c = self._c()
        c.execute("INSERT INTO persons (surname, canonical_name)"
                  " VALUES ('THR','John THR')")
        assert purge_fragment_persons(c, quiet=True) == 1
        assert purge_fragment_persons(c, quiet=True) == 0


class TestIndexFamilyUnification:
    def _c(self):
        import sqlite3
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, surname TEXT,"
                  " surname_key TEXT, entry_count INTEGER DEFAULT 0)")
        c.execute("CREATE TABLE name_xrefs (source_name TEXT, target_name TEXT,"
                  " n_seen INTEGER DEFAULT 1)")
        return c

    def _family(self, c, *names_and_counts):
        from etl.phonetic import skeleton
        for name, n in names_and_counts:
            c.execute("INSERT INTO persons (surname, surname_key, entry_count)"
                      " VALUES (?,?,?)", (name, skeleton(name), n))

    def _keys(self, c):
        return {r[0] for r in c.execute("SELECT DISTINCT surname_key FROM persons")}

    def test_one_family_split_by_a_fused_article_is_reunited(self):
        from etl.people import unify_families_by_index
        from etl.phonetic import skeleton
        c = self._c()
        self._family(c, ("Especer", 840), ("Lespicer", 21), ("Spicer", 201))
        c.execute("INSERT INTO name_xrefs VALUES ('Especer','Spicer',4)")
        c.execute("INSERT INTO name_xrefs VALUES ('Lespicer','Spicer',14)")
        unify_families_by_index(c, quiet=True)
        keys = self._keys(c)
        assert len(keys) == 1, keys          # one family, not three
        # the best-attested spelling's key survives
        assert keys == {skeleton("Especer")}

    def test_a_chain_cannot_walk_from_one_family_to_another(self):
        """The served corpus put 39 men named Henry under the Eure family.

        skeleton('Henry') is 'henr' and skeleton('Eyre') is 'er': the sound
        key had them right. A chain of cross-references walked them together,
        one plausible step at a time, and no single step looked wrong. So a
        key may only join a group every member of which it actually resembles.
        """
        from etl.people import unify_families_by_index
        from etl.phonetic import skeleton
        c = self._c()
        self._family(c, ("Eure", 600), ("Heir", 200), ("Henry", 300))
        # each link is individually plausible; together they are a walk
        c.execute("INSERT INTO name_xrefs VALUES ('Eure','Heir',4)")
        c.execute("INSERT INTO name_xrefs VALUES ('Heir','Henry',4)")
        unify_families_by_index(c, quiet=True)
        keys = self._keys(c)
        assert skeleton("Henry") in keys, (
            "Henry was walked into another family through an intermediate")

    def test_the_bridge_family_is_not_welded_to_both_ends(self):
        """de Burgh and atte Brigge are two families; Brugge sits between."""
        from etl.people import unify_families_by_index
        from etl.phonetic import skeleton
        c = self._c()
        self._family(c, ("Burgh", 900), ("Brugge", 300), ("Brigge", 200))
        c.execute("INSERT INTO name_xrefs VALUES ('Burgh','Brugge',4)")
        c.execute("INSERT INTO name_xrefs VALUES ('Brugge','Brigge',4)")
        unify_families_by_index(c, quiet=True)
        key = {r["surname"]: r["surname_key"] for r in
               c.execute("SELECT surname, surname_key FROM persons")}
        # Brugge and Brigge may well be one name; the point is that neither
        # of them may reach Burgh, which resembles neither.
        assert key["Burgh"] != key["Brigge"], (
            "Brigge was welded to Burgh through Brugge")
        assert key["Burgh"] != key["Brugge"]

    def test_the_latin_and_the_vernacular_still_join(self):
        """Mortuo Mari = Mortimer is the join the person page depends on.
        Any tightening that loses it has failed, whatever else it fixes."""
        from etl.people import unify_families_by_index
        c = self._c()
        self._family(c, ("Mortuo Mari", 900), ("Mortimer", 400))
        c.execute("INSERT INTO name_xrefs VALUES ('Mortimer','Mortuo Mari',6)")
        unify_families_by_index(c, quiet=True)
        assert len(self._keys(c)) == 1, "the Latin/vernacular join was lost"

    def test_a_reference_to_another_family_never_merges(self):
        from etl.people import unify_families_by_index
        c = self._c()
        self._family(c, ("Sandwich", 10), ("Downs", 10))
        c.execute("INSERT INTO name_xrefs VALUES ('Sandwich','Downs',9)")
        assert unify_families_by_index(c, quiet=True) == 0
        assert len(self._keys(c)) == 2

    def test_a_reference_only_one_volume_prints_is_a_scan_not_an_editor(self):
        """'Giyfford. See Clifford.' is the scan's reading of 'Clyfford', and
        it moved the whole Giffard family under Clifford's key."""
        from etl.people import unify_families_by_index
        from etl.phonetic import skeleton
        c = self._c()
        self._family(c, ("Giffard", 2427), ("Clifford", 3626))
        c.execute("INSERT INTO name_xrefs VALUES ('Giyfford','Clifford',1)")
        assert unify_families_by_index(c, quiet=True) == 0
        assert self._keys(c) == {skeleton("Giffard"), skeleton("Clifford")}

    def test_the_same_reference_in_several_volumes_is_the_editors_speaking(self):
        from etl.people import unify_families_by_index
        c = self._c()
        self._family(c, ("Lescrope", 364), ("Scrope", 968))
        c.execute("INSERT INTO name_xrefs VALUES ('Lescrope','Scrope',9)")
        assert unify_families_by_index(c, quiet=True) == 1
        assert len(self._keys(c)) == 1

    def test_a_refusal_is_asked_about_every_word_the_skeleton_carries(self, monkeypatch):
        """The served-corpus case, reproduced from the real name_xrefs rows.

        "Wheston. See Whetstone." is real and printed in three volumes --
        Wheston truly is a spelling of Whetstone -- but skeleton('Wheston')
        is skeleton('Weston'), a name attested in dozens of counties and
        nothing to do with either word. Refusing the pair the printed PLACE
        index actually has evidence about, Weston/Whetstone, used to do
        nothing: the group check built its one-representative-per-key set
        with `setdefault`, first word wins, and 'Woldweston. See Weston.'
        happened to be read before 'Wheston. See Whetstone.' was, so
        `members['westn']` held only 'Wheston' when the pair was tested --
        never 'Weston', the only word a refusal was ever written about. A
        person named Whetstan (skeleton wetstn, on neither printed line)
        rode the merge in on that account, silently, on the actual site.

        Woldweston has to keep merging in the same breath: refusing more
        than the evidence refuses is the same bug in the other direction.
        """
        from etl.people import unify_families_by_index
        import etl.people as people_module
        c = self._c()
        self._family(c, ("Weston", 900), ("Whetstan", 2), ("Woldweston", 1))
        c.execute("INSERT INTO name_xrefs VALUES ('Wheston','Whetstone',3)")
        c.execute("INSERT INTO name_xrefs VALUES ('Woldweston','Weston',3)")
        monkeypatch.setattr(people_module.surnamepairs, "load",
                            lambda *a, **kw: {("weston", "whetstone")})
        unify_families_by_index(c, quiet=True)
        keys = {r[0]: r[1] for r in
               c.execute("SELECT surname, surname_key FROM persons")}
        assert keys["Whetstan"] != keys["Weston"], (
            "a refusal of Weston/Whetstone must stop Whetstan riding in on"
            " Wheston's coattails")
        assert keys["Woldweston"] == keys["Weston"], (
            "an unrefused pair with real tied evidence must still merge")


class TestFamilyKeySplits:
    """"de Insula" (Lisle) held 25 forms on the served corpus -- Isle, Lyle
    and Lisle genuinely among them, tied by 24, 22 and 18 volumes of the
    editors' own cross-references, and also Jussel, Jocell' and
    Ijaunceliui, tied to nothing at all. `unify_families_by_index` only
    ever welds; nothing tore a key like this back apart before now."""

    def _c(self):
        import sqlite3
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, surname TEXT,"
                  " surname_key TEXT, entry_count INTEGER DEFAULT 0)")
        c.execute("CREATE TABLE name_xrefs (source_name TEXT, target_name TEXT,"
                  " n_seen INTEGER DEFAULT 1)")
        return c

    def _family(self, c, key, *names_and_counts):
        for name, n in names_and_counts:
            c.execute("INSERT INTO persons (surname, surname_key, entry_count)"
                      " VALUES (?,?,?)", (name, key, n))

    def test_an_orphan_with_no_evidence_is_proposed_for_a_split(self):
        from etl.people import family_key_split_candidates
        c = self._c()
        self._family(c, "insl", ("Insula", 3722), ("Insala", 4), ("Ijaunceliui", 1))
        c.execute("INSERT INTO name_xrefs VALUES ('Insula','Insala',3)")
        rows = family_key_split_candidates(c)
        assert len(rows) == 1
        assert rows[0]["forms"] == "Ijaunceliui"
        assert rows[0]["old_key"] == "insl"
        assert rows[0]["core_label"] == "Insula"

    def test_ocr_noise_of_the_core_is_not_split_even_with_no_evidence(self):
        """"Insala", "Insola" and "Insulu" have no cross-reference either --
        nobody cross-references a typo -- but each is one letter from
        "Insula" and must stay put; only "Ijaunceliui", which is not a
        plausible misreading of anything, comes out."""
        from etl.people import family_key_split_candidates
        c = self._c()
        self._family(c, "insl", ("Insula", 3722), ("Insala", 4),
                    ("Insola", 1), ("Insulu", 1), ("Ijaunceliui", 1))
        c.execute("INSERT INTO name_xrefs VALUES ('Insula','Insala',3)")
        rows = family_key_split_candidates(c)
        assert [r["forms"] for r in rows] == ["Ijaunceliui"]

    def test_a_key_every_member_is_tied_to_is_not_a_candidate(self):
        from etl.people import family_key_split_candidates
        c = self._c()
        self._family(c, "isl", ("Isle", 11), ("Lisle", 18), ("Lyle", 22))
        c.execute("INSERT INTO name_xrefs VALUES ('Isle','Lisle',18)")
        c.execute("INSERT INTO name_xrefs VALUES ('Lisle','Lyle',22)")
        assert family_key_split_candidates(c) == []

    def test_fewer_than_min_forms_is_never_a_candidate(self):
        from etl.people import family_key_split_candidates
        c = self._c()
        self._family(c, "isl", ("Isle", 11), ("Jussel", 1))
        assert family_key_split_candidates(c) == []

    def test_propose_then_apply_moves_only_the_unevidenced_form(self, tmp_path):
        from etl.people import propose_family_key_splits, apply_family_key_splits
        c = self._c()
        self._family(c, "insl", ("Insula", 3722), ("Insala", 4), ("Ijaunceliui", 1))
        c.execute("INSERT INTO name_xrefs VALUES ('Insula','Insala',3)")
        path = str(tmp_path / "splits.csv")
        added, promoted = propose_family_key_splits(c, csv_path=path, quiet=True)
        assert added == 1 and promoted == 1        # a lone, 1-entry orphan acts
        assert apply_family_key_splits(c, csv_path=path, quiet=True) == 1
        keys = {r[0]: r[1] for r in c.execute("SELECT surname, surname_key FROM persons")}
        assert keys["Ijaunceliui"] != "insl"
        assert keys["Insula"] == "insl" and keys["Insala"] == "insl"

    def test_a_well_attested_orphan_is_proposed_but_not_acted(self, tmp_path):
        """A singleton spelling with real weight behind it (>10 entries) is
        not the Jussel shape: it stays in the queue for a human, and an
        un-promoted proposal changes nothing on disk."""
        from etl.people import propose_family_key_splits, apply_family_key_splits
        c = self._c()
        self._family(c, "insl", ("Insula", 3722), ("Insala", 4), ("Somename", 40))
        c.execute("INSERT INTO name_xrefs VALUES ('Insula','Insala',3)")
        path = str(tmp_path / "splits.csv")
        added, promoted = propose_family_key_splits(c, csv_path=path, quiet=True)
        assert added == 1 and promoted == 0
        assert apply_family_key_splits(c, csv_path=path, quiet=True) == 0
        keys = {r[0]: r[1] for r in c.execute("SELECT surname, surname_key FROM persons")}
        assert keys["Somename"] == "insl"

    def test_a_multi_form_orphan_is_proposed_but_not_acted(self, tmp_path):
        """A real sub-cluster the skeleton also welded on (two spellings
        tied to EACH OTHER but not to the core) is a family the corpus
        attests on its own terms -- worth a human's attention, not a
        machine's silent move."""
        from etl.people import propose_family_key_splits, apply_family_key_splits
        c = self._c()
        self._family(c, "er", ("Aer", 40), ("Air", 12),
                    ("Eure", 3), ("Evere", 4))
        c.execute("INSERT INTO name_xrefs VALUES ('Aer','Air',5)")
        c.execute("INSERT INTO name_xrefs VALUES ('Eure','Evere',4)")
        path = str(tmp_path / "splits.csv")
        added, promoted = propose_family_key_splits(c, csv_path=path, quiet=True)
        assert added == 1 and promoted == 0
        assert apply_family_key_splits(c, csv_path=path, quiet=True) == 0

    def test_a_human_rejection_survives_a_rerun(self, tmp_path):
        from etl.people import propose_family_key_splits, apply_family_key_splits
        c = self._c()
        self._family(c, "insl", ("Insula", 3722), ("Insala", 4), ("Ijaunceliui", 1))
        c.execute("INSERT INTO name_xrefs VALUES ('Insula','Insala',3)")
        path = str(tmp_path / "splits.csv")
        propose_family_key_splits(c, csv_path=path, quiet=True)
        # a curator overrules the machine: Ijaunceliui really is Insula's
        import csv as _csv
        with open(path, newline="", encoding="utf-8") as f:
            reader = _csv.DictReader(f)
            fields, rows = reader.fieldnames, list(reader)
        for r in rows:
            if r["old_key"] == "insl":
                r["status"], r["decided_by"] = "rejected", "a-human"
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = _csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        # a rerun of propose must not revive it, and apply must not act on it
        added, promoted = propose_family_key_splits(c, csv_path=path, quiet=True)
        assert added == 0 and promoted == 0
        assert apply_family_key_splits(c, csv_path=path, quiet=True) == 0
        keys = {r[0]: r[1] for r in c.execute("SELECT surname, surname_key FROM persons")}
        assert keys["Ijaunceliui"] == "insl"


def test_a_span_ignores_a_date_we_do_not_trust():
    """One misread numeral should not stretch a life across four centuries."""
    conn = _mini_db()                       # person 1 is attested in 1300
    conn.execute("INSERT INTO entries (id, entry_text, entry_date, year,"
                 " date_confidence) VALUES (9,'x','1061-01-01',1061,'uncertain')")
    conn.execute("INSERT INTO entry_persons (entry_id, person_id) VALUES (9,1)")
    people.ensure_schema(conn)
    people.derive_core(conn)
    assert tuple(conn.execute(
        "SELECT date_min, date_max FROM persons WHERE id=1").fetchone()) \
        == ("1300-01-01", "1300-01-01")


def test_a_person_attested_only_in_uncertain_dates_keeps_them():
    conn = _mini_db()
    conn.execute("INSERT INTO persons (id, slug, canonical_name, status)"
                 " VALUES (2,'p','John de Foo','candidate')")
    conn.execute("INSERT INTO entries (id, entry_text, entry_date, year,"
                 " date_confidence) VALUES (9,'x','1300-01-01',1300,'uncertain')")
    conn.execute("INSERT INTO entry_persons (entry_id, person_id) VALUES (9,2)")
    people.ensure_schema(conn)
    people.derive_core(conn)
    assert conn.execute("SELECT date_min FROM persons WHERE id=2").fetchone()[0] \
        == "1300-01-01"


def test_a_closed_connection_cannot_lend_its_schema_to_the_next_one():
    """CPython reuses an id once the object it named is collected, so a cache
    keyed on id(conn) alone will hand one database's schema map to another."""
    import gc
    from etl.people import _refs_for
    a = sqlite3.connect(":memory:")
    a.executescript("CREATE TABLE persons (id INTEGER PRIMARY KEY);"
                    "CREATE TABLE kin (person_id INT, related_person_id INT);")
    assert ("kin", "related_person_id") in _refs_for(a)
    a.close()
    del a
    gc.collect()
    b = sqlite3.connect(":memory:")
    b.executescript("CREATE TABLE persons (id INTEGER PRIMARY KEY);"
                    "CREATE TABLE only_here (person_id INT);")
    assert _refs_for(b) == [("only_here", "person_id")]


class TestOrphanedLinks:
    """A reparse replaces entries; whatever pointed at the old ones is debris."""

    def _db(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT);"
            "CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT,"
            " canonical_name TEXT, status TEXT, entry_count INT DEFAULT 0);"
            "CREATE TABLE entry_persons (id INTEGER PRIMARY KEY, entry_id INT,"
            " person_id INT, UNIQUE(entry_id, person_id));")
        conn.execute("INSERT INTO entries (id, entry_text) VALUES (1, 'x')")
        conn.execute("INSERT INTO persons (id, slug, canonical_name, status)"
                     " VALUES (1, 'p', 'John de Foo', 'candidate')")
        conn.executemany("INSERT INTO entry_persons (entry_id, person_id)"
                         " VALUES (?, 1)", [(1,), (99,), (98,)])
        return conn

    def test_a_count_never_includes_an_entry_that_is_gone(self):
        conn = self._db()
        people.recount(conn)
        assert conn.execute("SELECT entry_count FROM persons").fetchone()[0] == 1

    def test_pruning_removes_only_the_dead_links(self):
        from etl.db import orphan_counts, prune_orphans
        conn = self._db()
        assert orphan_counts(conn) == {"entry_persons.entry_id": 2}
        prune_orphans(conn, quiet=True)
        assert orphan_counts(conn) == {}
        assert conn.execute("SELECT COUNT(*) FROM entry_persons").fetchone()[0] == 1


class TestDanglingLinks:
    """Every link, not only the ones pointing at entries."""

    def _db(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INT);"
            "CREATE TABLE locations (id INTEGER PRIMARY KEY);"
            "CREATE TABLE persons (id INTEGER PRIMARY KEY);"
            "CREATE TABLE entry_places (id INTEGER PRIMARY KEY, entry_id INT,"
            " location_id INT);")
        conn.execute("INSERT INTO locations (id) VALUES (1)")
        conn.execute("INSERT INTO entries (id, location_id) VALUES (1, 1)")
        conn.execute("INSERT INTO entries (id, location_id) VALUES (2, 77)")
        conn.executemany("INSERT INTO entry_places (entry_id, location_id)"
                         " VALUES (1, ?)", [(1,), (77,)])
        return conn

    def test_a_junction_row_with_a_dead_link_goes(self):
        from etl.db import prune_orphans
        conn = self._db()
        prune_orphans(conn, quiet=True)
        assert conn.execute("SELECT COUNT(*) FROM entry_places").fetchone()[0] == 1

    def test_an_entry_keeps_its_row_and_loses_only_the_link(self):
        """Deleting an entry because its place was tidied away would be a cure
        worse than any disease."""
        from etl.db import prune_orphans
        conn = self._db()
        prune_orphans(conn, quiet=True)
        assert conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 2
        assert conn.execute("SELECT location_id FROM entries WHERE id=2"
                            ).fetchone()[0] is None


class TestCompoundSurnames:
    """de Mortuo Mari is Mortimer; de Mari is the tail of it."""

    def _db(self, canonical, variant, freq=100):
        conn = _mini_db()
        conn.execute("INSERT INTO persons (id, slug, canonical_name, status)"
                     " VALUES (9, 'x', ?, 'candidate')", (canonical,))
        conn.execute("INSERT INTO person_variants (person_id, variant_name,"
                     " frequency) VALUES (9, ?, ?)", (variant, freq))
        people.ensure_schema(conn)
        people.derive_core(conn)
        return conn

    def _shown(self, conn):
        return conn.execute("SELECT display_name FROM persons WHERE id=9"
                            ).fetchone()[0]

    def test_the_whole_form_becomes_the_name_shown(self):
        conn = self._db("Roger de Mari", "Roger de Mortuo Mari")
        people.restore_compound_surnames(conn, quiet=True)
        assert self._shown(conn) == "Roger de Mortuo Mari"

    def test_a_different_surname_is_never_grafted_on(self):
        conn = self._db("William de Sutton", "William de Bereford")
        people.restore_compound_surnames(conn, quiet=True)
        assert self._shown(conn) != "William de Bereford"

    def test_only_a_known_latin_head_may_be_restored(self):
        conn = self._db("John de Weston", "John de Market Weston")
        people.restore_compound_surnames(conn, quiet=True)
        assert self._shown(conn) != "John de Market Weston"

    def test_the_best_attested_whole_form_wins(self):
        conn = self._db("Roger de Mari", "Roger de Mortuo Mari", freq=400)
        conn.execute("INSERT INTO person_variants (person_id, variant_name,"
                     " frequency) VALUES (9, 'Roger de Monte Mari', 3)")
        people.restore_compound_surnames(conn, quiet=True)
        assert self._shown(conn) == "Roger de Mortuo Mari"


class TestFamilyLabelNeverRenamesAMan:
    """A family key is a sound, and a sound gathers more than one family."""

    def _db(self, canonical, surname, key, label):
        conn = _mini_db()
        people.ensure_schema(conn)
        conn.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                     " surname, surname_key, entry_count)"
                     " VALUES (9, 'x', ?, 'candidate', ?, ?, 50)",
                     (canonical, surname, key))
        conn.execute("CREATE TABLE IF NOT EXISTS family_labels"
                     " (surname_key TEXT PRIMARY KEY, label TEXT)")
        conn.execute("INSERT INTO family_labels VALUES (?, ?)", (key, label))
        return conn

    def _shown(self, conn):
        r = conn.execute("SELECT display_name, canonical_name FROM persons"
                         " WHERE id=9").fetchone()
        return r[0] or r[1]          # unset means "shown as written"

    def test_a_spelling_of_his_own_name_is_applied(self):
        conn = self._db("John de Wylughby", "Wylughby", "wlgb", "Willoughby")
        people.standardize_display_names(conn, quiet=True)
        assert self._shown(conn) == "John de Willoughby"

    def test_a_different_name_from_the_same_sound_is_not(self):
        conn = self._db("Bartholomew de Burgherssh", "Burgherssh", "bartn",
                        "Barton")
        people.standardize_display_names(conn, quiet=True)
        assert self._shown(conn) == "Bartholomew de Burgherssh"


class TestSpotCheckStaysOutOfTheRepo:
    """Running the tests must not rewrite the curator's audit file."""

    def test_an_in_memory_database_writes_nothing(self, tmp_path):
        conn = _mini_db()
        assert people.spot_check_path(conn) is None
        people.write_spot_check(conn)          # must not raise, must not write
        assert not (tmp_path / "person_spot_check.md").exists()

    def test_a_real_database_writes_beside_itself(self, tmp_path):
        db = tmp_path / "corpus.db"
        conn = sqlite3.connect(str(db))
        conn.row_factory = sqlite3.Row
        conn.executescript(
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
            " entry_text TEXT);"
            "CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT,"
            " canonical_name TEXT, status TEXT, entry_count INT);"
            "CREATE TABLE entry_persons (entry_id INT, person_id INT);")
        conn.execute("INSERT INTO persons VALUES (1,'p','John de Foo','candidate',1)")
        assert people.spot_check_path(conn) == str(tmp_path / "person_spot_check.md")
        people.write_spot_check(conn)
        assert (tmp_path / "person_spot_check.md").exists()


class TestFamilyUnificationDoesNotChain:
    """A~B and B~C must not weld A to C: the corpus is not transitive."""

    def _db(self, xrefs, surnames):
        conn = _mini_db()
        people.ensure_schema(conn)
        conn.execute("CREATE TABLE IF NOT EXISTS name_xrefs (id INTEGER PRIMARY"
                     " KEY, source_name TEXT, target_name TEXT,"
                     " source_key TEXT, target_key TEXT, n_seen INT)")
        for a, b in xrefs:
            # two volumes: enough for the editors to be speaking, so these
            # tests measure the SHAPE rules and not the volume gate
            conn.execute("INSERT INTO name_xrefs (source_name, target_name,"
                         " n_seen) VALUES (?,?,2)", (a, b))
        from etl.phonetic import skeleton
        for i, (sur, n) in enumerate(surnames, start=50):
            conn.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                         " surname, surname_key, entry_count)"
                         " VALUES (?,?,?,'candidate',?,?,?)",
                         (i, f"p{i}", f"John de {sur}", sur, skeleton(sur), n))
        return conn

    def _key(self, conn, sur):
        return conn.execute("SELECT surname_key FROM persons WHERE surname=?",
                            (sur,)).fetchone()[0]

    def test_one_name_spelled_two_ways_still_unifies(self):
        conn = self._db([("Especer", "Spicer")], [("Especer", 10), ("Spicer", 90)])
        people.unify_families_by_index(conn, quiet=True)
        assert self._key(conn, "Especer") == self._key(conn, "Spicer")

    def test_a_chain_does_not_weld_unlike_names(self):
        """Market and Langton are not one family however the chain runs."""
        conn = self._db([("Market", "Markel"), ("Markel", "Langton")],
                        [("Market", 800), ("Markel", 5), ("Langton", 400)])
        people.unify_families_by_index(conn, quiet=True)
        assert self._key(conn, "Market") != self._key(conn, "Langton")


class TestAVariantMustBeTheSameName:
    """The index re-extraction resolves against; a wrong variant here is
    self-perpetuating."""

    def _db(self, canonical, variants):
        conn = _mini_db()
        people.ensure_schema(conn)
        conn.execute("INSERT INTO persons (id, slug, canonical_name, status)"
                     " VALUES (7, 'x', ?, 'candidate')", (canonical,))
        conn.executemany("INSERT INTO person_variants (person_id, variant_name,"
                         " frequency) VALUES (7,?,?)", variants)
        return conn

    def test_another_mans_name_is_not_identity(self):
        conn = self._db("William de Sutton", [("William de Bereford", 1211)])
        idx = people.person_index(conn)
        from etl.textnorm import fold_name
        assert fold_name("William de Sutton") in idx
        assert not any("bereford" in k for k in idx)

    def test_a_spelling_of_his_own_name_still_is(self):
        conn = self._db("John de Nevill", [("John de Nevill'", 300),
                                           ("John de Nevil", 50)])
        idx = people.person_index(conn)
        assert len([k for k in idx if "nevil" in k]) >= 2

    def test_a_dropped_latin_head_still_is(self):
        conn = self._db("Roger de Mari", [("Roger de Mortuo Mari", 3429)])
        assert any("mortuo" in k for k in people.person_index(conn))


class TestAnotherMansNameAndHisEntries:
    """Fixing the index stops the pooling; it does not undo it. The rows the
    old index wrote outlive it, and the entries end up on BOTH men."""

    def _db(self, envelope="William de Sutton", other="William de Bereford",
            status="candidate"):
        conn = _mini_db()
        people.ensure_schema(conn)
        conn.execute("INSERT INTO persons (id, slug, canonical_name, status)"
                     " VALUES (10,'env',?,?)", (envelope, status))
        conn.execute("INSERT INTO persons (id, slug, canonical_name, status)"
                     " VALUES (11,'oth',?, 'candidate')", (other,))
        conn.executemany("INSERT INTO person_variants (person_id, variant_name,"
                         " frequency) VALUES (?,?,?)",
                         [(10, envelope, 501), (10, other, 1211),
                          (11, other, 1211)])
        return conn

    def _link(self, conn, eid, text, pids):
        conn.execute("INSERT INTO entries (id, entry_text) VALUES (?,?)",
                     (eid, text))
        conn.executemany("INSERT INTO entry_persons (entry_id, person_id)"
                         " VALUES (?,?)", [(eid, p) for p in pids])

    def _links(self, conn, pid):
        return {r[0] for r in conn.execute(
            "SELECT entry_id FROM entry_persons WHERE person_id=?", (pid,))}

    def test_a_duplicated_entry_goes_back_to_the_man_it_names(self):
        conn = self._db()
        self._link(conn, 20, "Grant to William de Bereford of the manor.",
                   [10, 11])
        out = people.retire_other_mens_names(conn, quiet=True)
        assert out["links"] == 1 and out["names"] == 1
        assert self._links(conn, 10) == set()      # never his
        assert self._links(conn, 11) == {20}       # still attributed

    def test_an_entry_that_names_both_men_keeps_both_links(self):
        conn = self._db()
        self._link(conn, 21, "Pardon to William de Bereford at the suit of"
                             " William de Sutton.", [10, 11])
        people.retire_other_mens_names(conn, quiet=True)
        assert self._links(conn, 10) == {21} and self._links(conn, 11) == {21}

    def test_his_own_entries_are_untouched(self):
        conn = self._db()
        self._link(conn, 22, "Grant to William de Sutton of the manor.", [10])
        people.retire_other_mens_names(conn, quiet=True)
        assert self._links(conn, 10) == {22}

    def test_a_dropped_particle_still_finds_the_man(self):
        """The calendar writes him with the 'de' and without it, and the
        extractor pools both spellings as one man, so "John Weston" must go
        home to "John de Weston" and not sit on John Market for ever."""
        conn = self._db(envelope="John Market", other="John de Weston")
        conn.execute("INSERT INTO person_variants (person_id, variant_name,"
                     " frequency) VALUES (10,'John Weston',140)")
        self._link(conn, 30, "Grant to John Weston of the manor.", [10, 11])
        people.retire_other_mens_names(conn, quiet=True)
        assert self._links(conn, 10) == set() and self._links(conn, 11) == {30}
        moved = conn.execute("SELECT person_id, frequency FROM person_variants"
                             " WHERE variant_name='John Weston'").fetchall()
        assert [tuple(r) for r in moved] == [(11, 140)]

    def test_a_moved_name_keeps_the_higher_count(self):
        conn = self._db()
        conn.execute("UPDATE person_variants SET frequency=3 WHERE person_id=11")
        people.retire_other_mens_names(conn, quiet=True)
        assert conn.execute(
            "SELECT frequency FROM person_variants WHERE person_id=11"
            " AND variant_name='William de Bereford'").fetchone()[0] == 1211

    def test_a_name_with_no_record_of_its_own_is_left_for_a_human(self):
        conn = _mini_db()
        people.ensure_schema(conn)
        conn.execute("INSERT INTO persons (id, slug, canonical_name, status)"
                     " VALUES (10,'env','William de Sutton','candidate')")
        conn.executemany("INSERT INTO person_variants (person_id, variant_name,"
                         " frequency) VALUES (10,?,?)",
                         [("William de Sutton", 501), ("William de Clyff", 19)])
        self._link(conn, 23, "Grant to William de Clyff.", [10])
        assert people.retire_other_mens_names(conn, quiet=True) == {
            "names": 0, "links": 0, "records": 0}
        assert self._links(conn, 10) == {23}

    def test_a_spelling_of_his_own_name_is_never_retired(self):
        conn = self._db(envelope="John de Nevill", other="John de Nevill'")
        self._link(conn, 24, "Grant to John de Nevill' of the manor.", [10, 11])
        assert people.retire_other_mens_names(conn, quiet=True)["links"] == 0
        assert self._links(conn, 10) == {24}

    def test_a_confirmed_record_belongs_to_the_curator(self):
        conn = self._db(status="confirmed")
        self._link(conn, 25, "Grant to William de Bereford.", [10, 11])
        assert people.retire_other_mens_names(conn, quiet=True)["links"] == 0

    def test_running_it_twice_changes_nothing_the_second_time(self):
        """Two spellings of the same intruder must both go in one pass: the
        abbreviation mark is punctuation, so "Bereford'" is the same name as
        "Bereford" and lands on the same record."""
        conn = self._db()
        conn.executemany("INSERT INTO person_variants (person_id, variant_name,"
                         " frequency) VALUES (?,?,?)",
                         [(10, "William de Bereford'", 9),
                          (11, "William de Bereford'", 9)])
        self._link(conn, 26, "Grant to William de Bereford.", [10, 11])
        assert people.retire_other_mens_names(conn, quiet=True)["names"] == 2
        assert people.retire_other_mens_names(conn, quiet=True) == {
            "names": 0, "links": 0, "records": 0}

    def test_the_counts_on_both_pages_stop_double_counting(self):
        conn = self._db()
        self._link(conn, 27, "Grant to William de Bereford.", [10, 11])
        self._link(conn, 28, "Grant to William de Sutton.", [10])
        people.retire_other_mens_names(conn, quiet=True)
        counts = dict(conn.execute("SELECT canonical_name, entry_count"
                                   " FROM persons WHERE id IN (10,11)"))
        assert counts == {"William de Sutton": 1, "William de Bereford": 1}
