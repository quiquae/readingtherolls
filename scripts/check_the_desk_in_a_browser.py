"""Does the desk actually work in a browser?

    .venv/bin/python scripts/check_the_desk_in_a_browser.py

NOT A PYTEST FILE, deliberately: it needs Chrome, so it is a thing a person
runs rather than a thing CI runs, and it is named so pytest will not collect
it.

WHY IT EXISTS. web/tests/test_the_desk_is_the_readers_own.py proves that
desk.js holds no way to transmit and is the only file that writes to storage.
It cannot prove that desk.js RUNS. This project has already shipped two silent
JavaScript failures, every chart blank and every map unstyled, neither of which
raised anything anywhere: a deferred script that never executes cannot fail.
So the trail, the fold memory, the two shortcuts and the result cursor are
driven here for real, in Chrome, against a live server on a fixture corpus.

It starts its own server on port 8477 and its own throwaway database, so it
touches nothing that is running and no corpus that matters.
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from web.tests.conftest import build_test_db, TEST_SECRET

d = Path(tempfile.mkdtemp())
db = d / "t.db"
build_test_db(db)
os.environ["ROLLS_DB"] = str(db)
os.environ["APP_SECRET"] = TEST_SECRET

import uvicorn
from web.app import create_app

PORT = 8477
app = create_app()
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT,
                                       log_level="error"))
threading.Thread(target=server.run, daemon=True).start()
for _ in range(100):
    if server.started:
        break
    time.sleep(0.1)

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

o = Options()
o.binary_location = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
o.add_argument("--headless=new")
o.add_argument("--no-sandbox")
o.add_argument("--disable-dev-shm-usage")
o.add_argument("--window-size=1280,1000")
drv = webdriver.Chrome(options=o)
BASE = f"http://127.0.0.1:{PORT}"
fails = []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("   " + str(detail) if detail else ""))
    if not ok:
        fails.append(name)


try:
    # ---- 1. the trail fills itself from real visits
    drv.get(BASE + "/entry/patent-edw1-vol1-1")
    drv.get(BASE + "/person/joan-sackville")
    drv.get(BASE + "/place/westminster")
    drv.get(BASE + "/desk")
    rows = drv.find_elements(By.CSS_SELECTOR, ".desk-list .desk-row")
    check("trail records visited pages", len(rows) >= 3, f"{len(rows)} rows")
    if rows:
        first = rows[0]
        kind = first.find_element(By.CSS_SELECTOR, ".desk-kind").text
        name = first.find_element(By.CSS_SELECTOR, ".desk-name").text
        when = first.find_element(By.CSS_SELECTOR, ".desk-when").text
        check("newest visit is first and is the place", kind.lower() == "place",
              f"kind={kind!r} name={name!r} when={when!r}")
        check("the row names the page, not its address",
              name and not name.startswith("/"), repr(name))
        check("the row says when", bool(when), repr(when))

    # ---- 2. the site name is stripped from the trail label
    check("trail label drops the site name",
          "Reading the Rolls" not in (rows[0].find_element(
              By.CSS_SELECTOR, ".desk-name").text if rows else "x"))

    # ---- 3. searches are listed separately and re-runnable
    drv.get(BASE + "/search?q=the")
    drv.get(BASE + "/search?q=pardon")
    drv.get(BASE + "/desk")
    blocks = drv.find_elements(By.CSS_SELECTOR, '[data-desk="searches"] .desk-row')
    check("searches are recorded", len(blocks) == 2, f"{len(blocks)} searches")
    if blocks:
        href = blocks[0].find_element(By.CSS_SELECTOR, "a").get_attribute("href")
        check("a search is a link that runs it again", "/search?q=pardon" in href, href)
    trail_now = drv.find_elements(By.CSS_SELECTOR, '[data-desk="trail"] .desk-row')
    check("a search does not also fill the trail",
          all("/search" not in r.find_element(By.CSS_SELECTOR, "a").get_attribute("href")
              for r in trail_now), f"{len(trail_now)} trail rows")

    # ---- 4. the desk page is left off its own trail
    check("the desk keeps itself off the trail",
          all("/desk" not in r.find_element(By.CSS_SELECTOR, "a").get_attribute("href")
              for r in trail_now))

    # ---- 4b. one row per record, however many ways it was reached
    drv.get(BASE + "/search?q=the")
    drv.find_elements(By.CSS_SELECTOR, "a.result-h")[0].click()
    time.sleep(0.3)
    reached_as = drv.current_url
    drv.get(BASE + "/search?q=the&mode=fuzzy")
    hits = drv.find_elements(By.CSS_SELECTOR, "a.result-h")
    if hits:
        hits[0].click()
        time.sleep(0.3)
    drv.get(BASE + "/desk")
    paths = [r.find_element(By.CSS_SELECTOR, "a").get_attribute("href")
             .split("?")[0] for r in
             drv.find_elements(By.CSS_SELECTOR, '[data-desk="trail"] .desk-row')]
    check("a record reached twice is one trail row",
          len(paths) == len(set(paths)), paths)
    check("and its row keeps the cursor it was last read with",
          any("?" in r.find_element(By.CSS_SELECTOR, "a").get_attribute("href")
              for r in drv.find_elements(
                  By.CSS_SELECTOR, '[data-desk="trail"] .desk-row')),
          reached_as.split("/")[-1])

    # ---- 5. "/" focuses the search box
    drv.get(BASE + "/browse")
    drv.find_element(By.TAG_NAME, "body").send_keys("/")
    focused = drv.switch_to.active_element
    check("slash focuses the search box",
          focused.get_attribute("id") == "mast-q",
          focused.get_attribute("id") or focused.tag_name)
    # and typing "/" in a field is not hijacked
    focused.send_keys("a/b")
    check("slash inside a field is left alone",
          focused.get_attribute("value") == "a/b",
          repr(focused.get_attribute("value")))

    # ---- 6. fold memory
    drv.get(BASE + "/entry/patent-edw1-vol1-1")
    folds = drv.find_elements(By.CSS_SELECTOR, "details.fold")
    if not folds:
        check("entry page has folds to remember", False, "none found")
    else:
        summary = folds[0].find_element(By.TAG_NAME, "summary")
        was = folds[0].get_attribute("open")
        drv.execute_script("arguments[0].scrollIntoView(true);", summary)
        summary.click()
        time.sleep(0.2)
        now = folds[0].get_attribute("open")
        check("clicking a fold changes it", was != now, f"{was!r} -> {now!r}")
        drv.get(BASE + "/browse")                 # go away
        drv.get(BASE + "/entry/patent-edw1-vol1-1")   # and come back
        again = drv.find_elements(By.CSS_SELECTOR, "details.fold")[0]
        check("a fold stays as the reader left it",
              again.get_attribute("open") == now,
              f"left {now!r}, found {again.get_attribute('open')!r}")

    # ---- 6b. a life section closed by the KEYBOARD is remembered too
    #
    # site.js toggles a .lifesec from a click, from Enter and from Space. The
    # memory watches the attribute rather than the click for exactly this: a
    # click listener would have remembered what a mouse did and forgotten what
    # a keyboard did.
    drv.get(BASE + "/person/joan-sackville")
    heads = drv.find_elements(By.CSS_SELECTOR, ".lifesec > .sec-h")
    if not heads:
        print("SKIP  no .lifesec on the fixture person page")
    else:
        sec = heads[0].find_element(By.XPATH, "..")
        drv.execute_script("arguments[0].scrollIntoView(true);", heads[0])
        heads[0].send_keys(Keys.ENTER)
        time.sleep(0.3)
        closed = sec.get_attribute("data-closed") is not None
        check("Enter closes a life section", closed,
              sec.get_attribute("data-closed"))
        drv.get(BASE + "/browse")
        drv.get(BASE + "/person/joan-sackville")
        again = drv.find_elements(By.CSS_SELECTOR, ".lifesec")[0]
        check("and it is still closed on the way back",
              (again.get_attribute("data-closed") is not None) == closed,
              again.get_attribute("data-closed"))

    # ---- 7. the result cursor and the bracket keys
    drv.get(BASE + "/search?q=the")
    drv.find_elements(By.CSS_SELECTOR, "a.result-h")[0].click()
    time.sleep(0.3)
    place = drv.find_elements(By.CSS_SELECTOR, ".result-cursor .rc-place")
    check("the record says which result it is", bool(place),
          place[0].text if place else "no cursor")
    before = drv.current_url
    drv.find_element(By.TAG_NAME, "body").send_keys("]")
    time.sleep(0.6)
    check("] walks to the next result", drv.current_url != before,
          drv.current_url.split("/")[-1])
    place2 = drv.find_elements(By.CSS_SELECTOR, ".result-cursor .rc-place")
    check("and the next record carries the cursor too", bool(place2),
          place2[0].text if place2 else "no cursor")
    before2 = drv.current_url
    drv.find_element(By.TAG_NAME, "body").send_keys("[")
    time.sleep(0.6)
    check("[ walks back", drv.current_url != before2,
          drv.current_url.split("/")[-1])

    # ---- 7b. the cursor on a person's entry list, and the way back
    #
    # The worst place to lose your position is not a search, it is a
    # heavily-recorded person: 3,188 entries at sixty to a page is fifty-four
    # pages. The trail gets you back to the person; this gets you back to the
    # page of his entries you were reading.
    drv.get(BASE + "/person/joan-sackville")
    rows = drv.find_elements(By.CSS_SELECTOR, ".result-body.snippet a")
    if not rows:
        print("SKIP  the fixture person page listed no entries")
    else:
        came_from = drv.current_url
        rows[0].click()
        time.sleep(0.4)
        place = drv.find_elements(By.CSS_SELECTOR, ".result-cursor .rc-place")
        check("a record from a person's list says its place", bool(place),
              place[0].text if place else "no cursor")
        backs = drv.find_elements(By.CSS_SELECTOR, ".result-cursor a")
        check("it offers one way back and no way onward", len(backs) == 1,
              [b.text for b in backs])
        if backs:
            check("and the way back is worded for entries",
                  backs[0].text == "All entries", repr(backs[0].text))
            backs[0].click()
            time.sleep(0.4)
            check("following it returns to that person's list",
                  "/person/joan-sackville" in drv.current_url,
                  drv.current_url.replace(BASE, ""))
        # the keys must stay quiet where there is nothing to step along
        drv.get(BASE + "/person/joan-sackville")
        drv.find_elements(By.CSS_SELECTOR, ".result-body.snippet a")[0].click()
        time.sleep(0.4)
        here = drv.current_url
        drv.find_element(By.TAG_NAME, "body").send_keys("]")
        time.sleep(0.5)
        check("] does nothing on a list with no way onward",
              drv.current_url == here, drv.current_url.replace(BASE, ""))

    # ---- 8. emptying the desk takes two presses
    drv.get(BASE + "/desk")
    btn = drv.find_element(By.CSS_SELECTOR, "[data-desk-clear]")
    btn.click()
    time.sleep(0.2)
    check("emptying asks once", "Really" in btn.text, repr(btn.text))
    drv.find_element(By.CSS_SELECTOR, "[data-desk-clear]").click()
    time.sleep(0.8)
    left = drv.find_elements(By.CSS_SELECTOR, ".desk-list .desk-row")
    check("the second press empties it", len(left) == 0, f"{len(left)} rows left")

    # ---- 9. no JS errors anywhere in all of that
    bad = [e for e in drv.get_log("browser") if e["level"] == "SEVERE"]
    check("no severe console errors", not bad, bad[:3])
finally:
    drv.quit()
    server.should_exit = True

print()
print("FAILURES:", fails if fails else "none")
sys.exit(1 if fails else 0)
