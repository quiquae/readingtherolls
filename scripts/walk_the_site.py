#!/usr/bin/env python3
"""Every route, against the REAL corpus, without going over the network.

THE GAP THIS FILLS. There were two whole-site checks and on 21 September
2026 neither could answer "is the site right?":

  scripts/smoke.py          every route, but against the tiny test fixture,
                            so it never meets the data that actually varies
  scripts/smoke_surface.sh  every route against the served corpus, over
                            HTTP -- and the site was being scraped by 23,497
                            addresses, so a request for a 3 KB robots.txt
                            timed out at 180 seconds

This one drives the app in-process with Starlette's TestClient over the
corpus the site serves. No socket, so a saturated server cannot hide a
broken page, and no fixture, so a page that only breaks on real data cannot
hide either.

WHAT IT ASKS OF EVERY PAGE, and each rule is one this project has been
burned by:

  it arrives            a 500 on a real record is the commonest way a
                        template meets a column the fixture never had
  it says something     an empty <main> renders as a perfectly valid page
  nothing leaked        `{{`, `None`, `nan`, `undefined` reaching a reader
  R-89                  chrome prints "14 May 1268"; ISO belongs in
                        attributes
  no em/en dash         DESIGN-RULES, asked more than once by the owner
  one <h1>              R-49: a page says what it is, once

THE QUOTED-TEXT RULE, which is what makes the last three usable. An entry's
own words are the Victorian editor's printing and fidelity to them is the
point of this edition: /tag/admin shows "Francia, — Domino legato Francie"
and a citation reads "(1226–1257)". Both are the site QUOTING. Blocks whose
class marks them as quotation come out before the chrome rules are applied,
which is the same scoping scripts/complaints.py uses and had to learn.

    python3 scripts/walk_the_site.py --db data/rolls_public_demo.db
    python3 scripts/walk_the_site.py --db data/rolls_public_demo.db --records 6
"""
from __future__ import annotations

import argparse
import html
import os
import re
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# BEM DOUBLE UNDERSCORES TOO. The first version of this asked for
# `entry-body` and the entry template writes `entry__body`, so 654 KB of a
# printed index and a Stationery Office catalogue -- the paratext of an IPM
# volume, which the site correctly labels "Not a record: a page of the
# publisher's own matter" -- was read as chrome, and `None, Henry. See
# Noone.` and `([C. 441}}` were reported as a template leak. They are the
# Victorian editor's own words and an OCR'd parliamentary paper reference.
# ld+json is STRUCTURED DATA and R-89 puts ISO dates exactly there, so
# stripping scripts has to happen before the chrome rules or the JSON-LD
# an entry page carries reads as a violation of the rule it obeys.
TAGS = re.compile(r"(?s)<(script|style|svg|noscript|template)\b[^>]*>.*?</\1>")
MAIN = re.compile(r"(?s)<main\b.*?</main>")
ISO = re.compile(r"\b1[0-5]\d\d-\d\d-\d\d\b")
DASH = re.compile(r"[–—]")
LEAK = re.compile(r"\{\{|\}\}|\bNone\b|\bnan\b|\bundefined\b|\bNaN\b")
H1 = re.compile(r"(?i)<h1\b")


# The classes that mark a block as the site QUOTING rather than writing.
# Matched by name and then closed by COUNTING, because a non-greedy
# `<div ...>.*?</div>` stops at the first NESTED close: an entry body holds
# divs of its own, so 654 KB of a printed index stayed in the text and
# `([C. 441}}` -- a parliamentary paper reference the scanner mangled --
# came back as a template leak.
QUOTED_CLASSES = (
    "result-snippet", "result-body", "snippet", "entry-text", "entry-body",
    "entry__body", "entry__apparatus", "entry__text", "quote", "citation",
    "cite-block", "bibtex", "band-card", "roster", "roster-more",
    "facsimile", "printed-index", "index-line", "rail", "data-table",
    "entry-link", "entry-what", "entry-act", "entry-row", "entry-snippet",
)
_CLS = "|".join(re.escape(c) for c in QUOTED_CLASSES)
OPEN_TAG = re.compile(
    r'<(?P<tag>[a-z]+)\b[^>]*class="[^"]*\b(?:' + _CLS + r')\b[^"]*"[^>]*>',
    re.I)


def strip_quoted(markup: str) -> str:
    """Every quoted block out, each closed by counting its own tag."""
    out, i = [], 0
    while True:
        m = OPEN_TAG.search(markup, i)
        if not m:
            out.append(markup[i:])
            return "".join(out)
        out.append(markup[i:m.start()])
        tag = m.group("tag").lower()
        if m.group(0).rstrip().endswith("/>"):
            i = m.end()
            continue
        step = re.compile(r"</?" + tag + r"\b", re.I)
        depth, j = 1, m.end()
        while depth and j < len(markup):
            nxt = step.search(markup, j)
            if not nxt:
                return "".join(out)          # unbalanced: drop the rest
            depth += -1 if markup[nxt.start():nxt.start() + 2] == "</" else 1
            j = nxt.end()
        i = j


# CHROME THE READER MEETS OUTSIDE <main>. `visible()` takes the <main> block
# and strips tags, so the browser tab, the search result, the shared link card
# and the citation a reader copies were all invisible to the checks below. An
# en dash sat in six of them on every volume page (it comes from
# `volumes.title`, and web/tests/test_no_dashes.py scans source files, so a
# title that is a row in the corpus is outside its scope). These are read out
# of the attributes deliberately, because that is where they live.
#
# TWO GROUPS, and the split is the point. A TITLE and a CITATION are the site
# speaking about a record, so house style applies. A DESCRIPTION quotes the
# record: an entry page's description carries the calendar's own prose, em
# dashes and all, and web/textfmt.py says why -- "Entry TEXT is never passed
# through this: it is the calendar, shown verbatim." Holding a quotation to
# house style would be rewriting the source. Asked once without the split,
# this reported an entry page's description as three dash violations, which
# was the checker's mistake and not the page's.
_TITLE = re.compile(r"(?is)<title\b[^>]*>(.*?)</title>")
_CARD_TITLE = re.compile(
    r'(?is)<meta\b[^>]*\b(?:property="og:title"|name="twitter:title")'
    r'[^>]*\bcontent="([^"]*)"')
_CARD_TITLE_REV = re.compile(
    r'(?is)<meta\b[^>]*\bcontent="([^"]*)"[^>]*\b'
    r'(?:property="og:title"|name="twitter:title")')
# The citation block IS visible and IS the site's own sentence about a record.
_CITATION = re.compile(
    r'(?is)<[^>]*class="[^"]*citation-text[^"]*"[^>]*>(.*?)</')
_DESCRIPTION = re.compile(
    r'(?is)<meta\b[^>]*\b(?:name="description"|property="og:description"'
    r'|name="twitter:description")[^>]*\bcontent="([^"]*)"')

SITE_PROSE = (_TITLE, _CARD_TITLE, _CARD_TITLE_REV, _CITATION)
QUOTING = (_DESCRIPTION,)


def _text_of(markup: str, patterns) -> str:
    out = []
    for rx in patterns:
        for m in rx.finditer(markup or ""):
            out.append(re.sub(r"<[^>]+>", " ", m.group(1)))
    return re.sub(r"\s+", " ", html.unescape(" ".join(out)))


def chrome_site_prose(markup: str) -> str:
    """The tab title, the card titles and the citation: the site's own words."""
    return _text_of(markup, SITE_PROSE)


def chrome_quoting(markup: str) -> str:
    """The descriptions, which may quote a record verbatim."""
    return _text_of(markup, QUOTING)


def visible(markup: str) -> str:
    body = MAIN.search(markup)
    t = body.group(0) if body else markup
    t = TAGS.sub(" ", t)
    t = strip_quoted(t)
    v = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))
    # AND WHATEVER SITS INSIDE CURLY QUOTES. The site marks a quotation
    # typographically as well as by class -- an entry page prints related
    # readings as "Per J. de Lexinton'. Pro abbatissa de Wylton'. -" -- and
    # that convention holds wherever the class does not.
    return re.sub(r"\u201c[^\u201d]{0,4000}\u201d", " ", v)


def records(db: str, n: int) -> list[str]:
    """Real slugs for every parameterised route, biggest first, because a
    page that works for the median record can still fall over on the
    largest."""
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    out: list[str] = []

    def add(fmt: str, sql: str, k: int = n):
        try:
            for r in c.execute(sql, (k,)):
                if r[0] is not None:
                    out.append(fmt.format(r[0]))
        except sqlite3.Error:
            pass

    add("/entry/{}", "SELECT slug FROM entries WHERE slug IS NOT NULL"
                     " ORDER BY length(entry_text) DESC LIMIT ?")
    add("/entry/{}", "SELECT slug FROM entries WHERE slug IS NOT NULL"
                     " ORDER BY id LIMIT ?")
    # ONE OF EACH PROVENANCE, and this is not decoration. Sampling "biggest
    # first" walked 103 pages without once opening an entry or a volume from
    # the fifteen read at the University of Iowa Libraries, so it reported
    # zero findings while every one of those 47,279 entries offered a 404 as
    # its only route back to the source. Whatever the corpus distinguishes
    # its sources by, the walk must see one of each.
    add("/entry/{}",
        "SELECT (SELECT e.slug FROM entries e WHERE e.source = s.source"
        "         AND e.slug IS NOT NULL ORDER BY LENGTH(e.entry_text) DESC"
        "         LIMIT 1)"
        "  FROM (SELECT DISTINCT source FROM entries) s LIMIT ?", 99)
    add("/volume/{}",
        "SELECT (SELECT v.volume_code FROM volumes v JOIN entries e"
        "          ON e.volume_id = v.id WHERE e.source = s.source"
        "         GROUP BY v.id ORDER BY COUNT(*) DESC LIMIT 1)"
        "  FROM (SELECT DISTINCT source FROM entries) s LIMIT ?", 99)
    for tail in ("", "/entries", "/connections", "/index", "/profile"):
        add("/person/{}" + tail,
            "SELECT slug FROM persons ORDER BY n_entries DESC LIMIT ?")
    add("/place/{}", "SELECT slug FROM locations ORDER BY entry_count DESC LIMIT ?")
    # A COUNTY PAGE IS KEYED ON A SLUGGED COUNTY NAME, not on a place slug.
    # Asking for /county/<place-slug> gave two 404s that were this checker's
    # fault, and a checker that reports its own mistakes as the site's is
    # worse than no checker.
    from etl.textnorm import slugify
    try:
        for (county,) in c.execute(
                "SELECT county FROM locations WHERE county IS NOT NULL"
                "  AND county <> '' GROUP BY county"
                "  ORDER BY COUNT(*) DESC LIMIT ?", (n,)):
            out.append(f"/county/{slugify(county)}")
    except sqlite3.Error:
        pass
    add("/family/{}", "SELECT surname_key FROM persons WHERE surname_key"
                      " IS NOT NULL AND surname_key <> '' GROUP BY surname_key"
                      " ORDER BY COUNT(*) DESC LIMIT ?")
    add("/office/{}", "SELECT slug FROM offices ORDER BY holder_count DESC LIMIT ?")
    add("/tag/{}", "SELECT tag_id FROM taxonomy WHERE kind='facet' LIMIT ?")
    add("/tag/{}", "SELECT t.tag_id FROM taxonomy t JOIN entry_tag et"
                   " ON et.tag_id=t.tag_id GROUP BY t.tag_id"
                   " ORDER BY COUNT(*) DESC LIMIT ?")
    add("/king/{}", "SELECT short_code FROM monarchs ORDER BY reign_start LIMIT ?")
    add("/volume/{}", "SELECT volume_code FROM volumes ORDER BY entry_count"
                      " DESC LIMIT ?")
    add("/year/{}", "SELECT year FROM entries WHERE year IS NOT NULL"
                    " GROUP BY year ORDER BY COUNT(*) DESC LIMIT ?")
    # /name/<name_slug> is keyed on name_groups, not on a person slug --
    # another 404 this checker was creating for itself. And only a group
    # whose key somebody CARRIES: `name_groups` holds keys no person holds,
    # so /name/aacceed is correctly a 404 and asking for it was the checker
    # reporting the right answer as a fault.
    add("/name/{}",
        "SELECT g.name_slug FROM name_groups g"
        " WHERE EXISTS (SELECT 1 FROM persons p"
        "               WHERE p.surname_key = g.surname_keys) LIMIT ?")
    add("/api/entry/{}", "SELECT slug FROM entries WHERE slug IS NOT NULL LIMIT ?")
    add("/api/person/{}/network",
        "SELECT slug FROM persons ORDER BY n_entries DESC LIMIT ?")
    c.close()
    return list(dict.fromkeys(out))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--records", type=int, default=3,
                    help="how many real records per parameterised route")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    os.environ.setdefault("PRODUCTION", "0")
    os.environ.setdefault("APP_SECRET", "walk-the-site-not-for-production")
    os.environ.setdefault("ADMIN_TOKEN", "walk-the-site")
    os.environ["ROLLS_DB"] = a.db
    os.environ.setdefault("SITE_BASE_URL", "https://readingtherolls.com")

    from starlette.testclient import TestClient
    from web.app import app
    client = TestClient(app)

    plain = sorted(r.path for r in app.routes
                   if getattr(r, "methods", None) and "GET" in r.methods
                   and "{" not in r.path
                   and not r.path.startswith(("/admin", "/healthz")))
    paths = plain + records(a.db, a.records)
    print(f"{len(paths)} pages: {len(plain)} parameterless routes and"
          f" {len(paths) - len(plain)} real records\n")

    findings: list[str] = []
    slow: list[tuple[float, str]] = []
    for p in paths:
        t0 = time.time()
        try:
            r = client.get(p, follow_redirects=True)
        except Exception as exc:
            # A redirect cycle surfaces here as TooManyRedirects, and that is
            # how 24,434 looping family addresses were found. Named, not
            # swallowed: web/tests/test_a_redirect_lands_somewhere.py holds
            # the rule now.
            findings.append(f"{p}: raised {type(exc).__name__}: {exc}")
            continue
        dt = time.time() - t0
        slow.append((dt, p))
        if r.status_code != 200:
            findings.append(f"{p}: HTTP {r.status_code}")
            continue
        body = r.text
        # A DOWNLOAD IS NOT A PAGE. /search/export.csv is a CSV of the
        # corpus: ISO dates are the right format in it, an em dash inside a
        # quoted entry is the editor's, and it has no <h1> because it is not
        # HTML. /.well-known/api-catalog is a link document.
        if (p.endswith((".xml", ".json", ".txt", ".csv"))
                or p.startswith(("/api/", "/.well-known/"))):
            if len(body) < 20:
                findings.append(f"{p}: {len(body)} bytes")
            continue
        v = visible(body)
        # /compare with nothing chosen is a form and a prompt, which is
        # the whole page: it has nothing to compare yet.
        floor = 120 if p in ("/compare",) else 200
        if len(v) < floor:
            findings.append(f"{p}: only {len(v)} visible characters")
        for name, rx in (("ISO date in chrome (R-89)", ISO),
                         ("em/en dash", DASH),
                         ("template or None leaked", LEAK)):
            hit = rx.findall(v)
            if hit:
                findings.append(f"{p}: {len(hit)} {name}: "
                                f"{sorted(set(hit))[:3]}")
        # The same rules, over the chrome that is not in <main>: the tab
        # title, the description, the Open Graph and Twitter cards, and the
        # citation. Nothing here is a quotation of a printed page, so there is
        # no snippet to exempt.
        # House style over the site's own words outside <main>.
        prose = chrome_site_prose(body)
        for name, rx in (("ISO date in the title or citation (R-89)", ISO),
                         ("em/en dash in the title or citation", DASH),
                         ("template or None in the title or citation", LEAK)):
            hit = rx.findall(prose)
            if hit:
                findings.append(f"{p}: {len(hit)} {name}: "
                                f"{sorted(set(hit))[:3]}")
        # A description may quote the calendar, so only the faults that are
        # faults in a quotation too.
        quoting = chrome_quoting(body)
        for name, rx in (("ISO date in the description (R-89)", ISO),
                         ("template or None in the description", LEAK)):
            hit = rx.findall(quoting)
            if hit:
                findings.append(f"{p}: {len(hit)} {name}: "
                                f"{sorted(set(hit))[:3]}")
        n_h1 = len(H1.findall(body))
        if n_h1 != 1:
            findings.append(f"{p}: {n_h1} <h1> elements (R-49 wants one)")
        if not a.quiet:
            print(f"  {r.status_code} {dt:6.2f}s {len(body):>8,}B  {p}")

    slow.sort(reverse=True)
    print(f"\n{len(paths)} pages walked, {len(findings)} findings")
    for f in findings:
        print(f"  {f}")
    print(f"\nslowest five (in-process, so no network and no scrape):")
    for dt, p in slow[:5]:
        print(f"  {dt:6.2f}s  {p}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
