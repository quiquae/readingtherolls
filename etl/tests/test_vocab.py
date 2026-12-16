import sqlite3

from etl.vocab import SCHEMA, collect, mint


def _db(offices=(), subjects=(), themes=(), places=()):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE offices (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " title TEXT, of_place TEXT);"
        "CREATE TABLE entry_subjects (id INTEGER PRIMARY KEY, entry_id INTEGER,"
        " subject TEXT);"
        "CREATE TABLE entry_themes (id INTEGER PRIMARY KEY, entry_id INTEGER,"
        " theme TEXT);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, county TEXT);"
    )
    conn.executescript(SCHEMA)
    for i, (name, role, place) in enumerate(offices, start=1):
        conn.execute("INSERT INTO offices VALUES (?,?,?,?)", (i, name, role, place))
    for i, s in enumerate(subjects, start=1):
        conn.execute("INSERT INTO entry_subjects VALUES (?,?,?)", (i, i, s))
    for i, t in enumerate(themes, start=1):
        conn.execute("INSERT INTO entry_themes VALUES (?,?,?)", (i, i, t))
    for i, (slug, name, county) in enumerate(places, start=1):
        conn.execute("INSERT INTO locations VALUES (?,?,?,?)", (i, slug, name, county))
    conn.commit()
    return conn


def _minted(conn, prior=None):
    return {(k, ref): (sid, slug) for k, ref, sid, slug, _l, _f
            in mint(collect(conn), prior or {})}


def test_every_vocabulary_gets_its_own_serial_prefix():
    conn = _db(offices=[("Sheriff of Kent", "Sheriff", "Kent")],
               subjects=["Exchequer"], themes=["land"],
               places=[("westminster", "Westminster", "Middlesex")])
    got = _minted(conn)
    assert got[("office", "1")][0].startswith("o")
    assert got[("subject", "Exchequer")][0].startswith("s")
    assert got[("theme", "land")][0].startswith("t")
    assert got[("place", "1")][0].startswith("l")


def test_the_slug_is_readable_and_the_serial_is_the_identity():
    conn = _db(offices=[("Sheriff of Kent", "Sheriff", "Kent")])
    sid, slug = _minted(conn)[("office", "1")]
    assert slug == "sheriff-of-kent"
    assert sid != slug


def test_two_rows_for_one_office_share_one_citable_address():
    """8,523 office rows come from 73 role words, so the same office is
    enrolled many times over. Rows naming the same office get one serial."""
    conn = _db(offices=[("Sheriff of Kent", "Sheriff", "Kent"),
                        ("sheriff of kent", "SHERIFF", " Kent ")])
    got = _minted(conn)
    assert got[("office", "1")][0] == got[("office", "2")][0]


def test_a_near_spelling_is_not_silently_merged():
    """The lesson of /family/er: a machine that folds Kent into Kente also
    folds Eyre into Henry. Near-spellings stay apart until a human says."""
    conn = _db(offices=[("Sheriff of Kent", "Sheriff", "Kent"),
                        ("Sheriff of Kente", "Sheriff", "Kente")])
    got = _minted(conn)
    assert got[("office", "1")][0] != got[("office", "2")][0]


def test_different_offices_stay_different():
    conn = _db(offices=[("Sheriff of Kent", "Sheriff", "Kent"),
                        ("Sheriff of Essex", "Sheriff", "Essex"),
                        ("Escheator of Kent", "Escheator", "Kent")])
    serials = {v[0] for v in _minted(conn).values()}
    assert len(serials) == 3


def test_a_place_is_told_apart_by_its_county():
    """Medieval England is full of Newtons; the county is what separates them."""
    conn = _db(places=[("newton-lancashire", "Newton", "Lancashire"),
                       ("newton-suffolk", "Newton", "Suffolk")])
    got = _minted(conn)
    assert got[("place", "1")][0] != got[("place", "2")][0]


def test_a_recorded_serial_is_never_reissued():
    conn = _db(subjects=["Exchequer", "Customs"])
    first = mint(collect(conn), {})
    prior = {fp: sid for _k, _r, sid, _s, _l, fp in first}
    second = mint(collect(conn), prior)
    assert {(k, r, sid) for k, r, sid, *_ in first} == \
           {(k, r, sid) for k, r, sid, *_ in second}


def test_serials_do_not_collide_across_kinds():
    conn = _db(offices=[("A", "A", "x")], subjects=["B"], themes=["c"],
               places=[("d", "D", "E")])
    serials = [v[0] for v in _minted(conn).values()]
    assert len(serials) == len(set(serials))


def test_a_corpus_missing_a_vocabulary_is_survivable():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    assert collect(conn) == []
    assert mint([], {}) == []
