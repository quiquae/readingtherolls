"""An office is a post one person holds at a time; a rank is what thousands
are at once. That the corpus, not a typed list, is what says which.

Numbers in the assertions are the ones measured on the served corpus."""
import sqlite3

from etl import offices


def _db():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE offices (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, title TEXT, of_place TEXT, is_religious INT,"
        " holder_count INT, also_known_as TEXT);"
        "CREATE TABLE office_holders (office_id INT, person_id INT,"
        " first_date TEXT, last_date TEXT, entry_count INT);")
    return conn


def _office(conn, oid, canon, title):
    conn.execute("INSERT INTO offices (id, canonical_name, title) VALUES (?,?,?)",
                 (oid, canon, title))


def _held(conn, oid, pid, first, last):
    conn.execute("INSERT INTO office_holders VALUES (?,?,?,?,0)",
                 (oid, pid, first, last))


def test_a_succession_is_an_office():
    """One bishop of a see at a time, handed on. Three sees so the thin
    evidence guard has something to stand on."""
    conn = _db()
    for oid, see in ((1, "Winchester"), (2, "Lincoln"), (3, "Worcester")):
        _office(conn, oid, f"bishop of {see}", "bishop")
        _held(conn, oid, oid * 10, "1280-01-01", "1289-12-31")
        _held(conn, oid, oid * 10 + 1, "1290-01-01", "1299-12-31")
    got = {r["title"]: r for r in offices.derive_title_kinds(conn)}
    assert got["bishop"]["kind"] == "office"
    assert got["bishop"]["mean_concurrent"] == 1.0
    assert got["bishop"]["handovers"] == 3       # one per see


def test_a_crowd_is_not_a_succession():
    """"Knight" runs to 656 people in one year on the real corpus. Nothing
    about that is a post anybody was appointed to."""
    conn = _db()
    for oid in (1, 2, 3):
        _office(conn, oid, f"knight of Place{oid}", "knight")
        for pid in range(20):
            _held(conn, oid, oid * 100 + pid, "1300-01-01", "1310-12-31")
    got = {r["title"]: r for r in offices.derive_title_kinds(conn)}
    assert got["knight"]["kind"] == "rank-or-trade"
    assert got["knight"]["mean_concurrent"] == 20.0


def test_one_office_with_one_holder_settles_nothing():
    """The guard the measure cannot do without: an office nobody was ever
    recorded succeeding in scores 1.0 whether it is a post or not, and
    "friar" would otherwise be published with a succession."""
    conn = _db()
    _office(conn, 1, "friar of Ware", "friar")
    _held(conn, 1, 5, "1300-01-01", "1305-12-31")
    got = {r["title"]: r for r in offices.derive_title_kinds(conn)}
    assert got["friar"]["kind"] == "too-rare-to-say"


def test_a_crowd_outranks_the_thin_evidence_guard():
    """Forty-seven collectors of one subsidy in one year IS the observation.
    The guard stops a 1.0 being read as a succession; it has no business
    overruling a crowd."""
    assert offices.classify_kind(47.0, offices=1, observable=0) == "rank-or-trade"
    assert offices.classify_kind(1.0, offices=1, observable=0) == "too-rare-to-say"


def test_the_boundary_says_so_instead_of_guessing():
    """`escheator` (2.00) is a post the crown appointed several men to at
    once and `goldsmith` (2.00) is a trade with few enough members to look
    like a succession. Neither is callable either way."""
    assert offices.classify_kind(2.0, offices=16, observable=9) == "contested"
    assert offices.classify_kind(1.99, offices=16, observable=9) == "office"
    assert offices.classify_kind(3.0, offices=16, observable=9) == "rank-or-trade"


def test_concurrency_is_read_per_office_never_per_title_word():
    """Nineteen sees running at once is nineteen offices doing their job, not
    nineteen bishops of Winchester. Measuring the title word instead would
    call every dignity in England a rank."""
    conn = _db()
    for oid in range(1, 20):
        _office(conn, oid, f"bishop of See{oid}", "bishop")
        _held(conn, oid, oid * 10, "1280-01-01", "1289-12-31")
        _held(conn, oid, oid * 10 + 1, "1290-01-01", "1299-12-31")
    got = {r["title"]: r for r in offices.derive_title_kinds(conn)}
    assert got["bishop"]["kind"] == "office"
    assert got["bishop"]["max_concurrent"] == 1


def test_a_conflated_person_record_is_not_a_tenure():
    """A window longer than a life belongs to a person record that has
    swallowed a family, and would hold the office for a century."""
    conn = _db()
    for oid in (1, 2, 3):
        _office(conn, oid, f"earl of Place{oid}", "earl")
        _held(conn, oid, oid * 10, "1253-01-01", "1461-12-31")   # 208 years
        _held(conn, oid, oid * 10 + 1, "1280-01-01", "1289-12-31")
    got = {r["title"]: r for r in offices.derive_title_kinds(conn)}
    # only the real window survives, so no office looks doubly held
    assert got["earl"]["max_concurrent"] == 1


def test_load_asks_for_what_it_is_entitled_to():
    assert offices.load_title_kinds("/nonexistent/title_kinds.csv") == set()
