"""Does the place fold survive a browser?

    .venv/bin/python scripts/check_the_fold_in_a_browser.py

NOT A PYTEST FILE, deliberately: it needs Chrome, so it is a thing a person
runs rather than a thing CI runs, and it is named so pytest will not collect
it. `scripts/check_the_desk_in_a_browser.py` is the worked example this
follows.

WHY IT EXISTS. `etl.placefold` marks a location row as another row's name
misread and `etl.canonical` collapses the mark on every page that lists
places. Two of those surfaces are drawn by JavaScript -- the corpus map and
the place page's timebar -- and `curl` does not run JavaScript, so a passing
pytest run proves nothing about either. This project has already shipped two
silent JavaScript failures, every chart blank and every map unstyled, neither
of which raised anything anywhere: a deferred script that never executes
cannot fail.

The specific risk the fold introduces is not a wrong number in the HTML. It
is that `mapped_places` now returns fewer rows through a query with two more
clauses in it, and a map handed a broken payload renders nothing at all while
every server-side test still passes.

It builds its own corpus with a Westminster and four scanner misreadings at
Westminster's exact coordinate, runs the fold over it, starts its own server
on port 8479 and drives Chrome against that. It touches no corpus that
matters and nothing that is already running.
"""
import os
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from web.tests.conftest import TEST_SECRET, build_test_db     # noqa: E402

# The cluster, exactly as the served corpus has it: four misreadings on
# Westminster's own coordinate, all four filed under Greater London, created
# 1965, on a corpus that ends in 1509.
XY = (51.50098, -0.126143)
MISREADINGS = [("westminister", "Westminister", 82),
               ("wostminster", "Wostminster", 53),
               ("wetminster", "Wetminster", 5),
               ("wesminster", "Wesminster", 4)]

d = Path(tempfile.mkdtemp())
db = d / "fold.db"
build_test_db(db)
con = sqlite3.connect(str(db))
# The head of a cluster is its BEST-ATTESTED record, so the fixture's
# Westminster has to out-count its misreadings or the rule (correctly)
# nominates the misreading as the head and then refuses to fold the real
# place into it, because the editors' index names Westminster and not the
# other. That refusal is the rule working; it is not the case under test.
con.execute("UPDATE locations SET latitude=?, longitude=?, entry_count=183000"
            " WHERE slug='westminster'", XY)
nxt = con.execute("SELECT MAX(id) FROM locations").fetchone()[0]
eid = con.execute("SELECT MAX(id) FROM entries").fetchone()[0]
for i, (slug, name, n) in enumerate(MISREADINGS, start=1):
    lid = nxt + i
    con.execute("INSERT INTO locations (id, slug, canonical_name, county,"
                " latitude, longitude, geocoding_source, geocoding_confidence,"
                " entry_count) VALUES (?,?,?,'Greater London',?,?,'manual',0.95,?)",
                (lid, slug, name, XY[0], XY[1], n))
    # one real entry each, so the fold has something to move and the count on
    # the head page is a measurement rather than a stored number
    con.execute("INSERT INTO entries (id, slug, volume_id, roll_type_id,"
                " monarch_id, entry_date, year, date_confidence, location_id,"
                " entry_text, source, source_url)"
                " VALUES (?,?,1,1,1,'1275-05-04',1275,'exact',?,?,'ia','#')",
                (eid + i, f"{slug}-entry", lid,
                 f"Grant dated at {name}, as the scanner read it."))
# The editors' index: Westminster is a headword; not one of the four is.
# The test fixture does not carry the harvest, so it is created here -- and
# WITHOUT it the fold refuses outright rather than folding everything, which
# is the behaviour `etl.placefold` exists to guarantee.
con.execute("CREATE TABLE IF NOT EXISTS printed_index (id INTEGER PRIMARY KEY,"
            " volume_ia_id TEXT, headword TEXT, entry_type TEXT, county TEXT,"
            " see TEXT)")
con.executemany("INSERT INTO printed_index (volume_ia_id, headword,"
                " entry_type, county) VALUES ('v', 'Westminster', 'place',"
                " 'Middlesex')", [()] * 12)
con.commit()
con.close()

from etl.placefold import fold_verdicts, write_marks           # noqa: E402
from etl.db import connect as db_connect                       # noqa: E402

c = db_connect(str(db))
folds, refused = fold_verdicts(c)
written, removed = write_marks(c, folds)
c.commit()
c.close()
print(f"fixture: {written} marks written, {len(refused)} refused")
if written != 4:
    print(f"FAIL  the fixture did not fold its four misreadings ({written})")
    raise SystemExit(1)

os.environ["ROLLS_DB"] = str(db)
os.environ["APP_SECRET"] = TEST_SECRET

import uvicorn                                                 # noqa: E402
from web.app import create_app                                 # noqa: E402

PORT = 8479
server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1",
                                       port=PORT, log_level="error"))
threading.Thread(target=server.run, daemon=True).start()
for _ in range(100):
    if server.started:
        break
    time.sleep(0.1)

from selenium import webdriver                                 # noqa: E402
from selenium.webdriver.chrome.options import Options          # noqa: E402
from selenium.webdriver.common.by import By                    # noqa: E402

o = Options()
o.binary_location = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
for arg in ("--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
            "--window-size=1400,1000"):
    o.add_argument(arg)
drv = webdriver.Chrome(options=o)
BASE = f"http://127.0.0.1:{PORT}"
fails = []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"   {detail}" if detail else ""))
    if not ok:
        fails.append(name)


def severe(page):
    """Console errors, which is how both shipped JS failures would have said
    something. Reported per page, because a map that renders blank raises
    nothing anywhere else."""
    return [l for l in drv.get_log("browser") if l["level"] == "SEVERE"]


try:
    drv.get(BASE + "/map")
    time.sleep(5)
    check("no severe console errors on /map", not severe("/map"), severe("/map")[:2])
    check("the map canvas rendered",
          bool(drv.find_elements(By.CSS_SELECTOR, "canvas")))
    names = drv.execute_script(
        "var e=document.getElementById('map-places'); if(!e) return null;"
        "var d=JSON.parse(e.textContent); var a=(d.places||d);"
        "return a.map(function(p){return p.canonical_name;});")
    check("the map is handed a payload at all", names is not None)
    check("one Westminster pin, not five",
          names is not None and sorted(n for n in names if "minster" in n.lower())
          == ["Westminster"], names)

    drv.get(BASE + "/place/westminster")
    time.sleep(3)
    check("no severe console errors on the head place page",
          not severe("head"), severe("head")[:2])
    body = drv.find_element(By.TAG_NAME, "body").text
    check("the head page names the readings folded into it",
          "Readings folded in here" in body)
    check("the head page counts the folded entries with its own",
          all(m[1] in body for m in MISREADINGS), body[:120])

    drv.get(BASE + "/place/westminister")
    time.sleep(3)
    check("a folded place still has a page",
          "Westminister" in drv.find_element(By.TAG_NAME, "body").text)
    check("no severe console errors on the folded place page",
          not severe("folded"), severe("folded")[:2])
    check("the folded page says what it is a reading of",
          "is Westminster as read on these pages"
          in drv.find_element(By.TAG_NAME, "body").text)

    drv.get(BASE + "/counties")
    time.sleep(2)
    check("Greater London, created 1965, is gone from /counties",
          "Greater London" not in drv.find_element(By.TAG_NAME, "body").text)
finally:
    drv.quit()

print(f"\n{len(fails)} of the browser checks failed: {fails}" if fails
      else "\nall browser checks passed")
sys.exit(1 if fails else 0)
