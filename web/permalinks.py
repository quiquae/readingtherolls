"""Every address this site has ever published still answers.

Identity was re-founded on 2026-08-22 (`etl/identity.py`): entries are cited by
printed-page coordinate (`ccr07.532.3`), persons by minted serial (`p565`), and
the phonetic family key became the printed-index headword (`/name/eure`). None
of that is worth anything if the old links break, and the old links are the
ones already written down in other people's notes.

So this module answers on the way out rather than on the way in. It resolves
nothing that a route already handles; it only catches a 404 under `/entry/`,
`/person/`, `/family/` or `/name/` and asks two questions:

1. Is this a NEW address the routes do not know yet? A stable coordinate or a
   person serial resolves to the record it names.
2. Is it an OLD address? `url_redirects` holds 927,839 of them, and a **301**
   says permanently what the new one is.

Registering it as a fallback rather than as routes means it cannot shadow a
working page, and it keeps working while the route layer is being rebuilt.
"""
from __future__ import annotations

import re
import sqlite3
from urllib.parse import quote

from fastapi.responses import RedirectResponse

from etl.db import table_exists

# ccr07.532.3, cpr18.247.2, cchr04.x1533: a series code, a volume number,
# then either a printed page and sequence or an unpinned serial.
STABLE_ENTRY_RE = re.compile(r"^[a-z]{2,4}\d{1,3}\.(?:x\d+|\d+\.\d+)(?:-\d+)?$")
# p565, and the cosmetic slug that may follow it.
STABLE_PERSON_RE = re.compile(r"^(p\d+)(?:-(.*))?$", re.S)


def _one(conn: sqlite3.Connection, sql: str, *args):
    try:
        return conn.execute(sql, args).fetchone()
    except sqlite3.OperationalError:
        return None


def entry_slug_for(conn: sqlite3.Connection, stable_id: str) -> str | None:
    """The slug of the record this coordinate names, primary reading first."""
    if not table_exists(conn, "entry_identity"):
        return None
    row = _one(conn,
               "SELECT e.slug FROM entry_identity ei JOIN entries e ON e.id = ei.entry_id"
               " WHERE ei.stable_id = ? ORDER BY ei.is_primary DESC LIMIT 1",
               stable_id)
    return row[0] if row else None


def person_slug_for(conn: sqlite3.Connection, serial: str) -> str | None:
    if not table_exists(conn, "person_identity"):
        return None
    row = _one(conn,
               "SELECT p.slug FROM person_identity pi JOIN persons p ON p.id = pi.person_id"
               " WHERE pi.stable_id = ?", serial)
    return row[0] if row else None


def name_group_keys(conn: sqlite3.Connection, name_slug: str) -> list[str]:
    if not table_exists(conn, "name_groups"):
        return []
    row = _one(conn, "SELECT surname_keys FROM name_groups WHERE name_slug = ?",
               name_slug)
    return [k for k in (row[0] or "").split("|") if k] if row else []


def recorded_redirect(conn: sqlite3.Connection, path: str) -> str | None:
    if not table_exists(conn, "url_redirects"):
        return None
    row = _one(conn, "SELECT new_path FROM url_redirects WHERE old_path = ?", path)
    return row[0] if row else None


def _renders_a_family(conn: sqlite3.Connection, key: str) -> bool:
    """Does any person carry this surname key? A /family/<key> for a key
    nobody carries is a 404, so redirecting to it helps no one."""
    if not key:
        return False
    return bool(_one(conn, "SELECT 1 FROM persons WHERE surname_key = ?"
                           " LIMIT 1", key))


def _would_answer(conn: sqlite3.Connection, dest: str) -> bool:
    """Is there a page at `dest`, for the four kinds this file redirects to?

    A 301 TO A 404 IS NOT AN IMPROVEMENT ON A 404. Refusing the cycle got
    /family/aksd as far as "301 to /name/aacceed" and /name/aacceed as far
    as "404", which costs a reader a round trip to learn nothing and tells a
    crawler the old address moved somewhere that does not exist. The honest
    answer for an address whose subject is gone is 404, once.

    A STABLE ADDRESS ANSWERS, and the first version of this did not know it.
    `url_redirects` maps the descriptive slug onto the PERMANENT one --
    /entry/close-ia_calendarofcloser04grea-02958 -> /entry/ccr07.532.3 --
    and a 301 there is the whole point of the table. `ccr07.532.3` is not an
    entry slug, so asking `entries.slug = ?` about it said "nothing there"
    and withheld every citable permalink on the site. It resolves through
    the branch at the top of `resolve`, so that is what gets asked.

    Only the kinds `resolve` can send somebody to are known here. Anything
    else is assumed to answer, because guessing that a page is missing and
    withholding a good redirect is the worse mistake -- which is exactly the
    mistake above.
    """
    if dest.startswith("/family/"):
        return _renders_a_family(conn, dest[len("/family/"):].strip("/"))
    if dest.startswith("/name/"):
        keys = name_group_keys(conn, dest[len("/name/"):].strip("/"))
        return any(_renders_a_family(conn, k) for k in keys)
    if dest.startswith("/person/"):
        ident = dest[len("/person/"):].strip("/")
        m = STABLE_PERSON_RE.match(ident)
        if m:                       # a serial: the branch above resolves it
            return bool(person_slug_for(conn, m.group(1)))
        return bool(_one(conn, "SELECT 1 FROM persons WHERE slug = ? LIMIT 1",
                         ident))
    if dest.startswith("/entry/"):
        ident = dest[len("/entry/"):].strip("/")
        if STABLE_ENTRY_RE.match(ident):
            return bool(entry_slug_for(conn, ident))
        return bool(_one(conn, "SELECT 1 FROM entries WHERE slug = ? LIMIT 1",
                         ident))
    return True


def _comes_straight_back(conn: sqlite3.Connection, path: str,
                         dest: str) -> bool:
    """Would following `dest` return to `path`?

    A backstop, not the fix: the /name/ branch above no longer creates the
    cycle this catches. But `url_redirects` holds 927,839 rows built by
    etl.urlmap from several layers, and a table that large will acquire
    another cycle one day. A server should never serve one, whatever its
    data says: the reader sees nothing at all, and a crawler sees it
    forever.
    """
    if dest == path:
        return True
    try:
        back = resolve(conn, dest)
    except RecursionError:
        return True
    return bool(back) and back[0] == path


def resolve(conn: sqlite3.Connection, path: str) -> tuple[str, int] | None:
    """(destination, status) for a path no route answered, or None.

    302 when the address is current and merely needs pointing at the page that
    renders it; 301 when the address is genuinely superseded.
    """
    if path.startswith("/entry/"):
        ident = path[len("/entry/"):].strip("/")
        if STABLE_ENTRY_RE.match(ident):
            slug = entry_slug_for(conn, ident)
            if slug:
                return (f"/entry/{quote(slug)}", 302)
    elif path.startswith("/person/"):
        ident = path[len("/person/"):].strip("/")
        m = STABLE_PERSON_RE.match(ident)
        if m:
            slug = person_slug_for(conn, m.group(1))
            if slug:
                return (f"/person/{quote(slug)}", 302)
    elif path.startswith("/name/"):
        keys = name_group_keys(conn, path[len("/name/"):].strip("/"))
        # ONLY TO A FAMILY SOMETHING RENDERS. The name page is not built yet
        # and the largest spelling group under this headword is the nearest
        # true answer -- but `name_groups.surname_keys` carries keys no
        # person holds, left over from a build where the keys differed, and
        # sending a reader to one of those begins an infinite loop:
        #
        #   /name/aacceed  -> 302 /family/aksd   (this branch)
        #   /family/aksd   -> 301 /name/aacceed  (url_redirects)
        #
        # 24,434 addresses did that. `aksd` is in name_groups and no person
        # carries it, so /family/aksd 404s, this middleware fires, and the
        # two send each other back and forth until the browser gives up.
        # Where the key IS live the family route answers 200 and none of this
        # runs, which is why /family/a was fine and the count of rows in
        # url_redirects overstated the damage by more than half.
        live = next((k for k in keys if _renders_a_family(conn, k)), None)
        if live:
            return (f"/family/{quote(live)}", 302)

    # THIS FUNCTION SAYS WHAT THE CANONICAL ADDRESS IS. Whether serving a
    # redirect to it actually helps is a different question and belongs to
    # the middleware, which knows the request 404'd: the designed behaviour
    # is descriptive-slug -> 301 -> serial -> 302 -> current slug, and in
    # isolation that is indistinguishable from a loop. Guarding it here
    # withheld every citable permalink on the site.
    recorded = recorded_redirect(conn, path)
    if recorded:
        return (recorded, 301)
    return None


def register(app, ctx) -> None:
    """Install the fallback. `ctx` only needs `get_conn`."""

    @app.middleware("http")
    async def permalink_fallback(request, call_next):
        response = await call_next(request)
        if response.status_code != 404 or request.method not in ("GET", "HEAD"):
            return response
        path = request.url.path
        if not path.startswith(("/entry/", "/person/", "/family/", "/name/")):
            return response
        conn = ctx.get_conn()
        try:
            found = resolve(conn, path)
        finally:
            conn.close()
        if not found:
            return response
        dest, status = found
        # A BOUNDED CHAIN, HERE, WHERE THE 404 IS KNOWN. url_redirects holds
        # 927,839 rows built from several layers and will acquire a cycle one
        # day; a server must never serve one, because the reader sees nothing
        # and a crawler sees it for ever. Walked with its own connection and
        # a small limit: if the chain returns to where it started, the
        # honest answer is the 404 we already have.
        # WOULD FOLLOWING THIS GET ANYWHERE? Two ways it does not, and both
        # happened:
        #
        #   a circle. /name/aacceed -> /family/aksd -> /name/aacceed, for
        #   ever, on 24,434 addresses. The reader sees nothing at all and a
        #   crawler sees it as long as it keeps asking.
        #
        #   a chain that ends on another 404. Refusing only the circle left
        #   /family/aksd answering "301, try /name/aacceed" and
        #   /name/aacceed answering 404 -- a round trip to learn nothing,
        #   and a crawler told the address moved somewhere that is not
        #   there.
        #
        # Either way the honest answer is the 404 already in hand. Decided
        # HERE because only this layer knows the route declined to render
        # the path in the first place; `resolve` above only says which
        # address is canonical.
        # FOLLOW ONLY WHILE NOTHING ANSWERS. The first version of this kept
        # walking and so read the DESIGNED pair -- descriptive slug 301 to
        # serial, serial 302 back to the current slug -- as a circle, and
        # 404'd every citable permalink on the site. The chain is finished
        # the moment it reaches a page: that is the answer, not a step.
        seen = {path}
        probe, hops = dest, 0
        while True:
            if probe in seen or hops > 4:
                return response                  # a circle, or too long
            seen.add(probe)
            conn2 = ctx.get_conn()
            try:
                if _would_answer(conn2, probe):
                    break                        # somewhere real: serve it
                nxt = resolve(conn2, probe)
            finally:
                conn2.close()
            if not nxt:
                return response                  # the chain ends on a 404
            probe = nxt[0]
            hops += 1
        if request.url.query:
            dest = f"{dest}?{request.url.query}"
        return RedirectResponse(dest, status_code=status)
