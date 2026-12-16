"""320px and phone width, two of the checks DESIGN-RULES listed as unmeasured.

Usage: python scripts/narrow.py [PATH_TO.db]

Starts its own server, drives Chrome at 320 and 375 CSS pixels, and names
the element responsible for any sideways scroll. Run it after any layout
change. The companion is `scripts/zoom.py`, which covers 200%.

On 13 September 2026 this found nine page-and-width combinations that
scrolled sideways, worst of them the entry page at 154px over a citation
that would not wrap. All nine are fixed.

Two mistakes it is built to avoid are described in `scripts/pagecheck.py`:
a viewport that is silently clamped, and a pass reported over pages that
never loaded.
"""
import sys
import time

from pagecheck import Verdict, browser, emulate, find_db, serve

PORT = 8015
WIDTHS = (320, 375)
PAGES = {
    "home": "/", "search": "/search?q=wool", "map": "/map",
    "itinerary": "/itinerary", "network": "/network",
    "person": "/person/hugh-le-despenser", "county": "/county/kent",
}
SLOW = {"map", "itinerary", "network"}

OVERFLOW_JS = """
const vw = document.documentElement.clientWidth;
const out = [];
for (const el of document.querySelectorAll('body *')) {
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) continue;
  if (r.right > vw + 1 || r.left < -1) {
    out.push({tag: el.tagName.toLowerCase(),
              cls: (el.className || '').toString().slice(0, 40),
              left: Math.round(r.left), right: Math.round(r.right),
              w: Math.round(r.width)});
  }
}
out.sort((a, b) => b.right - a.right);
return {scrollW: document.documentElement.scrollWidth, clientW: vw,
        worst: out.slice(0, 5)};
"""

FOCUS_JS = """
const els = [...document.querySelectorAll(
  'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])')]
  .filter(e => e.offsetParent !== null);
const probe = [];
for (const el of els.slice(0, 8)) {
  el.focus();
  const cs = getComputedStyle(el);
  const visible = (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0)
    || cs.boxShadow !== 'none';
  probe.push({tag: el.tagName.toLowerCase(),
              outline: cs.outlineStyle + ' ' + cs.outlineWidth,
              visible: visible});
}
return {n: els.length, probe: probe};
"""


def main():
    db = find_db(sys.argv[1] if len(sys.argv) > 1 else None)
    v = Verdict()
    with serve(db, PORT, warm_paths=list(PAGES.values())) as base:
        d = browser()
        try:
            # A real entry, resolved from a real search. Guarded like every
            # other navigation: unguarded, a renderer timeout here killed
            # the whole audit before it measured anything, and the search
            # page is the slowest on the real corpus.
            hrefs = []
            try:
                d.get(base + "/search?q=wool")
                time.sleep(1.0)
                hrefs = d.execute_script(
                    "return [...document.querySelectorAll("
                    "'a[href^=\"/entry/\"]')]"
                    ".map(a => a.getAttribute('href')).slice(0,1)")
            except Exception as e:
                print(f"(could not resolve an entry slug: "
                      f"{type(e).__name__}; the entry page is skipped)")
            pages = dict(PAGES)
            if hrefs:
                pages["entry"] = hrefs[0]

            print(f"{'page':<12} {'w':>4}  {'scrollW':>8}  verdict")
            print("-" * 64)
            for name, path in pages.items():
                for w in WIDTHS:
                    emulate(d, w)
                    if not v.visit(d, base + path):
                        continue
                    time.sleep(2.0 if name in SLOW else 0.6)
                    r = d.execute_script(OVERFLOW_JS)
                    over = r["scrollW"] - r["clientW"]
                    print(f"{name:<12} {w:>4}  {r['scrollW']:>8}  "
                          + (f"SIDEWAYS SCROLL +{over}px" if over > 1
                             else "ok"))
                    if over > 1:
                        v.fail()
                        for el in r["worst"][:3]:
                            print(f"{'':<12} {'':>4}  {'':>8}    "
                                  f"{el['tag']}.{el['cls'][:34]} "
                                  f"right={el['right']} w={el['w']}")

            print()
            print("=== focus visibility (home, 375) ===")
            emulate(d, 375)
            if not v.visit(d, base + "/"):
                print("   (home did not load; focus not measured)")
                v.report_and_exit(
                    "pages with sideways scroll or invisible focus")
            time.sleep(0.6)
            f = d.execute_script(FOCUS_JS)
            print(f"tabbable elements: {f.get('n')}")
            for p in f.get("probe", []):
                print(f"   {p['tag']:<8} outline={p['outline']:<16} "
                      f"visible={'YES' if p['visible'] else 'NO'}")
                if not p["visible"]:
                    v.fail()
        finally:
            d.quit()
    v.report_and_exit("pages with sideways scroll or invisible focus")


if __name__ == "__main__":
    main()
