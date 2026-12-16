#!/usr/bin/env python3
"""What a reader can see and reach on every page type, asked in Chrome.

On 2026-11-10 the full design review's DOM audit reported 19 targets under
24x24 on five page-widths: source references beside entry links, kin links
beside a fold's summary, "See it on the map". Every one was inside a shut
<details>. Chrome lays out a closed fold's contents and getBoundingClientRect()
reports real boxes for them, laid over whatever follows the fold, while
checkVisibility() says false; the audit asked only the box, and counted 219 of
the 364 controls on a person page that no reader could see. The fixes made for
them would have changed nothing a reader sees
(`docs/review/2026-11-10-a-box-is-not-a-sight.md`). The audit and its two
probes then lived in a scratch directory, so the next review would have built
them again, box test and all.

So every element here is asked checkVisibility() as well as its box, and every
page is asked in the two states a reader reaches: as it loads, folds shut, and
with every fold opened. A control with a box and no sight is counted, as a
phantom, so the report says how much the visibility test took out.

It FAILS, exit 1, on any of these, in either state:
  - text under 14px (R-15), footnote superscripts excepted;
  - text under 4.5:1 against its ground, 3:1 if large (R-71), with the opacity
    of every ancestor applied: the chip counts of 2026-11-10 were muted ink at
    80% opacity, 3.64:1, which no stylesheet value showed;
  - a control with no accessible name (R-76);
  - a target under 24x24 that is not an inline link in a sentence and that
    WCAG 2.5.8's spacing exception does not excuse (R-73): a 24px circle on its
    centre meets another target, or another undersized target's circle. A
    target is placed by the part of it its scroll boxes show, because
    checkVisibility() says true for rows scrolled out of an `overflow: auto`
    box, whose boxes lie over whatever follows it (/itinerary's journey rows,
    found by this script's first run); one they show none of is counted as
    clipped. A control inside `aria-hidden` and out of the Tab order (the
    report form's spam trap) is counted as reached by no reader, and not
    asked;
  - not exactly one h1, or a heading level skipped (R-17);
  - an image with no alt;
  - a link in body text with no underline (R-05);
  - a first Tab that does not land on the skip link (R-74), or a focused
    element with no ring or scrolled off (R-72), over the first 25 Tabs;
  - a page wider than its viewport (it slides sideways);
  - a way back from a record that does not land on the reader's own row,
    marked and in view: "All results" ends `#r<n>`, and the row must be the
    page's :target, carry the accent's inset rail, and stand clear of the
    sticky person head (2026-11-10, `web/tests/test_the_way_back_lands_on_the_row.py`);
  - a check that asked nothing: a page with no text, no control or no
    heading, a layout width that is not the width asked, or a run in which
    any check saw no element at all.
Images are counted and judged, and a run that found none says so rather than
calling it a pass: they are few (one page as loaded, three with the folds
open, on 2026-11-10), so seeing none is no failure.

Every page `scripts/shots.py` lists (`targets()`), at each `--width`, 1280 and
390 unless told otherwise, through CDP emulation, because headless Chrome lays
a window under 500px out at 500 (measured 2026-11-10).

    ~/.venvs/rolls-outside-icloud/bin/python scripts/dom_audit.py \\
        --base http://127.0.0.1:8011 [--width 1280,390] [--only person,place] \\
        [--path /search?q=fine] [--out audit.json]

`--base` has no default, deliberately: scripts/complaints.py defaulted to the
public site and was once run at it by accident. `targets()` reads two entry
slugs from data/rolls_current.db, so run this from a checkout that has the
corpus. Selenium cannot be imported from .venv (iCloud EDEADLK), hence that
interpreter. Exit 2 means nothing could be asked: no selenium, no Chrome, no
corpus for the page list, or nothing answering at --base. Budget about 20
minutes for every page at two widths against a local server.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# The checks the audit makes on every page, each with the count of elements it
# asked. A check whose count is 0 over a whole run judged nothing, and fails
# the run, except the images': on 2026-11-10 one page of 47 showed an <img> as
# loaded (/about) and three with every fold open, so a run over a few pages
# can rightly see none, and that one is printed as judging nothing instead.
CHECKS = (
    ("small", "text", "text under 14px"),
    ("lowc", "text", "text under its contrast ratio"),
    ("noname", "controls", "controls with no name"),
    ("tiny", "controls", "targets under 24x24 that WCAG 2.5.8 does not excuse"),
    ("heads", "headings", "heading levels skipped"),
    ("noalt", "images", "images with no alt"),
    ("plainlinks", "links", "body links with no underline"),
)
MAY_SEE_NONE = ("images",)
# A page must hold some of each of these, or the audit asked it nothing.
EVERY_PAGE = ("text", "controls", "headings")
TABS = 25
# How long a page may go on adding elements after `load`. On 2026-11-10 the
# first full run read /itinerary at 1280 four seconds after load and got 13
# headings and 186 controls; the next two got 26 and 296.
PATIENCE = 20
GROWING = "return document.querySelectorAll('body *').length;"

# The visibility test, and what every check asks.
AUDIT = r"""
// A BOX IS NOT A SIGHT. Chrome lays out a closed <details>'s contents and
// reports their boxes, laid over whatever follows the fold. checkVisibility()
// says false for them, so it is asked of every element, beside the box.
const boxed = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
  return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
const vis = el => boxed(el) && el.checkVisibility();
// NOR IS A SCROLL BOX. A list in a box with `overflow: auto` lays its
// unscrolled rows out below the box, over whatever follows it, and
// checkVisibility() says true for them: on 2026-11-10 104 of /itinerary's 109
// journey rows at 390 stood below `ol#journey-stops`, and the help "?" and a
// range input "met" them. So a target is placed by the part of it its
// clipping boxes show (asked of the containing-block chain, so an absolute or
// fixed element escapes the boxes it escapes on the screen); one they show
// none of is counted as clipped and not asked where its box says.
const shown = el => { const r = el.getBoundingClientRect();
  let l = r.left, t = r.top, rt = r.right, b = r.bottom, pos = getComputedStyle(el).position;
  for (let e = el.parentElement; e && e !== document.body && e !== document.documentElement; e = e.parentElement) {
    if (pos === 'fixed') break;
    const cs = getComputedStyle(e);
    if (pos === 'absolute' && cs.position === 'static') continue;
    if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') { const q = e.getBoundingClientRect();
      l = Math.max(l, q.left); t = Math.max(t, q.top); rt = Math.min(rt, q.right); b = Math.min(b, q.bottom); }
    pos = cs.position; }
  return rt > l && b > t ? {left: l, top: t, right: rt, bottom: b} : null; };
// A spam trap is aria-hidden and out of the Tab order: no reader reaches it.
const unreached = el => !!el.closest('[aria-hidden="true"]') && el.tabIndex < 0;
const sel = el => { let s = el.tagName.toLowerCase(); if (el.id) s += '#' + el.id;
  if (el.classList.length) s += '.' + [...el.classList].slice(0, 3).join('.');
  const p = el.parentElement; let ps = '';
  if (p) { ps = p.tagName.toLowerCase(); if (p.classList.length) ps += '.' + [...p.classList].slice(0, 2).join('.'); }
  return ps + ' > ' + s; };
const rgba = s => { const m = s.match(/rgba?\(([^)]+)\)/); if (!m) return null;
  const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(parseFloat); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
const ratio = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };
const effBg = el => { let e = el; while (e) { const cs = getComputedStyle(e);
    if (cs.backgroundImage && cs.backgroundImage !== 'none' && !cs.backgroundImage.startsWith('url')) return null;
    const c = rgba(cs.backgroundColor); if (c && c[3] > 0.95) return c; e = e.parentElement; }
  return [255, 255, 255, 1]; };
const out = {small: [], lowc: [], noname: [], tiny: [], heads: [], noalt: [], plainlinks: [],
             asked: {text: 0, controls: 0, headings: 0, images: 0, links: 0}, phantoms: 0, clipped: 0,
             unreached: 0, h1: 0,
             sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
             width: innerWidth, details: document.querySelectorAll('details').length,
             shut: document.querySelectorAll('details:not([open])').length};
const seen = new Set();
const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
let n;
while ((n = w.nextNode())) {
  const t = n.nodeValue.replace(/\s+/g, ' ').trim(); if (!t) continue;
  const el = n.parentElement; if (!el || seen.has(el)) continue; seen.add(el);
  if (el.closest('script,style,noscript,svg,canvas,template,[hidden],.sr-only,.visually-hidden')) continue;
  if (!vis(el)) continue;
  out.asked.text++;
  const cs = getComputedStyle(el); const fs = parseFloat(cs.fontSize);
  if (fs < 13.9 && !el.closest('sup')) out.small.push([sel(el), +fs.toFixed(1), t.slice(0, 50)]);
  const fg = rgba(cs.color); const bg = effBg(el);
  let op = 1; for (let e = el; e; e = e.parentElement) op *= parseFloat(getComputedStyle(e).opacity);
  if (fg && bg && op > 0.05) {
    const a = fg[3] * op; const mix = [0, 1, 2].map(i => fg[i] * a + bg[i] * (1 - a));
    const r = ratio(mix, bg); const big = fs >= 24 || (fs >= 18.66 && parseInt(cs.fontWeight) >= 700);
    if (r < (big ? 3 : 4.5)) out.lowc.push([sel(el), +r.toFixed(2), cs.color, 'bg ' + bg.slice(0, 3).join(','),
                                            'opacity ' + op.toFixed(2), t.slice(0, 40)]);
  }
}
const all = [...document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=tab],[tabindex]:not([tabindex="-1"])')];
const ctrls = all.filter(el => vis(el) && !unreached(el));
out.phantoms = all.filter(el => boxed(el) && !el.checkVisibility()).length;
out.unreached = all.filter(el => vis(el) && unreached(el)).length;
const path = el => { const p = []; let e = el;
  for (let i = 0; e && i < 4; i++, e = e.parentElement) {
    let s = e.tagName.toLowerCase(); if (e.id) s += '#' + e.id;
    if (e.classList.length) s += '.' + [...e.classList].slice(0, 2).join('.');
    p.push(s); }
  return p.reverse().join(' > '); };
const rects = [];
for (const el of ctrls) {
  out.asked.controls++;
  const label = () => { if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
    const lb = el.getAttribute('aria-labelledby');
    if (lb) return lb.split(' ').map(i => (document.getElementById(i) || {}).textContent || '').join(' ');
    if (el.labels && el.labels.length) return [...el.labels].map(l => l.textContent).join(' ');
    const txt = (el.innerText || el.textContent || el.value || '').trim(); if (txt) return txt;
    const img = el.querySelector('img[alt]'); if (img && img.alt) return img.alt;
    return el.getAttribute('title') || ''; };
  const name = (label() || '').trim();
  if (!name) out.noname.push([sel(el), el.outerHTML.slice(0, 120)]);
  const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
  const inlineText = el.tagName === 'A' && cs.display === 'inline' && el.parentElement &&
      (el.parentElement.textContent.trim().length > el.textContent.trim().length + 2);
  const s = shown(el); if (!s) out.clipped++;
  const small = !!s && (r.width < 24 || r.height < 24) && !inlineText &&
      !(el.tagName === 'INPUT' && ['checkbox', 'radio'].includes(el.type) && el.labels && el.labels.length);
  rects.push([el, s, small, name, r]);
}
// WCAG 2.5.8's spacing exception: an undersized target passes if a 24px circle
// on its centre meets no other target, and no other undersized target's circle.
const dist = (cx, cy, r) => { const dx = Math.max(r.left - cx, 0, cx - r.right), dy = Math.max(r.top - cy, 0, cy - r.bottom);
  return Math.hypot(dx, dy); };
for (const [el, s, small, name, r] of rects) {
  if (!small) continue;
  const cx = (s.left + s.right) / 2, cy = (s.top + s.bottom) / 2;
  let clash = null, how = '';
  for (const [e2, s2, small2] of rects) { if (!s2 || e2 === el || e2.contains(el) || el.contains(e2)) continue;
    if (dist(cx, cy, s2) < 12) { clash = e2; how = 'within 12px of'; break; }
    if (small2) { const c2x = (s2.left + s2.right) / 2, c2y = (s2.top + s2.bottom) / 2;
      if (Math.hypot(cx - c2x, cy - c2y) < 24) { clash = e2; how = 'its circle meets'; break; } } }
  // what sets its size, so the rule can be found: probe_targets.py's detail
  const cs = getComputedStyle(el);
  if (clash) out.tiny.push([path(el), Math.round(r.width) + 'x' + Math.round(r.height), (name || '').slice(0, 30),
                            how + ' ' + path(clash), (clash.innerText || '').trim().slice(0, 30),
                            {display: cs.display, lh: cs.lineHeight, fs: cs.fontSize, pad: cs.paddingTop + ' ' + cs.paddingBottom,
                             top: Math.round(r.top + scrollY), meets_aria_hidden: !!clash.closest('[aria-hidden="true"]')}]);
}
const hs = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis);
let prev = 0;
for (const h of hs) { out.asked.headings++; const l = +h.tagName[1]; if (l === 1) out.h1++;
  if (prev && l > prev + 1) out.heads.push(['h' + prev + ' -> h' + l, h.textContent.trim().slice(0, 40)]); prev = l; }
for (const img of [...document.querySelectorAll('img')].filter(vis)) {
  out.asked.images++; if (!img.hasAttribute('alt')) out.noalt.push(img.src.slice(-60)); }
const links = [...document.querySelectorAll('main p a[href], main li a[href], main dd a[href], main td a[href]')].filter(vis);
for (const a of links) { const cs = getComputedStyle(a); if (cs.display !== 'inline') continue;
  const p = a.parentElement; if (!p || p.textContent.trim().length <= a.textContent.trim().length + 2) continue;
  out.asked.links++;
  if (!cs.textDecorationLine.includes('underline') && (cs.borderBottomStyle === 'none' || parseFloat(cs.borderBottomWidth) === 0))
    out.plainlinks.push([sel(a), a.textContent.trim().slice(0, 30)]); }
return out;
"""

# The other state a reader reaches: every fold opened. Measured in a call of
# its own, after a pause, so a fold that fills itself on `toggle` has filled.
OPEN_FOLDS = r"""
let n = 0;
for (const d of document.querySelectorAll('details')) { if (!d.open) { d.open = true; n++; } }
return n;
"""

FOCUSED = r"""
const el = document.activeElement; if (!el || el === document.body) return null;
const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
let s = el.tagName.toLowerCase(); if (el.id) s += '#' + el.id;
if (el.classList.length) s += '.' + [...el.classList].slice(0, 2).join('.');
return {el: s, outline: cs.outlineStyle, outlineWidth: cs.outlineWidth, shadow: cs.boxShadow,
        box: Math.round(r.width) + 'x' + Math.round(r.height), skip: el.classList.contains('skip-link'),
        text: (el.innerText || el.getAttribute('aria-label') || el.value || '').trim().slice(0, 30),
        off: r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth};
"""

# Where "All results" from a record landed.
LANDED = r"""
const t = document.querySelector(':target');
if (!t) return {hash: location.hash, target: null};
const r = t.getBoundingClientRect(); const cs = getComputedStyle(t);
let cover = 0;
for (const el of document.querySelectorAll('body *')) {
  const s = getComputedStyle(el);
  if ((s.position === 'sticky' || s.position === 'fixed') && el.offsetHeight > 0 && !el.contains(t)) {
    const b = el.getBoundingClientRect(); if (b.top <= 1 && b.bottom > cover) cover = b.bottom; } }
return {hash: location.hash, target: t.tagName.toLowerCase() + '#' + t.id, rail: cs.boxShadow,
        top: Math.round(r.top), bottom: Math.round(r.bottom), vh: innerHeight, sticky_bottom: Math.round(cover)};
"""
ROWS = ("return [...document.querySelectorAll('li.result[id^=r], li.entry-row[id^=r]')]"
        ".map(li => [li.id, (li.querySelector('a.result-h, a.entry-link, .result-body a')"
        " || {}).href || null]);")
WAY_BACK = ("const a = [...document.querySelectorAll('nav.result-cursor a')]"
            ".find(a => !a.dataset.rc); return a ? a.getAttribute('href') : null;")


def judge(state: dict) -> list[tuple[str, list]]:
    """The faults one measurement holds, as (what, examples), in CHECKS order."""
    found = [(what, state.get(key) or []) for key, _, what in CHECKS]
    if state.get("h1") != 1:
        found.append(("pages without exactly one h1", [f"{state.get('h1')} h1"]))
    if (state.get("sideways") or 0) > 0:
        found.append(("a page wider than its viewport", [f"{state['sideways']}px"]))
    return [(what, got) for what, got in found if got]


def asked_nothing(state: dict, width: int) -> list[str]:
    """What a measurement should have seen and did not: it judged nothing there."""
    out = [f"no {k} asked" for k in EVERY_PAGE if not state.get("asked", {}).get(k)]
    if state.get("width") != width:
        out.append(f"laid out at {state.get('width')}px, not {width}px")
    return out


def judged_nothing(totals: dict, tabs: int, way: list, lists: list) -> list[str]:
    """The checks that saw no element over a whole run, and so judged nothing:
    a selector that has stopped matching reads as a pass otherwise."""
    out = []
    for _, kind, what in CHECKS:
        if kind not in MAY_SEE_NONE and not totals["shut"][kind] + totals["open"][kind]:
            out.append(f"{what}: no {kind} asked on any page, so this judged nothing")
    if not tabs:
        out.append("the Tab walk focused nothing on any page")
    if lists and not way:
        out.append("no way back was followed")
    return out


def settle(d, least: float) -> int:
    """Wait `least` seconds, then until the page has added no element for a
    second, or PATIENCE seconds have passed; returns the seconds waited."""
    time.sleep(least)
    end = time.time() + PATIENCE
    last = d.execute_script(GROWING)
    while time.time() < end:
        time.sleep(1)
        now = d.execute_script(GROWING)
        if now == last:
            break
        last = now
    return round(least + PATIENCE - max(0, end - time.time()))


def walk_the_tabs(d, keys) -> dict:
    """Tab from the top of the page, and ask each stop whether it shows a ring."""
    from selenium.webdriver.common.action_chains import ActionChains
    d.execute_script("window.scrollTo(0, 0); document.activeElement && document.activeElement.blur();")
    stops, unseen, first = 0, [], None
    chain = ActionChains(d)
    for _ in range(TABS):
        chain.send_keys(keys.TAB).perform()
        f = d.execute_script(FOCUSED)
        if f is None:
            continue
        stops += 1
        if first is None:
            first = f
        ringed = (f["outline"] not in ("none", "") and f["outlineWidth"] != "0px") or f["shadow"] not in ("none", "")
        if not ringed or f["off"]:
            unseen.append(f"{f['el']} {f['text']!r} {'no ring' if not ringed else 'scrolled off'}")
    return {"stops": stops, "unseen": unseen, "first": first}


def the_way_back(d, base: str, path: str, shot: str | None = None) -> dict:
    """Open row 7's record (or the last row), follow its "All results", and ask
    whether the reader landed on their own row, marked and in view."""
    d.get(base + path)
    time.sleep(0.8)
    rows = d.execute_script(ROWS)
    if not rows:
        return {"list": path, "pass": False, "why": "no row carries an id"}
    rid, href = rows[min(6, len(rows) - 1)]
    if not href:
        return {"list": path, "row": rid, "pass": False, "why": "the row links no record"}
    d.get(href)
    time.sleep(0.8)
    back = d.execute_script(WAY_BACK)
    res = {"list": path, "row": rid, "way_back": back}
    if not back:
        return {**res, "pass": False, "why": "the record names no way back"}
    d.find_element("css selector", "nav.result-cursor a:not([data-rc])").click()
    time.sleep(1.0)
    res.update(d.execute_script(LANDED))
    if shot:
        d.save_screenshot(shot)
    res["pass"] = bool(res.get("hash") == "#" + rid and res.get("target") == "li#" + rid
                       and "inset" in (res.get("rail") or "")
                       and res["top"] >= res["sticky_bottom"] and res["bottom"] <= res["vh"])
    if not res["pass"]:
        res["why"] = "landed elsewhere, unmarked or out of view"
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", required=True, help="e.g. http://127.0.0.1:8011")
    ap.add_argument("--width", default="1280,390",
                    help="viewport widths to ask each page at, comma-separated")
    ap.add_argument("--only", default="",
                    help="page names from scripts/shots.py's targets(), comma-separated")
    ap.add_argument("--path", action="append", default=[],
                    help="another path to ask as well (repeatable)")
    ap.add_argument("--way-back", action="append", default=None, metavar="LIST",
                    help="a list to follow a record back to (repeatable); by default "
                         "a search, its page 2, a person and a place")
    ap.add_argument("--out", help="write every finding, with its detail, to this JSON file")
    ap.add_argument("--shots", metavar="DIR",
                    help="save a screenshot of each way back's landing here, to look at")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    try:
        widths = [int(w) for w in args.width.split(",") if w.strip()]
    except ValueError:
        print(f"--width takes whole pixels, comma-separated: {args.width!r}")
        return 2
    if not widths or any(w < 200 for w in widths):
        print(f"--width needs at least one width of 200px or more: {args.width!r}")
        return 2
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.common.keys import Keys
    except ImportError as exc:
        print(f"selenium cannot be imported ({exc}): run this with "
              "~/.venvs/rolls-outside-icloud/bin/python")
        return 2

    from scripts import shots
    shots.BASE = base                    # targets() reads its slugs off this site
    try:
        pages = shots.targets()
    except Exception as exc:              # noqa: BLE001: no corpus, or no site
        print(f"no page list: scripts/shots.py's targets() failed ({exc}). It reads "
              f"two entry slugs from data/rolls_current.db and the rest from {base}.")
        return 2
    only = [p.strip() for p in args.only.split(",") if p.strip()]
    if only:
        unknown = sorted(set(only) - set(pages))
        if unknown:
            print(f"--only names no such page: {', '.join(unknown)}")
            return 2
        pages = {k: v for k, v in pages.items() if k in only}
    for i, p in enumerate(args.path):
        pages[f"path{i + 1}"] = p
    lists = args.way_back if args.way_back is not None else [
        "/search?q=wool", "/search?q=wool&page=2",
        *(pages[k] for k in ("person", "place") if k in pages)]
    if args.way_back is None and only:
        lists = [x for x in lists if x in pages.values()]

    opts = Options()
    for arg in ("--headless=new", "--no-sandbox", "--hide-scrollbars"):
        opts.add_argument(arg)
    try:
        d = webdriver.Chrome(options=opts)
    except Exception as exc:              # noqa: BLE001: any way Chrome fails
        print(f"no Chrome: {exc}")
        return 2
    d.set_page_load_timeout(240)
    print(f"Chrome {d.capabilities.get('browserVersion')}, {len(pages)} pages, "
          f"widths {', '.join(map(str, widths))}px, both fold states")

    report, failures = {}, []
    totals = {state: {k: 0 for k in ("text", "controls", "headings", "images", "links")}
              for state in ("shut", "open")}
    phantoms = {"shut": 0, "open": 0}
    clipped = {"shut": 0, "open": 0}
    tabs = 0
    way = []
    try:
        for width in widths:
            d.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                              {"width": width, "height": 900,
                               "deviceScaleFactor": 1, "mobile": width <= 600})
            print(f"\nat {width}px:")
            for name, path in pages.items():
                t0 = time.time()
                try:
                    d.get(base + path)
                except Exception as exc:  # noqa: BLE001: a refused connection
                    print(f"nothing answered at {base}{path}: {exc}")
                    return 2
                settle(d, 4 if name in shots.SLOW else 1.2)
                row = {"path": path, "width": width}
                try:
                    row["shut"] = d.execute_script(AUDIT)
                    row["focus"] = walk_the_tabs(d, Keys)
                    row["opened"] = d.execute_script(OPEN_FOLDS)
                    time.sleep(0.8)
                    row["open"] = d.execute_script(AUDIT)
                except Exception as exc:  # noqa: BLE001: a page that broke the audit
                    failures.append(f"{width}px {path}: the audit could not be run ({repr(exc)[:200]})")
                    report[f"{name}@{width}"] = {**row, "error": repr(exc)[:300]}
                    continue
                row["secs"] = round(time.time() - t0, 1)
                report[f"{name}@{width}"] = row
                tabs += row["focus"]["stops"]
                for state in ("shut", "open"):
                    m = row[state]
                    phantoms[state] += m["phantoms"]
                    clipped[state] += m["clipped"]
                    for k, v in m["asked"].items():
                        totals[state][k] += v
                    for what, got in judge(m):
                        failures.append(f"{width}px {path} [{state}] {len(got)} {what}: "
                                        + "; ".join(map(str, got[:3])))
                    for what in asked_nothing(m, width):
                        failures.append(f"{width}px {path} [{state}] asked nothing: {what}")
                f = row["focus"]
                if not f["stops"]:
                    failures.append(f"{width}px {path}: {TABS} Tabs focused nothing")
                elif not f["first"]["skip"]:
                    failures.append(f"{width}px {path}: the first Tab lands on {f['first']['el']} "
                                    f"{f['first']['text']!r}, not the skip link")
                if f["unseen"]:
                    failures.append(f"{width}px {path}: {len(f['unseen'])} focused with no ring "
                                    "or off screen: " + "; ".join(f["unseen"][:3]))
                s, o = row["shut"], row["open"]
                print(f"{name} {path}: shut {s['asked']['text']} text, {s['asked']['controls']} "
                      f"controls ({s['phantoms']} with a box and no sight, {s['clipped']} "
                      f"clipped by a scroll box, {s['unreached']} no reader reaches), "
                      f"{s['asked']['headings']} headings, {s['asked']['images']} images, "
                      f"{s['asked']['links']} body links; {row['opened']} of {s['details']} folds "
                      f"opened: {o['asked']['text']} text, {o['asked']['controls']} controls "
                      f"({o['phantoms']} no sight, {o['clipped']} clipped); {f['stops']} Tab stops; "
                      f"{sum(len(g) for _, g in judge(s))} faults shut, "
                      f"{sum(len(g) for _, g in judge(o))} open; {row['secs']}s", flush=True)
            for i, path in enumerate(lists):
                shot = os.path.join(args.shots, f"way-back-{i}-{width}.png") if args.shots else None
                try:
                    res = the_way_back(d, base, path, shot)
                except Exception as exc:  # noqa: BLE001: a click or a page that failed
                    res = {"list": path, "pass": False, "why": repr(exc)[:200]}
                res["width"] = width
                way.append(res)
                print(f"way back from {path}: row {res.get('row')}, landed "
                      f"{res.get('hash')!r}, {'PASS' if res['pass'] else 'FAIL ' + res['why']}")
                if not res["pass"]:
                    failures.append(f"{width}px the way back from {path}: {res['why']} "
                                    f"(row {res.get('row')}, landed {res.get('hash')!r})")
    finally:
        d.quit()
        if args.out:
            with open(args.out, "w") as fh:
                json.dump({"pages": report, "way_back": way, "failures": failures}, fh, indent=1)

    asked = len(report)
    print(f"\n{len(pages)} pages asked at {len(widths)} widths, {asked} page-widths, "
          f"each as loaded and with every fold open; {tabs} Tab stops; "
          f"{len(way)} ways back followed, {sum(r['pass'] for r in way)} landed on their row.")
    for state in ("shut", "open"):
        t = totals[state]
        print(f"  {state}: {t['text']} text, {t['controls']} controls, {t['headings']} headings, "
              f"{t['images']} images, {t['links']} body links asked; "
              f"{phantoms[state]} controls had a box and no sight, so were not asked, and "
              f"{clipped[state]} were clipped out of a scroll box, so were not placed")
    for key, kind, what in CHECKS:
        # each state apart: a fault the folds do not hide is in both, once each
        n = {s: sum(len(r[s].get(key) or []) for r in report.values() if "open" in r)
             for s in ("shut", "open")}
        seen = totals["shut"][kind] + totals["open"][kind]
        print(f"  {what}: {n['shut']} of {totals['shut'][kind]} {kind} as loaded, "
              f"{n['open']} of {totals['open'][kind]} with every fold open"
              + ("" if seen else ": JUDGED NOTHING"))
    failures += judged_nothing(totals, tabs, way, lists)
    if failures:
        print(f"\n{len(failures)} FAILED:")
        for line in failures:
            print(f"  {line}")
        return 1
    print("every check saw what it judged, and judged no fault.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
