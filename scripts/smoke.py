"""Fixture smoke: build the test DB once, create the app, hit URLs; 5xx = BAD.

Usage: python scripts/smoke.py [AUTO] [URL ...]   POST via 'POST:/path|k=v&k=v'
AUTO = every parameterless GET route + entry/person/place pages resolved from
the DB.

This is the cheapest whole-site check there is: it exercises every route
against the test fixture in about a minute, which catches the class of
breakage a unit test never sees, a router that does not import, a template
that names something the context does not carry, a query against a table this
database does not have. Run it before every commit, with the full suite.

It lived in the gitignored scratchpad until 13 September 2026, which meant the
handoff told the next person to run a file they would not have. Paths resolve
off this file, so it runs from any directory.
"""
import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from web.tests.conftest import build_test_db, TEST_SECRET  # noqa: E402

t0 = time.time()
db = tempfile.mktemp(suffix=".db")
build_test_db(db)
os.environ["ROLLS_DB"] = db
os.environ["APP_SECRET"] = TEST_SECRET

from starlette.testclient import TestClient  # noqa: E402

from web.app import create_app  # noqa: E402

app = create_app()
print(f"app built in {time.time() - t0:.1f}s; {len(app.routes)} routes")
c = TestClient(app, raise_server_exceptions=False)

urls = [u for u in sys.argv[1:] if u != "AUTO"]
if "AUTO" in sys.argv:
    conn = sqlite3.connect(db)

    def one(sql):
        try:
            r = conn.execute(sql).fetchone()
            return r[0] if r else None
        except sqlite3.Error:
            return None

    for r in app.routes:
        p = getattr(r, "path", "")
        m = getattr(r, "methods", None) or set()
        if "GET" in m and "{" not in p and p not in ("/static", "/health"):
            urls.append(p)
    e = one("SELECT slug FROM entries LIMIT 1")
    p = (one("SELECT slug FROM persons ORDER BY n_entries DESC LIMIT 1")
         or one("SELECT slug FROM persons LIMIT 1"))
    loc = (one("SELECT slug FROM locations ORDER BY entry_count DESC LIMIT 1")
           or one("SELECT slug FROM locations LIMIT 1"))
    if e:
        urls += [f"/entry/{e}", f"/entry/{e}/cite"]
    if p:
        urls += [f"/person/{p}", f"/person/{p}/entries",
                 f"/person/{p}/network", f"/person/{p}/profile"]
    if loc:
        urls += [f"/place/{loc}"]
    urls += ["/search?q=john", "/search?q=john&sort=date"]

bad = 0
slow = []
for u in urls:
    t1 = time.time()
    if u.startswith("POST:"):
        path, _, body = u[5:].partition("|")
        data = dict(kv.split("=", 1) for kv in body.split("&")) if body else {}
        r = c.post(path, data=data)
    else:
        r = c.get(u)
    dt = time.time() - t1
    ok = r.status_code < 500
    bad += not ok
    if dt > 3:
        slow.append((u, round(dt, 1)))
    print(f"  {'ok ' if ok else 'BAD'} {r.status_code} {dt:5.1f}s {u}")
if slow:
    print("SLOW:", slow)
print(f"SMOKE {'FAIL' if bad else 'PASS'} ({len(urls)} urls, {bad} bad)")
sys.exit(1 if bad else 0)
