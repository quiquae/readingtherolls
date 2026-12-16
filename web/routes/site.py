"""The site's own pages: the front door, /browse and /coverage, and the
holdings summary they share (every figure the one /coverage prints). Handler
bodies moved out of create_app unchanged.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse

from etl.db import named_person_sql, volume_language_sql
from etl.canonical import canonical_sql, place_canonical_sql
from .. import coverage as coveragelib, seo, spine
from ..people import entry_count
from ..config import SITE_NAME
from ..db import memo_whole_corpus
from ..featured import card as featured_card


def register(app, ctx) -> None:
    """Attach the site routes."""
    get_conn = ctx.get_conn
    render = ctx.render
    site_meta = ctx.site_meta
    _coverage_facts = ctx.coverage_facts
    _random_readable_entry = ctx.random_readable_entry
    search_url = ctx.search_url
    settings = ctx.settings

    # ---------- home ----------------------------------------------------------

    def _languages(conn: sqlite3.Connection) -> dict:
        """{language: (volumes, counted entries)} for the volumes that print
        the Latin of the roll. The front page said "Twenty-three volumes,
        75,330 entries" in a sentence typed on 25 September, of a corpus that
        now holds 21 Latin volumes and 2 mixed, 68,801 counted entries in the
        Latin ones; counted here, it cannot go stale."""
        if "language" not in {r[1] for r in conn.execute(
                "PRAGMA table_info(volumes)")}:
            return {}

        def compute():
            return {lang: [n_vol, n_ent] for lang, n_vol, n_ent in conn.execute(
                "SELECT v.language, COUNT(DISTINCT v.id), COUNT(e.id)"
                "  FROM volumes v LEFT JOIN entries e ON e.volume_id = v.id"
                f"   AND {canonical_sql(conn, 'e')}"
                " WHERE v.language IN ('latin', 'mixed') GROUP BY v.language")}
        return memo_whole_corpus(conn, ("home_languages",), compute)

    def _holdings(conn: sqlite3.Connection) -> dict:
        """What the corpus holds and what it does not, for the front page.

        Every figure is the one /coverage prints, taken from the same count
        (_coverage_facts), so the summary and the full page cannot disagree.
        Nothing here is a limit dressed as a total: the series list is every
        series, and the gap figures are sums over all of them.
        """
        try:
            cov = _coverage_facts(conn)
        except sqlite3.Error:
            return {}          # a corpus too minimal to count says nothing
        series = [{
            "code": s["code"], "name": s["name"], "entries": s["entries"],
            "volumes": s["volumes"], "y0": s["y0"], "y1": s["y1"],
            "years_held": s["years_held"], "years_span": s["years_span"],
            # the years, not the volumes: a year with nothing in it is what a
            # reader who searched 1345 and found nothing actually ran into
            "years_missing": s["years_span"] - s["years_held"],
            "url": search_url({"roll": s["code"]}),
        } for s in cov["series"]]
        reign_entries: dict = {}
        for s in cov["series"]:
            for r in s["reigns"]:
                if r["code"]:
                    reign_entries[r["code"]] = \
                        reign_entries.get(r["code"], 0) + r["entries"]
        return {
            "series": series,
            "volumes": cov["volumes"],
            "entries": cov["entries"],
            # what is NOT here, in the shapes it comes in
            "not_here": cov["not_here"],          # published volumes we lack
            "years_missing": sum(s["years_missing"] for s in series),
            # the denominator the missing years are a share of, so the figure
            # cannot be misread as a count of calendar years
            "years_span": sum(s["years_span"] for s in series),
            # counted, never asserted: "every series has gaps" is true of this
            # corpus and need not be true of the next one
            "series_with_gaps": sum(1 for s in series if s["years_missing"]),
            "undated": cov["undated"],            # dates too damaged to place
            "elsewhere": [e["name"] for e in cov["elsewhere"]],
            "has_inventory": cov["has_inventory"],
            "languages": _languages(conn),
            # Entries per reign, so the home page's list of reigns can say how
            # much is behind each door instead of offering thirteen identical
            # ones. Summed out of the same cached count as everything else
            # here, so it costs no query of its own.
            "reign_entries": reign_entries,
        }

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        conn = get_conn()
        try:
            kings = conn.execute(
                "SELECT short_code, name, reign_start, reign_end FROM monarchs "
                "ORDER BY reign_start").fetchall()
            # editor-curated "featured entry" (Fine-of-the-Month style): read a
            # small JSON file the owner edits; resolve the entry for date/place.
            # Dormant unless featured.json has "live": true, until then the slot
            # shows a random entry (a quick "stumble through the rolls" instead).
            featured = None
            try:
                fp = Path(settings.db_path).parent / "featured.json"
                with open(fp, encoding="utf-8") as fh:
                    fc = json.load(fh)
                if fc.get("live") and fc.get("slug"):
                    er = conn.execute(
                        "SELECT slug, entry_date, raw_location_text,"
                        " substr(entry_text,1,200) AS preview FROM entries"
                        " WHERE slug = ?", (fc["slug"],)).fetchone()
                    if er:
                        featured = {**fc, "entry_date": er["entry_date"],
                                    "place": er["raw_location_text"],
                                    "preview": er["preview"]}
            except (OSError, ValueError):
                featured = None
            if featured is None:
                # shaped by web.featured.card, the same function
                # /api/random uses, so the page and the button cannot
                # disagree about what a featured entry looks like
                featured = featured_card(_random_readable_entry(conn))
            return render(request, "index.html", {
                "_conn": conn,
                "kings": kings,
                "featured": featured,
                "holdings": _holdings(conn),
                "page_title": None,
                "jsonld": seo.website_jsonld(
                    settings.site_base_url, SITE_NAME,
                    "A free scholarly search and analysis layer over the"
                    " calendared records of medieval England: the Patent,"
                    " Close and Fine Rolls and more, machine-read from"
                    " public-domain scans of the printed calendars.",
                    site_meta(conn)),
            })
        finally:
            conn.close()

    # ---------- browse / dimension pages --------------------------------------

    @app.get("/browse", response_class=HTMLResponse)
    def browse(request: Request):
        conn = get_conn()
        try:
            counts = {
                "kings": conn.execute("SELECT COUNT(*) AS n FROM monarchs").fetchone()["n"],
                # The SAME count /places prints, folded the same way, for the
                # same reason the people count beneath it is filtered: a card
                # that promises more than the page it opens onto is a card
                # that lies.
                "places": conn.execute(
                    "SELECT COUNT(*) AS n FROM locations l WHERE "
                    + place_canonical_sql(conn)).fetchone()["n"],
                # The SAME count /people prints, filtered the same way. The
                # raw persons total is 285,423 and the page the card links to
                # says 285,348, so the card promised 75 people that were not
                # there when the reader arrived.
                "people": conn.execute(
                    "SELECT COUNT(*) AS n FROM persons WHERE "
                    + named_person_sql(conn, "")).fetchone()["n"],
                "people_recurring": conn.execute(
                    "SELECT COUNT(*) AS n FROM persons WHERE entry_count >= 2"
                    " AND " + named_person_sql(conn, "")).fetchone()["n"],
                "volumes": conn.execute("SELECT COUNT(*) AS n FROM volumes").fetchone()["n"],
                # The map and the itinerary moved off the masthead and onto
                # this page, so like every other card here they say how big the
                # thing behind them is rather than promising an unsized tool.
                # What /map actually DRAWS, which is what this card opens
                # onto. Counting every row with a latitude promised 736 and
                # the map showed 729: mapped_places drops the seven whose
                # gazetteer match is disputed.
                "mapped": conn.execute(
                    "SELECT COUNT(*) AS n FROM locations l"
                    " WHERE latitude IS NOT NULL AND longitude IS NOT NULL"
                    " AND geocoding_source IS NOT 'os_gazetteer_disputed'"
                    " AND " + place_canonical_sql(conn)
                ).fetchone()["n"],
            }
            # A DOOR HAS TO OPEN ONTO SOMETHING.
            #
            # Every link on this page pointed at another index: /people,
            # /places, /families, /kings, /titles. It was a directory of
            # directories - a table of contents for a table of contents -
            # and not one link on it reached an entry, a person, a place or
            # a volume. The most-linked page on the site voted for nothing.
            #
            # That is why it matters. Search Console reports 971,054 URLs
            # "Discovered - currently not indexed": a sitemap is a hint and
            # an internal link is a vote, and a crawler arriving here found
            # no evidence that the corpus contained anything at all. These
            # are the pages a reader should be offered first anyway, so the
            # crawl fix and the reading fix are the same edit.
            #
            # Named by the corpus, not chosen by hand: the best-attested
            # people and the busiest places, which is what "where should I
            # start" actually means here. surname_key is required so the
            # bare-forename buckets (every "John" pooled into one) stay out,
            # the same rule /people uses.
            start_people = [dict(r) for r in conn.execute(
                "SELECT id, slug, display_name, canonical_name, entry_count"
                " FROM persons"
                " WHERE slug IS NOT NULL AND surname_key IS NOT NULL"
                " AND surname_key <> ''"
                " ORDER BY entry_count DESC, canonical_name LIMIT 12"
            ).fetchall()]
            # Each printed as their own page prints them: the entries it can
            # list, and the years of those (spine.own_years). The stored
            # entry_count and date_min/date_max can count second readings and
            # reach past every entry; they only rank the twelve.
            for p in start_people:
                p["entry_count"] = entry_count(conn, p["id"])
                p["y0"], p["y1"] = spine.own_years(conn, p["id"])
            start_places = conn.execute(
                "SELECT l.slug, l.canonical_name, l.county, l.entry_count"
                " FROM locations l WHERE l.slug IS NOT NULL AND "
                + place_canonical_sql(conn) +
                " ORDER BY l.entry_count DESC, l.canonical_name LIMIT 12"
            ).fetchall()
            # The printed volumes, which are the one hub that now lists its
            # own entries a page at a time: 183 of them standing in front of
            # 584,660 entry pages that had no internal link anywhere.
            start_volumes = conn.execute(
                "SELECT v.volume_code, v.title, rt.name AS roll_name, "
                + volume_language_sql(conn, "v") +
                " FROM volumes v JOIN roll_types rt ON rt.id = v.roll_type_id"
                " ORDER BY rt.name, v.ord, v.volume_code").fetchall()
            return render(request, "browse.html", {
                "_conn": conn, "counts": counts,
                "start_people": start_people, "start_places": start_places,
                "start_volumes": start_volumes,
                # the same cached count the home page and /coverage read, so
                # the card describing coverage carries real figures
                "holdings": _holdings(conn), "page_title": "Browse",
                "meta_description": "Browse the rolls by king, place, person "
                                    "or volume."})
        finally:
            conn.close()

    # ---------- the reader's own page -----------------------------------------

    @app.get("/desk", response_class=HTMLResponse)
    def desk(request: Request):
        """The reader's trail and their searches, which this server has never
        seen.

        Every other page on the site is about the archive. This one is about
        the reader, and it is the only page whose content the server cannot
        render: the trail, the searches and the fold states all live in the
        reader's own browser (web/static/js/desk.js) and are never sent here.
        So this handler serves the empty state and the explanation, and the
        page is complete with scripting switched off.

        `thin` because there is nothing here to index: the served page is the
        same for every reader and says nothing about the corpus. Links are
        still followed, so the pages it points at lose nothing."""
        return render(request, "desk.html", {
            "page_title": "Your desk",
            "thin": True,
            "meta_description": "The records you have been reading and the "
                                "searches you have run, kept by your own "
                                "browser and never sent to this site."})

    @app.get("/coverage", response_class=HTMLResponse)
    def coverage_page(request: Request):
        """The whole corpus at once: every series, the reigns it runs through,
        the years it holds, and the published volumes that are not here.

        Counted from the corpus, never stored: a stored figure would go on
        saying 1216 to 1489 long after the next volume moved the boundary. The
        count is cached against the corpus FILE (_coverage_facts), so a new
        corpus recounts and nothing else does."""
        conn = get_conn()
        try:
            cov = _coverage_facts(conn)
            return render(request, "coverage.html", {
                # The totals the front page used to print ("152 years with no
                # entry ... All 8 series have gaps in them"), summed over every
                # series rather than stated per series. This page is now the
                # only home for that question, so it needs the summary the
                # front page was carrying as well as the detail it always had.
                # Same figures, same _coverage_facts, one count.
                "holdings": _holdings(conn),
                "cov": cov, "states": coveragelib.STATES,
                "page_title": "What is here, and what is not",
                "meta_description": "Which record series this corpus holds,"
                " reign by reign: the volumes read, the years they cover, the"
                " years they do not, and the published volumes still missing.",
                # THE CORPUS AS A DATASET, on the page that states its extent.
                #
                # The home page has carried a Dataset record on its own, which
                # made the claim in the place with the least evidence for it.
                # This page is the table of holdings and gaps, so a machine
                # reading the record can see what it describes. Dataset is
                # also what Google Dataset Search indexes, which is a
                # discovery channel for a scholarly corpus that this site was
                # using on exactly one URL.
                "jsonld": [
                    seo.corpus_dataset_jsonld(
                        settings.site_base_url, site_meta(conn),
                        n_volumes=(_holdings(conn) or {}).get("volumes") or 0,
                        n_people=conn.execute(
                            "SELECT COUNT(*) FROM persons"
                            " WHERE slug IS NOT NULL").fetchone()[0],
                        n_places=conn.execute(
                            "SELECT COUNT(*) FROM locations l"
                            " WHERE l.slug IS NOT NULL AND "
                            + place_canonical_sql(conn)).fetchone()[0]),
                    seo.breadcrumb_jsonld(settings.site_base_url, (
                        ("Browse", "/browse"),
                        ("What is here, and what is not", "/coverage"))),
                ]})
        finally:
            conn.close()
