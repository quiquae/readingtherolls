"""200% zoom, the third of the checks DESIGN-RULES listed as unmeasured.

Usage: python scripts/zoom.py [PATH_TO.db]

Two different things get called "zoom" and they fail in different ways:

  PAGE zoom   the whole layout scales, so 200% of a 1280px window leaves
              640 CSS pixels. That makes it a width test (WCAG 1.4.10
              Reflow, which asks for no two-dimensional scrolling).
  TEXT zoom   only the font scales; the box does not. This is the one that
              clips, because a control given a fixed pixel height keeps it
              while the words inside grow past it (WCAG 1.4.4 Resize Text,
              which asks for 200% with no loss of content).

The companion is `scripts/narrow.py`, for 320px and phone width. The shared
harness, and the two mistakes both scripts are built to avoid, are in
`scripts/pagecheck.py`.
"""
import sys
import time

from pagecheck import Verdict, browser, emulate, find_db, serve

PORT = 8016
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
              cls: (el.className||'').toString().slice(0,36),
              right: Math.round(r.right), w: Math.round(r.width)});
  }
}
out.sort((a,b) => b.right - a.right);
return {scrollW: document.documentElement.scrollWidth, clientW: vw,
        worst: out.slice(0,4)};
"""

CLIP_JS = """
const out = [];
for (const el of document.querySelectorAll('body *')) {
  const cs = getComputedStyle(el);
  if (cs.display === 'none' || cs.visibility === 'hidden') continue;
  // A screen-reader-only label is a 1px box with its overflow hidden ON
  // PURPOSE: its text is for the accessibility tree, which reads the DOM
  // and not the rendered box, so clipping loses nothing. Excluded by
  // geometry rather than by class name, so every spelling of the pattern
  // is covered. Without this every sr-only label reports as a failure and
  // a real finding is lost in the noise.
  if (el.clientWidth <= 2 || el.clientHeight <= 2 || cs.clipPath !== 'none')
    continue;
  const hidesY = cs.overflowY === 'hidden' || cs.overflow === 'hidden';
  const hidesX = cs.overflowX === 'hidden' || cs.overflow === 'hidden';
  const cutY = hidesY && el.scrollHeight - el.clientHeight > 2;
  const cutX = hidesX && el.scrollWidth - el.clientWidth > 2;
  if ((cutY || cutX) && (el.textContent || '').trim().length > 2) {
    out.push({tag: el.tagName.toLowerCase(),
              cls: (el.className||'').toString().slice(0,36),
              cutY: el.scrollHeight - el.clientHeight,
              cutX: el.scrollWidth - el.clientWidth,
              text: (el.textContent||'').trim().slice(0,40)});
  }
}
out.sort((a,b) => (b.cutY + b.cutX) - (a.cutY + a.cutX));
return out.slice(0, 6);
"""


def main():
    db = find_db(sys.argv[1] if len(sys.argv) > 1 else None)
    v = Verdict()
    with serve(db, PORT, warm_paths=list(PAGES.values())) as base:
        d = browser()
        try:
            # Guarded, like every other navigation. This one was not, and a
            # 90s renderer timeout here killed the whole audit before it had
            # measured anything: the search page is the slowest on the real
            # corpus and the machine is not always idle.
            hrefs = []
            try:
                d.get(base + "/search?q=wool")
                time.sleep(1.0)
                hrefs = d.execute_script(
                    "return [...document.querySelectorAll("
                    "'a[href^=\"/entry/\"]')]"
                    ".map(a => a.getAttribute('href')).slice(0,1)")
            except Exception as e:
                print(f"(could not resolve an entry slug: {type(e).__name__};"
                      f" the entry page is skipped, the rest still run)")
            pages = dict(PAGES)
            if hrefs:
                pages["entry"] = hrefs[0]

            print("=== page zoom 200%: 640 CSS px of 1280 (WCAG 1.4.10) ===")
            for name, path in pages.items():
                emulate(d, 640, 720, mobile=False)
                if not v.visit(d, base + path):
                    continue
                time.sleep(2.0 if name in SLOW else 0.6)
                r = d.execute_script(OVERFLOW_JS)
                over = r["scrollW"] - r["clientW"]
                print(f"  {name:<11} scrollW={r['scrollW']:>5} "
                      + (f"SIDEWAYS +{over}px" if over > 1 else "ok"))
                if over > 1:
                    v.fail()
                    for el in r["worst"][:3]:
                        print(f"      {el['tag']}.{el['cls'][:32]} "
                              f"right={el['right']}")

            print()
            print("=== text zoom 200%: root font doubled (WCAG 1.4.4) ===")
            for name, path in pages.items():
                emulate(d, 1280, 900, mobile=False)
                if not v.visit(d, base + path):
                    continue
                time.sleep(2.0 if name in SLOW else 0.6)
                d.execute_script(
                    "document.documentElement.style.fontSize = '200%';")
                time.sleep(0.5)
                clipped = d.execute_script(CLIP_JS)
                over = d.execute_script(
                    "return document.documentElement.scrollWidth"
                    " - document.documentElement.clientWidth;")
                flag = []
                if clipped:
                    flag.append(f"{len(clipped)} clipped")
                if over > 1:
                    flag.append(f"sideways +{over}px")
                print(f"  {name:<11} {', '.join(flag) if flag else 'ok'}")
                if flag:
                    v.fail()
                for c in clipped[:3]:
                    print(f"      {c['tag']}.{c['cls'][:30]} "
                          f"cutY={c['cutY']} cutX={c['cutX']} "
                          f"{c['text'][:32]!r}")
                # name the element for the sideways case too, not just the
                # clipped one: "+4px somewhere" is not a finding anyone can act
                # on, and the first version of this reported exactly that
                if over > 1:
                    for el in d.execute_script(OVERFLOW_JS)["worst"][:3]:
                        print(f"      {el['tag']}.{el['cls'][:32]} "
                              f"right={el['right']} w={el['w']}")
        finally:
            d.quit()
    v.report_and_exit("pages failing a zoom check")


if __name__ == "__main__":
    main()
