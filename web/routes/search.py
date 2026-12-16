"""Search and the pages built on it: /search and its CSV export, the
visualisations and the topic summary. Handler bodies moved out of create_app
unchanged.
"""
from __future__ import annotations

import csv
import io

from urllib.parse import parse_qsl, urlencode

from fastapi import Request
from fastapi.responses import (HTMLResponse, RedirectResponse,
                               StreamingResponse)

from etl.canonical import (excluded_counts, ledger_sentences,
                           place_canonical_sql, place_county_sql)
from etl.db import table_exists
from etl.themes import THEME_LABELS

from .. import freeform, querylex, searchlib, suggest
from ..constants import MONTH_NAMES, TYPE_LABELS
from ..context import _safe_json, regnal_as_read
from ..db import memo_whole_corpus
from ..entries import common_tags


def register(app, ctx) -> None:
    """Attach the search routes."""
    get_conn = ctx.get_conn
    render = ctx.render
    enforce_rate = ctx.enforce_rate
    parse_or_400 = ctx.parse_or_400
    params_dict = ctx.params_dict
    hidden_pairs = ctx.hidden_pairs
    snippet_html = ctx.snippet_html
    item_snip_html = ctx.item_snip_html
    search_url = ctx.search_url
    monarch_names = ctx.monarch_names
    _corpus_facts = ctx.corpus_facts
    settings = ctx.settings

    # ---------- search --------------------------------------------------------

    def apply_freeform(conn, p, request) -> tuple[str | None, str | None]:
        """Free-form understanding: "pardons in Kent under Edward II in the
        1310s" -> structured filters, applied to ``p`` in place.

        Opt-out via ``?literal=1``; extracted values never override filters
        the user set explicitly. Returns the sentence to show the reader and
        the address that turns the reading off, both ``None`` if nothing was
        read.

        WRITTEN ONCE BECAUSE TWO ROUTES MUST AGREE. /search/at has to resolve
        "result 21" against the same set the reader was looking at, and a
        freeform query is rewritten before it is run: had this stayed inline
        in /search, Next on "pardons in Kent" would have walked a different
        result set from the one on screen and landed on the wrong record.
        """
        if not (p.q and request.query_params.get("literal") != "1"
                and freeform.looks_freeform(p.q)):
            return None, None
        # Only counties that still have a page. `Greater London` was carried
        # by four scanner misreadings of Westminster and by nothing else;
        # parsing "pardons in Greater London" into a county filter after the
        # fold would send a reader to an empty result set.
        counties = {r["c"] for r in conn.execute(
            "SELECT DISTINCT c FROM (SELECT"
            f" {place_county_sql(conn)} AS c FROM locations l WHERE "
            + place_canonical_sql(conn) + ") WHERE c IS NOT NULL")}
        fp = freeform.parse(p.q, counties)
        if not fp:
            return None, None
        literal_url = search_url(params_dict(p, literal="1"))
        if not p.kings and fp.get("kings"):
            p.kings = fp["kings"]
        for fld in ("roll", "county", "etype", "date_from", "date_to"):
            if not getattr(p, fld) and fp.get(fld):
                setattr(p, fld, fp[fld])
        p.q = fp.get("q", p.q)
        return fp["interpreted"], literal_url

    @app.get("/search", response_class=HTMLResponse)
    def search(request: Request):
        enforce_rate(request, "search", settings.rl_search)
        p = parse_or_400(request)
        conn = get_conn()
        try:
            interpreted, literal_url = apply_freeform(conn, p, request)
            # a place, person or volume filter may arrive as a slug (from a
            # link) or as a name (from the form): settle it before anything
            # counts or describes it
            filter_names = searchlib.resolve_named(conn, p)
            result = searchlib.run_search(conn, p, settings.page_size)
            rows = result["rows"]
            total = result["total"]

            # Person-aware search: a modern spelling ("Sackville") should reach
            # medieval variants via the persons/person_variants tables.
            people = searchlib.match_people(conn, p.q) if p.q else []
            people_fallback = False
            if p.q and total == 0 and people:
                rows, total = searchlib.search_by_people(
                    conn, p, [pp["id"] for pp in people],
                    settings.page_size, p.page)
                people_fallback = total > 0
                if people_fallback:
                    # the counts must describe the rows actually shown, not
                    # the text search that found none of them
                    result["items"] = searchlib.people_item_analytics(
                        conn, p, [pp["id"] for pp in people])

            # surface a strong place / family match too (not just people), so
            # "bordeaux" offers the place and "sackville" the family up top.
            # only confident hits, capped, minor matches stay out of the way.
            top_places, top_families = [], []
            if p.q and len(p.q) >= 3:
                top_places = [pl for pl in searchlib.match_places(conn, p.q, 3)
                              if pl["score"] >= 0.8][:3]
                top_families = searchlib.match_families(conn, p.q, 3)
            # the editors' own subject heads: q matching a printed-index
            # subject tag offers "entries the editors filed under this"
            subject_match = None
            if p.q and len(p.q) >= 4 and table_exists(conn, "entry_subjects"):
                sm = conn.execute(
                    "SELECT subject, COUNT(*) AS n FROM entry_subjects"
                    " WHERE subject = ? COLLATE NOCASE"
                    " OR subject = ? COLLATE NOCASE"
                    " GROUP BY subject ORDER BY n DESC LIMIT 1",
                    (p.q.strip(), p.q.strip().rstrip("s"))).fetchone()
                if sm and sm["n"] >= 2:
                    subject_match = {"subject": sm["subject"], "n": sm["n"],
                                     "url": search_url({"tag": sm["subject"]})}

            pages = max(1, (total + settings.page_size - 1) // settings.page_size)
            pages = min(pages, settings.max_page)

            base = params_dict(p)
            facet_groups = []
            f = result["facets"]
            if f:
                # NO "KING" GROUP. A reign is a date range, and this page
                # already has one control for dates: the time bar above the
                # results, drawn over the years the hits actually fall in.
                #
                # "we have so much redundancy in these ways: like why filter
                # by decade when we have the little date thing?" and, the
                # next morning, "i said to KEEP the time bar line for
                # filtering and get rid of decades/king". The person page did
                # that in August; this page kept twelve reign links beside the
                # bar, which is the same redundancy in the same words -- three
                # chips for two hundred years, the calendar again, coarser.
                #
                # The reigns are NOT gone from the site: /kings and
                # /king/<code> are pages about them, and the advanced panel
                # still offers reign checkboxes, where a reader stacks filters
                # on purpose and they combine rather than compete.
                facet_groups.append(("Roll type", [
                    {"label": r["label"], "n": r["n"], "active": p.roll == r["code"],
                     "url": search_url(params_dict(p, page=None, roll=(
                         None if p.roll == r["code"] else r["code"])))}
                    for r in f.get("rolls", [])]))
                facet_groups.append(("Act type", [
                    # entries, not acts: this filter selects documents, and a
                    # document can enrol the same kind of act twice
                    {"label": TYPE_LABELS.get(b["type"], b["type"]),
                     "n": b["entries"], "active": p.etype == b["type"],
                     "url": search_url(params_dict(p, page=None, etype=(
                         None if p.etype == b["type"] else b["type"])))}
                    for b in result["items"].get("by_type", [])[:12]]))
                facet_groups.append(("Date confidence", [
                    {"label": r["label"], "n": r["n"], "active": p.conf == r["code"],
                     "url": search_url(params_dict(p, page=None, conf=(
                         None if p.conf == r["code"] else r["code"])))}
                    for r in f.get("confs", [])]))
                facet_groups.append(("County", [
                    {"label": r["label"], "n": r["n"],
                     "active": (p.county or "").lower() == (r["label"] or "").lower(),
                     "url": search_url(params_dict(p, page=None, county=(
                         None if (p.county or "").lower() == (r["label"] or "").lower()
                         else r["label"])))}
                    for r in f.get("counties", [])]))
                facet_groups.append(("Place", [
                    {"label": r["label"], "n": r["n"], "active": p.location == r["code"],
                     "url": search_url(params_dict(p, page=None, location=(
                         None if p.location == r["code"] else r["code"])))}
                    for r in f.get("locations", [])]))

            monarch_opts = conn.execute(
                "SELECT short_code, name FROM monarchs ORDER BY reign_start"
            ).fetchall()

            corpus = _corpus_facts(conn)

            def menu(key, whole_corpus):
                """A filter menu's choices. Counted over this search when there
                is one to count over, and otherwise offered without a number:
                the corpus-wide figure is not what choosing it returns."""
                scoped = result["menus"].get(key) if result["menus"] else None
                if scoped:
                    return scoped
                return [{"code": o["code"], "label": o.get("name") or o["label"],
                         "n": None} for o in whole_corpus]

            filters = searchlib.active_filters(
                p, monarch_names(conn), filter_names)

            def _dropped(fl):
                """The parameter change that removes this one filter."""
                out = {fl["field"]: fl["drop"]}
                if fl.get("also"):
                    out[fl["also"]] = None      # a date span has two ends
                return out

            # A name typed into the place or person field that the corpus does
            # not hold would otherwise return nothing and leave the reader to
            # guess whether the place is absent or the spelling is. Say which
            # name failed and offer the nearest ones the corpus does hold.
            unmatched = []
            for field in ("location", "mentions", "person"):
                typed = getattr(p, field)
                if not typed or field in filter_names:
                    continue
                near = (searchlib.match_people(conn, typed, 5)
                        if field == "person"
                        else searchlib.match_places(conn, typed, 5))
                unmatched.append({
                    "field": field, "typed": typed,
                    "kind": "person" if field == "person" else "place",
                    "near": [{"name": n.get("canonical_name"),
                              "url": search_url(params_dict(
                                  p, page=None, **{field: n["slug"]}))}
                             for n in near]})

            # A filter VALUE the corpus cannot hold is the same failure one
            # step along, and it read worse: "0 entries. Try fewer words",
            # which puts the fault on the reader's query. conf=exact is the
            # standing case, every date here is reconstructed and the corpus
            # holds only inferred and uncertain, and the value survives in
            # bookmarks and links after the menu stopped offering it. Say
            # which control is empty and what the corpus does hold.
            empty_filters = []

            def _dead(field, label, holds, words):
                empty_filters.append({
                    "label": label, "holds": holds, "words": words,
                    "url": search_url(params_dict(p, page=None,
                                                  **{field: None}))})

            if p.conf and p.conf not in corpus["confidences"]:
                _dead("conf", f"date confidence: {p.conf}",
                      ", ".join(corpus["confidences"]),
                      "Every date in this corpus is reconstructed from the "
                      "roll, so none of them is recorded as stated outright.")
            if p.feast and not corpus["has_feasts"]:
                _dead("feast", f"feast day: {p.feast}", "",
                      "No entry in this corpus records a feast day. The dates "
                      "were read as dates, not resolved back to the church "
                      "calendar, so this field has nothing to match.")
            if p.etype and p.etype not in {a["code"] for a in corpus["act_types"]}:
                _dead("etype", f"act type: {TYPE_LABELS.get(p.etype, p.etype)}",
                      ", ".join(sorted(TYPE_LABELS.get(a["code"], a["code"])
                                       for a in corpus["act_types"][:8])),
                      "No act of that kind was segmented out of this corpus.")
            if p.roll and p.roll not in {s["code"] for s in corpus["series_codes"]}:
                _dead("roll", f"series: {p.roll}",
                      ", ".join(s["code"] for s in corpus["series_codes"]),
                      "That series is not among the ones read here.")

            # Focus mode: the best matching sentence(s) per entry.
            focus = request.query_params.get("focus") == "1"
            item_snips = {}
            if focus and rows:
                item_snips = searchlib.item_snippets(
                    conn, [r["id"] for r in rows], p)

            # verbatim re-enrolments (same roll, same text, "The like" runs
            # repeated membrane after membrane) fold into one result
            results, grouped = [], {}
            for r in rows:
                key = ((r["volume_id"], r["text_hash"])
                       if r["text_hash"] else None)
                if key and key in grouped:
                    grouped[key]["repeats"].append(r)
                    continue
                snip = item_snip_html(item_snips.get(r["id"])) if focus else None
                item = {"row": r, "snippet": snip or snippet_html(r),
                        "focused": bool(snip), "repeats": []}
                if key:
                    grouped[key] = item
                results.append(item)

            suggestions = suggest.suggestions_for(conn, p.q, result["tokens"]) \
                if p.q else {"spelling": [], "concept": None}

            export_url = None
            if p.advanced or p.has_filters() or p.q:
                qpart = search_url(base)
                export_url = ("/search/export.csv" + qpart[7:]) \
                    if qpart != "/search" else "/search/export.csv"

            return render(request, "search.html", {
                "_conn": conn,
                "p": p, "results": results, "total": total,
                "pages": pages, "fuzzy": result["fuzzy"],
                # what the canonical names (web/context.py). A route that
                # paginates MUST declare the page it served: the canonical
                # now carries a page number only when one is declared, so
                # that non-paginating pages stop minting ?page=N duplicates.
                "page": min(p.page, pages) if pages else 1,
                # The list marker and the result cursor both need to know
                # where this page starts in the whole result set, and they
                # must agree: the template used to hardcode 20 for the <ol>
                # start, which would have put "result 41 of 412" beside a
                # marker reading 21 the day this setting changed.
                "page_size": settings.page_size,
                "people": people, "people_fallback": people_fallback,
                "top_places": top_places, "top_families": top_families,
                "subject_match": subject_match,
                "facet_groups": facet_groups,
                # THE TIMEBAR, the same control every other list of entries
                # carries. Its surface is this search counted by year with
                # the year filter left out, so the plot spans everywhere the
                # query reaches and the handles can always be dragged back
                # out again. It submits to /search, so it has to hand over
                # every other filter in force as a hidden field: a GET form
                # sends its fields and nothing else, and the query string on
                # the action is discarded. Dropping the page is deliberate,
                # narrowing the years puts a reader on page 1 of a shorter
                # list, not on page 14 of one that no longer has fourteen.
                "year_series": result["year_series"],
                "timebar_hidden": hidden_pairs(
                    base, skip=("date_from", "date_to", "page")),
                "timebar_reset": search_url(params_dict(
                    p, page=None, date_from=None, date_to=None)),
                "monarch_opts": monarch_opts,
                # What each menu may offer, counted over THIS search. The
                # counts used to be corpus wide, so a search for "pardon"
                # (18,834 entries) offered "Papal Registers (21,492)" and
                # choosing it returned fifteen.
                "roll_opts": menu("rolls", corpus["series_codes"]),
                "etype_opts": menu("etypes", [
                    {"code": a["code"], "n": a["n"],
                     "label": TYPE_LABELS.get(a["code"], a["code"])}
                    for a in corpus["act_types"] if a["code"] in TYPE_LABELS]),
                "conf_opts": menu("confs", [{"code": c, "n": None,
                                             "label": c.capitalize()}
                                            for c in corpus["confidences"]]),
                # a field that can match nothing is a dead end, not a filter
                "has_feasts": corpus["has_feasts"],
                "item_counts": result["items"],
                "explain": result["explain"],
                # each one carries the link that takes it off again
                "filters": [
                    dict(fl, url=search_url(params_dict(
                        p, page=None, **_dropped(fl))))
                    for fl in filters],
                "filter_names": filter_names, "unmatched": unmatched,
                "empty_filters": empty_filters,
                "interpreted": interpreted, "literal_url": literal_url,
                "suggestions": suggestions,
                "mode_labels": querylex.MODE_LABELS,
                "focus": focus,
                "type_labels": TYPE_LABELS, "theme_labels": THEME_LABELS,
                "tag_opts": common_tags(settings.db_path),
                "topic_url": search_url(params_dict(p, page=None)).replace(
                    "/search", "/topic", 1),
                "page_url": lambda n: search_url(params_dict(p, page=n if n > 1 else None)),
                "clear_url": search_url({"q": p.q, "mode": p.mode if p.mode != "auto" else None,
                                         "whole_word": "1" if p.whole_word else None,
                                         "advanced": "1" if p.advanced else None}),
                "focus_toggle_url": search_url(params_dict(
                    p, focus=None if focus else "1")),
                "toggle_mode_url": search_url(params_dict(
                    p, advanced=None if p.advanced else "1")),
                "export_url": export_url,
                "page_title": (f"Search: {p.q}" if p.q else "Search"),
                # A results page that quietly drops 15% of the corpus is
                # hiding an editorial decision. etl.canonical decides which
                # entries count; this says so, in the same words everywhere.
                # A corpus constant, so counted once per corpus: it was a
                # scan of all 584,660 rows of entry_identity on every search,
                # 650 to 700 ms of each one, measured on the served corpus.
                "exclusion_ledger": ledger_sentences(memo_whole_corpus(
                    conn, ("excluded_counts",),
                    lambda: excluded_counts(conn))),
                "meta_description": "Search the Calendar of Patent Rolls and Close "
                                    "Rolls by keyword, date, king, place and county.",
            })
        finally:
            conn.close()

    # ---------- one step along the result set ---------------------------------

    @app.get("/search/at")
    def search_at(request: Request):
        """Result ``n`` of a search, as a redirect to the record itself.

        This is what Previous and Next on a record point at. The record page
        cannot know the order of a result set it was never given, and giving
        it one would mean carrying a list of slugs through the address bar, so
        position is resolved here, where the search already lives, and the
        reader lands on the record rather than on a page about the record.

        A REDIRECT AND NOT A PAGE. There stays exactly one address per record,
        so the cursor never becomes a second way to read one and no permalink
        is invented (R-67). It is a 302 and not a 301 because which record is
        twenty-first is a fact about today's corpus: the next volume read will
        move it, and a cached 301 would send a reader to the wrong record
        forever.

        WHEN IT CANNOT ANSWER IT SENDS THE READER TO THEIR OWN RESULTS. Off
        the end of the set, a set that changed underneath them, a position
        past the last page this site serves: in every case the results they
        asked for are both the honest answer and where they were heading.
        """
        enforce_rate(request, "search", settings.rl_search)
        p = parse_or_400(request)
        conn = get_conn()
        try:
            apply_freeform(conn, p, request)
            back = search_url(params_dict(p))
            try:
                n = int(request.query_params.get("n") or 0)
            except (TypeError, ValueError):
                n = 0
            if n < 1 or n > searchlib.CURSOR_MAX_TOTAL:
                return RedirectResponse(back, status_code=302)
            page, idx = searchlib.cursor_page(n, settings.page_size)
            if page > settings.max_page:
                return RedirectResponse(back, status_code=302)

            p.page = page
            searchlib.resolve_named(conn, p)
            result = searchlib.run_search(conn, p, settings.page_size)
            rows = result["rows"]
            if idx >= len(rows):
                return RedirectResponse(back, status_code=302)

            # The search carried onward, with `page` set to the page that
            # actually holds this record. Without that, walking from result 20
            # to result 21 would leave "All results" pointing at page 1 while
            # the reader stood on a record from page 2.
            pairs = [(k, v) for k, v in
                     parse_qsl(request.url.query, keep_blank_values=False)
                     if k not in ("n", "of", "page")]
            if page > 1:
                pairs.append(("page", str(page)))
            # the list's own relative address, the shape searchlib.result_cursor
            # reads: path and query together, so one component on the record
            # serves a search and an entry list alike
            onward = {"in": "/search?" + urlencode(pairs), "n": n,
                      # counted here, not carried: this route has just run the
                      # search, so it knows the total the reader was told
                      "of": result["total"]}
            if p.q:
                onward = {"q": p.q, **onward}
            return RedirectResponse(
                f"/entry/{rows[idx]['slug']}?{urlencode(onward)}",
                status_code=302)
        finally:
            conn.close()

    @app.get("/search/export.csv")
    def search_export(request: Request):
        enforce_rate(request, "export", settings.rl_export)
        p = parse_or_400(request)
        conn = get_conn()
        try:
            result = searchlib.run_search(conn, p, settings.page_size,
                                          with_facets=False,
                                          limit_override=settings.csv_max_rows)
            buf = io.StringIO()
            w = csv.writer(buf)
            # in text-restricted mode the export carries the derived metadata
            # but not the transcribed text, just a REF link to the source
            restricted = settings.text_restricted
            cols = ["slug", "site_url", "entry_date", "date_confidence",
                    "regnal_year", "king", "roll_type", "volume", "membrane",
                    "location", "county", "feast_day", "source", "source_url"]
            w.writerow(cols if restricted else cols + ["entry_text"])
            for r in result["rows"]:
                row = [
                    r["slug"], f"{settings.site_base_url}/entry/{r['slug']}",
                    r["entry_date"], r["date_confidence"],
                    regnal_as_read(r["king_code"], r["regnal_year"]),
                    r["king_name"], r["roll_code"], r["volume_code"],
                    r["membrane"], r["location_name"], r["county"],
                    r["feast_day"], r["source"], r["source_url"]]
                if not restricted:
                    row.append(r["entry_text"])
                w.writerow(row)
            buf.seek(0)
            headers = {"Content-Disposition":
                       'attachment; filename="patent-rolls-results.csv"'}
            return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                     headers=headers)
        finally:
            conn.close()

    # ---------- visualizations -------------------------------------------------

    @app.get("/viz", response_class=HTMLResponse)
    def viz(request: Request):
        p = parse_or_400(request)
        conn = get_conn()
        try:
            names = searchlib.resolve_named(conn, p)
            # NO MEMO HERE, AND THE REASON IS WORTH KEEPING. /viz measured
            # 17.9s in the surface check, so a route-level
            # memo_whole_corpus went round this call on 21 September. It was
            # a second cache over a cache: searchlib._facets and
            # searchlib._item_analytics already memoise on the same corpus
            # stamp, and run_stats(conn, p) unfiltered is 20.7s cold and
            # 0.01s WARM with nothing added. The 17.9s was the first request
            # after a restart, measured once, and read as the page's speed.
            #
            # scripts/smoke_surface.sh now asks twice and reports both, so
            # the next reader of that table can tell a cold start from a
            # slow page. See test_viz_cache_never_serves_a_filter, which is
            # kept: it guards the property those inner memos have to have.
            stats = searchlib.run_stats(conn, p)
            base = params_dict(p)
            return render(request, "viz.html", {
                "_conn": conn, "p": p, "stats": stats,
                "stats_json": _safe_json(stats),
                "filter_bits": searchlib.describe_filters(
                    p, monarch_names(conn), names),
                "carried": hidden_pairs(base, skip=("q", "gran")),
                "month_names": MONTH_NAMES,
                "gran_options": searchlib.GRAN_CODES,
                "gran_url": lambda g: search_url(params_dict(p, gran=g)).replace(
                    "/search", "/viz", 1),
                "search_link": search_url(base),
                "topic_url": search_url(base).replace("/search", "/topic", 1),
                "page_title": "Visualizations",
                "meta_description": "Charts of entries per year, month "
                                    "of the year, feast day and roll "
                                    "type."})
        finally:
            conn.close()

    # ---------- topic summary -------------------------------------------------

    @app.get("/topic", response_class=HTMLResponse)
    def topic(request: Request):
        """A single analytical dossier for a query: counts, trend, geography,
        co-occurring acts, spelling/concept suggestions, related searches."""
        enforce_rate(request, "search", settings.rl_search)
        p = parse_or_400(request)
        conn = get_conn()
        try:
            names = searchlib.resolve_named(conn, p)
            # No facets and no filter menus: this page renders neither, and
            # building them cost it a second and a half of sidebar it then
            # threw away. The act and people analytics it DOES show are
            # handed to run_stats rather than counted a second time.
            result = searchlib.run_search(conn, p, settings.page_size,
                                          with_facets=False)
            stats = searchlib.run_stats(conn, p, items=result["items"])
            tokens = result["tokens"]
            suggestions = suggest.suggestions_for(conn, p.q, tokens) if p.q else \
                {"spelling": [], "concept": None}
            sample = [{"row": r, "snippet": snippet_html(r)}
                      for r in result["rows"][:8]]
            base = params_dict(p)
            return render(request, "topic.html", {
                "_conn": conn, "p": p, "total": result["total"],
                "item_counts": result["items"], "explain": result["explain"],
                # an auto-built search that shows only its results is
                # indistinguishable from a broken one, on this page too
                "filter_bits": searchlib.describe_filters(
                    p, monarch_names(conn), names),
                "stats": stats, "stats_json": _safe_json(stats),
                "suggestions": suggestions, "sample": sample,
                "month_names": MONTH_NAMES, "type_labels": TYPE_LABELS,
                "fuzzy": result["fuzzy"],
                "search_link": search_url(base),
                "viz_link": search_url(base).replace("/search", "/viz", 1),
                "export_url": ("/search/export.csv" + (search_url(base)[7:]
                              if search_url(base) != "/search" else "")),
                "gran_url": lambda g: search_url(params_dict(p, gran=g)).replace(
                    "/search", "/topic", 1),
                "gran_options": searchlib.GRAN_CODES,
                "page_title": (f"{p.q}: topic analysis" if p.q
                               else "Topic analysis"),
                "meta_description": (f"Temporal, geographic and statistical "
                                     f"analysis of “{p.q}” across the Patent and "
                                     f"Close Rolls." if p.q else
                                     "Build an analytical summary for any query.")})
        finally:
            conn.close()
