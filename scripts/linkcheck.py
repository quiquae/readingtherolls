"""Follow the site's own links and report the ones that do not arrive.

WHY THIS EXISTS

Every href on this site is generated: a slug from the corpus, a filter built
out of a facet, a fragment pointing at a heading in /about. Nothing is typed by
hand, which is exactly why links rot silently. A slug changes in a rebuild, a
section is renamed, a filter loses the parameter it was named for, and the page
still renders perfectly. Nobody sees it until a reader clicks.

So this walks the site the way a reader would, over HTTP, and asks only one
question of each link: does it arrive? A page that renders is not the same
object as a link that works, and this file is about the second one.

WHAT IT CHECKS, AND WHAT IT DOES NOT

Internal links are followed and their status recorded. A 404 or a 5xx is a
finding. A redirect is followed, and reported separately: /random is supposed
to redirect, a link that has quietly become a redirect chain is not.

Fragments (#contact) are checked too, because a link promising a place on a
page and landing at the top of it is a broken link a status code will never
show: the id has to exist in the markup.

External links are NOT followed unless asked (--external). They are somebody
else's server, most of them the Internet Archive's, and hammering them on every
run would be rude and would make this file fail for reasons that are not ours.

WHERE IT STARTS

Nowhere hardcoded except "/". The seeds are discovered: the home page and the
pages the masthead and footer name, then one specimen of each kind of record
page (an entry, a person, a place, a county, a volume, a family, an office),
found by reading the index page that lists them. A corpus without families
simply contributes no family page, instead of failing.

    python3 scripts/linkcheck.py                        # the live site
    python3 scripts/linkcheck.py --base http://127.0.0.1:8010
    python3 scripts/linkcheck.py --max 300              # sweep wider
    python3 scripts/linkcheck.py --external             # third parties too

Exit code is 1 when anything is broken, so it can gate a deploy.
"""
from __future__ import annotations

import argparse
import html
import os
import re
import sys
import time
from urllib.parse import urljoin, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl import net                                               # noqa: E402

LIVE = "https://readingtherolls.com"
# Long enough for a cold worker to open a five-gigabyte corpus, short enough
# that a hung service fails the run instead of hanging it.
TIMEOUT = 45

# Routes that exist to be fetched by a machine, not followed by a reader, and
# routes that are deliberately gated. Checking them says nothing about whether
# the site's links work, and /admin/* would report 401 forever.
# `/cdn-cgi/` is Cloudflare's, not ours. It rewrites any mailto: in the page
# to /cdn-cgi/l/email-protection so crawlers cannot read the address, and that
# path answers 404 to a plain fetch and works in a browser, where its script
# puts the address back. Reporting it as a dead link says our page is broken
# when what it really shows is the address being protected as intended.
SKIP = re.compile(
    r"^/(admin|api|healthz|sitemap|robots\.txt|facsimile/iiif|cdn-cgi/)")

_HREF = re.compile(r'<a\b[^>]*\bhref="([^"]+)"', re.I)
_ID = re.compile(r'\bid="([^"]+)"')
_MAIN = re.compile(r"(?s)<main\b.*?</main>")


def fetch(url: str, method: str = "GET") -> tuple[int, str, str]:
    """Status, final URL and body, through etl.net.

    curl, because this project reaches the network that way everywhere else
    and because Python's SSL stack has failed on this machine before -- and
    through the shared wrapper rather than beside it, so that "0 means the
    question could not be asked" is defined in one place. RETRY_ON below
    depends on that distinction."""
    r = net.curl_response(url, method=method, timeout=TIMEOUT,
                          ua=net.user_agent("linkcheck"))
    return r.status, r.url, r.body


# A checker that cries wolf is worse than no checker. Under load this site
# queues: four workers, a five-gigabyte corpus, and a page that answers in two
# seconds on its own can miss a forty-five second budget while the sweep itself
# is the thing keeping them busy. So a first bad answer is treated as a
# question, not a finding, and asked again after a pause. 429 is the site's own
# rate limiter saying the same thing more politely.
RETRY_ON = (0, 429, 502, 503, 504)


def probe(url: str, pause: float = 0.0) -> tuple[int, str, str]:
    """Fetch, and give a struggling server one second chance."""
    code, final, body = fetch(url)
    if code in RETRY_ON:
        time.sleep(8)
        code, final, body = fetch(url)
    if pause:
        time.sleep(pause)
    return code, final, body


def links_on(base: str, path: str, body: str) -> set[str]:
    """Every href in the reading area, absolute-ised, chrome excluded.

    The masthead and footer repeat on every page; following them from each of
    two hundred pages would check the same nine links two hundred times and
    starve the budget for the links that differ.
    """
    main = _MAIN.search(body)
    region = main.group(0) if main else body
    out = set()
    for raw in _HREF.findall(region):
        href = html.unescape(raw).strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        out.add(urljoin(base.rstrip("/") + path, href))
    return out


# One specimen of every kind of record page, and where to look for one. More
# than one index may name a kind, and a corpus without that kind has none of
# them, so each is a list and a miss is not a failure.
#
# WHAT WAS MISSING, found by listing the routes against this table: /tag,
# whose taxonomy is 6,115 nodes and whose /tag/murage went 404 in the
# etl.taxonomy accident; /name, /series, /glossary, /year, /facsimile; and
# the five sub-pages of a person, which no seed reached at all.
KINDS = (
    ("person", ("/people",)),
    ("place", ("/places",)),
    ("county", ("/counties",)),
    ("family", ("/families",)),
    ("office", ("/titles",)),
    ("entry", ("/",)),
    ("king", ("/kings",)),
    ("tag", ("/topic", "/browse", "/")),
    ("name", ("/people", "/")),
    ("series", ("/volumes", "/browse")),
    ("glossary", ("/glossary", "/help")),
    ("year", ("/years", "/coverage")),
    ("facsimile", ("/",)),
)

# The routes a record page carries under itself. /profile is gone: it
# redirects to the record page, so a seed of it reports its own redirect.
SUBPAGES = ("/connections", "/entries", "/index")


def _one_of(base: str, index_path: str, kind: str) -> str | None:
    """The first record page of a kind, taken from the index that lists them.

    Naming a slug here would date the moment the corpus was rebuilt, which is
    the failure this whole file is about.
    """
    _, _, body = fetch(base.rstrip("/") + index_path)
    m = re.search(rf'href="(/{kind}/[^"#?]+)"', body)
    return m.group(1) if m else None


def seeds(base: str) -> list[str]:
    """Where to start: the home page, whatever it and the chrome link to, and
    one specimen of each kind of record page."""
    found = ["/"]
    _, _, home = fetch(base.rstrip("/") + "/")
    for url in sorted(links_on(base, "/", home) | _chrome(base, home)):
        p = _internal_path(base, url)
        if p and p not in found:
            found.append(p)
    for kind, indexes in KINDS:
        for index_path in indexes:
            p = _one_of(base, index_path, kind)
            if p:
                if p not in found:
                    found.append(p)
                break
    # A SECOND PASS OVER THE SPECIMENS THEMSELVES. A tag, a name, a series
    # and a facsimile are on no index page: they are linked from a record.
    # "filed under" puts /tag on an entry, the facsimile link sits beside
    # it, and a person names a /name. So the pages already found are the
    # index for these, and a kind still missing after this is one the
    # corpus does not hold.
    for kind, _ in KINDS:
        if any(f.startswith(f"/{kind}/") for f in found):
            continue
        for page in list(found):
            p = _one_of(base, page, kind)
            if p:
                if p not in found:
                    found.append(p)
                break
    # The sub-pages of a record, derived from the specimen already found so
    # that no slug is named here: /person/<x> has five routes of its own, and
    # a seed list of record pages alone never reaches any of them.
    person = next((f for f in found
                   if f.startswith("/person/") and f.count("/") == 2), None)
    if person:
        for suffix in SUBPAGES:
            if person + suffix not in found:
                found.append(person + suffix)
    return found


def _chrome(base: str, home: str) -> set[str]:
    """The masthead and footer links, taken once from the home page: they are
    excluded from every page's own link set, so they are collected here."""
    outside = _MAIN.sub(" ", home)
    return {urljoin(base.rstrip("/") + "/", html.unescape(h))
            for h in _HREF.findall(outside)}


def _internal_path(base: str, url: str) -> str | None:
    """The path of a URL if it belongs to this site, else None."""
    u, b = urlsplit(url), urlsplit(base)
    if u.scheme and u.netloc and (u.netloc != b.netloc):
        return None
    path = u.path or "/"
    if SKIP.match(path):
        return None
    return path + (f"?{u.query}" if u.query else "") + \
        (f"#{u.fragment}" if u.fragment else "")


def sweep(base: str, limit: int = 150, extra: tuple = (),
          pause: float = 0.4) -> list[str]:
    """Follow the site's links and return one line per link that fails.

    Breadth first from the seeds, capped at `limit` fetches so this stays a
    sweep and never becomes a crawl of half a million entry pages. Returns the
    findings, so a caller (scripts/complaints.py) can fold them into a larger
    report instead of reimplementing the walk.
    """
    # Anything the caller asked for goes first: a budget spent on the seeds
    # before reaching the extras would silently drop them, and a check that
    # never ran reports a pass.
    queue = list(dict.fromkeys(list(extra) + list(seeds(base))))
    # code AND body, because the anchor check below needs the markup and a
    # fragment link is usually met AFTER its page has already been walked:
    # keeping only the status silently skipped every fragment on the site,
    # which is the one class of broken link a status code cannot see.
    seen: dict[str, tuple] = {}
    bad: list[str] = []
    fetched = 0
    while queue and fetched < limit:
        path = queue.pop(0)
        page, _, frag = path.partition("#")
        if page in seen:
            code, body = seen[page]
        else:
            code, final, body = probe(base.rstrip("/") + page, pause)
            fetched += 1
            seen[page] = (code, body)
            if code >= 400 or code == 0:
                bad.append(f"{code or f'no answer in {TIMEOUT}s'}  {page}")
                continue
            # a redirect is not a fault, but a link that has BECOME one is
            if _internal_path(base, final) not in (page, None) and \
                    not page.startswith("/random"):
                bad.append(f"{code} redirect  {page} now goes to {final}")
            for url in links_on(base, page, body):
                p = _internal_path(base, url)
                if p and p.partition("#")[0] not in seen and p not in queue:
                    queue.append(p)
        # A fragment is a promise about a place on the page, and a status code
        # cannot keep it: this is how "/about#related-enrolments" went on
        # looking fine while landing at the top of /about.
        if frag and body and f'id="{frag}"' not in body \
                and frag not in _ID.findall(body):
            bad.append(f"{code} no anchor  {page}#{frag} is not on that page")
    return bad


def external(base: str, limit: int = 40) -> list[str]:
    """Third-party links, one per host at most: enough to catch a dead domain
    or a moved archive, few enough to be a decent guest."""
    bad: list[str] = []
    by_host: dict[str, str] = {}
    for path in seeds(base)[:20]:
        _, _, body = fetch(base.rstrip("/") + path)
        for raw in _HREF.findall(_MAIN.search(body).group(0)
                                 if _MAIN.search(body) else body):
            href = html.unescape(raw)
            u = urlsplit(href)
            if u.scheme in ("http", "https") and u.netloc \
                    and u.netloc != urlsplit(base).netloc:
                by_host.setdefault(u.netloc, href)
    for host, url in list(by_host.items())[:limit]:
        code, _, _ = probe(url)
        if code >= 400 or code == 0:
            bad.append(f"{code or 'no answer'}  {host}  {url}")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="linkcheck", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=LIVE, help="site to sweep")
    ap.add_argument("--max", type=int, default=150, help="pages to fetch")
    ap.add_argument("--external", action="store_true",
                    help="also check one link per third-party host")
    args = ap.parse_args(argv)

    bad = sweep(args.base, args.max)
    if args.external:
        bad += external(args.base)
    for line in bad:
        print(line)
    print(f"\n{len(bad)} broken on {args.base}"
          f" (swept up to {args.max} pages)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
