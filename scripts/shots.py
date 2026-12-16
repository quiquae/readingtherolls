"""Screenshot every human-facing page type, and MEASURE what the eye then looks at.

    ROLLS_DB=data/rolls_public_demo.db DEMO_MODE=0 .venv/bin/python \
        -m uvicorn web.app:app --host 127.0.0.1 --port 8011
    python3 scripts/shots.py TAG                 # 390 and 1280
    python3 scripts/shots.py TAG 390 820 1280    # any widths

Saves scratchpad/shots/TAG/PAGE-WIDTH.png and, beside them, report.txt.

NEVER 8010. That port is public.

WHY A REAL BROWSER. curl does not run JavaScript, so every chart, map and
filter renders as an empty box to it. Twice a whole library went missing and
nothing failed, because the only thing that would have noticed was an eye on
a rendered page.

WHY IT ALSO MEASURES. An eye on 98 screenshots misses things, and some faults
are invisible in a picture by construction: a table whose right-hand columns
are CLIPPED looks exactly like a table that ends there. So each page is also
asked three questions whose answers are numbers:

  DOES THE PAGE SLIDE SIDEWAYS -- documentElement.scrollWidth against
  clientWidth. On 22 September /people measured 721px of content in a 390px
  viewport.

  WHAT IS STICKING OUT, named. Not "something overflows" but "this <time> is
  488px wide", reported for the OUTERMOST offender only, because otherwise
  one wide cell reports itself and all sixteen of its ancestors.

  WHAT IS BEING CLIPPED -- an element whose own scrollWidth exceeds its
  clientWidth with overflow hidden is losing content silently, which is the
  difference between a table a reader can scroll and one they cannot.

HEIGHT IS REPORTED, NOT JUST CAPPED. The image is capped so the file stays
openable; the true height goes in the report, because one entry page renders
886,105 pixels tall and a capped screenshot of it looks unremarkable.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl import net                                               # noqa: E402
from etl.db import connect                                        # noqa: E402

BASE = os.environ.get("SHOTS_BASE", "http://127.0.0.1:8011")
MAX_PX = 6000
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# The pages that draw something are still assembling when the document says
# it is loaded.
SLOW = ("map", "itinerary", "network", "viz", "topic", "places-network",
        "people-connections", "person-connections", "family", "compare")

MEASURE = r"""
const vw = document.documentElement.clientWidth;
const over = el => { const r = el.getBoundingClientRect();
                     return r.width > 0 && r.right > vw + 1; };
const all = [...document.querySelectorAll('body *')];
// INSIDE A SCROLLER IS NOT STICKING OUT. A table wider than the phone whose
// container takes overflow-x: auto is the intended design, not a fault, and
// six index pages reported their thead and tbody every run for exactly that
// reason. What matters is content a reader cannot reach.
const scrollable = el => {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const ox = getComputedStyle(p).overflowX;
    if (ox === 'auto' || ox === 'scroll') return true;
  }
  return false;
};
const sticking = all
  .filter(el => over(el) && !(el.parentElement && over(el.parentElement))
                && !scrollable(el))
  .map(el => ({tag: el.tagName.toLowerCase(),
               cls: (el.className && el.className.baseVal !== undefined
                     ? el.className.baseVal : el.className || '').toString().slice(0, 40),
               w: Math.round(el.getBoundingClientRect().width),
               right: Math.round(el.getBoundingClientRect().right),
               text: (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 50)}))
  .slice(0, 6);
// Overflow measured from REAL CHILDREN, not from scrollWidth. The coverage
// bar's segments each carry an ::after that extends the tap target 3px past
// each end (deliberately: "the hit area grows instead, 3px past each end"),
// so the last one pushes scrollWidth 3px beyond clientWidth and
// overflow:hidden clips it. Six bars on /coverage reported as CLIPPED at
// both 390 and 1280, and nothing was being lost: a pseudo-element is not a
// child, so asking the children asks about content.
const spills = el => {
  const box = el.getBoundingClientRect();
  const edge = box.left + el.clientWidth + 1;
  return [...el.children].some(c => c.getBoundingClientRect().right > edge);
};
const clipped = all
  .filter(el => {
     const s = getComputedStyle(el);
     // A BOX TWO PIXELS WIDE IS NOT A READER LOSING CONTENT. The first
     // version of this reported every page in the site, because the
     // screen-reader pattern (.visually-hidden: 1px, clipped, absolute) and
     // the spam honeypot (.hp-field) are BOTH 1px boxes holding real text,
     // deliberately. A check that fires on 45 of 45 pages teaches nothing.
     // Measured by size rather than by class name, so a fourth hidden
     // pattern added later is also not an alarm.
     return el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 2 &&
            (s.overflowX === 'hidden' || s.overflowX === 'clip') &&
            spills(el);
  })
  .map(el => ({tag: el.tagName.toLowerCase(),
               cls: (el.className || '').toString().slice(0, 40),
               shown: el.clientWidth, needs: el.scrollWidth}))
  .slice(0, 6);
// WHAT SCROLLS, reported as a fact and not left to be inferred. A table
// wider than the phone is FINE if a reader can swipe it and BROKEN if they
// cannot, and the two look identical in a screenshot; the difference is
// whether some ancestor took overflow-x: auto.
const scrollers = [...document.querySelectorAll('table, .table-wrap, main *')]
  .filter(el => el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 2 &&
                ['auto', 'scroll'].includes(getComputedStyle(el).overflowX))
  .map(el => ({tag: el.tagName.toLowerCase(),
               cls: (el.className || '').toString().slice(0, 30),
               shown: el.clientWidth, needs: el.scrollWidth}))
  .slice(0, 6);
// PROSE SQUEEZED TO A RIBBON. Nothing overflows, nothing is clipped, and
// the page is unreadable: /document-types put a series note in a 28px
// column at 390px and rendered it one or two words a line, hundreds of
// pixels tall, because a three-column grid kept all three columns. No
// numeric check here caught it and no eye would catch it on every page of
// 90 screenshots, so it is measured: an element holding a real sentence
// whose line fits fewer than about eight characters.
const ribbons = all
  .filter(el => {
     const t = (el.textContent || '').trim();
     if (t.length < 40) return false;
     // the element that HOLDS the text, not its sixteen ancestors
     if ([...el.children].some(c => (c.textContent || '').trim().length >= 40))
       return false;
     // CONTENT A READER CAN ACTUALLY SEE. A closed <details> still has a
     // laid-out box, and /person reported a 118-item list as 88px wide and
     // 8,649px tall -- shut, invisible, and 334px wide the moment it opens.
     // checkVisibility() is the question that was meant.
     if (el.checkVisibility && !el.checkVisibility()) return false;
     if (el.closest('details:not([open])')) return false;
     const r = el.getBoundingClientRect();
     // The same two exclusions the clipping check needs, for the same
     // reason: a 1px .visually-hidden caption is the screen-reader pattern,
     // not a ribbon, and a <select>'s textContent is every option run
     // together, which is not a line of prose at all.
     if (r.width < 3 || r.height < 1) return false;
     if (['select', 'option', 'optgroup', 'textarea'].includes(
           el.tagName.toLowerCase())) return false;
     const fs = parseFloat(getComputedStyle(el).fontSize) || 16;
     return r.width < fs * 8;
  })
  .map(el => {
     const r = el.getBoundingClientRect();
     const fs = parseFloat(getComputedStyle(el).fontSize) || 16;
     return {tag: el.tagName.toLowerCase(),
             cls: (el.className || '').toString().slice(0, 30),
             w: Math.round(r.width), h: Math.round(r.height),
             chars: Math.round(r.width / (fs * 0.5)),
             text: (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 45)};
  })
  .slice(0, 5);
// A CONTROL NOBODY CAN CLICK IS NOT A CONTROL. The nav toggle is positioned
// against the top right of the masthead and the masthead search ran to the
// same edge, so from 832px down to about 640px the toggle sat on top of the
// Search button and took its clicks: every page, the whole tablet band, and
// invisible to every measurement here because both elements were the right
// size in the right place. Ask the browser who actually receives the click.
const covered = [];
for (const el of document.querySelectorAll(
       'a[href],button,input:not([type=hidden]),select,textarea,label[for]')) {
  const r = el.getBoundingClientRect();
  if (r.width < 4 || r.height < 4) continue;
  if (r.bottom < 0 || r.top > window.innerHeight) continue;
  const s2 = getComputedStyle(el);
  if (s2.display === 'none' || s2.visibility === 'hidden' || s2.pointerEvents === 'none') continue;
  // AN ELEMENT CLIPPED AWAY IS NOT COVERED, IT IS PUT AWAY. The office chips
  // behind "and 24 more offices" keep their layout boxes inside a collapsed
  // container, and their centres land on whatever is drawn there -- on
  // /place that is the map canvas. A first version reported five of them as
  // unclickable links, and the screenshot showed chips and map not touching.
  // Walk up: if a clipping ancestor does not contain the centre, skip it.
  const cx0 = r.left + r.width / 2, cy0 = r.top + r.height / 2;
  let clipped = false;
  for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
    const as = getComputedStyle(a);
    if (as.overflow === 'visible' && as.overflowX === 'visible'
        && as.overflowY === 'visible') continue;
    const ar = a.getBoundingClientRect();
    if (cx0 < ar.left || cx0 > ar.right || cy0 < ar.top || cy0 > ar.bottom) {
      clipped = true;
      break;
    }
  }
  if (clipped) continue;
  if (el.closest('.visually-hidden') || el.classList.contains('visually-hidden')) continue;
  // The browser's own answer to "can this be seen", which knows about
  // content-visibility and opacity as well as display. The hand-rolled walk
  // above still misses however the "and 24 more offices" list puts its chips
  // away, and this catches it.
  if (el.checkVisibility && !el.checkVisibility(
        {checkOpacity: true, checkVisibilityCSS: true, contentVisibilityAuto: true}))
    continue;
  const hit = document.elementFromPoint(
    Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2));
  if (!hit) continue;
  if (hit === el || el.contains(hit) || hit.contains(el)) continue;
  covered.push({tag: el.tagName.toLowerCase(),
                cls: (el.className || '').toString().slice(0, 26),
                txt: (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 26),
                by: hit.tagName.toLowerCase() + '.' +
                    (hit.className || '').toString().split(' ')[0]});
  if (covered.length >= 5) break;
}

// NOTHING A FOLD REVEALS MAY OUTSHOUT ITS SUMMARY, the owner's complaint
// "like 20 times". The tests read classes, and on 2026-11-01 twelve folds on
// /place, /county and /itinerary passed them with 18px prose under a 14px
// summary, because a plain <p> asks no class for its size: it inherits one.
// Only the browser knows the size text ends up at, and only an open fold has
// any, so each is opened, asked, and put back as it was found.
const loud = [];
let folds = 0;
for (const d of document.querySelectorAll('main details')) {
  const sum = d.querySelector(':scope > summary');
  if (!sum) continue;
  const was = d.open;
  d.open = true;
  folds++;
  const lab = sum.querySelector('.lab');
  const limit = Math.max(parseFloat(getComputedStyle(sum).fontSize),
                         lab ? parseFloat(getComputedStyle(lab).fontSize) : 0);
  const w = document.createTreeWalker(d, NodeFilter.SHOW_TEXT);
  let worst = 0, said = '';
  while (w.nextNode()) {
    const t = w.currentNode, el = t.parentElement;
    if (!t.textContent.trim() || sum.contains(el) || el.closest('script,style')
        || el.offsetParent === null) continue;
    const size = parseFloat(getComputedStyle(el).fontSize);
    if (size > worst) { worst = size; said = t.textContent.trim().slice(0, 40); }
  }
  d.open = was;
  if (worst > limit + .01 && loud.length < 5)
    loud.push({sum: sum.textContent.trim().replace(/\s+/g, ' ').slice(0, 40),
               limit: limit, size: worst, text: said});
}
// A HEADING STANDS OVER ITS COLUMN. .fam-n put the right-aligned heading of
// /families 92 to 142px from the left-aligned number it headed, because
// `.data-table td` outranks a bare class and `th.fam-n` outranks
// `.data-table th`. Numbers in a table read as a column or not at all.
const adrift = [];
for (const t of document.querySelectorAll('main table')) {
  const ths = t.querySelectorAll('thead th');
  const row = t.querySelector('tbody tr');
  if (!row || row.children.length !== ths.length) continue;
  ths.forEach((th, i) => {
    // `start` and `left` are one thing in English, and a heading a stacked
    // table has hidden stands over nothing.
    const side = el => getComputedStyle(el).textAlign.replace('start', 'left');
    if (side(th) !== side(row.children[i]) && th.offsetParent !== null
        && th.textContent.trim() && adrift.length < 5)
      adrift.push({th: th.textContent.trim().slice(0, 20), head: side(th),
                   cell: side(row.children[i])});
  });
}

// A SHORT PAGE STILL ENDS AT THE BOTTOM. /compare and /404 left 288px and
// 273px of bare paper under the footer at 1280, and half a screen at 820,
// because nothing made the page fill the window. Reported as the gap so a
// regression says how much rather than merely that.
const _f = document.querySelector('.site-footer');
const _gap = _f
  ? Math.round(document.documentElement.scrollHeight
               - (_f.getBoundingClientRect().bottom + window.scrollY))
  : 0;
return {vw: vw,
        docW: document.documentElement.scrollWidth,
        docH: document.documentElement.scrollHeight,
        title: document.title,
        footerGap: _gap,
        covered: covered,
        folds: folds, loud: loud, adrift: adrift,
        sticking: sticking, clipped: clipped, scrollers: scrollers,
        ribbons: ribbons};
"""


def _first(path: str, rx: str) -> str | None:
    """The first slug of its kind that the site's own index links to."""
    m = re.search(rx, net.curl_text(BASE + path, timeout=180) or "")
    return m.group(1) if m else None


def targets() -> dict:
    """Every human-facing page type, with real slugs.

    SLUGS COME FROM THE SITE, not from the schema. The first version of this
    asked the corpus directly and got four column names wrong out of eight
    (`entries.text`, a `families` table, a `places` table, `persons.
    mention_count`) -- none of which exist. Reading the first link off the
    index that lists them cannot be wrong in that way: if /families offers no
    family link, there is no family page to photograph, and that is itself
    the finding.

    API routes, sitemaps, /healthz and the IIIF endpoints are excluded: they
    have no appearance. /admin is excluded because it is gated."""
    person = _first("/people", r'href="/person/([^"/?#]+)"')
    family = _first("/families", r'href="/family/([^"/?#]+)"')
    place = _first("/places", r'href="/place/([^"/?#]+)"')
    office = _first("/titles", r'href="/office/([^"/?#]+)"')
    # /series/patent, not /volumes: that address is a retired route and 301s
    # to /kings, which lists no volume at all, so this resolved nothing and
    # the volume page went unphotographed in every pass. The harness said so
    # -- "NO SLUG FOUND, so not photographed: name, tag, volume" -- and it
    # was the report nobody read.
    volume = _first("/series/patent", r'href="/volume/([^"?#]+?)"')
    term = _first("/glossary", r'href="/glossary/([^"/?#]+)"')
    # THE SITEMAP, because nothing else links a tag. Only tag.html points at
    # a /tag/ address, so the taxonomy is reachable only from inside itself;
    # /sitemap-tags.xml is the site's own list of the ones worth indexing and
    # is a legitimate place to ask.
    tag = (_first("/document-types", r'href="/tag/([^"/?#]+)"')
           or _first("/browse", r'href="/tag/([^"/?#]+)"')
           or _first("/sitemap-tags.xml", r'<loc>[^<]*/tag/([^<]+)</loc>'))
    county = _first("/counties", r'href="/county/([^"/?#]+)"')
    king = _first("/kings", r'href="/king/([^"/?#]+)"')
    # NOT PHOTOGRAPHED, DELIBERATELY. /name/<headword> renders the family
    # page byte for byte -- measured 2026-09-23, 135,244 bytes each and the
    # only difference the canonical -- so a shot of it is a second shot of
    # /family. It is in this list as None so the "no slug found" line names
    # it and nobody has to rediscover why.
    name = None

    # The two entries: an ordinary one, and the longest reading in the
    # corpus, because a page that is fine at 3,000 characters can be
    # 886,105 pixels tall at 597,337 and only the second one shows it.
    c = connect(os.path.join(ROOT, "data", "rolls_current.db"), readonly=True)
    entry = (c.execute("select slug from entries where year=1305"
                       " limit 1").fetchone() or [None])[0]
    longest = (c.execute("select slug from entries order by"
                         " length(entry_text) desc limit 1").fetchone()
               or [None])[0]
    c.close()

    pages = {
        # the front of the site
        "home": "/", "browse": "/browse", "search": "/search?q=wool",
        "search-at": "/search/at?q=wool", "404": "/no-such-page",
        # one record of each kind
        "entry": f"/entry/{entry}",
        "entry-longest": f"/entry/{longest}",
        "person": f"/person/{person}",
        "person-entries": f"/person/{person}/entries",
        "person-connections": f"/person/{person}/connections",
        "person-index": f"/person/{person}/index",
        "person-profile": f"/person/{person}/profile",
        "family": f"/family/{family}", "place": f"/place/{place}",
        "office": f"/office/{office}", "volume": f"/volume/{volume}",
        "tag": f"/tag/{tag}", "king": f"/king/{king}",
        "county": f"/county/{county}", "year": "/year/1305",
        "series": "/series/patent", "glossary-term": f"/glossary/{term}",
        "name": f"/name/{name}",
        # the indexes
        "people": "/people", "places": "/places", "families": "/families",
        "families-prefix": "/families/d", "counties": "/counties",
        "kings": "/kings", "titles": "/titles", "volumes": "/volumes",
        "years": "/years", "coverage": "/coverage", "glossary": "/glossary",
        "document-types": "/document-types",
        # the drawn pages
        "map": "/map", "itinerary": "/itinerary", "network": "/network",
        "viz": "/viz", "topic": "/topic?q=wool", "compare": "/compare",
        "people-connections": "/people/connections",
        "places-network": "/places/network",
        # the prose
        "help": "/help", "about": "/about", "cite": "/cite",
        "privacy": "/privacy", "desk": "/desk",
    }
    # A page whose slug could not be found is NOT quietly dropped: a missing
    # index link is a finding, and photographing /person/None is not.
    missing = {k: v for k, v in pages.items() if "/None" in v}
    for k in missing:
        pages.pop(k)
    if missing:
        print("NO SLUG FOUND, so not photographed: "
              + ", ".join(sorted(missing)))
    # RE-SHOOTING ONE PAGE AFTER FIXING IT COST 94 PHOTOGRAPHS. Checking a
    # change to the glossary meant rebuilding the whole sweep, five minutes
    # for two images that mattered, which is the sort of friction that ends
    # in nobody looking. SHOTS_ONLY takes a comma-separated list of page
    # names; anything it does not name is skipped. The full sweep is still
    # what runs when it is unset, so the default is unchanged.
    only = [p.strip() for p in os.environ.get("SHOTS_ONLY", "").split(",")
            if p.strip()]
    if only:
        unknown = [p for p in only if p not in pages]
        if unknown:
            print("SHOTS_ONLY names no such page: " + ", ".join(unknown))
        pages = {k: v for k, v in pages.items() if k in only}
    return pages


def _canonical_of(body: str) -> tuple[str, int] | None:
    """The canonical's path, and the page number it claims (1 when bare)."""
    m = re.search(r'rel="canonical" href="([^"]*)"', body)
    if not m:
        return None
    tail = m.group(1).split("://", 1)[-1]
    tail = tail[tail.index("/"):] if "/" in tail else "/"
    path, _, qs = tail.partition("?")
    n = re.search(r"(?:^|&)page=(\d+)", qs)
    return path, int(n.group(1)) if n else 1


def _claims_page(body: str) -> int:
    """The page the body says it is on: 0 when it offers no pager at all."""
    m = re.search(r"page ([\d,]+) of ([\d,]+)", body)
    if m:
        return int(m.group(1).replace(",", ""))
    return -1 if re.search(r'rel="next"|rel="prev"', body) else 0


def state_sweep(pages: dict) -> int:
    """Every page type in the states a reader reaches by EDITING THE ADDRESS.

    The photographic pass looks at each page as the site means it to be seen.
    Until 2026-09-23 nothing had looked at a page whose page number is past
    the end, or is negative, or is not a number, and that is where the whole
    of the following was living: 26 of the 46 page types accepted ?page=N
    without paginating and minted a self-canonical address for every N (52
    findings on the first run, 0 once fixed); three result
    builders derived the page number from an unchecked offset, so
    /tag/murage?page=99999 printed "1,733 entries, page 99999 of 29" over an
    empty list; and seven routes answered a browser with FastAPI's
    int_parsing JSON.

    No browser, so it costs seconds. Worth running after any corpus swap:
    every one of those findings was visible only against a corpus the size of
    the served one, and none of them against the fixture.
    """
    findings = []
    looked = 0
    for name, path in sorted(pages.items()):
        base = net.curl_response(BASE + path, timeout=180)
        if not base.ok or "text/html" not in str(
                base.headers.get("content-type", "")).lower():
            continue          # not a page a reader reads (jpeg, 301, gated)
        looked += 1
        # THE BARE PAGE'S OWN CANONICAL is the thing to compare against, not
        # the address asked for. /person/<s>/profile, /places/network and
        # /search/at deliberately canonicalise elsewhere (they are aliases),
        # and /volumes 301s to /kings, so requiring canonical == requested
        # reported fourteen findings that were all this check's own. What
        # must hold is that adding a page parameter does not change WHICH
        # page you are the canonical of.
        first = _canonical_of(base.body)
        want_path = first[0] if first else path.partition("?")[0]
        sep = "&" if "?" in path else "?"

        # A TITLE OF ITS OWN. base.html renders "<page_title> - <site name>"
        # when a route sets one and the bare site title when it does not, and
        # it falls og:title and twitter:title back the same way. Detected by
        # the separator rather than by matching the site string, so this
        # keeps working if the wording changes. All 6,121 subject pages had
        # no title, 2,128 of them in the sitemap.
        t = re.search(r"<title>([^<]*)</title>", base.body)
        if name != "home" and t and " \u00b7 " not in t.group(1):
            findings.append(
                f"{name}: {path} has no title of its own, so it prints the "
                f"site's: {t.group(1).strip()[:60]!r}")
        content = len(re.findall(r'href="/(?:entry|person|family|place)/', base.body))

        for asked in ("2", "99999", "-1", "abc"):
            url = f"{path}{sep}page={asked}"
            r = net.curl_response(BASE + url, timeout=180)
            ct = str(r.headers.get("content-type", "")).lower()

            if r.status in (400, 404):
                # refusing a value is fair; answering as a machine is not
                if "text/html" not in ct:
                    findings.append(f"{name}: {url} refused as {ct}, not as a page")
                continue
            if not r.ok:
                findings.append(f"{name}: {url} answered {r.status}")
                continue

            got = _canonical_of(r.body)
            if got is None:
                findings.append(f"{name}: {url} carries no canonical")
                continue
            canon_path, canon_page = got
            if canon_path != want_path:
                findings.append(
                    f"{name}: {url} canonicalises to {canon_path}, but "
                    f"{path} canonicalises to {want_path}")
            og = re.search(r'property="og:url" content="([^"]*)"', r.body)
            if og and not og.group(1).endswith(
                    canon_path + (f"?page={canon_page}" if canon_page > 1 else "")):
                findings.append(f"{name}: {url} og:url and canonical disagree")

            says = _claims_page(r.body)
            if says == 0 and canon_page != 1:
                findings.append(
                    f"{name}: {url} offers no pager yet calls itself "
                    f"page {canon_page}, a new address for every N")
            elif says > 0 and canon_page != says:
                findings.append(
                    f"{name}: {url} shows page {says}, calls itself {canon_page}")

            if asked == "99999" and content and not re.findall(
                    r'href="/(?:entry|person|family|place)/', r.body):
                findings.append(
                    f"{name}: {url} is empty where page 1 lists {content}")

    for f in findings:
        print("  " + f)
    print(f"\n{looked} page types in 4 states each; {len(findings)} findings")
    return 1 if findings else 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    tag = argv.pop(0) if argv and not argv[0].isdigit() else "shots"
    widths = [int(w) for w in argv] or [390, 1280]
    out = os.path.join(ROOT, "scratchpad", "shots", tag)
    os.makedirs(out, exist_ok=True)

    # ASK ONCE WHETHER THERE IS A SERVER, before photographing 45 pages of
    # nothing. A run where uvicorn had stopped produced 102 rows of
    # ERR_CONNECTION_REFUSED and a report saying "102 of 102 page-widths have
    # something to look at", which is true and useless.
    if not net.curl_response(BASE + "/healthz", timeout=30,
                             want_body=False).ok:
        print(f"nothing is answering at {BASE}. Start the review server:\n"
              "  ROLLS_DB=data/rolls_public_demo.db DEMO_MODE=0 "
              ".venv/bin/python \\\n"
              "      -m uvicorn web.app:app --host 127.0.0.1 --port 8011")
        return 2

    # WARM THE DATA THE DRAWN PAGES WAIT ON, or photograph empty boxes.
    # /itinerary draws five canvases from /api/stats. On a cold worker that
    # call takes 14.9s and returns 351 KB; warm it is 0.03s. The waits below
    # are 2.5s, so a sweep taken just after a restart produced an /itinerary
    # with six blank chart frames -- "the centralization curve", "war on
    # paper", "chancery output by roll" and three more -- none of which is
    # broken. A reviewer reading those images would file six findings that
    # are not there, which is worse than no sweep: it spends the one thing
    # this whole exercise is for, an eye, on the instrument's own fault.
    # THE LIST IS READ OFF THE PAGES, NOT TYPED HERE. The first version of
    # this warmed /api/stats and three others by hand and still photographed
    # /itinerary with six blank frames, because the endpoint that page
    # actually waits on is /api/itinerary.json -- named in the page itself,
    # as `<div id="itin-data" data-api="/api/itinerary.json">`, and not in my
    # list. A hand-written list of what to warm goes stale the day someone
    # adds a chart; the pages already say what they need.
    warm = {"/api/stats", "/api/places.json"}
    for _name, _path in sorted(targets().items()):
        body = net.curl_text(BASE + _path, timeout=300) or ""
        warm.update(re.findall(r'data-api="(/[^"]+)"', body))
    for path in sorted(warm):
        t0 = time.time()
        r = net.curl_response(BASE + path, timeout=300, want_body=False)
        took = time.time() - t0
        if took > 3.0:
            print(f"  warmed {path} ({took:.1f}s cold)")
        if not r.ok:
            print(f"  WARNING: {path} answered {r.status}; pages that draw"
                  f" from it will photograph empty")

    pages = targets()
    if tag == "states":
        return state_sweep(pages)
    # RESUMABLE, AND IT HAS TO BE. Chrome's session was killed part way
    # through the first run of this -- 30 of 45 pages -- on a laptop with
    # 673 MB of swap left, and everything measured up to that point went with
    # it. Each page's numbers are written as they are taken and a page
    # already photographed is skipped, so a crash costs one page.
    done = {}
    if os.path.exists(f"{out}/measured.json"):
        try:
            done = {(f["page"], f["w"]): f
                    for f in json.load(open(f"{out}/measured.json"))
                    if not f.get("error")}
        except Exception:
            done = {}

    browser = [None]

    def fresh():
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        if browser[0] is not None:
            try:
                browser[0].quit()
            except Exception:
                pass
        opts = Options()
        for a in ("--headless=new", "--no-sandbox", "--disable-gpu",
                  "--use-gl=swiftshader", "--enable-unsafe-swiftshader",
                  "--hide-scrollbars", "--disable-dev-shm-usage",
                  "--js-flags=--max-old-space-size=512"):
            opts.add_argument(a)
        opts.binary_location = CHROME
        browser[0] = webdriver.Chrome(options=opts)
        browser[0].set_page_load_timeout(150)
        return browser[0]

    def viewport(d, w, h):
        """Set the VIEWPORT, not the window.

        set_window_size(390, ...) reports success and gives you 500: headless
        Chrome on macOS will not make a window narrower than that, and the
        page then lays out at 500 while every filename and every number says
        390. A whole pass was taken that way and read as a phone. The CDP
        override has no such floor, so this is the only way to see 390 on
        this machine -- and `mobile` makes it a phone rather than a very
        narrow desktop, which is what hover-only affordances hang on."""
        d.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                          {"width": w, "height": h, "deviceScaleFactor": 1,
                           "mobile": w <= 600})

    def shoot(name, path, w):
        """One page at one width, or an {"error"} row. Never raises."""
        d = browser[0] or fresh()
        viewport(d, w, 1000)
        d.get(BASE + path)
        time.sleep(2.0 if name in SLOW else 0.4)
        m = d.execute_script(MEASURE)
        m.update(page=name, w=w, path=path)
        if m.get("vw") != w:
            m["viewport_refused"] = m.get("vw")
        viewport(d, w, min(m.get("docH", 1000), MAX_PX) + 60)
        # WAIT AGAIN AFTER THE RESIZE, and for the drawn pages wait properly.
        #
        # A chart here is lazy: measured 2026-09-23, /itinerary has six
        # canvases and every one of them is BLANK in a 900px viewport at
        # both 390 and 1280, because nothing has scrolled them into view.
        # Making the viewport the height of the page brings them all into
        # view at once and they start drawing -- and the old 0.25s caught
        # them mid-draw, so band 2 of /itinerary photographed four empty
        # bordered boxes and read as "the charts do not render on a phone".
        # They do. The screenshot was early.
        time.sleep(2.5 if name in SLOW else 0.4)
        d.save_screenshot(f"{out}/{name}-{w}.png")
        return m

    findings = list(done.values())
    fresh()
    for name, path in sorted(pages.items()):
        for w in widths:
            if (name, w) in done:
                continue
            row = None
            for attempt in (1, 2):
                try:
                    row = shoot(name, path, w)
                    break
                except Exception as e:
                    why = str(e).strip().splitlines()[0][:110]
                    if attempt == 1:
                        print(f"  {name}-{w}  retrying after: {why}")
                        try:
                            fresh()
                        except Exception as e2:
                            print(f"  cannot restart the browser: {e2}")
                            row = {"page": name, "w": w, "path": path,
                                   "error": why}
                            break
                    else:
                        row = {"page": name, "w": w, "path": path,
                               "error": why}
            findings.append(row)
            json.dump(findings, open(f"{out}/measured.json", "w"), indent=1)
        print(f"  {name}")
    try:
        browser[0].quit()
    except Exception:
        pass

    lines = []
    for f in findings:
        if f.get("error"):
            lines.append(f"{f['page']}-{f['w']}: ERROR {f['error']}")
            continue
        bits = []
        if f.get("viewport_refused"):
            bits.append(f"MEASURED AT {f['viewport_refused']}px, NOT"
                        f" {f['w']}px -- everything below is that width")
        if f["docW"] > f["vw"] + 1:
            bits.append(f"page slides sideways: {f['docW']}px in {f['vw']}px")
        for c in f.get("covered", []):
            bits.append(f"<{c['tag']} class={c['cls']!r}> {c['txt']!r} is covered"
                        f" by {c['by']}, so a click on it lands there instead")
        for c in f.get("loud", []):
            bits.append(f"FOLD SHOUTS: {c['sum']!r} is {c['limit']:g}px and"
                        f" reveals {c['size']:g}px: {c['text']!r}")
        for c in f.get("adrift", []):
            bits.append(f"ADRIFT: column {c['th']!r} is headed {c['head']}"
                        f" over {c['cell']} cells")
        if (f.get("footerGap") or 0) > 40:
            bits.append(f"{f['footerGap']}px of bare paper under the footer")
        for s in f.get("sticking", []):
            bits.append(f"sticks out: <{s['tag']} class={s['cls']!r}> "
                        f"{s['w']}px wide, right edge {s['right']} -- {s['text']!r}")
        for s in f.get("clipped", []):
            bits.append(f"CLIPPED: <{s['tag']} class={s['cls']!r}> shows "
                        f"{s['shown']}px of {s['needs']}px")
        for s in f.get("ribbons", []):
            bits.append(f"RIBBON: <{s['tag']} class={s['cls']!r}> {s['w']}px"
                        f" wide (~{s['chars']} chars a line), {s['h']}px"
                        f" tall -- {s['text']!r}")
        # "FINE" WAS DOING TOO MUCH WORK. This line read "scrolls (fine)"
        # for /places at 358px of 511px -- 30% of the table off screen,
        # including the Entries column a reader is there for -- and for
        # /counties at 358 of 369, where 11px of padding hangs over the
        # edge. Those are not the same finding, and calling both fine is
        # why the first sat open in the register for two days with a
        # measurement beside it saying it was fine.
        #
        # A swipeable table is still better than a clipped one, so this is
        # not an error; it is sorted by how much is hidden, and anything
        # over a fifth is named as hiding something.
        for s in f.get("scrollers", []):
            hidden = s["needs"] - s["shown"]
            share = hidden / s["needs"] if s["needs"] else 0
            if share > 0.20:
                bits.append(
                    f"HIDES {round(share * 100)}% until swiped: <{s['tag']}"
                    f" class={s['cls']!r}> shows {s['shown']}px of"
                    f" {s['needs']}px. Check which column is off the end.")
            else:
                bits.append(f"scrolls, {hidden}px over (fine): <{s['tag']}"
                            f" class={s['cls']!r}> {s['shown']}px of"
                            f" {s['needs']}px")
        if f["docH"] > 20000:
            bits.append(f"{f['docH']:,}px tall")
        if bits:
            lines.append(f"{f['page']}-{f['w']}:")
            lines.extend("    " + b for b in bits)
    open(f"{out}/report.txt", "w").write("\n".join(lines) + "\n")
    heads = [l for l in lines if not l.startswith(" ")]
    print(f"\n{len(pages)} pages x {len(widths)} widths -> {out}")
    print(f"{len(heads)} of {len(findings)} page-widths have something to"
          " look at; see report.txt")
    print(f"{sum(f.get('folds', 0) for f in findings)} folds opened and"
          " measured")
    return 0


if __name__ == "__main__":
    sys.exit(main())
