#!/usr/bin/env python3
"""The price pages, asked in Chrome: what a reader can reach, read and open on them.

On 17 November 2026 the 29 pages at https://quiquae.github.io/rolls-prices/ held 51,850 Tab stops between
them. 50,007 were chart and map dots, each a link 8px across, 49,275 of them with no name (11,062 stops on
the private debts' page), and a dot told its sum only on hover, so neither a keyboard nor a phone could read one. Text under
14px stood on 56 of 58 page-widths; the two read series had no link home; and a Tab past the lock's "Open"
went to links under it, out of sight (docs/review/2026-11-17-the-price-pages-reviewed.md). None of it
showed in a test: the pages are drawn by their scripts, so only a browser can ask them.

It FAILS, exit 1, on any of these:
  - a fault scripts/dom_audit.py's in-browser AUDIT finds on any page, at 1280 and 390, folds shut and
    open: text under 14px, contrast, a control with no name, a target under 24x24, a heading skipped,
    an image with no alt, a body link with no underline, a page wider than its viewport;
  - more than MAX_STOPS visible Tab stops on a page;
  - a page without the site's four links (its own marked), whose first Tab is not the skip link, or whose
    title does not name the site;
  - a chart or map whose arrow keys do not read a dot aloud and show it, whose Enter opens no entry, whose
    click on a dot opens none, or whose tap does not show the dot with a link to its entry (a second tap
    opening it);
  - the lock leaving anything under it reachable by Tab;
  - a scatter that opens on another line than its data says, whose note (scripts/price_models.py's
    held-out pick) names another line or is missing, whose decade bars do not add up to the dots shown, or
    whose curve, asked for, draws nothing or is not the local median, or whose table by decade does not hold
    what the bars count and the value of the line drawn (23 November 2026: the lines became medians scored on
    volumes held out, and nothing but a browser runs the script that draws them);
  - any error a page's scripts log to the console, at load or while asked.
Every check says how much it saw, and a run that saw nothing fails.

    ~/.venvs/rolls-outside-icloud/bin/python scripts/check_the_price_pages_in_a_browser.py \\
        --base http://127.0.0.1:8462 [--pages index.html,price-of-mortmain-licence.html]

Serve the written site first (python3 -m http.server 8462 --directory <the site>). Nothing is written.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts import dom_audit as da  # noqa: E402
from scripts import ward_marriage_view as wv  # noqa: E402

MAX_STOPS = 200
UNLOCK = "localStorage.setItem('rolls-prices', '1')"
STOPS = r"""
return [...document.querySelectorAll('a[href], button, input, select, textarea, summary, [tabindex]')]
  .filter(e => e.tabIndex >= 0 && !e.closest('[aria-hidden=true]') && e.checkVisibility()).length;
"""
FRAME = r"""
const nav = document.querySelector('nav.site'), links = nav ? [...nav.querySelectorAll('a')] : [];
return {links: links.map(a => a.getAttribute('href')), current: links.filter(a => a.getAttribute('aria-current') === 'page')
  .map(a => a.getAttribute('href')), skip: !!document.querySelector('a.skip-link[href="#main"]') && !!document.getElementById('main'),
  title: document.title, fields: document.querySelectorAll('svg[tabindex="0"]').length};
"""
# window.open recorded, not followed
CATCH = "window.__opened = []; window.open = u => { window.__opened.push(String(u)); return null; };"
# the scatter's lines: what it opens on, its note, its decade bars, and its curve asked for (then put back)
LINES = r"""
const box = document.getElementById('scatter');
if (!box) return null;
const D = JSON.parse(document.getElementById('data').textContent);
const pressed = [...box.querySelectorAll('[data-trend]')].filter(b => b.getAttribute('aria-pressed') === 'true')
  .map(b => b.dataset.trend);
const note = (document.getElementById('why-line') || {}).textContent || '';
const bars = [...box.querySelectorAll('#counts rect.count')]
  .map(r => +r.querySelector('title').textContent.split(': ')[1].split(' ')[0].replace(/,/g, ''));
const shown = +document.getElementById('shown').textContent.split(' ')[0].replace(/,/g, '');
const rows = [...document.querySelectorAll('#decades tr')].map(tr => [...tr.children].map(c => c.textContent));
const table = {rows: rows.length, dots: rows.reduce((s, r) => s + +(r[1] || '0').replace(/,/g, ''), 0),
               valued: rows.filter(r => r[2] && r[2] !== '–').length};
let curve = null;
const c = box.querySelector('[data-trend="curve"]');
if (c && D.trend) {
  c.click();
  curve = {runs: box.querySelectorAll('#meds polyline.trend').length, cap: document.getElementById('cap').textContent};
  box.querySelector('[data-trend="' + D.default + '"]').click();
}
return {opens: D.default, scored: !!D.trend, pressed, note, bars, shown, curve, table};
"""
READ = r"""
const tip = document.querySelector(arguments[0]), said = document.getElementById('said');
const at = [...document.querySelector(arguments[1]).querySelectorAll('.dot.at')];
return {tip: tip ? !tip.hidden : null, text: tip ? tip.textContent : '', link: tip ? !!tip.querySelector('a[href]') : false,
        said: said ? said.textContent : null, opened: window.__opened || [], at: at.length,
        which: at.map(c => c.getAttribute('cx') + ',' + c.getAttribute('cy')).join(' ')};
"""


def pages_of(base: str) -> list[str]:
    """Every page the index links, and the index."""
    with urllib.request.urlopen(base + "/index.html", timeout=30) as r:
        s = r.read().decode("utf-8")
    found = ["index.html"] + sorted(set(re.findall(r'href="((?:price-of|prices)-[^"#]+\.html)"', s)))
    return found


def ask_static(d, keys, base: str, page: str, width: int) -> tuple[list[str], dict]:
    """dom_audit's checks, both fold states, and the frame and the Tab stops."""
    fails, seen = [], {}
    d.get(f"{base}/{page}")
    da.settle(d, 1.0)
    shut = d.execute_script(da.AUDIT)
    seen["stops"] = d.execute_script(STOPS)
    seen["frame"] = d.execute_script(FRAME)
    seen["focus"] = da.walk_the_tabs(d, keys)
    d.execute_script(da.OPEN_FOLDS)
    time.sleep(0.5)
    opened = d.execute_script(da.AUDIT)
    for state, m in (("shut", shut), ("open", opened)):
        for what, got in da.judge(m):
            fails.append(f"{width}px {page} [{state}] {len(got)} {what}: " + "; ".join(map(str, got[:2])))
        for what in da.asked_nothing(m, width):
            fails.append(f"{width}px {page} [{state}] asked nothing: {what}")
    seen["text"], seen["controls"] = shut["asked"]["text"], shut["asked"]["controls"]
    if seen["stops"] > MAX_STOPS:
        fails.append(f"{width}px {page}: {seen['stops']} Tab stops, more than {MAX_STOPS}")
    f = seen["frame"]
    if len(f["links"]) != 4 or not f["skip"]:
        fails.append(f"{width}px {page}: the frame has {len(f['links'])} of 4 links, skip link {f['skip']}")
    if page in f["links"] and f["current"] != [page]:
        fails.append(f"{width}px {page}: its own link is not the one marked current ({f['current']})")
    if page != "index.html" and "Prices in the Patent Rolls" not in f["title"]:
        fails.append(f"{width}px {page}: the title {f['title']!r} does not name the site")
    first = seen["focus"]["first"] or {}
    if not first.get("skip"):
        fails.append(f"{width}px {page}: the first Tab lands on {first.get('el')} {first.get('text')!r}, not the skip link")
    if seen["focus"]["unseen"]:
        fails.append(f"{width}px {page}: focused with no ring or off screen: {seen['focus']['unseen'][:2]}")
    return fails, seen


def ask_lines(d, base: str, page: str, width: int) -> tuple[list[str], dict | None]:
    """The scatter's lines as a reader meets them: the line it opens on, the note naming it, the decade bars, the
    curve asked for; and every error the page's scripts logged since the console was last read."""
    d.get(f"{base}/{page}")
    da.settle(d, 1.0)
    got = d.execute_script(LINES)
    fails = [f"{width}px {page}: the console said {e['message'][:160]}" for e in d.get_log("browser")
             if e["level"] == "SEVERE"]
    if not got:
        return fails, None
    where = f"{width}px {page} scatter"
    if got["pressed"] != [got["opens"]]:
        fails.append(f"{where}: opens on {got['pressed']}, its data says {got['opens']}")
    if got["scored"] and not got["note"].startswith(wv.LINE_NAMES[got["opens"]]):
        fails.append(f"{where}: the note {got['note'][:60]!r} does not name the line it opens on ({got['opens']})")
    if sum(got["bars"]) != got["shown"] or (got["shown"] and not got["bars"]):
        fails.append(f"{where}: the decade bars count {sum(got['bars'])} of the {got['shown']} dots shown")
    t = got["table"]
    if t["rows"] != len(got["bars"]) or t["dots"] != got["shown"]:
        fails.append(f"{where}: the table by decade has {t['rows']} rows and {t['dots']} dots, the bars "
                     f"{len(got['bars'])} and {got['shown']}")
    if got["opens"] != "none" and not t["valued"]:
        fails.append(f"{where}: the table by decade gives no value of the line it opens on ({got['opens']})")
    if got["scored"] and not (got["curve"] and got["curve"]["runs"] and "local median" in got["curve"]["cap"]):
        fails.append(f"{where}: the curve, asked for, drew {got['curve']}")
    return fails, got


def ask_field(d, keys, page: str, svg_sel: str, tip_sel: str, scope: str) -> tuple[list[str], dict]:
    """One chart or map, by key, by mouse and by tap."""
    from selenium.webdriver.common.action_chains import ActionChains
    fails, seen = [], {}
    links = d.execute_script("return document.querySelectorAll(arguments[0] + ' a circle.dot').length;", svg_sel)
    if links:                       # the pages of 17 November: driving them opened a tab per click and hung the driver
        return [f"{page} {svg_sel}: {links} dots are links, a Tab stop each"], None
    svg = d.find_element("css selector", svg_sel)
    d.execute_script(CATCH + "arguments[0].scrollIntoView({block: 'center'}); arguments[0].focus();", svg)
    ActionChains(d).send_keys(keys.ARROW_RIGHT).perform()
    one = d.execute_script(READ, tip_sel, scope)
    ActionChains(d).send_keys(keys.ARROW_RIGHT).perform()
    two = d.execute_script(READ, tip_sel, scope)
    ActionChains(d).send_keys(keys.ENTER).perform()
    entered = d.execute_script(READ, tip_sel, scope)["opened"]
    ActionChains(d).send_keys(keys.ESCAPE).perform()
    gone = d.execute_script(READ, tip_sel, scope)
    seen["key"] = (one["said"], two["said"])
    if not (one["tip"] and one["said"] and one["at"] == 1):
        fails.append(f"{page} {svg_sel}: an arrow key read no dot ({one})")
    if one["which"] == two["which"]:
        fails.append(f"{page} {svg_sel}: a second arrow key chose the same dot ({one['which']})")
    if not (entered and entered[0].startswith("https://readingtherolls.com/entry/")):
        fails.append(f"{page} {svg_sel}: Enter opened {entered}")
    if gone["tip"] or gone["at"]:
        fails.append(f"{page} {svg_sel}: Escape left the dot shown")
    # the mouse: a click on a shown dot opens its entry
    dot = d.execute_script("return [...document.querySelectorAll(arguments[0] + ' circle.dot:not(.off)')].find(c => {"
                           "const r = c.getBoundingClientRect(); return r.width && r.top > 0 && r.bottom < innerHeight; });",
                           svg_sel)
    d.execute_script("window.__opened = [];")
    ActionChains(d).move_to_element(dot).click().perform()
    clicked = d.execute_script(READ, tip_sel, scope)
    seen["click"] = clicked["opened"][:1]
    if not clicked["opened"]:
        fails.append(f"{page} {svg_sel}: a click on a dot opened nothing")
    # a tap: shows the dot and a link; a second tap opens it
    d.execute_script("arguments[0].scrollIntoView({block: 'center'}); window.__opened = [];", dot)
    time.sleep(0.4)
    r = d.execute_script("const r = arguments[0].getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2];", dot)

    def tap():
        # touch events, as a finger gives them; Input.synthesizeTapGesture refused points inside the page
        d.execute_cdp_cmd("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": r[0], "y": r[1]}]})
        d.execute_cdp_cmd("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        time.sleep(0.8)                                   # two taps closer than this are one double tap
        return d.execute_script(READ, tip_sel, scope)

    d.execute_cdp_cmd("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
    try:
        tapped, again = tap(), tap()
    finally:
        d.execute_cdp_cmd("Emulation.setTouchEmulationEnabled", {"enabled": False})
    seen["tap"] = (tapped["link"], len(again["opened"]))
    if not (tapped["tip"] and tapped["link"] and not tapped["opened"]):
        fails.append(f"{page} {svg_sel}: a tap did not show the dot with its link ({tapped})")
    if not again["opened"]:
        fails.append(f"{page} {svg_sel}: a second tap opened nothing")
    return fails, seen


def ask_lock(d, keys, base: str) -> tuple[list[str], int]:
    """With no word given, every Tab stays in the lock."""
    from selenium.webdriver.common.action_chains import ActionChains
    d.get(base + "/index.html")
    d.execute_script("localStorage.removeItem('rolls-prices')")
    d.get(base + "/price-of-mortmain-licence.html")
    time.sleep(1)
    out, tabs = [], 0
    for _ in range(8):
        ActionChains(d).send_keys(keys.TAB).perform()
        tabs += 1
        where = d.execute_script("const a = document.activeElement; return a === document.body ? 'body' "
                                 ": (a.closest('#gate') ? 'gate' : a.tagName + ' ' + (a.textContent || '').trim().slice(0, 30));")
        if where not in ("gate", "body"):
            out.append(f"the lock let Tab {tabs} reach {where!r} under it")
            break
    d.execute_script(UNLOCK)
    return out, tabs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", required=True, help="the written site, served: e.g. http://127.0.0.1:8462")
    ap.add_argument("--pages", default="", help="pages to ask, comma-separated (default: every page the index links)")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.common.keys import Keys
    except ImportError as exc:
        print(f"selenium cannot be imported ({exc}): run this with ~/.venvs/rolls-outside-icloud/bin/python")
        return 2
    pages = [p for p in args.pages.split(",") if p] or pages_of(base)
    o = Options()
    for a in ("--headless=new", "--no-sandbox", "--hide-scrollbars"):
        o.add_argument(a)
    o.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    d = webdriver.Chrome(options=o)
    d.set_page_load_timeout(240)
    fails, stops, words, controls, fields, scatters = [], [], 0, 0, [], []
    try:
        lock, tabs = ask_lock(d, Keys, base)
        fails += lock
        print(f"the lock: {tabs} Tabs from the top, {'all in the lock' if not lock else lock[0]}")
        for width in (1280, 390):
            d.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                              {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": width <= 600})
            for page in pages:
                got, seen = ask_static(d, Keys, base, page, width)
                fails += got
                stops.append(seen["stops"])
                words += seen["text"]
                controls += seen["controls"]
                print(f"{width} {page}: {seen['stops']} Tab stops, {seen['text']} texts, {seen['controls']} controls, "
                      f"{seen['frame']['fields']} dot fields, {len(got)} faults", flush=True)
                got, lines = ask_lines(d, base, page, width)
                fails += got
                if lines:
                    scatters.append(lines)
                    print(f"     the scatter opens on {lines['pressed']}, {len(lines['bars'])} decade bars count "
                          f"{sum(lines['bars']):,} of {lines['shown']:,} dots, the curve "
                          f"{lines['curve']['runs'] if lines['curve'] else 'not offered'} runs; {len(got)} faults",
                          flush=True)
                if width == 1280:
                    for sel, tip, scope in (("#dots", "#tip", "#scatter"),
                                             ("section[data-mapfig] .panel svg", "section[data-mapfig] .tip",
                                              "section[data-mapfig]")):
                        if not d.find_elements("css selector", sel):
                            continue
                        home = d.current_window_handle
                        try:
                            got, seen = ask_field(d, Keys, page, sel, tip, scope)
                        except Exception as exc:  # noqa: BLE001: a chart the check cannot drive fails, it does not stop the run
                            got, seen = [f"{page} {sel}: could not be driven ({type(exc).__name__}: {str(exc)[:80]})"], None
                        for h in d.window_handles:            # a dot that was a link opened a tab of its own
                            if h != home:
                                d.switch_to.window(h)
                                d.close()
                        d.switch_to.window(home)
                        fails += got
                        if seen:
                            fields.append((page, sel, seen))
                            print(f"     {sel}: keys {(seen['key'][0] or '')[:60]!r}; click {seen['click']}; tap link "
                                  f"{seen['tap'][0]}, opened {seen['tap'][1]}", flush=True)
    finally:
        d.quit()
    print(f"\n{len(pages)} pages at 2 widths: {words:,} texts and {controls:,} controls asked, at most {max(stops or [0])} "
          f"Tab stops on a page; {len(fields)} charts and maps driven by key, mouse and tap; {len(scatters)} scatters' "
          f"lines asked ({sum(1 for s in scatters if s['curve'])} curves drawn).")
    if not pages or not words or not controls or not fields or not scatters:
        fails.append("a check saw nothing: no page, text, control or chart was asked")
    if fails:
        print(f"{len(fails)} FAILED:")
        for line in fails:
            print("  " + line)
        return 1
    print("every page and every chart answered as it should.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
