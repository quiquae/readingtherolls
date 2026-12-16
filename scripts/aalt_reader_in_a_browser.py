"""Does the AALT reader work in a browser, on AALT itself?

    ~/.venvs/rolls-outside-icloud/bin/python scripts/aalt_reader_in_a_browser.py

NOT A PYTEST FILE, deliberately: it needs Chrome and it asks AALT for real
pages, so it is run by a person, not by CI. The tests prove the routes; only
a browser can prove the viewer draws, the keys turn the roll and the
position line says where it is.

WHY IT EXISTS. The reader was built against one task the owner could not do
by hand: open Cecily Chaumpaigne's quitclaim, cited as KB 27/477, m. 58d.
Done on AALT on 2026-11-03 it took 8 page loads, 189 thumbnails scanned and 3
full frames read, and it is the first entry on dorse IMG_0299. Here that task
is typed into the reader, and the check passes when the frame shown is
IMG_0299 and the position line says m. 58d and how that is known.

It starts its own server on port 8478 over a throwaway corpus. The reader's
own data, AALT's pages and images among them, goes to --data (by default
~/.cache/aalt-reader-check), so a second run asks AALT for nothing it has.
"""
import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--data", default=str(Path.home() / ".cache" / "aalt-reader-check"))
ap.add_argument("--shot", default=str(Path(tempfile.gettempdir()) / "aalt-reader-check.png"))
ap.add_argument("--wait", type=float, default=120, help="seconds to wait for a frame")
args = ap.parse_args()

from web.tests.conftest import build_test_db, TEST_SECRET  # noqa: E402

d = Path(tempfile.mkdtemp())
build_test_db(d / "t.db")
os.environ.update({"ROLLS_DB": str(d / "t.db"), "APP_SECRET": TEST_SECRET,
                   "AALT_PASSWORD": "check", "AALT_DATA_DIR": args.data})

import uvicorn  # noqa: E402
from web.app import create_app  # noqa: E402

PORT = 8478
server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=PORT,
                                       log_level="error"))
threading.Thread(target=server.run, daemon=True).start()
for _ in range(100):
    if server.started:
        break
    time.sleep(0.1)

from selenium import webdriver  # noqa: E402
from selenium.webdriver.chrome.options import Options  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.common.keys import Keys  # noqa: E402

o = Options()
o.binary_location = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
o.add_argument("--headless=new")
o.add_argument("--no-sandbox")
o.add_argument("--window-size=1280,1000")
o.set_capability("goog:loggingPrefs", {"browser": "ALL"})
drv = webdriver.Chrome(options=o)
BASE = f"http://127.0.0.1:{PORT}"
fails, seen = [], []


def check(ok, what):
    seen.append(what)
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


def position():
    return drv.find_element(By.ID, "aalt-pos").text


def frame_drawn(timeout=args.wait):
    """Wait until the viewer has drawn a frame; its width in px, or 0."""
    end = time.time() + timeout
    while time.time() < end:
        w = drv.execute_script(
            "var i = document.getElementById('aalt-img');"
            "var l = document.getElementById('aalt-loading');"
            "return (i && i.complete && l && l.hidden) ? i.naturalWidth : 0;")
        if w:
            return w
        time.sleep(0.5)
    return 0


def press(key, expect, timeout=args.wait):
    drv.find_element(By.TAG_NAME, "body").send_keys(key)
    end = time.time() + timeout
    while time.time() < end and expect not in position():
        time.sleep(0.2)
    return frame_drawn(timeout)


try:
    drv.get(BASE + "/aalt")
    check(bool(drv.find_elements(By.ID, "aalt-pw")), "/aalt asks for the password")
    drv.find_element(By.ID, "aalt-pw").send_keys("check", Keys.ENTER)
    box = drv.find_element(By.ID, "aalt-c")
    t0 = time.time()
    box.send_keys("KB 27/477, rot. 58d", Keys.ENTER)
    width = frame_drawn()
    print(f"     first open took {time.time() - t0:.1f} s (walks the roll on AALT the first time)")
    pos = position()
    check(width > 1000, f"the frame is drawn ({width} px wide)")
    check("m. 58d" in pos and "IMG_0299" in pos, f"the position line: {pos!r}")
    check(any(w in pos for w in ("exact", "proposed", "estimated")), "it says how the membrane is known")
    drv.save_screenshot(args.shot)
    print(f"     screenshot: {args.shot}")

    w = press(Keys.ARROW_RIGHT, "m. 59d")
    check("m. 59d" in position() and w > 0, f"right arrow: next membrane: {position()!r}")
    w = press("f", "m. 59 (")
    check("m. 59 (" in position() and w > 0, f"F: the other face of m. 59: {position()!r}")
    drv.back()
    end = time.time() + 30
    while time.time() < end and "m. 59d" not in position():
        time.sleep(0.2)
    check("m. 59d" in position(), f"Back returns to the dorse: {position()!r}")

    bad = [e["message"] for e in drv.get_log("browser") if e["level"] == "SEVERE"]
    check(not bad, f"no console errors ({len(bad)})" + ("".join("\n       " + b[:160] for b in bad)))
finally:
    drv.quit()

print(f"\n{len(seen)} checks, {len(fails)} failed")
sys.exit(1 if fails else 0)
