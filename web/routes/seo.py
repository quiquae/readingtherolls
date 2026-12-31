"""What a crawler asks for: robots.txt, the sitemaps, the API catalogue.

The most self-contained group on the site: three closure names between the lot
of them, and nothing else here reads the corpus except to count it.
"""
from __future__ import annotations

from xml.sax.saxutils import escape as xml_escape

from fastapi import HTTPException
from fastapi.responses import (JSONResponse, PlainTextResponse, RedirectResponse,
                               Response)

from etl.canonical import canonical_sql
from etl.db import table_exists
from etl.canonical import place_canonical_sql, place_county_sql
from etl.textnorm import slugify

from .. import glossary, seo as seo_rules, spine
from ..context import _safe_json
from ..revision import code_revision


def register(app, ctx) -> None:
    """Attach the crawler-facing routes."""
    get_conn = ctx.get_conn
    settings = ctx.settings
    site_meta = ctx.site_meta

    # ---------- robots / sitemap / health -----------------------------------------

    @app.get("/funding.json")
    def funding_manifest():
        """funding.json v1.1.1 manifest for FLOSS/fund."""
        from pathlib import Path
        f = Path(__file__).resolve().parent.parent / "static" / "funding.json"
        if not f.is_file():
            raise HTTPException(status_code=404, detail="No funding manifest.")
        return Response(f.read_text(encoding="utf-8"), media_type="application/json")

    @app.get("/.well-known/api-catalog")
    def api_catalog():
        """RFC 9727: where this site's read-only JSON API lives, for a client
        that found the site and wants the data rather than the pages. It
        describes only endpoints that are actually served; there is no
        authentication to discover, because there is nothing to authenticate
        against."""
        base = settings.site_base_url.rstrip("/")
        return Response(
            _safe_json({"linkset": [{
                "anchor": f"{base}/api/search",
                "service-doc": [{"href": f"{base}/about#api",
                                 "type": "text/html",
                                 "title": "How to query the corpus"}],
                "status": [{"href": f"{base}/healthz",
                            "type": "application/json"}],
                "describedby": [{"href": f"{base}/cite",
                                 "type": "text/html",
                                 "title": "How to cite this corpus"}],
            }]}),
            media_type="application/linkset+json")

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots():
        # /search is a crawler trap and was being crawled: 26 hits in 400 log
        # lines, while the four uvicorn workers sat at 130 to 160% of a core
        # each and readers waited 40 seconds for a page. A query endpoint has
        # no bottom, because every distinct query string is a new URL, and
        # each one here costs seconds of SQL.
        #
        # Nothing is lost by refusing it. The sitemap already offers every
        # entry, person, place and family by its own address, which is what a
        # search engine should index; a results page is a view OF those, and
        # indexing it competes with the thing itself.
        #
        # /compare and /facsimile go for the same reason, one combinatorial
        # and one an image proxy.
        # NAMED GROUPS, because the wildcard group is not reliably ours.
        #
        # Cloudflare injects its own managed block ABOVE this one, and it
        # opens with its own `User-agent: *` / `Allow: /`. RFC 9309 says a
        # crawler should merge groups sharing a token; not all of them do, and
        # a directive in the second `*` group is a directive that might never
        # be read. A group named for one crawler cannot be lost that way.
        #
        # Who is actually here, measured over 39,694 requests in the access
        # log while the site was timing out at 14.4 requests/second:
        #
        #     29.3%  Applebot          11,639
        #     26.2%  Meta / Facebook   10,413
        #     36.6%  Cloudflare edge   (readers, and bots behind the proxy)
        #
        # Cloudflare's block already refuses `Applebot-Extended` and
        # `meta-externalagent`, and neither is what is hitting us: those are
        # the AI-training variants. Plain `Applebot` and `facebookexternalhit`
        # index for search, were never addressed, and between them are more
        # than half of all traffic.
        #
        # So they are slowed, not blocked. The site should be findable in
        # Apple's search and should preview correctly when someone shares a
        # link; it just cannot serve either of them eight pages a second off
        # one laptop. Applebot documents that it honours Crawl-delay.
        # WHY THE DELAY CAME DOWN FROM THIRTY.
        #
        # Thirty seconds is 2,880 pages a day. This site advertises 982,009
        # URLs, so at that rate a full pass takes NINE HUNDRED YEARS, and
        # Bing's index is what ChatGPT's search reads: the number was not a
        # politeness, it was a decision not to be in a search engine.
        #
        # It was the right decision while it was true that a crawler hit a
        # 5 GB SQLite file on one laptop. It is no longer true. Reading pages
        # are held at the edge for a build (web/caching.py) and the edge is
        # filled deliberately after each one (scripts/warm_edge.py), so a
        # crawler's request is answered by a CDN and never reaches the
        # origin. The load a crawl puts on the laptop is now close to zero,
        # and a delay that assumes otherwise costs pages for nothing.
        #
        # One second, not none: a cold page is still expensive, and this is
        # the guard for the window between a build and a finished warm.
        # Google ignores Crawl-delay entirely and is governed from Search
        # Console; Bing honours it, and its own advice is to use Bing
        # Webmaster Tools' crawl control for anything finer.
        CRAWL_DELAY = 1
        crawlers = ("Applebot", "facebookexternalhit", "meta-externalfetcher",
                    "Bingbot", "Amazonbot", "PetalBot", "YandexBot",
                    # THE AI SEARCH BOTS THAT ARE STILL ALLOWED IN.
                    #
                    # Cloudflare's managed block (injected ABOVE everything
                    # this function returns, so nothing here can countermand
                    # it) refuses GPTBot, ClaudeBot, CCBot, Google-Extended,
                    # Applebot-Extended, Bytespider, meta-externalagent and
                    # Amazonbot outright. Those are the TRAINING crawlers,
                    # and refusing them is a licensing decision that belongs
                    # to whoever owns the corpus, not to this file.
                    #
                    # These two are not in that block and are not training
                    # crawlers: they fetch a page to answer a question and
                    # cite it. They were falling into the `*` group and
                    # inheriting a ten-second delay by accident, which is the
                    # answer-engine equivalent of the Bing problem above.
                    # Named here so the choice is deliberate.
                    "OAI-SearchBot", "PerplexityBot")
        # /person/*/connections is 285,428 addresses of a network built per
        # request across two databases: the app rate-limits it by IP for that
        # reason, and a route we refuse to serve at speed is a route we must
        # not invite a crawler into. Nothing is lost. Who the rolls put around
        # a person is already stated on the person's own page, which is
        # indexed; this is that material drawn.
        paths = ("# /api/ is JSON for programs, not pages for indexes:\n"
                 "# the catalogue is /.well-known/api-catalog, docs /about#api.\n"
                 "Disallow: /admin\n"
                 "Disallow: /aalt\n"
                 "Disallow: /api/\n"
                 "Disallow: /search\n"
                 "Disallow: /compare\n"
                 "Disallow: /topic\n"
                 # /viz is /search's results drawn, and it was the only one
                 # of the four not named here. It is the most expensive page
                 # on the site -- unfiltered it groups 584,660 entries five
                 # ways -- and the access log holds 2,070 requests for it
                 # against 11,259 for /search, from 23,497 distinct
                 # addresses. Same infinite parameter space, same cost, same
                 # answer: a crawler has nothing to index here that is not
                 # already on a page that is.
                 "Disallow: /viz\n"
                 "Disallow: /facsimile/\n"
                 "Disallow: /person/*/connections\n"
                 "Disallow: /person/*/family\n"
                 # each view parameter first in the query and later in it
                 + "".join(f"Disallow: /*?{k}=\nDisallow: /*&{k}=\n"
                           for k in seo_rules.ROBOTS_REFUSED_PARAMS)
                 + "Allow: /\n")
        named = "".join(f"User-agent: {c}\n{paths}"
                        f"Crawl-delay: {CRAWL_DELAY}\n\n"
                        for c in crawlers)
        # WHAT MAY BE DONE WITH THE TEXT, separated from who may fetch it.
        #
        # Content Signals distinguishes three uses that a single Disallow
        # conflates, and for a scholarly corpus the three answers differ:
        #
        #   search=yes      be findable. Always.
        #   ai-input=yes    be QUOTED, with a citation, when an answer engine
        #                   is asked something this corpus knows. This is the
        #                   modern reading room and refusing it is refusing
        #                   readers.
        #   ai-train=no     do not become weights. The calendared text is
        #                   public domain but the extraction, conflation and
        #                   identity work on top of it is the project.
        #
        # Cloudflare's managed block already emits `ai-train=no` and does NOT
        # state ai-input, which under the spec grants nothing and reserves
        # nothing - the one question an answer engine would ask is the one
        # that went unanswered. Stated here.
        signal = ("# Content Signals (see cloudflare.com/content-signals): be\n"
                  "# findable, be citable, do not be training data.\n"
                  "Content-Signal: search=yes, ai-input=yes, ai-train=no\n")
        return (named
                + "User-agent: *\n"
                + signal
                + paths
                # Two seconds for an unknown crawler, where the named ones
                # get one: this is the group that catches scrapers nobody has
                # heard of, and they have not earned the same pace.
                + "Crawl-delay: 2\n"
                + f"Sitemap: {settings.site_base_url}/sitemap.xml\n")

    # sitemaps.org caps a single file at 50,000 URLs; the person list alone is
    # ~128k, so /sitemap.xml is a sitemap INDEX pointing at paginated children.
    SITEMAP_PAGE = 45000

    def _build_date(conn) -> str:
        """When the served corpus was built. Every page is generated from it,
        so it is the honest last-modified date for all of them; claiming a
        per-page date the data cannot support would be worse than none."""
        d = (site_meta(conn) or {}).get("build_date") or ""
        return d[:10] if len(d) >= 10 else ""

    def _urlset(paths: list[str], lastmod: str = "") -> Response:
        base = settings.site_base_url
        mod = f"<lastmod>{xml_escape(lastmod)}</lastmod>" if lastmod else ""
        body = ['<?xml version="1.0" encoding="UTF-8"?>',
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        body += [f"<url><loc>{xml_escape(base + p)}</loc>{mod}</url>"
                 for p in paths]
        body.append("</urlset>")
        return Response("\n".join(body), media_type="application/xml")

    def _sitemap_pages(n: int, cap: int = 0) -> int:
        """How many child files a list of `n` URLs needs. `cap`, when set,
        bounds the total offered; 0 offers all of them."""
        if cap:
            n = min(n, cap)
        return max(1, (n + SITEMAP_PAGE - 1) // SITEMAP_PAGE)

    def _offerable_entries(conn) -> str:
        """The WHERE clause for entries a crawler should be offered.

        WHAT A SITEMAP IS FOR. 94,625 of the 584,660 entries, 16.2%, are
        second readings of a page this edition already holds -- the same
        writ enrolled twice, or two scans of one membrane. They are KEPT,
        because fidelity to the rolls is the point and a duplicate reading
        is evidence; the entry page shows them and says what they are. But
        offering them to a search engine as separate documents is asking it
        to index the same text twice, and a crawler that finds 16% of a
        corpus duplicated learns something untrue about the rest of it.

        TWO MEANINGS OF THE WORD, which is how this survived. The guard
        `a_sitemap_url_has_a_link_pointing_at_it` checks the HTML
        <link rel="canonical"> tag, and every one of these pages has a
        correct one. `entries.is_canonical` is a different thing entirely:
        which reading this edition counts. The first was green throughout.
        """
        return canonical_sql(conn, "e")

    @app.get("/sitemap.xml")
    def sitemap_index():
        conn = get_conn()
        try:
            base = settings.site_base_url
            n_people = conn.execute(
                "SELECT COUNT(*) FROM persons WHERE slug IS NOT NULL").fetchone()[0]
            # NOT web.db.entry_count, which is the corpus's size and stays
            # 584,660: the site says how many readings it holds, and that
            # is a true statement about the rolls. This is the smaller
            # question of how many DOCUMENTS to advertise.
            n_entries = conn.execute(
                f"SELECT COUNT(*) FROM entries e"
                f" WHERE {_offerable_entries(conn)}").fetchone()[0]
            pages = _sitemap_pages(n_people)
            # Entries are paginated for the same reason people are. One file
            # held the first 10,000 of 577,718, ordered by how busy their
            # place was, and a sitemap that offers 1.7% of the corpus is a
            # search engine told the other 98% does not exist.
            epages = _sitemap_pages(n_entries, settings.sitemap_entry_cap)
            # Families are 78,206 surname keys and were listed inside
            # sitemap-core under a LIMIT of 45,000: 33,206 family pages
            # dropped, and the file that dropped them still came to 53,828
            # URLs, over the 50,000 a single sitemap may hold. Their own
            # paginated child fixes both.
            n_fam = conn.execute(
                "SELECT COUNT(DISTINCT surname_key) FROM persons"
                " WHERE surname_key IS NOT NULL AND surname_key <> ''"
            ).fetchone()[0]
            children = ["/sitemap-core.xml", "/sitemap-places.xml",
                        "/sitemap-offices.xml", "/sitemap-tags.xml"]
            children += [f"/sitemap-families-{i}.xml"
                         for i in range(1, _sitemap_pages(n_fam) + 1)]
            children += [f"/sitemap-entries-{i}.xml"
                         for i in range(1, epages + 1)]
            children += [f"/sitemap-people-{i}.xml" for i in range(1, pages + 1)]
            body = ['<?xml version="1.0" encoding="UTF-8"?>',
                    '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
            # LASTMOD ON THE INDEX TOO, not only inside each child.
            #
            # A sitemap index entry carries its own lastmod and a crawler
            # uses it to decide which children are worth re-fetching. Without
            # one, all 26 of these are opaque: Google either pulls every
            # child on every visit -- 982,009 URLs of XML off a laptop -- or
            # leaves them alone and misses a rebuild. Both are bad, and the
            # measured indexing rate is 0.68%, so crawl spent on unchanged
            # sitemaps is crawl not spent on pages.
            #
            # The corpus build date, which is what the children already
            # report and the only date the data supports: every page is
            # generated from that corpus, so they all change together.
            mod = f"<lastmod>{xml_escape(_build_date(conn))}</lastmod>" \
                if _build_date(conn) else ""
            body += [f"<sitemap><loc>{xml_escape(base + c)}</loc>{mod}</sitemap>"
                     for c in children]
            body.append("</sitemapindex>")
            return Response("\n".join(body), media_type="application/xml")
        finally:
            conn.close()

    @app.get("/sitemap-core.xml")
    def sitemap_core():
        conn = get_conn()
        try:
            # Every page type a reader can reach from the nav, the footer or
            # /browse. Ten of these were linked from the site and missing from
            # the sitemap, including the whole county, family and office layers
            # and the two map pages, which is a search engine told they do not
            # exist.
            # /search and /topic are NOT here, and were. robots.txt refuses
            # both, so submitting them asked a search engine to fetch a page
            # we had just told it not to: Search Console reports that as an
            # error against the sitemap, and an error there is read as a
            # statement about the whole file.
            paths = ["/", "/browse", "/kings", "/places", "/counties",
                     "/people", "/people/connections", "/families", "/titles",
                     "/document-types", "/map", "/itinerary", "/network",
                     # /viz is not here: robots now refuses it, for the
                     # reasons given beside that line, and a sitemap that
                     # offers a path robots forbids is the site telling a
                     # crawler two different things.
                     "/help", "/coverage", "/cite", "/about",
                     "/privacy", "/glossary", "/subjects"]
            # The glossary, one page per act. These are the only pages on the
            # site that answer an informational question - every one of the
            # 117 queries this site ranked for over three months was somebody
            # hunting a named person, because there was nothing here to find
            # when somebody asked what a recognisance was.
            paths += [f"/glossary/{c}" for c in sorted(glossary.TERMS)]
            paths.append("/years")
            # One page per year the corpus actually holds. "patent rolls 1327"
            # is how somebody outside this project asks for a year, and there
            # was nothing here to answer it. Only years with an entry are
            # offered: a sitemap that lists a 404 is reported as an error
            # against the whole file.
            paths += [f"/year/{r['year']}" for r in conn.execute(
                "SELECT DISTINCT year FROM entries WHERE year IS NOT NULL"
                " ORDER BY year")]
            # One page per record series: "what are the patent rolls" is the
            # head term this project should own and had no page for. Offered
            # only for series the corpus actually holds an entry from.
            paths += [f"/series/{r['code']}" for r in conn.execute(
                "SELECT rt.code, COUNT(e.id) AS n FROM roll_types rt"
                " LEFT JOIN entries e ON e.roll_type_id = rt.id"
                " GROUP BY rt.id HAVING n > 0 ORDER BY rt.code")]
            # The alphabet that reaches every family. /families is ordered by
            # prominence and stops at 12,000 of 100,204, so these 26 pages
            # are the only route to the other 88,204 - and, because a family
            # page lists its members and 285,369 of 285,423 people belong to
            # a family, the only route to most of the people as well.
            # A letter with no families behind it 404s, so they are offered
            # only where the corpus has one: a sitemap that lists a 404 is
            # reported as an error against the whole file.
            initials = sorted({
                (r["label"] or "")[:1].lower() for r in conn.execute(
                    "SELECT RTRIM((SELECT surname FROM persons p2"
                    "  WHERE p2.surname_key = p.surname_key"
                    "  AND surname IS NOT NULL AND surname <> ''"
                    "  GROUP BY surname ORDER BY SUM(entry_count) DESC"
                    "  LIMIT 1), ' ' || CHAR(39) || '.,') AS label"
                    " FROM persons p WHERE surname_key IS NOT NULL"
                    " AND surname_key <> '' GROUP BY surname_key")})
            paths += [f"/families/{a}" for a in initials if a.isalpha()]
            paths += [f"/king/{r['short_code']}"
                      for r in conn.execute("SELECT short_code FROM monarchs")]
            paths += [f"/volume/{r['volume_code']}"
                      for r in conn.execute("SELECT volume_code FROM volumes")]
            # THROUGH THE FOLD, or this file lists a county that 404s.
            # `Greater London` was carried by four rows and nothing else, all
            # four scanner misreadings of Westminster; folded, the county page
            # no longer exists, and a sitemap is the one place a dead URL is
            # certain to be crawled.
            paths += sorted({f"/county/{slugify(r['c'])}" for r in
                             conn.execute(
                                 "SELECT DISTINCT c FROM (SELECT"
                                 f" {place_county_sql(conn)} AS c"
                                 " FROM locations l WHERE "
                                 + place_canonical_sql(conn) +
                                 ") WHERE c IS NOT NULL AND c <> ''")})
            return _urlset(paths, _build_date(conn))
        finally:
            conn.close()

    @app.get("/sitemap-offices.xml")
    def sitemap_offices():
        conn = get_conn()
        try:
            if not table_exists(conn, "offices"):
                return _urlset([])
            return _urlset([f"/office/{r['slug']}" for r in conn.execute(
                "SELECT DISTINCT o.slug FROM offices o"
                " JOIN office_holders oh ON oh.office_id = o.id"
                " WHERE o.slug IS NOT NULL")], _build_date(conn))
        finally:
            conn.close()

    @app.get("/sitemap-tags.xml")
    def sitemap_tags():
        """The subject pages substantial enough to be worth a crawl.

        All 6,121 taxonomy nodes said "index, follow" and not one of them was
        in any sitemap: the site invited indexing of about four thousand
        stubs and gave a crawler no way to find even the good ones. Only from
        tag.html did anything link to a /tag/ address at all, so the
        taxonomy was reachable only from inside itself.

        The floor is the same twenty entries web/routes/pages.py uses to
        decide the page is not thin, and it has to be, or this would offer
        addresses whose own pages tell a crawler not to file them.

        COUNTED THE WAY THE PAGE COUNTS, over the closure rather than off
        taxonomy.n_entries. The two disagree, and not rarely: sampled at 300
        nodes, five crossed the floor differently, and the cases are not
        small. `writ` records 10 of its own and rolls up 14,453, so the
        column would have left one of the largest subjects on the site out
        of the sitemap; `homicide-pardon` records 3,565 and rolls up 0, so
        the column would have offered a crawler an empty page. A sitemap has
        to promise what the page will actually show.

        One grouped pass over the closure, not a subquery per node.
        """
        conn = get_conn()
        try:
            if not table_exists(conn, "taxonomy"):
                return _urlset([])
            return _urlset(
                [f"/tag/{r['tag_id']}" for r in spine.subjects_that_index(
                    conn, seo_rules.TAG_INDEX_FLOOR)], _build_date(conn))
        finally:
            conn.close()

    def _page_or_404(paths: list[str], page: int, conn):
        """A paginated sitemap page past the end does not exist.

        `/sitemap.xml` advertises eleven entry pages; twelve and ninety
        nine both answered 200 with an empty `<urlset>`, 109 bytes. An
        empty sitemap is an error in Search Console, and a crawler that
        probes past the end gets no signal to stop. This site has
        982,009 URLs discovered against 6,711 indexed, so a wasted
        crawler signal is not free.

        The test is EMPTINESS, not a page count, so it cannot drift away
        from whatever the index decided to advertise. Page 1 is always
        served: `/sitemap-entries.xml` redirects to it and a corpus with
        nothing in it should say so with an empty list rather than a 404.
        """
        if not paths and page > 1:
            raise HTTPException(status_code=404, detail="No such sitemap page.")
        return _urlset(paths, _build_date(conn))

    @app.get("/sitemap-families-{page}.xml")
    def sitemap_families(page: int):
        conn = get_conn()
        try:
            off = (max(1, page) - 1) * SITEMAP_PAGE
            return _page_or_404(
                [f"/family/{r['surname_key']}" for r in conn.execute(
                    "SELECT surname_key FROM persons WHERE surname_key IS NOT"
                    " NULL AND surname_key <> '' GROUP BY surname_key"
                    " ORDER BY surname_key LIMIT ? OFFSET ?",
                    (SITEMAP_PAGE, off))], page, conn)
        finally:
            conn.close()

    @app.get("/sitemap-places.xml")
    def sitemap_places():
        conn = get_conn()
        try:
            # No LIMIT: 2,902 places is a tenth of one file, and a limit here
            # would only ever be a truncation nobody would see.
            # FOLDED PLACES STAY IN. /place/westminister still resolves, still
            # shows its own reading and still says what it is a reading of;
            # that is the difference between this and a merge, and dropping it
            # from the sitemap would be the merge by another route.
            return _urlset([f"/place/{r['slug']}" for r in conn.execute(
                "SELECT slug FROM locations WHERE slug IS NOT NULL")],
                _build_date(conn))
        finally:
            conn.close()

    @app.get("/sitemap-people-{page}.xml")
    def sitemap_people(page: int):
        conn = get_conn()
        try:
            off = (max(1, page) - 1) * SITEMAP_PAGE
            return _urlset([f"/person/{r['slug']}" for r in conn.execute(
                "SELECT slug FROM persons WHERE slug IS NOT NULL"
                " ORDER BY id LIMIT ? OFFSET ?", (SITEMAP_PAGE, off))],
                _build_date(conn))
        finally:
            conn.close()

    @app.get("/sitemap-entries-{page}.xml")
    def sitemap_entries(page: int):
        conn = get_conn()
        try:
            off = (max(1, page) - 1) * SITEMAP_PAGE
            n = SITEMAP_PAGE
            if settings.sitemap_entry_cap:
                n = max(0, min(n, settings.sitemap_entry_cap - off))
            # By id, which is the primary key: the old ordering sorted all
            # 577,718 rows by their place's popularity to choose a best
            # 10,000, and now that every entry is offered there is nothing
            # left to choose. An index walk also keeps this page cheap on a
            # box already serving the corpus.
            return _page_or_404(
                [f"/entry/{r['slug']}" for r in conn.execute(
                    f"SELECT e.slug FROM entries e"
                    f" WHERE {_offerable_entries(conn)}"
                    " ORDER BY e.id LIMIT ? OFFSET ?",
                    (n, off))], page, conn)
        finally:
            conn.close()

    @app.get("/sitemap-entries.xml")
    def sitemap_entries_legacy():
        """The single-file address search engines already hold. Kept so a
        crawler that fetched it before does not meet a 404."""
        return RedirectResponse("/sitemap-entries-1.xml", status_code=301)

    # THE SNAPSHOT THIS CHECK ANSWERS FROM, taken once at startup.
    #
    # Read at every request until 28 October 2026, which made the liveness
    # check the least live route on the site: it was a sync `def`, so
    # Starlette ran it in the threadpool, where it queued behind every page
    # build ahead of it, and then it opened the corpus. Asked over
    # 127.0.0.1 while a scrape saturated the box it timed out at 25
    # seconds -- so nothing, here or outside, could tell a busy origin from
    # a dead one, and the owner found every outage before any check did.
    #
    # A snapshot is not a staleness risk here, it is the opposite: both
    # scripts/deploy.sh and scripts/ship_corpus.sh `systemctl restart` the
    # unit, so no process can outlive the corpus it opened. If that ever
    # stops being true, this goes stale loudly rather than silently --
    # entry_count would disagree with /coverage, which counts at load.
    _snapshot: dict = {"corpus_read": False}
    try:
        _c = get_conn()
        try:
            _m = site_meta(_c)
            _snapshot = {"corpus_read": True,
                         "entry_count": _m["entry_count"],
                         "build_date": _m["build_date"],
                         "fixture": _m["is_fixture"]}
        finally:
            _c.close()
    except Exception:  # a process that cannot read the corpus is still alive
        pass           # and must still be able to say so
    _snapshot["code"] = code_revision()

    @app.get("/healthz")
    async def healthz():
        """Liveness that cannot queue, and enough identity to compare origins.

        `async`, so it runs on the event loop and never asks the threadpool
        for a slot. This is the one route that must answer while the site is
        too busy to serve anything else -- see web/app.py's
        shed_rather_than_queue, which exempts it for that reason.

        `code` is the half this endpoint was missing. Three connectors are
        registered on the `rolls-demo` tunnel and Cloudflare picks one per
        request, so the two origins can serve DIFFERENT CODE to alternate
        readers. entry_count and build_date describe the corpus, and both
        machines can carry the identical corpus while running builds a month
        apart: on 22 September 2026 fourteen healthz samples were
        byte-identical and proved nothing about the code. See
        web/revision.py and `scripts/deploy.sh --check-origins`."""
        return JSONResponse({"status": "ok", **_snapshot})

