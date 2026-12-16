"""Does the site's JavaScript actually run, in a real browser?

WHY THIS EXISTS. On 2026-10-02 the owner reported, for the second time,
that the home page's "Show another" button did nothing. The button was
correct, `/api/random` was correct, every test passed, and the
JavaScript was dead on every page of the site.

Cloudflare **Rocket Loader** was on. It rewrites every script's type to
`<token>-text/javascript` so the browser skips it, then re-executes
them itself. The site sends `script-src 'self' 'nonce-...'` with no
`unsafe-inline`, so the browser refused Rocket Loader's re-execution:

    rocket-loader.min.js  Executing inline script violates the
                          following Content Security Policy directive

Nothing in the repository could see it. The setting lives on the
Cloudflare zone, the HTML leaves the origin correct and is rewritten at
the edge, and pytest does not run JavaScript. The only instrument that
could have caught it is a browser pointed at the public domain, which
is what this is.

    python3 scripts/the_javascript_actually_runs.py
    python3 scripts/the_javascript_actually_runs.py --base http://127.0.0.1:8011

Needs selenium. `.venv` cannot import it (iCloud `EDEADLK`); use
`~/.venvs/rolls-outside-icloud/bin/python`.

The map is checked too. The swiftshader flags below are belt and
braces: measured 2026-10-03, this script passes every page and builds
the map with both of them deleted. See CLAUDE.md for the measurement
and for why the claim they were load-bearing was wrong.

Exit 0 when every page is clean, 1 when any page has a CSP violation, a
script whose type has been rewritten, or a dead "Show another".
"""
from __future__ import annotations

import argparse
import sys
import time

# EVERY READER-FACING TYPE THAT CARRIES SCRIPTS, not a sample. The
# fault this script exists for was a ZONE setting: it killed the
# JavaScript on every page at once, and a five-page list happened to
# catch it. The next edge rewriter may not be so obliging -- a rule
# scoped to one path prefix would walk straight past a sample. The
# listing pages and the three detail types are here for that reason,
# and the detail slugs are stable ones chosen from the corpus.
PAGES = (
    "/", "/map", "/viz", "/coverage", "/network", "/desk", "/itinerary",
    "/compare", "/browse", "/people", "/places", "/kings", "/families",
    "/about",
    "/person/hugh-le-despenser",
    "/family/despnsr",
    "/entry/close-ia_cu31924091767883-01071",
)
MANGLED = ("return [...document.querySelectorAll('script[type]')]"
           ".filter(s => /-text\\/javascript$/.test(s.type)).map(s => s.type)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default="https://readingtherolls.com")
    a = ap.parse_args(argv)

    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By

    o = Options()
    o.add_argument("--headless=new")
    o.add_argument("--window-size=1400,1400")
    # MAPLIBRE NEEDS WEBGL. These two flags force the software path for
    # a machine with no usable GPU in headless. They are NOT what makes
    # this check work here: on Chrome 154.0.8037.93, /map loads with a
    # live WebGL context under both spellings, with and without
    # --disable-gpu, and with no GL flag at all, and this script passes
    # with both lines deleted (measured 2026-10-03, all six). An earlier
    # comment here said the other spelling crashes. It does not. Kept
    # for a machine that does need them; never reach for them to
    # diagnose a map that will not draw.
    o.add_argument("--use-angle=swiftshader")
    o.add_argument("--enable-unsafe-swiftshader")
    o.add_argument("--disable-dev-shm-usage")
    o.page_load_strategy = "eager"
    o.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    d = webdriver.Chrome(options=o)
    d.set_page_load_timeout(90)
    bad = 0
    seen = 0          # script tags across every page, so a run says how
    try:              # much it actually looked at and not merely "ok"

        for path in PAGES:
            d.get(a.base + path)
            time.sleep(3)
            logs = d.get_log("browser")
            csp = [e for e in logs if "Content Security Policy" in e["message"]]
            mangled = d.execute_script(MANGLED)
            # HOW MUCH DID THIS PAGE LET US SEE? A page with no script
            # on it cannot exhibit a script-killing fault, so printing
            # "clean" for it is the failure mode this whole file is
            # about: a check that cannot express the fault reporting
            # success. Every page in PAGES was measured carrying
            # between 8 and 14 script tags on 2026-10-03, so zero means
            # the page changed or the request was intercepted, and
            # either way this run no longer covers it.
            nscript = d.execute_script(
                "return document.querySelectorAll('script').length")
            seen += nscript
            note = []
            if csp:
                note.append(f"{len(csp)} CSP violation(s)")
            if mangled:
                note.append(f"script type rewritten to {mangled[0]!r}"
                            " (Rocket Loader, or another edge rewriter)")
            if not nscript:
                note.append("NO SCRIPT TAGS AT ALL -- this page cannot"
                            " show a script fault, so it is not covered")
            print(f"  {path:<42}{'  '.join(note) if note else f'clean ({nscript} scripts)'}")
            bad += bool(note)

        # The button is the thing the owner reports, so check the
        # BEHAVIOUR and not just the absence of errors: a page can be
        # free of violations and still have nothing wired up.
        d.get(a.base + "/")
        time.sleep(3)
        link = d.find_elements(By.ID, "show-another")
        if not link:
            print("  show-another  the button is not on the page at all")
            bad += 1
        else:
            sel = '#featured-card [data-f="link"]'
            before = d.find_element(By.CSS_SELECTOR, sel).text
            url = d.current_url
            d.execute_script("arguments[0].click();", link[0])
            time.sleep(4)
            if d.current_url != url:
                print("  show-another  NAVIGATED AWAY: the handler never"
                      " attached and the bare href fired")
                bad += 1
            elif d.find_element(By.CSS_SELECTOR, sel).text == before:
                print("  show-another  clicked and nothing changed")
                bad += 1
            else:
                print("  show-another  swaps the card in place")
        # THE MAP, WHICH IS THE ONE THAT NEEDS WEBGL. Count the DOM
        # MapLibre builds, never the canvas pixels: a WebGL canvas reads
        # back blank unless preserveDrawingBuffer is set, which MapLibre
        # does not set, so sampling it says "one colour" for a map that
        # is drawing Britain perfectly. That mistake was made here on
        # 2026-10-03 and is why this comment exists.
        d.get(a.base + "/map")
        time.sleep(12)
        lib = d.execute_script("return typeof maplibregl")
        nodes = d.execute_script(
            "return document.querySelectorAll('[class*=maplibregl]').length")
        canvas = d.execute_script("return document.querySelectorAll('canvas').length")
        if lib != "function" or not canvas or nodes < 5:
            print(f"  /map          maplibregl {lib}, {canvas} canvas,"
                  f" {nodes} maplibre nodes: the map did not build")
            bad += 1
        else:
            print(f"  /map          builds ({nodes} maplibre nodes, {canvas} canvas)")
    finally:
        d.quit()
    # SAY HOW MUCH WAS SEEN, always. A pass over nothing looks exactly
    # like a pass over everything unless the run prints its own reach.
    print(f"\n{len(PAGES)} pages, {seen} script tags seen")
    print(f"{bad} page(s) with a problem" if bad
          else "every page clean, and the button works")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
