"""One page, one width, cropped and scaled down so it can be read at a glance.

Usage: python scripts/shot1.py PATH WIDTH OUT.png [CROP_HEIGHT]

The companion to shots.py for the loop you are actually in: change one rule,
look at one page. Needs the review server on 8011, never 8010.

THE WIDTH IS THE VIEWPORT'S, SET BY CDP. This used `set_window_size`, and
headless Chrome on macOS will not make a window narrower than about 500px:
asked for 390 it reported success and laid the page out at 500, so every
phone picture this script took was a narrow desktop (found 2026-11-01;
`shots.py`'s `viewport` says the same). The emulation has no floor, and
`mobile` makes it a phone, which is what hover-only affordances hang on. The
script prints the width the page saw, and refuses a picture at another.
"""
import sys
import time

from PIL import Image
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

path, w, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
crop = int(sys.argv[4]) if len(sys.argv) > 4 else 1600

o = Options()
for a in ("--headless=new", "--no-sandbox", "--disable-gpu",
          "--use-gl=swiftshader", "--enable-unsafe-swiftshader",
          "--hide-scrollbars"):
    o.add_argument(a)
o.binary_location = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
d = webdriver.Chrome(options=o)


def viewport(width, height):
    d.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                      {"width": width, "height": height,
                       "deviceScaleFactor": 1, "mobile": width <= 600})


viewport(w, 1000)
d.get("http://127.0.0.1:8011" + path)
time.sleep(1.0)
seen = d.execute_script("return window.innerWidth")
if seen != w:
    d.quit()
    sys.exit(f"asked for {w}px and the page was laid out at {seen}px: no picture")
h = min(d.execute_script("return document.documentElement.scrollHeight"), 6000)
viewport(w, h + 50)
time.sleep(0.3)
d.save_screenshot(out)
d.quit()
im = Image.open(out)
keep = min(im.size[1], crop)
im.crop((0, 0, w, keep)).resize((720, int(keep * 720 / w))).save(out)
print(out, im.size, f"laid out at {seen}px")
