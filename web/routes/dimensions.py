"""The dimension pages: titles, offices, kings and reigns, places and counties,
volumes and document types. The county and place pages read the movement
network the geo router publishes. Handler bodies moved out of create_app
unchanged.
"""
from __future__ import annotations

import re
from urllib.parse import urlencode

from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from etl import iiif, itemtypes
from etl.iiif import SCAN_READ as SCAN_READ_SOURCES
from etl.canonical import (canonical_sql, folded_county_moves,
                           place_canonical_sql, place_county_sql,
                           place_entries_sql, place_join_sql)
from etl.db import table_exists
from etl.textnorm import slugify
from etl.urls import ia_details, ia_download

from ..config import index_name
from .. import (analytics, citations, coverage as coveragelib,
                houses as houseslib, querylex, searchlib, seo, spine)
from ..db import memo_whole_corpus
from ..hands import volume_hands
from ..people import name_without_collision
from ..offices import office_merges
from ..constants import RECORD_GUIDES, RECORD_SERIES, TYPE_LABELS
from ..context import _safe_json
from ..db import entry_count, row_get
from ..entries import ocr_cols_sql
from ..offices import _score_titles, _SINGLE_HOLDER_OFFICES
from ..places import _county_boundary, _settled_here, _variants
from ..textfmt import sentence_case, volume_title


def register(app, ctx) -> None:
    """Attach the dimensions routes."""
    get_conn = ctx.get_conn
    render = ctx.render
    search_url = ctx.search_url
    cite_page_as = ctx.cite_page_as
    settings = ctx.settings
    movement_network = ctx.movement_network

    @app.get("/titles", response_class=HTMLResponse)
    def titles_page(request: Request, q: str = "", mode: str = "words",
                    page: int = 1):
        """Index of the major one-holder-at-a-time offices (Earl of X, Sheriff
        of Y, Bishop of Z), each with the people the rolls record holding it.
        Excludes many-holder roles (canon, knight, clerk).

        `mode` controls match precision, in the site's one vocabulary for it
        (querylex.MODE_LABELS): 'terms' (default, every query word must
        prefix-match a word in the office), 'exact' (substring only) or 'fuzzy'
        (tolerant of misspellings). This page used to call the first of those
        'words' and label it differently from /search, which is two wordings
        for one idea; 'words' is still accepted so old links keep working."""
        q = (q or "").strip()[:80]
        mode = {"words": "terms"}.get(mode, mode)
        mode = mode if mode in ("terms", "exact", "fuzzy") else "terms"
        conn = get_conn()
        try:
            if not table_exists(conn, "offices"):
                return render(request, "dim_titles.html", {
                    "items": [], "q": q, "mode": mode, "total": 0,
                    "mode_labels": {k: v for k, v
                                    in querylex.MODE_LABELS.items()
                                    if k in ("terms", "exact", "fuzzy")},
                    "mode_label": querylex.MODE_LABELS.get(mode, mode),
                    "page_title": index_name("titles")})
            # The office layer (etl.offices) is the one place that knows who
            # held what and when. This page used to re-derive its own list from
            # the persons.titles strings, which is why "sheriff of Salop" could
            # be a real office page with 23 holders and still return nothing
            # here.
            # Counted from the holders themselves, not from offices.holder_count.
            # That stored number disagrees with the people this page can
            # actually name for 633 of the 6,111 offices, and for 224 of them
            # it claims holders where the corpus records none: fifty such
            # offices used to print here as a title with nobody under it, which
            # is exactly the row a reader cannot get back to a source from.
            rows = conn.execute(
                "SELECT o.slug AS slug, o.canonical_name AS canonical_name,"
                " o.title AS title, COUNT(*) AS holder_count FROM offices o"
                " JOIN office_holders oh ON oh.office_id = o.id"
                " JOIN persons p ON p.id = oh.person_id"
                " GROUP BY o.id").fetchall()
            items = []
            for r in rows:
                name = r["canonical_name"] or ""
                if (r["title"] or "").lower() not in _SINGLE_HOLDER_OFFICES:
                    continue
                if " of " not in name.lower():
                    continue          # a bare "sheriff" names no post
                items.append({"title": name, "slug": r["slug"],
                              "n": r["holder_count"] or 0, "holders": []})
            if q:
                items = _score_titles(items, q, mode)
            else:
                # MOST HELD FIRST. "i asked for there to be the titles &
                # offices sorted by 'popularity' not alphabetical" -- asked
                # long before it reached this hub: the person page was sorted
                # and this, the directory itself, stayed alphabetical. Name
                # ties break alphabetically so equal offices keep a stable
                # order.
                items.sort(key=lambda it: (-it["n"], it["title"].lower()))
            total = len(items)
            # One page of offices, and holders for every office ON it. Sixty
            # offices used to get their holders and the other 1,491 were
            # printed anyway, as a bare title over a holder count with nobody
            # under it and no way to reach the rest of the list.
            per_page = 60
            pages = max(1, (total + per_page - 1) // per_page)
            page = min(max(1, page), pages)
            items = items[(page - 1) * per_page: page * per_page]
            for it in items:
                # NAMED APART HERE TOO. /titles printed "John de Warenna"
                # twice in one line under Earl of Surrey; the single-office
                # page had been fixed and its index had not, because the two
                # build their holder lists from different queries.
                it["holders"] = name_without_collision([
                    {"slug": h["slug"],
                     "display_name": h["display_name"],
                     "canonical_name": h["canonical_name"],
                     "n": h["entry_count"] or 0}
                    for h in conn.execute(
                        "SELECT p.slug, p.display_name, p.canonical_name,"
                        " (SELECT COUNT(*) FROM office_holder_entries ohe WHERE ohe.person_id = oh.person_id AND ohe.office_id = oh.office_id) AS entry_count FROM office_holders oh"
                        " JOIN persons p ON p.id = oh.person_id"
                        " JOIN offices o ON o.id = oh.office_id"
                        " WHERE o.slug = ? ORDER BY oh.entry_count DESC LIMIT 6",
                        (it["slug"],))])
            # A query that finds nothing should say what it looked in and offer
            # the way on, rather than leaving a blank page.
            near = []
            if q and not items:
                near = _score_titles(
                    [{"title": (r["canonical_name"] or ""), "slug": r["slug"],
                      "n": r["holder_count"] or 0, "holders": []}
                     for r in rows], q, "fuzzy")[:8]
            return render(request, "dim_titles.html", {
                "items": items, "q": q, "mode": mode, "total": total,
                # the subset of the site's one precision vocabulary that this
                # page can honour, so /search and /titles offer one wording
                "mode_labels": {k: v for k, v in querylex.MODE_LABELS.items()
                                if k in ("terms", "exact", "fuzzy")},
                "mode_label": querylex.MODE_LABELS.get(mode, mode),
                "near": near, "page": page, "pages": pages,
                "first_shown": (page - 1) * per_page + 1,
                "page_url": lambda n: "/titles?" + urlencode(
                    {k: v for k, v in
                     (("q", q), ("mode", mode if mode != "terms" else ""),
                      ("page", n if n > 1 else "")) if v}),
                "search_url": search_url({"q": q}) if q else None,
                "page_title": index_name("titles"),
                "meta_description": "Major medieval offices (earls, sheriffs, "
                                    "bishops…) and who held them in the rolls."})
        finally:
            conn.close()

    # A ROSTER IS DRAWN A PAGE AT A TIME, and the page is deliberately not
    # settings.page_size. 7,739 people are recorded as "clerk"; at 20 a page
    # that is 387 pages, past the max_page of 200 that bounds how deep a bot
    # may walk a search, and clamping there would have made 3,739 of them
    # unreachable without saying so. This route clamps to the real number of
    # pages instead, which is a fact about the office rather than a ceiling,
    # so every holder stays reachable however the corpus grows.
    OFFICE_ROSTER_PAGE = 100

    @app.get("/office/{slug}", response_class=HTMLResponse)
    def office_page(request: Request, slug: str, page: int = 1,
                    holder: str = ""):
        """One office (e.g. dean of Lincoln) and the succession of people the rolls
        record holding it, earliest first, a fasti. Holder rows are still
        name-match: same-named individuals are not yet separated (person-splitting),
        so the page says so rather than overstating a clean succession."""
        conn = get_conn()
        try:
            has = table_exists(conn, 'offices')
            off = conn.execute("SELECT * FROM offices WHERE slug = ?",
                               (slug,)).fetchone() if has else None
            if not off:
                raise HTTPException(status_code=404, detail="Unknown office.")
            # ONE OFFICE, HOWEVER THE SCAN SPELT IT, AND ONE COUNT.
            #
            # This roster asked for `oh.office_id = <this one>` and counted
            # without etl.canonical, and the chip that links here does
            # neither: it is built from analytics.fold_offices over the whole
            # office FAMILY and counts the canonical entries. So the chip on
            # /person/hugh-le-despenser said 176 and the row it deep-links on
            # /office/earl-of-winchester said 236 -- of which 61 were second
            # readings of the same writ and 2 were enrolled under "Earl of
            # Win", a line that broke mid-name.
            #
            # Both halves come from the same two helpers the chip uses, so the
            # two numbers are now one measurement.
            fam = analytics.office_family(conn, office_merges(), slug) \
                or [off["id"]]
            _q = ",".join("?" * len(fam))
            holders = [dict(h) for h in conn.execute(
                "SELECT p.id AS person_id, p.slug, p.display_name, p.canonical_name,"
                " MIN(oh.first_date) AS first_date, MAX(oh.last_date) AS last_date,"
                " (SELECT COUNT(DISTINCT ep.entry_id) FROM entry_persons ep"
                "   JOIN entries e ON e.id = ep.entry_id"
                "   WHERE ep.person_id = oh.person_id"
                "     AND ep.entry_id IN (SELECT entry_id FROM office_holder_entries"
                f"       WHERE office_id IN ({_q}) AND person_id = oh.person_id)"
                f"     AND {canonical_sql(conn, 'e')})"
                " AS entry_count FROM office_holders oh"
                f" JOIN persons p ON p.id = oh.person_id WHERE oh.office_id IN ({_q})"
                " GROUP BY p.id"
                " ORDER BY first_date IS NULL, first_date, last_date, p.canonical_name",
                (*fam, *fam)).fetchall()]
            # A date outside every reign the corpus holds is a misread numeral
            # on one entry, and printing it made a machine's slip into a claim
            # about a man: "Justice of North Wales, 1025 to 1330".
            _span = analytics.reign_span(conn)
            for h in holders:
                h["first_date"], h["last_date"], h["unread_ends"] = \
                    analytics.readable_span(h["first_date"], h["last_date"], _span)
            holders.sort(key=lambda h: (h["first_date"] is None,
                                        h["first_date"] or "",
                                        h["last_date"] or "",
                                        h["canonical_name"] or ""))
            # TWO HOLDERS MUST NOT READ ALIKE ON ONE ROSTER. This page printed
            # "Gregory de Rokesle" at 1273 to 1285 and again at 1280, which is
            # not one man listed twice: the second is gregory-de-rokeley, whose
            # own record is named Rokeley and whose surname key folds to the
            # same `roksl`. See web.people.name_without_collision.
            name_without_collision(holders)
            # For a focused office (e.g. bailiff of Woodstock) show the ACTUAL roll
            # entries the extractor tied to each holder, read from the precise
            # office_holder_entries junction (built by etl.offices from titles_in), so
            # the succession is auditable against the text, not a loose keyword match.
            # Skipped for the huge generic offices (clerk, parson…) and for a DB whose
            # offices were built before the junction existed.
            has_ohe = table_exists(conn, 'office_holder_entries')
            if has_ohe and 0 < (off["holder_count"] or 0) <= 60:
                for h in holders:
                    h["entries"] = [dict(x) for x in conn.execute(
                        "SELECT e.slug, substr(e.entry_date,1,10) AS d, e.entry_text"
                        " FROM office_holder_entries ohe JOIN entries e ON e.id = ohe.entry_id"
                        " WHERE ohe.office_id = ? AND ohe.person_id = ?"
                        " ORDER BY e.entry_date IS NULL, e.entry_date LIMIT 8",
                        (off["id"], h["person_id"])).fetchall()]
            place = None
            if off["of_place"]:
                place = conn.execute(
                    "SELECT slug, canonical_name FROM locations"
                    " WHERE canonical_name = ? COLLATE NOCASE", (off["of_place"],)).fetchone()
            cite = cite_page_as(conn, off["canonical_name"], f"/office/{slug}")
            # THE ENTRIES THAT NAME THE OFFICE, with a holder or without one.
            # An entry's words link here (web.inline), and the roster ties an
            # entry to a named holder only: /office/prior-of-dunstaple listed
            # 4 of the 51 counted entries naming it. Counted by the search's own
            # fragment, so the link below opens on the same number.
            named, named_total = [], 0
            if all(table_exists(conn, t) for t in ("entry_title_holders",
                                                   "office_grants")):
                _named = (f"e.id IN ({searchlib.office_entries_sql()})"
                          f" AND {canonical_sql(conn, 'e')}")
                named_total = conn.execute(
                    f"SELECT COUNT(*) FROM entries e WHERE {_named}",
                    (slug, slug)).fetchone()[0]
                named = [dict(x) for x in conn.execute(
                    "SELECT e.slug, substr(e.entry_date,1,10) AS d, e.entry_text"
                    f" FROM entries e WHERE {_named}"
                    " ORDER BY e.entry_date IS NULL, e.entry_date LIMIT 10",
                    (slug, slug)).fetchall()]
            # The page prints ONE succession, not a dated roster and then a
            # linked list of the same holders with the same years and the same
            # counts in them. The roster's own row link went to an anchor on
            # the list three inches below it, which is as plainly "the same
            # thing twice" as this site has ever got. What the roster carried
            # and the list did not is the overlap, so that is measured here and
            # printed on the row it belongs to, in words.
            overlap = analytics.mark_overlaps(holders)
            # EVERY DERIVED FACT IS STILL OVER THE WHOLE ROSTER. The overlap
            # above, the count below, the span in the title and the number in
            # the description all describe the office, not the slice of it
            # this request happens to draw; computing any of them from the
            # slice would put a page number into a sentence about a man's
            # career. Only the rows are bounded, and the pager reaches the
            # rest: /office/clerk was 2,069,618 bytes of HTML in one response.
            held = len(holders)
            pages = max(1, -(-held // OFFICE_ROSTER_PAGE))
            # A DEEP LINK MUST LAND ON ITS ROW. The Offices held chip on a
            # person page links /office/<slug>#h-<person>, and this roster is
            # drawn a hundred at a time, so for an office with 6,612 holders
            # the anchor was on page 67 and the reader arrived at page 1 with
            # nothing to see. Percy's Knight chip did exactly that.
            #
            # The full ordering is already in hand here, so the page that
            # holds the row is found rather than guessed at by the caller.
            if holder:
                for i, h in enumerate(holders):
                    if h.get("slug") == holder:
                        page = i // OFFICE_ROSTER_PAGE + 1
                        break
            page = max(1, min(page, pages))
            shown = holders[(page - 1) * OFFICE_ROSTER_PAGE:
                            page * OFFICE_ROSTER_PAGE]
            return render(request, "dim_office.html", {
                # the trail the page's crumbs draw, for a search result's
                # breadcrumb (SEO audit item 20)
                "jsonld": [seo.breadcrumb_jsonld(settings.site_base_url, (
                    ("People", "/people"), ("Titles and offices", "/titles"),
                    (sentence_case(off["canonical_name"] or "Office"),
                     f"/office/{slug}")))],
                "report_slug": slug, "overlap": overlap,
                "holders_total": held, "page": page, "pages": pages,
                "_conn": conn, "office": off, "holders": shown, "place": place,
                "named": named, "named_total": named_total,
                # str.title() writes "Earl Of Gloucester", which the editors
                # never do and the page heading never did: the office name is
                # already stored the way a headword is written (etl.indexnames
                # .heading_case), so it only needs its first letter assured.
                "cite": cite,
                # The years the succession actually covers, off the roster the
                # page prints, and only where the roster carries dates. Said
                # "the Patent and Close Rolls" before, on a corpus that also
                # holds fine rolls, inquisitions and papal registers.
                "page_title": seo.span_title(
                    sentence_case(off["canonical_name"] or "Office"),
                    min((h["first_date"] for h in holders if h["first_date"]),
                        default=None),
                    max((h["last_date"] for h in holders if h["last_date"]),
                        default=None)),
                "meta_description": (
                    f"{seo.count_of(held, 'person', 'people')} the calendared "
                    f"rolls of medieval England record as "
                    f"{off['canonical_name']}, earliest first, with the years "
                    f"and the entries behind each.")})
        finally:
            conn.close()

    def _largest_group(acts) -> str:
        """The year's largest group of entries by act, as a sentence."""
        if not acts:
            return "."
        kind, n = acts[0]["primary_type"], acts[0]["n"]
        if kind == "other" or kind not in TYPE_LABELS:
            return f". The largest group, {n:,}, is not yet classified by act."
        if kind == "latin":
            return f". The largest group, {n:,}, is Latin not yet classified by act."
        return f". The commonest act is the {TYPE_LABELS[kind].lower()} ({n:,})."

    def _kings_facts(conn) -> dict:
        """Every reign, its entry count, and the two comparison series.

        Three GROUP BYs over every entry in the corpus, for a page that is
        the same for every reader and changes only when the corpus is
        replaced. Memoised against the corpus file, so a rebuild still
        shows new numbers on the next request.
        """
        # THE ENTRIES THIS EDITION COUNTS, not every row that mentions
        # the reign. Without this, Edward III's page said 194,394 where
        # the edition holds 142,071 of his: 52,323 of the difference are
        # second readings of a page already held, or the publisher's
        # matter and index pages entry_text_class rules out. The place
        # pages have always been right because they go through searchlib,
        # which applies this; the kings were counted by hand and nothing
        # compared the two. LEFT JOIN, so a reign with nothing keeps 0.
        rows = [dict(r) for r in conn.execute(
            "SELECT m.short_code, m.name, m.reign_start, m.reign_end,"
            " COUNT(e.id) AS n FROM monarchs m"
            f" LEFT JOIN entries e ON e.monarch_id = m.id"
            f"   AND {canonical_sql(conn, 'e')}"
            " GROUP BY m.id ORDER BY m.reign_start")]
        # comparison data: documents per year coloured by reign, and the
        # act-type mix (as a share) for each reign
        year_reign = conn.execute(
            "SELECT m.short_code AS code, e.year AS year, COUNT(*) AS n"
            " FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
            f" WHERE e.year IS NOT NULL AND {canonical_sql(conn, 'e')}"
            " GROUP BY m.id, e.year"
            " ORDER BY e.year").fetchall()
        act_reign = conn.execute(
            "SELECT m.short_code AS code, e.primary_type AS t, COUNT(*) AS n"
            " FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
            f" WHERE e.primary_type IS NOT NULL AND {canonical_sql(conn, 'e')}"
            " GROUP BY m.id, e.primary_type"
            ).fetchall()
        return {
            "rows": rows,
            "cmp": {
                # No colours here: the page takes them from the palette.
                "reigns": [{"code": r["short_code"], "name": r["name"]}
                           for r in rows],
                "year_reign": [{"code": r["code"], "year": r["year"],
                                "n": r["n"]} for r in year_reign],
                "act_reign": [{"code": r["code"],
                               "label": TYPE_LABELS.get(r["t"], r["t"]),
                               "n": r["n"]} for r in act_reign]}}

    @app.get("/kings", response_class=HTMLResponse)
    def kings_page(request: Request):
        conn = get_conn()
        try:
            facts = memo_whole_corpus(conn, ("kings",),
                                      lambda: _kings_facts(conn))
            return render(request, "dim_kings.html", {
                "_conn": conn, "rows": facts["rows"],
                "cmp_json": _safe_json(facts["cmp"]),
                "page_title": index_name("kings"),
                "meta_description": "Each reign the calendared rolls of "
                                    "medieval England cover, with its entries "
                                    "and the volumes read for it."})
        finally:
            conn.close()

    @app.get("/king/{code}", response_class=HTMLResponse)
    def king_page(request: Request, code: str):
        conn = get_conn()
        try:
            m = conn.execute("SELECT * FROM monarchs WHERE short_code = ?",
                             (code,)).fetchone()
            if not m:
                raise HTTPException(status_code=404, detail="Unknown king.")
            facts = memo_whole_corpus(conn, ("king", code),
                                      lambda: _king_facts(conn, m))
            vols = facts["vols"]
            n, n_other = facts["n"], facts["n_other"]
            per_year = facts["per_year"]
            top_places, top_counties = facts["top_places"], facts["top_counties"]
            county_count, vol_counts = facts["county_count"], facts["vol_counts"]
            acts = facts["acts"]
            king_json = _safe_json({
                "per_year": [{"key": r["year"], "n": r["n"]} for r in per_year],
                "acts": acts})
            cite = cite_page_as(conn, m["name"], f"/king/{code}")
            return render(request, "dim_king.html", {
                "jsonld": [seo.breadcrumb_jsonld(settings.site_base_url, (
                    ("Browse", "/browse"), ("Reigns", "/kings"),
                    (m["name"], f"/king/{code}")))],
                "_conn": conn, "m": m, "vols": vols, "n": n, "n_other": n_other,
                "county_count": county_count, "vol_counts": vol_counts,
                # Inside the memo with everything else: it reads the same
                # corpus and the same inventory file for the same reign, and
                # it was the 353 ms still left on a king page after the eight
                # aggregate scans were memoised.
                "coverage": facts["coverage"],
                "per_year": per_year, "cite": cite,
                "top_places": top_places, "top_counties": top_counties,
                "acts": acts, "king_json": king_json,
                "search_link": search_url({"king": [code]}),
                # The reign years are what a reader searching a king wants
                # beside the name, and the monarchs table already holds them.
                "page_title": seo.span_title(m["name"], m["reign_start"],
                                             m["reign_end"]),
                "meta_description": (
                    f"{n:,} entries of the calendared rolls of medieval England "
                    f"from the reign of {m['name']}"
                    + (f", {seo.year_span(m['reign_start'], m['reign_end'])}"
                       if m["reign_start"] else "")
                    + ", by volume, place and act.")})
        finally:
            conn.close()

    def _king_facts(conn, m) -> dict:
        """Everything /king/{code} counts, once per corpus per reign.

        EIGHT AGGREGATE SCANS OF A REIGN, per request. Edward III's reign
        holds about 180,000 entries and this page walked them eight times to
        say how many, in which volumes, at which places, in which counties
        and doing what - 2,471 ms of SQL measured on the served corpus, the
        slowest page on the site by a factor of two.
        None of it can differ between two readers asking at the same moment,
        and there are THIRTEEN kings, so the whole set fits in a memo the
        first reader fills. `/kings`, the plural, has been memoised since
        72ab9d8; the singular was missed.

        JSON-SAFE TYPES ON BOTH PATHS, deliberately. memo_whole_corpus stores
        what it is given as JSON, so a cache HIT hands back plain dicts while
        a MISS would hand back sqlite3.Row - and the template would be
        reading two different shapes depending on who arrived first. Rows are
        converted here so the first reader and the thousandth get the same
        object.

        The key carries `code`, which the memo's docstring requires: "the key
        cannot see [bound parameters], so passing one would serve one
        reader's answer to the next."
        """
        # Every volume holding an entry from this reign, with how many of
        # them are his: a volume spans an accession, and a Papal Register
        # spans centuries, so "volumes of this king" and "entries of this
        # king" have to be counted the same way or the page contradicts
        # itself.
        vols = conn.execute(
            "SELECT v.volume_code, v.title, rt.name AS roll_name,"
            " COUNT(*) AS entry_count,"
            f" (SELECT COUNT(*) FROM entries e2 WHERE e2.volume_id = v.id"
            f"    AND {canonical_sql(conn, 'e2')}) AS volume_total"
            " FROM entries e JOIN volumes v ON v.id = e.volume_id"
            " JOIN roll_types rt ON rt.id = v.roll_type_id"
            f" WHERE e.monarch_id = ? AND {canonical_sql(conn, 'e')}"
            " GROUP BY v.id"
            " ORDER BY v.ord, v.volume_code", (m["id"],)).fetchall()
        n = conn.execute(
            "SELECT COUNT(*) AS n FROM entries e WHERE e.monarch_id = ?"
            f" AND {canonical_sql(conn, 'e')}", (m["id"],)).fetchone()["n"]
        # Papal letters fall inside a reign without being acts of it; say
        # so plainly rather than counting them as the king's own business.
        n_other = conn.execute(
            "SELECT COUNT(*) AS n FROM entries e"
            " JOIN roll_types rt ON rt.id = e.roll_type_id"
            f" WHERE e.monarch_id = ? AND {canonical_sql(conn, 'e')}"
            " AND rt.code IN (%s)"
            % ",".join("?" * len(itemtypes.NON_CROWN_SERIES)),
            (m["id"], *sorted(itemtypes.NON_CROWN_SERIES))).fetchone()["n"]
        per_year = conn.execute(
            "SELECT e.year AS year, COUNT(*) AS n FROM entries e"
            " WHERE e.monarch_id = ? AND e.year IS NOT NULL"
            f" AND {canonical_sql(conn, 'e')} GROUP BY e.year ORDER BY e.year",
            (m["id"],)).fetchall()
        # reign summary: where the seal sat, in which counties, what it did
        top_places = conn.execute(
            "SELECT l.slug, l.canonical_name AS name, COUNT(*) AS n"
            " FROM entries e" + place_join_sql(conn) + ""
            f" WHERE e.monarch_id = ? AND {canonical_sql(conn, 'e')}"
            " GROUP BY l.id ORDER BY n DESC LIMIT 10",
            (m["id"],)).fetchall()
        top_counties = conn.execute(
            "SELECT l.county AS county, COUNT(*) AS n"
            " FROM entries e" + place_join_sql(conn) + ""
            " WHERE e.monarch_id = ? AND l.county IS NOT NULL AND l.county <> ''"
            f" AND {canonical_sql(conn, 'e')}"
            " GROUP BY l.county ORDER BY n DESC LIMIT 10", (m["id"],)).fetchall()
        county_count = conn.execute(
            "SELECT COUNT(DISTINCT l.county) AS n"
            " FROM entries e" + place_join_sql(conn) + ""
            " WHERE e.monarch_id = ? AND l.county IS NOT NULL AND l.county <> ''"
            f" AND {canonical_sql(conn, 'e')}",
            (m["id"],)).fetchone()["n"]
        vol_counts: dict = {}            # volumes per roll series (Patent/Close/…)
        for v in vols:
            vol_counts[v["roll_name"]] = vol_counts.get(v["roll_name"], 0) + 1
        acts = conn.execute(
            "SELECT e.primary_type AS t, COUNT(*) AS n FROM entries e"
            " WHERE e.monarch_id = ? AND e.primary_type IS NOT NULL"
            f" AND {canonical_sql(conn, 'e')}"
            " GROUP BY e.primary_type ORDER BY n DESC LIMIT 10",
            (m["id"],)).fetchall()
        acts = [{"label": TYPE_LABELS.get(r["t"], r["t"]), "n": r["n"]}
                for r in acts]
        return {
            "vols": [dict(v) for v in vols], "n": n, "n_other": n_other,
            "per_year": [dict(r) for r in per_year],
            "top_places": [dict(r) for r in top_places],
            "top_counties": [dict(r) for r in top_counties],
            "county_count": county_count, "vol_counts": vol_counts,
            "acts": acts,
            # Reads the volume inventory off disk and re-derives the whole
            # reign's series states on every view. Same corpus, same reign,
            # same answer, and thirteen reigns exist.
            "coverage": coveragelib.reign_coverage(
                conn, settings.db_path, m["name"]),
        }


    @app.get("/places", response_class=HTMLResponse)
    def places_page(request: Request, q: str = "", page: int = 1):
        q = (q or "").strip()[:120]
        conn = get_conn()
        try:
            county_match = None
            per_page = 200
            if q:
                # Unlimited: the whole match set is what `total` counts, and
                # the pager then hands the reader all of it. It used to stop at
                # 200 with nothing to say it had.
                matched = searchlib.match_places(conn, q, limit=10 ** 6)
                total = len(matched)
                pages = max(1, (total + per_page - 1) // per_page)
                page = min(max(1, page), pages)
                rows = matched[(page - 1) * per_page: page * per_page]
                # if the query names a county/country, surface its page too
                ql = q.lower()
                cm = conn.execute(
                    f"SELECT {place_county_sql(conn)} AS county,"
                    " COUNT(*) AS n FROM locations l"
                    f" WHERE {place_canonical_sql(conn)}"
                    " AND l.county IS NOT NULL AND LOWER(l.county) LIKE ?"
                    " GROUP BY county ORDER BY n DESC LIMIT 1",
                    (f"%{ql}%",)).fetchone()
                if cm:
                    county_match = {"name": cm["county"],
                                    "slug": _county_slug(cm["county"]),
                                    "places": cm["n"]}
            else:
                total = conn.execute(
                    "SELECT COUNT(*) AS n FROM locations l WHERE "
                    + place_canonical_sql(conn)).fetchone()["n"]
                pages = max(1, (total + per_page - 1) // per_page)
                page = min(max(1, page), pages)
                # Counted from the entries, not read out of locations.entry_count:
                # that column is stale for 1,380 of the 2,361 rows here, so the
                # table promised Westminster 215,759 and the search behind it
                # returned 180,632.
                rows = conn.execute(
                    "SELECT l.slug, l.canonical_name, l.county, l.latitude,"
                    " l.longitude, COUNT(e.id) AS entry_count FROM locations l"
                    " LEFT JOIN entries e ON " + place_entries_sql(conn) +
                    f" WHERE {place_canonical_sql(conn)} GROUP BY l.id"
                    " ORDER BY entry_count DESC, l.canonical_name"
                    " LIMIT ? OFFSET ?",
                    (per_page, (page - 1) * per_page)).fetchall()
            return render(request, "dim_places.html", {
                "_conn": conn, "rows": rows, "q": q, "total": total,
                "shown": len(rows), "page": page, "pages": pages,
                "first_shown": (page - 1) * per_page + 1,
                "page_url": lambda n: "/places?" + urlencode(
                    {k: v for k, v in (("q", q), ("page", n if n > 1 else ""))
                     if v}),
                "county_match": county_match,
                "page_title": index_name("places") + (f": {q}" if q else ""),
                "meta_description": "Places of issue and mention in the Patent "
                                    "and Close Rolls, mapped."})
        finally:
            conn.close()

    _county_slug = slugify   # shared slug (etl.textnorm), same one the Jinja filter uses

    @app.get("/counties", response_class=HTMLResponse)
    def counties_page(request: Request, q: str = ""):
        """Browsable index of every county/country, with place and entry counts.
        Counties were previously reachable only by clicking through a place."""
        q = (q or "").strip()[:80]
        conn = get_conn()
        try:
            # Counted from the entries, not from SUM(locations.entry_count).
            # That stored column is stale for 1,380 of the 2,361 places in the
            # served corpus, which is how this table came to claim 33,113
            # entries for Yorkshire while the county's own page, and the search
            # both of them link to, found 24,650. A count that a rebuild can
            # falsify is not a count; the join costs a quarter of a second.
            # Through the fold on both axes: a folded row is not a place of
            # its own (so it is not counted, and its own county label never
            # reaches this list), and its entries are counted under its head.
            rows = conn.execute(
                f"SELECT {place_county_sql(conn)} AS county,"
                " COUNT(DISTINCT l.id) AS places,"
                " COUNT(e.id) AS entries FROM locations l"
                " LEFT JOIN entries e ON " + place_entries_sql(conn) +
                f" WHERE {place_canonical_sql(conn)}"
                " AND l.county IS NOT NULL AND l.county <> ''"
                " GROUP BY county ORDER BY entries DESC, county").fetchall()
            cos = [{"name": r["county"], "slug": _county_slug(r["county"]),
                    "places": r["places"], "entries": r["entries"] or 0}
                   for r in rows]
            if q:
                ql = q.lower()
                cos = [c for c in cos if ql in c["name"].lower()]
            return render(request, "dim_counties.html", {
                "counties": cos, "q": q, "total": len(cos),
                "page_title": index_name("counties"),
                "meta_description": "Browse the medieval counties and countries "
                                    "named in the Patent and Close Rolls."})
        finally:
            conn.close()

    # ---------- the years -----------------------------------------------------
    #
    # WHAT A YEAR PAGE IS FOR. "patent rolls 1327" is how somebody outside
    # this project asks for a year of the rolls, and there was no page here to
    # answer it: every one of the 117 queries this site ranked for over three
    # months was a person's name. A year is also the one axis a reader already
    # has in their head before they arrive - they know the date of the thing
    # they are chasing - so this is a door that needs no explaining.
    #
    # ON `entries.year` RATHER THAN THE DATE. The column is indexed
    # (idx_entries_year, 0.001s for a year of 10,562) and it holds 545,523
    # entries against entry_date's 520,350: 25,000 entries are dated to the
    # year by their volume or their regnal year without the calendar giving a
    # day. Reading the year off substr(entry_date) would silently drop every
    # one of them. Checked before building on it: zero rows where the two
    # disagree.
    YEAR_PAGE = 100

    def _year_counts(conn) -> dict:
        """Entries per year, once per corpus."""
        return memo_whole_corpus(conn, ("year_counts",), lambda: {
            str(r["year"]): r["n"] for r in conn.execute(
                "SELECT year, COUNT(*) AS n FROM entries"
                " WHERE year IS NOT NULL GROUP BY year ORDER BY year")})

    @app.get("/years", response_class=HTMLResponse)
    def years_page(request: Request):
        """Every year the corpus holds an entry for, reign by reign."""
        conn = get_conn()
        try:
            counts = _year_counts(conn)
            reigns = [dict(r) for r in conn.execute(
                "SELECT short_code, name, reign_start, reign_end FROM monarchs"
                " ORDER BY reign_start")]
            # A year is filed under the reign it falls in. Reigns overlap at
            # the accession year, and rather than pick one the year is filed
            # under the LATEST reign that had begun by then, which is what a
            # reader means by "1327" (Edward III acceded that year).
            rows = []
            for y in sorted(counts, key=int):
                yi = int(y)
                reign = None
                for m in reigns:
                    if m["reign_start"] and int(str(m["reign_start"])[:4]) <= yi:
                        reign = m
                rows.append({"year": y, "n": counts[y],
                             "reign": reign["name"] if reign else None,
                             "reign_code": reign["short_code"] if reign else None})
            total = sum(counts.values())
            return render(request, "dim_years.html", {
                "_conn": conn, "rows": rows, "total": total,
                "page_title": "The rolls year by year",
                "meta_description": (
                    f"Every year the calendared rolls of medieval England "
                    f"hold an entry for, {rows[0]['year']} to "
                    f"{rows[-1]['year']}: {total:,} dated entries, reign by "
                    f"reign, with how many fall in each year."
                    if rows else "The rolls year by year.")})
        finally:
            conn.close()

    @app.get("/year/{y}", response_class=HTMLResponse)
    def year_page(request: Request, y: str, page: int = 1):
        """One year: how much survives, what kind of act, and the entries."""
        if not (y.isdigit() and len(y) == 4):
            raise HTTPException(status_code=404, detail="Not a year.")
        yi = int(y)
        conn = get_conn()
        try:
            counts = _year_counts(conn)
            n = counts.get(y) or 0
            if not n:
                raise HTTPException(
                    status_code=404,
                    detail=f"This corpus holds no entry dated {y}.")
            # Which reign, named from the monarchs table, so the page and
            # the king pages agree.
            reign = conn.execute(
                "SELECT short_code, name FROM monarchs"
                " WHERE CAST(substr(reign_start,1,4) AS INTEGER) <= ?"
                " ORDER BY reign_start DESC LIMIT 1", (yi,)).fetchone()
            # What was being enrolled that year, in the glossary's vocabulary
            # so each row is a link to the definition.
            acts = [dict(r) for r in conn.execute(
                "SELECT primary_type, COUNT(*) AS n FROM entries"
                " WHERE year = ? AND primary_type IS NOT NULL"
                " GROUP BY primary_type ORDER BY n DESC LIMIT 12", (yi,))]
            places = [dict(r) for r in conn.execute(
                "SELECT l.slug, l.canonical_name, COUNT(*) AS n"
                " FROM entries e" + place_join_sql(conn) + ""
                " WHERE e.year = ? GROUP BY l.id ORDER BY n DESC LIMIT 8",
                (yi,))]
            pages = max(1, (n + YEAR_PAGE - 1) // YEAR_PAGE)
            pg = max(1, min(page, pages))
            rows = conn.execute(
                "SELECT slug, entry_date, raw_date_text, primary_type,"
                " substr(entry_text, 1, 200) AS head FROM entries"
                " WHERE year = ? ORDER BY entry_date, id LIMIT ? OFFSET ?",
                (yi, YEAR_PAGE, (pg - 1) * YEAR_PAGE)).fetchall()
            have = set(counts)
            prev_y = max((int(k) for k in have if int(k) < yi), default=None)
            next_y = min((int(k) for k in have if int(k) > yi), default=None)
            return render(request, "dim_year.html", {
                "_conn": conn, "y": y, "n": n, "reign": reign, "acts": acts,
                "places": places, "rows": rows, "page": pg, "pages": pages,
                "size": YEAR_PAGE, "prev_y": prev_y, "next_y": next_y,
                "type_labels": TYPE_LABELS,
                "page_url": lambda k: f"/year/{y}" + (f"?page={k}" if k > 1 else ""),
                "page_title": (
                    f"The rolls in {y}"
                    + (f", {reign['name']}" if reign else "")
                    + (f" (entries {(pg - 1) * YEAR_PAGE + 1:,}–"
                       f"{min(pg * YEAR_PAGE, n):,})" if pg > 1 else "")),
                "meta_description": (
                    f"{n:,} entr{'y' if n == 1 else 'ies'} of the calendared "
                    f"rolls of medieval England dated {y}"
                    + (f", in the reign of {reign['name']}" if reign else "")
                    # the year's largest group, in words: "Chiefly latin act
                    # (396)" and "Chiefly unclassified (361)" named a language
                    # and a shrug (SEO audit item 22)
                    + _largest_group(acts)),
                "jsonld": [seo.breadcrumb_jsonld(settings.site_base_url, (
                    ("Browse", "/browse"), ("Years", "/years"),
                    (y, f"/year/{y}")))]})
        finally:
            conn.close()

    @app.get("/county/{slug}", response_class=HTMLResponse)
    def county_page(request: Request, slug: str):
        """A county (or, for foreign places, a country) as a unit: the places
        in it, entries over time, where the seal arrived from, and the
        entries themselves.

        The list was the missing half. Every other page that gathers entries
        offers them as a list; this one printed a total, drew a chart, and
        sent the reader to the search to see what it was talking about.
        """
        conn = get_conn()
        try:
            # reverse the slug to the stored county string
            # A COUNTY IS A COUNTY OF ITS UNFOLDED PLACES. `Greater London`,
            # created 1965, was carried by four rows and nothing else -- the
            # four scanner misreadings of Westminster -- and `Reading`, which
            # is not a county, by one. Both leave the site here, without
            # anybody editing a county.
            counties = [r["c"] for r in conn.execute(
                "SELECT DISTINCT c FROM (SELECT"
                f" {place_county_sql(conn)} AS c FROM locations l"
                f" WHERE {place_canonical_sql(conn)})"
                " WHERE c IS NOT NULL AND c <> ''")]
            match = next((c for c in counties if _county_slug(c) == slug), None)
            if not match:
                # A COUNTY THE FOLD TOOK AWAY STILL HAS SOMEWHERE TO GO.
                # `Greater London` had a page because four scanner
                # misreadings of Westminster carried it; folding them takes
                # the page with it and 404s a URL that resolved yesterday.
                # Its entries are Middlesex's, so that is where it points.
                for old, new in folded_county_moves(conn).items():
                    if _county_slug(old) == slug:
                        return RedirectResponse(
                            f"/county/{_county_slug(new)}", status_code=301)
                raise HTTPException(status_code=404, detail="Unknown county.")
            # Live counts, for the same reason /counties uses them: the stored
            # locations.entry_count is stale for most rows in the served corpus.
            places = conn.execute(
                "SELECT l.slug, l.canonical_name, l.latitude, l.longitude,"
                " COUNT(e.id) AS entry_count FROM locations l"
                " LEFT JOIN entries e ON " + place_entries_sql(conn) +
                f" WHERE {place_county_sql(conn)} = ?"
                # ONE PLACE, ONCE. Westminster and its four misreadings stood
                # here as five rows on one dot; the four are folded, their
                # entries counted above with the join, and the row they
                # occupied is gone from the list, not from the corpus.
                f" AND {place_canonical_sql(conn)} GROUP BY l.id"
                # A PLACE THE ROLLS NEVER NAME IS NOT A PLACE IN THE COUNTY.
                # 121 of the 2,902 locations carry no entries at all (checked
                # against the entries table, not the build-time snapshot: 0 of
                # the 121 has one), and 40 county pages listed at least one as
                # a link, so /county/kent ended on "Bishopsbourn 0" and
                # "Flokeston 0". Dropped in the query rather than the
                # template, so the deck count, the heading count, the list and
                # the map's hull of "recorded places" all still agree.
                " HAVING COUNT(e.id) > 0"
                " ORDER BY entry_count DESC, l.canonical_name",
                (match,)).fetchall()
            place_ids_sql = (
                # Every place whose entries count under this county, folded
                # rows included: Westminister's 82 entries are Westminster's
                # and belong to Middlesex, not to Greater London.
                f"SELECT l.id FROM locations l WHERE {place_county_sql(conn)} = ?")
            # Two numbers, because they answer two questions and the page says
            # which is which: every entry placed in the county (what the search
            # this page links to returns) and the subset carrying a date (what
            # the chart below can draw).
            totals = conn.execute(
                "SELECT COUNT(*) AS n_all,"
                " SUM(CASE WHEN entry_date IS NOT NULL THEN 1 ELSE 0 END) AS n,"
                " MIN(entry_date) AS dmin, MAX(entry_date) AS dmax FROM entries"
                f" WHERE location_id IN ({place_ids_sql})"
                f" AND {canonical_sql(conn, 'entries')}", (match,)).fetchone()
            # `key` is an INT. substr() hands back text, and the timebar does
            # arithmetic on the first and last key to size its axis, so a
            # string here is a 500 on the page rather than a wrong number.
            # The chart above reads the same series and is happy either way,
            # which is exactly why this went unnoticed until the timebar
            # arrived: only one of the two consumers ever did sums with it.
            per_year = [
                {"key": int(r["y"]), "n": r["n"]} for r in conn.execute(
                    "SELECT substr(entry_date,1,4) AS y, COUNT(*) AS n"
                    f" FROM entries WHERE location_id IN ({place_ids_sql})"
                    f" AND {canonical_sql(conn, 'entries')}"
                    " AND entry_date IS NOT NULL GROUP BY y ORDER BY y", (match,))
                if (r["y"] or "").isdigit()]
            # where the seal arrived from, into this county's places (origins
            # outside the county), via the shared movement network
            mv = movement_network()
            in_slugs = {p["slug"] for p in places}
            origins: dict = {}
            dests: dict = {}
            for ps in places:
                nd = mv["place_moves"].get(ps["slug"])
                if not nd:
                    continue
                for m in nd["in"]:
                    if m["slug"] in in_slugs:
                        continue          # within-county hop, skip
                    o = origins.setdefault(m["slug"],
                                           {"name": m["name"], "slug": m["slug"], "n": 0})
                    o["n"] += m["n"]
                for m in nd["out"]:
                    if m["slug"] in in_slugs:
                        continue
                    o = dests.setdefault(m["slug"],
                                         {"name": m["name"], "slug": m["slug"], "n": 0})
                    o["n"] += m["n"]
            origins = sorted(origins.values(), key=lambda x: -x["n"])[:12]
            dests = sorted(dests.values(), key=lambda x: -x["n"])[:12]
            flow_json = _safe_json({
                "in": [{"name": o["name"], "slug": o["slug"], "n": o["n"]}
                       for o in origins[:8]],
                "out": [{"name": o["name"], "slug": o["slug"], "n": o["n"]}
                        for o in dests[:8]]})
            geo = [{"lat": p["latitude"], "lon": p["longitude"],
                    "name": p["canonical_name"], "slug": p["slug"],
                    "n": p["entry_count"]} for p in places
                   if p["latitude"] is not None]
            boundary = _county_boundary(match)
            # non-English places are grouped under a country/region, not a shire
            _UNIT = {"France": "Country", "Ireland": "Country", "Italy": "Country",
                     "Scotland": "Country", "Wales": "Country",
                     "Gascony": "Region", "Low Countries": "Region",
                     "Papal court": "Region"}
            unit = _UNIT.get(match, "County")
            # The entries themselves, on the shape every other entity page
            # uses (spine.entries_where, macros.ms_entry_list) and under the
            # shared timebar. `per_year` above is counted over the WHOLE
            # county, window or no window, which is what the timebar's axis
            # has to be drawn from: an axis counted inside its own window
            # collapses on every submit and takes the handles with it.
            _q = request.query_params
            _yf = (_q.get("date_from") or "")[:4]
            _yt = (_q.get("date_to") or "")[:4]
            _yf = _yf if _yf.isdigit() else ""
            _yt = _yt if _yt.isdigit() else ""
            if _yf and _yt and int(_yf) > int(_yt):
                _yf, _yt = _yt, _yf      # dragged backwards is the same window
            _sort = _q.get("sort") or "year"
            _pg = _q.get("page") or "1"
            _page = int(_pg) if _pg.isdigit() else 1
            entries = spine.county_entries(
                conn, match, _yf or None, _yt or None, _sort,
                60, max(0, (max(1, _page) - 1) * 60))
            return render(request, "dim_county.html", {
                "jsonld": [seo.breadcrumb_jsonld(settings.site_base_url, (
                    ("Places", "/places"), ("Counties", "/counties"),
                    (match, f"/county/{slug}")))],
                "_conn": conn, "county": match, "places": places,
                "entries": entries, "per_year": per_year,
                # what the canonical names (web/context.py): the page the
                # clamp in spine.entries_where actually served, not the one
                # the query string asked for
                "page": entries["page"],
                "here": f"/county/{slug}",
                "q": {"date_from": _yf, "date_to": _yt,
                      "sort": entries["sort"], "page": entries["page"]},
                "windowed": bool(_yf or _yt),
                "unit": unit, "is_foreign": match in _UNIT,
                "n_entries": totals["n_all"] or 0,
                "n_dated": totals["n"] or 0, "date_min": totals["dmin"],
                "date_max": totals["dmax"], "origins": origins, "dests": dests,
                "flow_json": flow_json,
                "search_link": search_url({"county": match}),
                "per_year_json": _safe_json(per_year),
                "geo_json": _safe_json(geo) if geo else None,
                "boundary_json": _safe_json(boundary["geometry"]) if boundary else None,
                "boundary_name": boundary["properties"]["name"] if boundary else None,
                "page_title": f"{match}: county",
                "meta_description": f"Places, activity and movement for "
                                    f"{match} in the rolls."})
        finally:
            conn.close()

    def _place_offices(conn, place_name):
        """Offices titled 'of <this place>' and who held them, e.g. bishop /
        archdeacon / prior / bailiff of Norwich on Norwich's page.

        Read from the offices table etl.offices builds, so each office is the
        one the /office page already knows by slug and the place page can hand
        the reader straight to that succession. Scanning persons.titles for the
        place-name instead gave the office no identity: it could only offer a
        title search, and one office arrived as two ("monk of Westminster" and
        "monk of Westminster Abbey"). `of_place` is matched against the same
        canonical_name the office page resolves back to a place, so the two
        directions agree on which offices belong here.
        """
        if not place_name or not table_exists(conn, "office_holders"):
            return []
        rows = conn.execute(
            "SELECT o.slug AS office_slug, o.canonical_name AS title,"
            " p.slug, p.display_name, p.canonical_name, oh.entry_count"
            " FROM offices o JOIN office_holders oh ON oh.office_id = o.id"
            " JOIN persons p ON p.id = oh.person_id"
            " WHERE o.of_place = ? COLLATE NOCASE"
            " ORDER BY oh.entry_count DESC", (place_name,)).fetchall()
        offices: dict[str, dict] = {}
        for r in rows:
            o = offices.setdefault(r["office_slug"],
                                   {"slug": r["office_slug"],
                                    "title": r["title"], "holders": []})
            o["holders"].append({
                "slug": r["slug"],
                "display_name": r["display_name"],
                "canonical_name": r["canonical_name"],
                "n": r["entry_count"] or 0})
        items = list(offices.values())
        for it in items:
            name_without_collision(it["holders"])
            it["n"] = len(it["holders"])
        items.sort(key=lambda it: (-it["n"], (it["title"] or "").lower()))
        return items

    @app.get("/place/{slug}", response_class=HTMLResponse)
    def place_page(request: Request, slug: str,
                   date_from: str = "", date_to: str = ""):
        conn = get_conn()
        try:
            _q = request.query_params
            _pg = _q.get("page") or "1"
            # Stage 2: the place page IS the spine twin of the person page --
            # identity, the entries-over-time timebar and one filterable page of
            # the entries issued here, on web.spine. None for an unknown slug.
            ctx = spine.place_context(
                conn, slug, date_from=date_from, date_to=date_to,
                sort=_q.get("sort") or "year",
                page=int(_pg) if _pg.isdigit() else 1)
            if ctx is None:
                raise HTTPException(status_code=404, detail="Unknown place.")
            loc = ctx["loc"]
            shown = ctx["id"]["name"]
            _county = ctx["id"]["county"] or ""
            n_here = ctx["id"]["n_entries"]
            # ---- the richer sections a place carries, from the modules that
            # already compute them (people named here, spellings, offices,
            # houses, the court's itinerary, the map): carried over from the old
            # page unchanged, so the redesign loses none of what it held. ----
            variants = _variants(conn, "location_variants", "location_id", loc["id"])
            index_named = row_get(loc, "display_source") == "printed-index"
            map_data = None
            if ctx["id"]["lat"] is not None and ctx["id"]["lon"] is not None:
                map_data = {"lat": ctx["id"]["lat"], "lon": ctx["id"]["lon"],
                            "name": shown}
            corpus_n = entry_count(conn)
            # The lift-ranked "people named here" is a grouped pass over the
            # place's entries, so on a mega-place (Westminster: 147k entries,
            # 107k people) it costs tens of seconds. Above this bound the page
            # shows the precomputed count and sends the reader to the search and
            # the network, where the co-occurrence is explorable; every smaller
            # place keeps the rich lift-ranked list. Keeps every place page fast.
            _big = (loc["entry_count"] or 0) > 8000
            summary = None
            associated = []
            if not _big and (loc["entry_count"] or 0) >= settings.summary_min_entries:
                summary = analytics.place_summary(conn, loc["id"], corpus_n)
                associated = summary.pop("associated")
            elif not _big:
                associated = analytics.associated_people(
                    conn, "e.location_id = ?", (loc["id"],),
                    scope_n=n_here, corpus_n=corpus_n)
            settled = [dict(s, url=f"/place/{s['slug']}")
                       for s in _settled_here(conn, shown)]
            moves = movement_network()["place_moves"].get(slug)
            offices = _place_offices(conn, loc["canonical_name"])
            religious_houses = houseslib.houses_at_place(slug)
            n_mentions, mentions = 0, []
            if table_exists(conn, "entry_places"):
                n_mentions = conn.execute(
                    "SELECT COUNT(*) FROM entry_places WHERE location_id = ?",
                    (loc["id"],)).fetchone()[0]
                if n_mentions:
                    mentions = conn.execute(
                        "SELECT e.slug, e.entry_date,"
                        " substr(e.entry_text, 1, 180) AS preview"
                        " FROM entry_places ep JOIN entries e ON e.id = ep.entry_id"
                        " WHERE ep.location_id = ?"
                        " ORDER BY e.entry_date IS NULL, e.entry_date LIMIT 10",
                        (loc["id"],)).fetchall()
            cite = cite_page_as(conn, shown, f"/place/{slug}")
            ctx.update({
                "_conn": conn, "variants": variants, "index_named": index_named,
                "offices": offices, "associated": associated,
                "religious_houses": religious_houses,
                "house_confidence_help": houseslib.HOUSE_CONFIDENCE_HELP,
                "n_mentions": n_mentions, "mentions": mentions,
                "map_data_json": _safe_json(map_data) if map_data else None,
                "summary": summary, "settled": settled, "moves": moves,
                "type_labels": TYPE_LABELS, "cite": cite,
                "search_link": search_url({"location": slug}),
                "page_title": seo.place_title(shown, _county),
                "jsonld": [
                    seo.place_jsonld(settings.site_base_url, {
                        **dict(loc), **{k: ctx["where"][k] for k in (
                            "latitude", "longitude", "county")}}),
                    seo.breadcrumb_jsonld(settings.site_base_url, tuple(
                        t for t in (
                            ("Places", "/places"),
                            ((_county, f"/county/{slugify(_county)}")
                             if _county else None),
                            (shown, f"/place/{slug}"),
                        ) if t)),
                ],
                "meta_description": seo.place_description(
                    shown, n_here, str(ctx["id"]["y0"] or ""),
                    str(ctx["id"]["y1"] or ""), county=_county,
                    n_people=(summary["people_total"] if summary
                              else ctx["id"]["n_people"]) or 0),
            })
            return render(request, "place_profile.html", ctx)
        finally:
            conn.close()

    @app.get("/volumes")
    def volumes_page():
        # the standalone volumes index was retired; per-reign volume counts and
        # the per-volume list now live on each king page (cleaner browse menu).
        return RedirectResponse("/kings", status_code=301)

    # A volume's entries, a page at a time. 100 is the office roster's size
    # too, so the two long lists on this site read the same.
    VOLUME_PAGE = 100

    @app.get("/volume/{code:path}", response_class=HTMLResponse)
    def volume_page(request: Request, code: str, p: str = "", page: int = 1):
        conn = get_conn()
        try:
            v = conn.execute(
                "SELECT v.*, rt.name AS roll_name, m.name AS king_name,"
                " m.short_code AS king_code"
                " FROM volumes v JOIN roll_types rt ON rt.id = v.roll_type_id"
                " JOIN monarchs m ON m.id = v.monarch_id WHERE v.volume_code = ?",
                (code,)).fetchone()
            if not v:
                raise HTTPException(status_code=404, detail="Unknown volume.")
            # The "first entry as enrolled" lookup that used to be here is
            # gone with the link it fed: the roster below opens on that same
            # entry, so the query was paying for a duplicate.
            # Counted, not read from volumes.entry_count, which is wrong for
            # 102 of the 121 volumes in the served corpus: the header line said
            # "4,243 entries" and the OCR paragraph one sentence below it said
            # 4,217, both about the same volume, because one counted and the
            # other trusted the column.
            # ... and canonically, which the count alone was not. The
            # header said 1,333 for a volume this edition holds 700 of:
            # the rest are second readings of pages already here, and
            # /king/<code> lists this same volume with the canonical
            # figure beside it, so two pages disagreed about one book.
            n_entries = conn.execute(
                "SELECT COUNT(*) AS n FROM entries e WHERE e.volume_id = ?"
                f" AND {canonical_sql(conn, 'e')}",
                (v["id"],)).fetchone()["n"]
            # No `derived_from` here: on a volume page the LABEL is already
            # the printed volume's proper reference, and naming it twice read
            # as "“Calendar of the Patent Rolls, Edward II, vol. 3” ...
            # Derived from Calendar of the Patent Rolls, Edward II, vol. 3."
            cite = cite_page_as(conn, volume_title(v["title"], v["volume_code"]),
                                f"/volume/{code}")
            # The printed title carries the years the editors gave the volume;
            # the stored range is derived from the dates read out of it. Where
            # they disagree the page was printing both as though they agreed:
            # "Papal Registers (1216 to 1304)" over a stored range starting
            # 1198, and an Inquisitions volume titled 1237 to 1506 over a
            # range of 1025 to 1597. The title is the authority and the range
            # is a reading, so the disagreement is shown as one.
            title_years = [int(y) for y in re.findall(
                r"\b(1[0-5]\d\d)\b", v["title"] or "")]
            range_disagrees = None
            if len(title_years) >= 2 and v["date_range_start"] \
                    and v["date_range_end"]:
                a, b = min(title_years), max(title_years)
                ra = int(str(v["date_range_start"])[:4])
                rb = int(str(v["date_range_end"])[:4])
                if (a, b) != (ra, rb):
                    range_disagrees = {"title": (a, b), "read": (ra, rb)}
            # One printed page of this volume, which is where a footnote citing
            # "p. 374" of it has to land. Not a search: the reader asked for a
            # page, and a page is a short, complete list, so it is shown whole
            # and says so when there is nothing on it.
            page_no, page_entries = None, []
            if p.strip().isdigit():
                page_no = int(p.strip())
                page_entries = conn.execute(
                    "SELECT slug, entry_date, primary_type,"
                    " substr(entry_text, 1, 220) AS head FROM entries"
                    " WHERE volume_id = ? AND page_number = ?"
                    " ORDER BY entry_order", (v["id"], page_no)).fetchall() \
                    if "page_number" in {r[1] for r in conn.execute(
                        "PRAGMA table_info(entries)")} else []
            # THE VOLUME'S OWN ENTRIES, WHICH IT DID NOT LINK.
            #
            # Until now this page named a count and offered exactly one entry
            # ("start reading from the first"), and the rest only if the
            # reader already knew a printed page number to ask for. So the
            # most natural relationship in the corpus - this printed volume
            # contains these entries - existed in the database and nowhere in
            # the HTML.
            #
            # That is an indexing fault before it is a navigation one.
            # Search Console reports 982,009 URLs discovered here and 6,711
            # indexed, with 971,054 "Discovered - currently not indexed", and
            # entry pages are 61% of the sitemap while earning 3.3% of the
            # impressions. A sitemap is a hint; an internal link is a vote.
            # 585,000 entry pages had no vote from anywhere, because the one
            # page that should have voted for them listed none.
            #
            # Ordered by enrolment (entry_order, then id) so the list reads
            # as the volume reads, and PAGED rather than cut: the count above
            # is the true total and this shows a window on it, which is the
            # rule the office roster already follows.
            roster_pages = max(1, (n_entries + VOLUME_PAGE - 1) // VOLUME_PAGE)
            roster_page = max(1, min(page, roster_pages))
            roster = conn.execute(
                "SELECT slug, entry_date, raw_date_text, primary_type,"
                " substr(entry_text, 1, 220) AS head FROM entries"
                " WHERE volume_id = ? ORDER BY entry_order, id"
                " LIMIT ? OFFSET ?",
                (v["id"], VOLUME_PAGE,
                 (roster_page - 1) * VOLUME_PAGE)).fetchall()
            # OCR summary + the public-domain scan links, for machine-read volumes.
            #
            # "machine-read" is the test, not "on the Internet Archive". Fifteen
            # volumes were read from the University of Iowa Libraries' Patent
            # Rolls project (etl/provenance.py) and this gate said `== "ia"`, so
            # correcting their provenance would have taken away a summary that
            # is true of them -- how many of their entries carry a date, a place
            # -- for no reason. What is NOT true of them is the Archive
            # identifier, the item PDF, and the licence: see below.
            ocr = None
            srow = conn.execute("SELECT source, source_url FROM entries"
                                " WHERE volume_id = ? LIMIT 1", (v["id"],)).fetchone()
            if srow and srow["source"] in SCAN_READ_SOURCES:
                ident = iiif.ia_identifier(srow["source_url"])
                # "Each entry links to its scanned page" is a promise, so it
                # is counted rather than asserted: 210,336 entries carry no
                # leaf, and for the fifteen Iowa volumes the figure is every
                # entry they have.
                has_leaf = "leaf" in {r[1] for r in
                                      conn.execute("PRAGMA table_info(entries)")}
                s = conn.execute(
                    "SELECT COUNT(*) n, SUM(entry_date IS NOT NULL) dated,"
                    " SUM(raw_location_text IS NOT NULL) placed,"
                    f" {'AVG(ocr_confidence) conf,' if ocr_cols_sql(conn) else 'NULL conf,'}"
                    f" {'SUM(leaf IS NOT NULL) leaves,' if has_leaf else 'NULL leaves,'}"
                    " SUM(CASE WHEN (raw_date_text IS NOT NULL AND entry_date IS NULL)"
                    "  THEN 1 ELSE 0 END) review"
                    " FROM entries WHERE volume_id = ?", (v["id"],)).fetchone()
                # counts, not scores: the reader sees "614 of 655 dated";
                # the only number-as-score (mean confidence) lives in hover
                ocr = {
                    "identifier": ident,
                    "provider": citations.provider_name(srow["source"]),
                    # Whose reading this is. The Archive volumes were read here
                    # by Tesseract; the Iowa volumes arrived with a text layer
                    # already in the page PDFs and were never re-read, so the
                    # badge must not claim an engine that never saw them.
                    "read_here": srow["source"] == "ia",
                    "leaves": s["leaves"] or 0,
                    "n": s["n"] or 0,
                    "dated": s["dated"] or 0,
                    "placed": s["placed"] or 0,
                    "review": s["review"] or 0,
                    "mean_conf": round(s["conf"]) if s["conf"] is not None else None,
                    # An item PDF is an Archive facility; a site that served
                    # one loose PDF per printed page has no such thing, so the
                    # link is offered only where it exists.
                    "pdf_url": ia_download(ident, f"{ident}.pdf") if ident else None,
                    "reader_url": (ia_details(ident) if ident
                                   else srow["source_url"]),
                }
            return render(request, "dim_volume.html", {
                "_conn": conn, "v": v, "cite": cite, "ocr": ocr,
                # Who made the volume: the copy scanned, the library, the
                # editors its record and preface name (web/hands.py).
                "hands": volume_hands(settings.db_path, code),
                "n_entries": n_entries, "range_disagrees": range_disagrees,
                "page_no": page_no, "page_entries": page_entries,
                "roster": roster, "roster_page": roster_page,
                "roster_pages": roster_pages, "roster_size": VOLUME_PAGE,
                "search_link": search_url({"volume": code}),
                # Page 2 of a roster is genuinely other content (web/seo.py
                # keeps `page` in the canonical for exactly that reason), so
                # it must not carry page 1's title: two pages a search engine
                # cannot tell apart is how a corpus this size becomes
                # near-duplicates of itself.
                "page_title": (f"{volume_title(v['title'], v['volume_code'])}"
                               + (f", p. {page_no}" if page_no else "")
                               + (f" (entries {(roster_page - 1) * VOLUME_PAGE + 1:,}"
                                  f"–{min(roster_page * VOLUME_PAGE, n_entries):,})"
                                  if roster_page > 1 else "")),
                "meta_description": (
                    f"{n_entries:,} entries from "
                    f"{volume_title(v['title'], v['volume_code'])}"
                    " with dates, places and links to the page each was"
                    " read from."),
                # Two records, because two things are true of this page: the
                # printed calendar is a publication, and what this site read
                # out of it is a dataset. Dataset is also one of only two
                # types here Google renders at all, and the one that feeds
                # Google Dataset Search.
                #
                # The licence is asserted ONLY for a volume read from a
                # public-domain Internet Archive scan. Where the text came
                # from elsewhere no licence is claimed, because this is
                # precisely the field that would otherwise grant a
                # permission that is not ours to grant.
                "jsonld": [
                    seo.volume_jsonld(settings.site_base_url, v, n_entries),
                    seo.volume_dataset_jsonld(
                        settings.site_base_url, v, n_entries,
                        ia_identifier=(ocr or {}).get("identifier"),
                        # Gated on the Archive IDENTIFIER, not on `ocr`. The
                        # comment above has always said the licence is asserted
                        # only for a public-domain Archive scan; `if ocr` made
                        # it assert one for anything machine-read, which is how
                        # fifteen volumes from the Iowa project came to carry a
                        # CC-BY-4.0 claim that was never ours to make.
                        license_url=(
                            "https://creativecommons.org/licenses/by/4.0/"
                            if (ocr or {}).get("identifier")
                            and not settings.text_restricted else None)),
                    seo.breadcrumb_jsonld(settings.site_base_url, (
                        ("Browse", "/browse"),
                        (v["king_name"] or "Reign", f"/king/{v['king_code']}"),
                        (volume_title(v["title"], v["volume_code"]),
                         f"/volume/{code}"))),
                ]})
        finally:
            conn.close()

    @app.get("/document-types", response_class=HTMLResponse)
    def document_types_page(request: Request):
        """A reference page GENERATED FROM THE CORPUS: the record series present
        and the kinds of royal act enrolled in them, each with a live count, a
        real example, and a link to browse them, plus links to the standard
        scholarly guides for these forms. No hand-written catalogue of types."""
        conn = get_conn()
        try:
            built = memo_whole_corpus(conn, ("doctypes",),
                                      lambda: _document_type_facts(conn))
            return render(request, "document_types.html", {
                "roll_meta": built["roll_meta"], "types": built["types"],
                "guides": RECORD_GUIDES,
                "total": sum(t["n"] for t in built["types"]),
                "page_title": "Document types in the rolls",
                "meta_description": "The royal acts enrolled in the patent and"
                " close rolls, generated from the corpus, with counts, examples"
                " and links to the National Archives guides for these forms."})
        finally:
            conn.close()

    def _document_type_facts(conn) -> dict:
        """The series present and the acts enrolled in them, with counts and
        one real example each. Three GROUP BYs over every entry, for a page
        identical for every reader; memoised against the corpus file."""
        try:
            # THE READINGS THIS EDITION COUNTS. Patent said 234,577 where
            # it holds 198,888. The LEFT JOIN keeps a series with none.
            rolls = conn.execute(
                "SELECT rt.code, rt.name, COUNT(e.id) n FROM roll_types rt"
                " LEFT JOIN entries e ON e.roll_type_id = rt.id"
                f"   AND {canonical_sql(conn, 'e')}"
                " GROUP BY rt.id HAVING n > 0 ORDER BY n DESC").fetchall()
            _TYPES = ("WHERE e.primary_type IS NOT NULL"
                      " AND e.primary_type NOT IN ('', 'other', 'latin')"
                      f" AND {canonical_sql(conn, 'e')}")
            rows = conn.execute(
                f"SELECT e.primary_type AS primary_type, COUNT(*) n"
                f" FROM entries e {_TYPES}"
                f" GROUP BY e.primary_type ORDER BY n DESC").fetchall()
            # One example per type, in ONE pass. Asked type by type it was 38
            # separate scans of all 407,594 entries, each of them reading
            # entry_text to measure it and each sorting the lot to keep one
            # row: 12.7s to print 38 slugs. Grouped, it is a single scan, and
            # SQLite hands back the bare columns of the row that produced the
            # one MIN(), so the example is still the earliest dated entry of
            # its type, undated last, entry id breaking a same-day tie. Same
            # 38 rows, verified against the old query type by type.
            # "Earliest" is taken over dates the corpus is willing to stand
            # behind, the same test _corpus_facts uses to quote the site-wide
            # span. Without it the illustration of a Commission was dated
            # 1025-07-02, three centuries before the corpus begins, because a
            # misread numeral sorts first: all 405 entries outside the
            # advertised span carry date_confidence 'uncertain'.
            # `_TYPES` carries the e. alias (it holds the canonical test),
            # so this query must name the table `entries e` as well.
            examples = {r["primary_type"]: r for r in conn.execute(
                f"SELECT e.primary_type AS primary_type, e.slug AS slug,"
                f" e.entry_date AS entry_date,"
                f" MIN(IFNULL(e.entry_date, '9999') || '/' || e.id) AS earliest"
                f" FROM entries e {_TYPES} AND LENGTH(e.entry_text) > 40"
                f" AND COALESCE(e.date_confidence,'') <> 'uncertain'"
                f" GROUP BY e.primary_type")}
            types = []
            for r in rows:
                ex = examples.get(r["primary_type"])
                types.append({
                    "code": r["primary_type"],
                    "label": TYPE_LABELS.get(r["primary_type"], r["primary_type"].title()),
                    "n": r["n"], "browse": search_url({"etype": r["primary_type"]}),
                    "example": ex["slug"] if ex else None,
                    "example_date": (ex["entry_date"] if ex else None)})
            roll_meta = [{**dict(rt), **RECORD_SERIES.get(rt["code"], {})} for rt in rolls]
            return {"roll_meta": roll_meta, "types": types}
        finally:
            pass
