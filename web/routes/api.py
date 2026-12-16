"""The read-only JSON API: full-text search, one entry, corpus stats, mapped places.

Self-contained JSON endpoints, moved out of create_app unchanged. They share the
entity fetch and row serialisation with the page handlers through the AppContext,
so a page and its /api row can never carry different numbers.
"""
from __future__ import annotations

import sqlite3

from fastapi import Request
from fastapi.responses import JSONResponse

from .. import citations, searchlib


def register(app, ctx) -> None:
    """Attach the JSON API routes."""
    get_conn = ctx.get_conn
    settings = ctx.settings
    enforce_rate = ctx.enforce_rate
    parse_or_400 = ctx.parse_or_400
    serialize_entry_row = ctx.serialize_entry_row
    fetch_entry = ctx.fetch_entry
    mapped_places = ctx.mapped_places
    _built_day = ctx.built_day

    @app.get("/api/search")
    def api_search(request: Request):
        enforce_rate(request, "search", settings.rl_search)
        p = parse_or_400(request)
        conn = get_conn()
        try:
            result = searchlib.run_search(conn, p, settings.page_size)
            rows, total = result["rows"], result["total"]
            people = searchlib.match_people(conn, p.q) if p.q else []
            people_fallback = False
            if p.q and total == 0 and people:
                rows, total = searchlib.search_by_people(
                    conn, p, [pp["id"] for pp in people],
                    settings.page_size, p.page)
                people_fallback = total > 0
            return JSONResponse({
                "query": p.q, "page": p.page, "total": total,
                "fuzzy_fallback": result["fuzzy"],
                "people_fallback": people_fallback,
                "people": [
                    {k: pp[k] for k in
                     ("slug", "canonical_name", "status", "entry_count", "score")}
                    for pp in people
                ],
                "results": [serialize_entry_row(r) for r in rows],
            })
        finally:
            conn.close()

    @app.get("/api/entry/{slug}")
    def api_entry(slug: str):
        conn = get_conn()
        try:
            e = fetch_entry(conn, slug)
            persons = conn.execute(
                "SELECT p.slug, p.canonical_name, p.status, ep.confidence, ep.method"
                " FROM entry_persons ep JOIN persons p ON p.id = ep.person_id"
                " WHERE ep.entry_id = ?", (e["id"],)).fetchall()
            out = serialize_entry_row(e, full_text=True)
            out["citation"] = citations.entry_citation_text(
                e, settings.site_base_url, built=_built_day(conn))
            out["persons"] = [dict(r) for r in persons]
            try:
                out["related_enrolments"] = [dict(r) for r in conn.execute(
                    "SELECT l.kind, l.built_by, l.scope, l.direction,"
                    " l.confidence, l.note, l.similarity, l.editor_attested,"
                    " o.slug FROM entry_links l"
                    " JOIN entries o ON o.id = CASE WHEN l.entry_id = ?1"
                    "   THEN l.other_id ELSE l.entry_id END"
                    " WHERE ?1 IN (l.entry_id, l.other_id)"
                    " ORDER BY l.built_by, l.confidence DESC, o.entry_date",
                    (e["id"],))]
            except sqlite3.OperationalError:
                pass
            return JSONResponse(out)
        finally:
            conn.close()

    @app.get("/api/stats")
    def api_stats(request: Request):
        p = parse_or_400(request)
        conn = get_conn()
        try:
            return JSONResponse(searchlib.run_stats(conn, p))
        finally:
            conn.close()

    @app.get("/api/places")
    @app.get("/api/places.json")
    def api_places():
        conn = get_conn()
        try:
            # the one query the map itself uses, so the island and the fallback
            # fetch can never carry different counts (mapped_places)
            return JSONResponse(
                {"places": [dict(r) for r in mapped_places(conn)]})
        finally:
            conn.close()
