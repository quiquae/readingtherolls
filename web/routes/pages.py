"""The pages that explain the site: help, citing, about, privacy.

Static-ish prose and one autocomplete endpoint. Nothing here is on a hot path, and nothing else in the site depends on it.
"""
from __future__ import annotations

import json
import sqlite3

from etl.canonical import canonical_sql
from etl.db import table_exists

from .. import citations, glossary, querylex, seo, suggest, spine
from ..config import SITE_NAME
from ..db import memo_whole_corpus
from ..constants import RECORD_GUIDES, RECORD_SERIES, TYPE_LABELS
from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import HTMLResponse
from fastapi.responses import JSONResponse
from fastapi.responses import RedirectResponse


def register(app, ctx) -> None:
    """Attach these routes."""
    settings = ctx.settings
    _built_day = ctx.built_day
    get_conn = ctx.get_conn
    render = ctx.render
    site_meta = ctx.site_meta

    @app.get("/person/{slug}/profile")
    def person_profile_redirect(request: Request, slug: str):
        """/profile was the parallel staging URL while the person page was moved
        onto the spine. That swap is done -- /person/{slug} IS this page now -- so
        this permanently redirects there, query string and all, rather than serve
        the same page under a second URL."""
        q = request.url.query
        return RedirectResponse(f"/person/{slug}" + (f"?{q}" if q else ""),
                                status_code=301)


    @app.get("/tag/{tag_id}", response_class=HTMLResponse)
    def tag_page(request: Request, tag_id: str, year_from: str = "",
                   year_to: str = "", sort: str = "year", page: int = 1):
        """Entries under one taxonomy node, rolled up its subtree,
        sortable and paged so the whole set is reachable."""
        conn = get_conn()
        try:
            node = spine.tag_node(conn, tag_id)
            if not node:
                # Through the handler, never straight at the template: that
                # handler is the one place that sets the heading and the
                # browser title, so rendering error.html here gave an unknown
                # tag an empty <h1> and the site's generic title, where every
                # other missing page says "Page not found".
                raise HTTPException(status_code=404, detail="No such tag.")
            limit = 60
            offset = max(0, (max(1, page) - 1) * limit)
            results = spine.entries_by_tag(conn, tag_id, year_from or None,
                                           year_to or None, sort, limit, offset)
            # A subject no counted entry is filed under is not a page: 391 of
            # 6,121 nodes (14 December 2026), each "0 entries" over an empty
            # list. 358 were filed against second readings alone, whose
            # pages no longer link them (spine.subjects_of_entry,
            # printed_index).
            if not (year_from or year_to) and not results.get("total"):
                raise HTTPException(status_code=404, detail="No such tag.")
            # A SUBJECT WITH FIVE ENTRIES IS NOT A PAGE TO INDEX.
            #
            # All 6,121 taxonomy nodes said "index, follow" and none of them
            # was in any sitemap, so the site invited indexing of ~4,000
            # stubs and offered a crawler no way to find even the good ones.
            # Measured: 6,083 nodes have any entries at all, 2,024 have more
            # than twenty, 450 more than a hundred, and 118 carry a
            # definition.
            #
            # On a site with 982,009 URLs and a measured indexing rate of
            # 0.68%, thin pages are not free -- every one is crawl not spent
            # on an entry. The substantial ones go in the sitemap
            # (web/routes/seo.py); the rest are still reachable, still
            # readable, and still pass their links on, they just stop asking
            # to be filed.
            # A TITLE OF ITS OWN.
            #
            # Every one of the 6,121 subject pages printed the site's generic
            # title, and base.html falls the og: and twitter: titles back to
            # the same string, so 2,128 addresses in the sitemap shared three
            # titles between them on a site indexed at 0.68%. The <h1> was
            # right the whole time; only the head was empty. Measured: 0
            # labels are shared between taxonomy nodes, so the label alone
            # tells any two subject pages apart.
            _n = results.get("total") or 0
            # A REAL TITLE AND THE SUBJECT'S OWN YEARS. The title was the bare
            # label, and every description said "the Patent and Close Rolls,
            # 1199 to 1509" whatever the subject (SEO audit item 12).
            _label = node["label"][:1].upper() + node["label"][1:]
            _y0, _y1 = spine.tag_year_span(conn, tag_id)
            _span = seo.year_span(str(_y0 or ""), str(_y1 or ""))
            return render(request, "tag.html",
                          {"_conn": conn, "node": node, "results": results,
                           "jsonld": [seo.breadcrumb_jsonld(
                               settings.site_base_url,
                               (("Subjects", "/subjects"),
                                *((a["label"], f"/tag/{a['tag_id']}")
                                  for a in node["ancestry"]),
                                (_label, f"/tag/{tag_id}"))),
                               seo.subject_jsonld(settings.site_base_url,
                                                  tag_id, _label,
                                                  node.get("definition"))],
                           "page_title": seo.span_title(_label, str(_y0 or ""), str(_y1 or "")),
                           "meta_description":
                               (node.get("definition") or "").strip()
                               or f"{seo.count_of(_n, 'entry', 'entries')} "
                                  f"filed under {node['label']} in the "
                                  f"calendared rolls of medieval England"
                                  + (f", {_span}." if _span else "."),
                           # what the canonical names (web/context.py): the
                           # page actually served, after the clamp above
                           "page": results.get("page"),
                           "thin": (results.get("total") or 0) < seo.TAG_INDEX_FLOOR,
                           "q": {"year_from": year_from, "year_to": year_to, "sort": sort}})
        finally:
            conn.close()

    @app.get("/subjects", response_class=HTMLResponse)
    def subjects_index(request: Request):
        """The themes, each with its subjects that index themselves.

        No hub page linked a subject (SEO audit, 10 December 2026: 0 of 19).
        The volume editors' index headings (facet `subject`) are left out:
        many are names or misreadings ("soas", "nigholas"), and sorting
        them is the tag repair's (docs/superpowers/specs/
        2026-09-18-tag-corpus-repair-design.md). Each entry still shows its
        own."""
        conn = get_conn()
        try:
            if not table_exists(conn, "taxonomy"):
                raise HTTPException(status_code=404, detail="No subjects here.")
            rows = [r for r in spine.subjects_that_index(conn, seo.TAG_INDEX_FLOOR)
                    if r["facet"] != "subject"]
            themes = {r["facet"]: {"root": r, "subjects": []}
                      for r in rows if r["kind"] == "facet"}
            for r in rows:
                if r["kind"] != "facet" and r["facet"] in themes:
                    themes[r["facet"]]["subjects"].append(r)
            for t in themes.values():
                t["subjects"].sort(key=lambda r: r["label"].lower())
            themes = sorted(themes.values(), key=lambda t: t["root"]["label"].lower())
            n = sum(len(t["subjects"]) for t in themes)
            return render(request, "subjects.html", {
                "_conn": conn, "themes": themes, "n_subjects": n,
                "floor": seo.TAG_INDEX_FLOOR, "page_title": "Subjects",
                "meta_description":
                    f"{n:,} subjects under {len(themes)} themes, each with "
                    f"{seo.TAG_INDEX_FLOOR} entries or more, in the calendars "
                    "of medieval England's royal records."})
        finally:
            conn.close()


    # ---------- the glossary ------------------------------------------------
    #
    # The one part of this site that CREATES demand rather than capturing it.
    # Search Console, three months: 117 distinct queries and every one a
    # known-item lookup - a person by name, or an exact phrase out of an
    # entry. Not one informational query, because there was no page here that
    # answered one. The corpus records an act 584,660 times and could not say
    # what the act was.
    #
    # web/glossary.py holds the sentences and says plainly that they are
    # written rather than measured. This is the other half: how often the act
    # actually appears, over what years, and which entries to read. Those
    # numbers are the corpus's own.

    def _type_counts(conn) -> dict:
        """Entries per act type, with the years each spans.

        One GROUP BY, memoised against the corpus file, for a page identical
        for every reader. `_document_type_facts` in routes/dimensions.py asks
        a larger version of this question for /document-types; this is
        deliberately the small one - the glossary needs a count and a span per
        type and nothing else, and the two are not worth coupling for that.

        Dates are taken only where the corpus will stand behind them: 405
        entries carry dates outside the advertised span (a misread numeral
        sorts to 1025) and every one of them is date_confidence 'uncertain',
        so an unfiltered MIN() would date the earliest Commission three
        centuries before the corpus begins. /document-types learned this the
        same way.
        """
        return memo_whole_corpus(conn, ("glossary_counts",), lambda: {
            r["primary_type"]: {"n": r["n"], "lo": r["lo"], "hi": r["hi"]}
            for r in conn.execute(
                "SELECT e.primary_type AS primary_type, COUNT(*) AS n,"
                " MIN(CASE WHEN e.date_confidence <> 'uncertain'"
                "     THEN e.entry_date END) AS lo,"
                " MAX(CASE WHEN e.date_confidence <> 'uncertain'"
                "     THEN e.entry_date END) AS hi"
                " FROM entries e WHERE e.primary_type IS NOT NULL"
                f" AND {canonical_sql(conn, 'e')}"
                " GROUP BY e.primary_type")})

    @app.get("/glossary", response_class=HTMLResponse)
    def glossary_index(request: Request):
        """Every act this corpus records, defined, with how often it occurs."""
        conn = get_conn()
        try:
            counts = _type_counts(conn)
            rows = []
            for t in glossary.all_terms():
                c = counts.get(t["code"]) or {}
                rows.append({**t, "n": c.get("n") or 0,
                             "lo": c.get("lo"), "hi": c.get("hi")})
            total = sum(r["n"] for r in rows)
            return render(request, "glossary.html", {
                "_conn": conn, "rows": rows, "total": total,
                "page_title": "What the acts in the rolls are",
                "meta_description": (
                    f"Every kind of act recorded in the calendared rolls of "
                    f"medieval England, defined in a sentence, with how many "
                    f"of the {total:,} classified entries records each and "
                    f"the years it spans."),
                "jsonld": [
                    {"@context": "https://schema.org",
                     "@type": "DefinedTermSet",
                     "name": "Acts of the English royal record calendars",
                     "url": settings.site_base_url.rstrip("/") + "/glossary",
                     "description": (
                         "The kinds of act enrolled in the patent, close, "
                         "fine and charter rolls and the papal registers, "
                         "each defined and counted in this corpus."),
                     "hasDefinedTerm": [
                         {"@type": "DefinedTerm", "name": r["label"],
                          "description": r["short"],
                          "url": (settings.site_base_url.rstrip("/")
                                  + f"/glossary/{r['code']}")}
                         for r in rows]},
                    seo.breadcrumb_jsonld(settings.site_base_url, (
                        ("Help", "/help"), ("Glossary", "/glossary"))),
                ]})
        finally:
            conn.close()

    @app.get("/glossary/{code}", response_class=HTMLResponse)
    def glossary_term(request: Request, code: str):
        """One act: what it is, how often, and entries to read.

        The definition is the whole first paragraph and nothing precedes it.
        That is deliberate and it is the one piece of answer-engine
        mechanics worth designing around: ChatGPT, Perplexity and AI
        Overviews all read the opening sentence or two of a section to decide
        whether it answers the query, and move on if it is scene-setting.
        """
        t = glossary.term((code or "").strip().lower())
        if not t:
            raise HTTPException(status_code=404, detail="No such act.")
        conn = get_conn()
        try:
            c = (_type_counts(conn) or {}).get(t["code"]) or {}
            n = c.get("n") or 0
            # A handful of real entries, earliest first among the dates the
            # corpus trusts. Evidence, and the only internal links on this
            # site that point INTO the entries from written prose.
            examples = conn.execute(
                "SELECT slug, entry_date, raw_date_text,"
                " substr(entry_text, 1, 200) AS head FROM entries"
                " WHERE primary_type = ? AND date_confidence <> 'uncertain'"
                " AND entry_date IS NOT NULL"
                " ORDER BY entry_date LIMIT 6", (t["code"],)).fetchall()
            span = seo.year_span(c.get("lo"), c.get("hi"))
            see = [x for x in (glossary.term(s) for s in t["see"]) if x]
            base = settings.site_base_url.rstrip("/")
            return render(request, "glossary_term.html", {
                "_conn": conn, "t": t, "n": n, "span": span,
                "examples": examples, "see": see,
                "guides": RECORD_GUIDES,
                "page_title": f"{t['label']}: what it means in the rolls",
                "meta_description": (
                    f"{t['short']}"
                    + (f" {n:,} entr{'y' if n == 1 else 'ies'} in this corpus"
                       + (f", {span}" if span else "") + "." if n else "")),
                "jsonld": [
                    {"@context": "https://schema.org",
                     "@type": "DefinedTerm",
                     "name": t["label"],
                     "description": t["short"],
                     "url": f"{base}/glossary/{t['code']}",
                     "inDefinedTermSet": {
                         "@type": "DefinedTermSet",
                         "name": "Acts of the English royal record calendars",
                         "url": f"{base}/glossary"}},
                    seo.breadcrumb_jsonld(settings.site_base_url, (
                        ("Help", "/help"), ("Glossary", "/glossary"),
                        (t["label"], f"/glossary/{t['code']}"))),
                ]})
        finally:
            conn.close()

    # ---------- one page per record series ------------------------------------
    #
    # "What are the patent rolls" is the head term this project ought to own
    # and does not: that ground belongs to Wikipedia, GenGuide and
    # medievalgenealogy.org.uk, all of which explain the records without being
    # able to show any. This site can end the explanation with 584,660 of them.
    #
    # Built on constants.RECORD_SERIES, which already carries a written note
    # and the National Archives manuscript class for each series - the same
    # discipline as the glossary: the prose is editorial and says so, the
    # numbers beside it are the corpus's own. /document-types lists all eight
    # series on one page; these are the eight pages a searcher asking about
    # one of them should land on.

    def _series_facts(conn) -> dict:
        """Per series: entries, years, volumes, and the acts enrolled in it."""
        return memo_whole_corpus(conn, ("series_facts",), lambda: {
            r["code"]: {
                "code": r["code"], "name": r["name"], "n": r["n"],
                "lo": r["lo"], "hi": r["hi"], "volumes": r["volumes"]}
            for r in conn.execute(
                "SELECT rt.code, rt.name, COUNT(e.id) AS n,"
                " COUNT(DISTINCT e.volume_id) AS volumes,"
                " MIN(CASE WHEN e.date_confidence <> 'uncertain'"
                "     THEN e.entry_date END) AS lo,"
                " MAX(CASE WHEN e.date_confidence <> 'uncertain'"
                "     THEN e.entry_date END) AS hi"
                " FROM roll_types rt"
                " LEFT JOIN entries e ON e.roll_type_id = rt.id"
                " GROUP BY rt.id HAVING n > 0")})

    @app.get("/series/{code}", response_class=HTMLResponse)
    def series_page(request: Request, code: str):
        """One record series: what it is, what is in it, what to read."""
        code = (code or "").strip().lower()
        # NOT `meta`. That is base.html's own name for the corpus build facts
        # (build date, entry count, span), which every page's footer reads;
        # passing a series dict under it shadowed the real one and 500ed the
        # whole page on an Undefined in the footer, nowhere near this route.
        series_meta = RECORD_SERIES.get(code)
        conn = get_conn()
        try:
            facts = (_series_facts(conn) or {}).get(code)
            if not series_meta or not facts:
                raise HTTPException(status_code=404,
                                    detail="Unknown record series.")
            rt = conn.execute("SELECT id FROM roll_types WHERE code = ?",
                              (code,)).fetchone()
            # What kinds of act this series actually carries, in the
            # glossary's vocabulary so every row is a link to a definition.
            acts = [dict(r) for r in conn.execute(
                "SELECT primary_type, COUNT(*) AS n FROM entries"
                " WHERE roll_type_id = ? AND primary_type IS NOT NULL"
                " AND primary_type NOT IN ('', 'other')"
                " GROUP BY primary_type ORDER BY n DESC LIMIT 10",
                (rt["id"],))] if rt else []
            vols = [dict(r) for r in conn.execute(
                "SELECT volume_code, title FROM volumes"
                " WHERE roll_type_id = ? ORDER BY ord, volume_code",
                (rt["id"],))] if rt else []
            examples = conn.execute(
                # "The earliest 5" was three acts, two of them printed
                # twice: /series/patent opened on the same Rex Johanni
                # de Manebreg writ and the same G. de Marisco writ in
                # consecutive pairs, each read from a second scan of the
                # same printed page. Every other list on the site
                # collapses those; this one did not.
                "SELECT slug, entry_date, raw_date_text,"
                " substr(entry_text, 1, 200) AS head FROM entries e"
                " WHERE roll_type_id = ? AND date_confidence <> 'uncertain'"
                f"   AND {canonical_sql(conn, 'e')}"
                " AND entry_date IS NOT NULL ORDER BY entry_date LIMIT 5",
                (rt["id"],)).fetchall() if rt else []
            span = seo.year_span(facts.get("lo"), facts.get("hi"))
            n = facts.get("n") or 0
            base = settings.site_base_url.rstrip("/")
            return render(request, "series.html", {
                "_conn": conn, "code": code, "series_meta": series_meta,
                "facts": facts,
                "acts": acts, "vols": vols, "examples": examples,
                "span": span, "n": n, "type_labels": TYPE_LABELS,
                "guides": RECORD_GUIDES,
                "page_title": f"The {facts['name']}: what they are",
                "meta_description": (
                    f"{facts['name']}"
                    + (f" ({series_meta['series']})"
                       if series_meta.get("series") else "")
                    + f": {n:,} calendared entries"
                    + (f", {span}" if span else "")
                    + f", read from {facts['volumes']:,} printed volumes. "
                    + (series_meta.get("note") or "").strip()[:150]),
                "jsonld": [
                    {"@context": "https://schema.org",
                     "@type": "Dataset",
                     "name": f"{facts['name']}: {n:,} calendared entries",
                     "description": (series_meta.get("note") or "").strip(),
                     "url": f"{base}/series/{code}",
                     "isAccessibleForFree": True,
                     "inLanguage": "en",
                     "creator": {"@type": "Organization",
                                 "name": "Reading the Rolls",
                                 "url": base + "/"},
                     **({"temporalCoverage": span.replace(" to ", "/")}
                        if span else {}),
                     "spatialCoverage": {"@type": "Place", "name": "England"},
                     "variableMeasured": ["date", "place of issue",
                                          "persons named", "type of act"]},
                    seo.breadcrumb_jsonld(settings.site_base_url, (
                        ("Browse", "/browse"),
                        ("Document types", "/document-types"),
                        (facts["name"], f"/series/{code}"))),
                ]})
        finally:
            conn.close()

    @app.get("/help", response_class=HTMLResponse)
    def help_page(request: Request):
        return render(request, "help.html", {
            "mode_labels": querylex.MODE_LABELS,
            "type_labels": TYPE_LABELS,
            "page_title": "How to search",
            "meta_description": "Search syntax, fuzzy and phonetic modes, "
                                "Boolean operators and precision controls."})

    @app.get("/api/suggest")
    def api_suggest(request: Request):
        q = (request.query_params.get("q") or "").strip()[:120]
        conn = get_conn()
        try:
            pq = querylex.parse(q)
            return JSONResponse(suggest.suggestions_for(
                conn, q, pq.positive_words()))
        finally:
            conn.close()

    # ---------- static-ish pages -------------------------------------------------

    @app.get("/cite", response_class=HTMLResponse)
    def cite_page(request: Request):
        conn = get_conn()
        try:
            return render(request, "cite.html", {
                "_conn": conn,
                # The corpus is a citable thing like any other, so it gets the
                # SAME control the entry, person, place, volume and reign pages
                # carry rather than a hand-typed blockquote of its own that
                # could drift from them.
                "cite": citations.Citation(
                    citations.corpus_citation_text(
                        settings.site_base_url, built=_built_day(conn)),
                    citations.citation_record(
                        SITE_NAME, "", settings.site_base_url,
                        built=_built_day(conn))),
                "page_title": "How to cite",
                "meta_description": f"How to cite {SITE_NAME} and the "
                                    "underlying calendar sources."})
        finally:
            conn.close()

    def _about_facts(conn) -> dict:
        """Every number the About page quotes, over the whole corpus.

        Measured rather than stored, so the prose cannot drift as the corpus
        grows -- and memoised against the corpus FILE, which keeps that
        promise exactly: a rebuild replaces the file, the stamp changes, and
        the next reader gets the new numbers. What it stops is re-measuring
        them for every visitor, and one of these is a LIKE over the text of
        every entry in a five-gigabyte corpus.
        """
        facts = conn.execute(
            "SELECT COUNT(*) AS n,"
            " ROUND(100.0 * SUM(membrane IS NOT NULL) / COUNT(*)) AS memb,"
            " ROUND(100.0 * SUM(entry_date IS NOT NULL) / COUNT(*)) AS dated"
            " FROM entries").fetchone()
        places = conn.execute(
            "SELECT COUNT(*) AS n, SUM(latitude IS NOT NULL) AS mapped"
            " FROM locations").fetchone()
        # Counted here, never quoted from the run that built them: the
        # judging pass is re-run whenever the corpus changes and a stored
        # figure would go on describing the corpus before last.
        links = {"repetition": 0, "citation": 0, "total": 0, "possible": 0}
        try:
            for r in conn.execute(
                    "SELECT built_by, confidence, COUNT(*) AS n"
                    " FROM entry_links GROUP BY built_by, confidence"):
                links[r["built_by"]] = links.get(r["built_by"], 0) + r["n"]
                links["total"] += r["n"]
                if r["confidence"] == "possible":
                    links["possible"] += r["n"]
        except sqlite3.OperationalError:
            links = None      # built before the judging pass: say nothing
        # The editors' own duplicate markers, counted rather than promised:
        # this page described the editor-noted link as though the corpus
        # were full of them while not one link carried the mark.
        if links is not None:
            links["marked_entries"] = conn.execute(
                "SELECT COUNT(*) FROM entries WHERE entry_text LIKE"
                " '%acated because otherwise%'").fetchone()[0]
            links["editor_attested"] = conn.execute(
                "SELECT COUNT(*) FROM entry_links WHERE editor_attested = 1"
            ).fetchone()[0]
        # The Latin editions CATMuS read again (etl.catmuspages), counted
        # here so the sentence says what this corpus holds, or nothing.
        catmus = None
        try:
            r = conn.execute(
                "SELECT (SELECT COUNT(DISTINCT volume_id) FROM catmus_pages),"
                " (SELECT COUNT(*) FROM catmus_pages),"
                " (SELECT COUNT(DISTINCT entry_id) FROM entry_catmus_pages)"
            ).fetchone()
            if r and r[2]:
                catmus = {"volumes": r[0], "pages": r[1], "entries": r[2]}
        except sqlite3.OperationalError:
            pass              # a corpus built before the layer: say nothing
        return {
            "links": links,
            "catmus": catmus,
            "facts": {"membrane_pct": int(facts["memb"] or 0),
                      "dated_pct": int(facts["dated"] or 0),
                      "people": conn.execute(
                          "SELECT COUNT(*) FROM persons").fetchone()[0],
                      "places": places["n"],
                      "places_mapped": places["mapped"] or 0}}

    @app.get("/about", response_class=HTMLResponse)
    def about_page(request: Request):
        conn = get_conn()
        try:
            m = site_meta(conn)
            report = None
            if m["data_report"]:
                try:
                    report = json.loads(m["data_report"])
                except ValueError:
                    report = None
            counted = memo_whole_corpus(conn, ("about",),
                                        lambda: _about_facts(conn))
            return render(request, "about.html", {
                "_conn": conn, "report": report,
                "links": counted["links"],
                "facts": counted["facts"],
                "catmus": counted.get("catmus"),
                "page_title": "About",
                "meta_description": "Provenance, method and data quality of "
                                    f"{SITE_NAME}."})
        finally:
            conn.close()

    @app.get("/privacy", response_class=HTMLResponse)
    def privacy_page(request: Request):
        return render(request, "privacy.html", {
            "page_title": "Privacy",
            "meta_description": "Privacy note: no tracking, no accounts."})
