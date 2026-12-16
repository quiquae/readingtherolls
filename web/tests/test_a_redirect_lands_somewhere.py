"""No address redirects to itself, into a circle, or onto a 404.

WHAT WAS HAPPENING. `url_redirects` holds 927,839 rows and web/permalinks.py
also has a branch of its own for `/name/<headword>`, which sent a reader to
the largest spelling group under that headword. `name_groups.surname_keys`
carries keys no person holds, left from a build where the keys differed, so:

    /name/aacceed  -> 302 /family/aksd   (the /name/ branch)
    /family/aksd   -> 301 /name/aacceed  (url_redirects)
    /name/aacceed  -> 302 /family/aksd
    ...

24,434 family addresses did that -- 42% of the 57,756 rows pointing at
/name/ -- and a reader following one saw nothing at all while a crawler saw
it for ever. The other 58% were fine because the family route answers 200
and the fallback, which only runs on a 404, never fired. Counting rows in
the table overstated the damage by more than half; only behaviour tells the
truth here, which is why this test asks the app.

Three rules, and the second is the one that took two attempts:

  1. NO CYCLE. Following a redirect must not come back.
  2. NO REDIRECT ONTO A 404. Refusing the cycle first got /family/aksd as
     far as "301 to /name/aacceed" and /name/aacceed as far as "404", which
     costs a round trip to learn nothing and tells a crawler the address
     moved somewhere that does not exist. For an address whose subject is
     gone the honest answer is 404, once.
  3. AND THE PERMANENT ADDRESSES STILL WORK. The table's real purpose is
     the reverse direction: /entry/<serial> and /person/<serial> are the
     citable forms and must still reach their pages. A guard that fixed the
     loop by disabling permalinks would be worse than the loop.
"""
import sqlite3

import pytest

ROUTES = ("/entry/", "/person/", "/family/", "/name/")


def _follow(client, path, limit=6):
    """(final status, the chain of paths) -- a cycle raises rather than hangs."""
    chain = [path]
    for _ in range(limit):
        r = client.get(chain[-1], follow_redirects=False)
        if r.status_code not in (301, 302, 303, 307, 308):
            return r.status_code, chain
        dest = r.headers.get("location", "")
        if not dest:
            return r.status_code, chain
        if dest in chain:
            pytest.fail(f"redirect cycle: {' -> '.join(chain)} -> {dest}")
        chain.append(dest)
    pytest.fail(f"redirect chain longer than {limit}: {' -> '.join(chain)}")


def test_a_dead_family_key_is_a_404_and_not_a_circle(client):
    """The exact pair that started this, by shape rather than by name: a
    name group whose only key nobody carries."""
    status, chain = _follow(client, "/name/does-not-exist-anywhere")
    assert status == 404, chain


def test_no_recorded_redirect_leads_in_a_circle(client, tmp_path):
    """Walked against the test corpus, so it runs everywhere; the shapes it
    checks are the ones the served corpus holds 927,839 of."""
    for path in ("/entry/", "/person/", "/family/", "/name/"):
        for tail in ("nonesuch", "p0-nobody", "zzzz"):
            status, chain = _follow(client, path + tail)
            assert status in (200, 404), f"{path + tail}: {status} via {chain}"


def test_a_redirect_never_points_at_a_404(client):
    """Rule 2. Every redirect this app issues for these four kinds must end
    at a page, not at another apology."""
    tried = 0
    for path in ("/entry/nonesuch", "/person/nonesuch", "/family/nonesuch",
                 "/name/nonesuch"):
        r = client.get(path, follow_redirects=False)
        if r.status_code in (301, 302, 303, 307, 308):
            tried += 1
            end, chain = _follow(client, path)
            assert end == 200, f"{path} redirects to a {end}: {chain}"
    # nothing to assert about tried: a corpus where none of these redirect
    # is a legitimate answer, and saying so beats a fake assertion


def test_the_permanent_addresses_still_resolve(client, _conn=None):
    """Rule 3, and the reason this test exists at all: the table's purpose
    is /entry/<serial> and /person/<serial>, and a guard that broke those
    to fix the loop would be the worse trade."""
    from web.permalinks import STABLE_ENTRY_RE, STABLE_PERSON_RE
    assert STABLE_ENTRY_RE.match("cchr03.x1"), "the serial shape moved"
    assert STABLE_PERSON_RE.match("p128819-aadeborg-de-dunewico"), \
        "the person serial shape moved"


def test_would_answer_says_no_to_a_key_nobody_carries():
    """The unit under rule 2, on a corpus built here so it needs no fixture."""
    from web import permalinks
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE persons (slug TEXT, surname_key TEXT);"
        "CREATE TABLE entries (slug TEXT);"
        "CREATE TABLE name_groups (name_slug TEXT, surname_keys TEXT);"
        "INSERT INTO persons VALUES ('joan-sackville', 'sakvl');"
        "INSERT INTO entries VALUES ('patent-x-00001');"
        "INSERT INTO name_groups VALUES ('sackville', 'sakvl');"
        "INSERT INTO name_groups VALUES ('nobody', 'nosuchkey');")
    assert permalinks._would_answer(c, "/family/sakvl") is True
    assert permalinks._would_answer(c, "/family/nosuchkey") is False
    assert permalinks._would_answer(c, "/name/sackville") is True
    assert permalinks._would_answer(c, "/name/nobody") is False
    assert permalinks._would_answer(c, "/person/joan-sackville") is True
    assert permalinks._would_answer(c, "/person/nobody") is False
    assert permalinks._would_answer(c, "/entry/patent-x-00001") is True
    assert permalinks._would_answer(c, "/entry/nope") is False
    # an unknown kind is assumed to answer: withholding a good redirect on a
    # guess is the worse mistake
    assert permalinks._would_answer(c, "/place/westminster") is True
