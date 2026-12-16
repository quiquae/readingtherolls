"""The facsimile routes: the web-sized page image for an entry and the deep-zoom
IIIF endpoints (info.json + tiles). The proxy answers only for volumes this
corpus was read from; that set is per app, read once from the served database.
Handler bodies moved out of create_app unchanged.
"""
from __future__ import annotations

import sqlite3

from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse, Response

from etl import iiif
from ..facsimile import (ScanUnavailable, _facsimile_bytes, _ia_identifier,
                         _iiif_info, _iiif_tile)

# A leaf this machine holds no copy of is taken from the Archive's zip the
# first time it is asked for, and the Archive can be slow to send a page
# nobody has asked for lately. That is not a missing page, so it is never
# a 404: it says so, and when to ask again. Non-200s are never cached
# (web/app.py), so the edge cannot keep the refusal.
NOT_YET = ("The Internet Archive has not sent this page's image yet. A page"
           " nobody has asked for lately can take a minute; try again shortly.")
RETRY_AFTER = {"Retry-After": "30"}


def register(app, ctx) -> None:
    """Attach the facsimile routes."""
    get_conn = ctx.get_conn
    settings = ctx.settings

    @app.get("/facsimile/{slug}")
    def facsimile(slug: str):
        """The scanned page image behind an OCR'd entry, served same-origin so it
        loads under the strict img-src 'self' CSP. The IA id + leaf come from the
        entry row, so a slug either maps to one of our IA pages or 404s, the
        proxy can never be pointed at arbitrary content."""
        conn = get_conn()
        try:
            row = conn.execute("SELECT source, source_url, leaf FROM entries"
                               " WHERE slug = ?", (slug,)).fetchone()
        except sqlite3.OperationalError:
            row = None
        finally:
            conn.close()
        if not row or row["source"] != "ia" or row["leaf"] is None:
            raise HTTPException(status_code=404, detail="No facsimile for this entry.")
        ident = _ia_identifier(row["source_url"])
        if not ident:
            raise HTTPException(status_code=404, detail="No facsimile for this entry.")
        data = _facsimile_bytes(settings.db_path.parent, ident, int(row["leaf"]))
        if not data:
            raise HTTPException(status_code=404, detail="Scanned page unavailable.")
        return Response(content=data, media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=604800"})

    # The deep-zoom proxy answers only for pages of the books this corpus was
    # read from, between the first and the last leaf its entries cite: 116
    # items, 64,889 leaves on 23 November 2026, read once in about 3 s. A page
    # inside that span is in the book even where no entry is filed on it (leaf
    # 113 of Close Edward III vol. 1 holds the end of an act filed on 112); a
    # leaf past it is refused HERE, before any outbound call, because the
    # Archive answers a member its zip lacks 503, as it answers a page it is
    # slow to send, so past this point the two cannot be told apart. This is
    # also what keeps the proxy from being an open image relay. A corpus with
    # no `leaf` column cites no page, and every request is refused.
    _ia_spans: dict[str, tuple[int, int]] = {}

    def corpus_ia_spans() -> dict[str, tuple[int, int]]:
        if not _ia_spans:
            conn = get_conn()
            try:
                for r in conn.execute(
                        "SELECT source_url, MIN(leaf) AS first, MAX(leaf) AS last"
                        " FROM entries WHERE source = 'ia' AND leaf IS NOT NULL"
                        " GROUP BY source_url"):
                    ident = _ia_identifier(r["source_url"])
                    try:
                        first, last = int(r["first"]), int(r["last"])
                    except (TypeError, ValueError):
                        continue
                    if ident and iiif.valid_target(ident, last):
                        lo, hi = _ia_spans.get(ident, (first, last))
                        _ia_spans[ident] = (min(lo, first), max(hi, last))
            except sqlite3.OperationalError:
                pass
            finally:
                conn.close()
        return _ia_spans

    def _iiif_guard(ident: str, leaf: int) -> None:
        span = corpus_ia_spans().get(ident) if iiif.valid_target(ident, leaf) else None
        if not span or not span[0] <= int(leaf) <= span[1]:
            raise HTTPException(status_code=404,
                                detail="Not a scanned page of this corpus.")

    @app.get("/facsimile/iiif/{ident}/{leaf}/info.json")
    def facsimile_info(request: Request, ident: str, leaf: int):
        """The IIIF Image API description of one scanned leaf, pointing at this
        site rather than at the Archive, so the deep-zoom viewer stays inside
        the 'self' CSP and no reader is handed to a third party."""
        _iiif_guard(ident, leaf)
        self_id = f"{settings.site_base_url}/facsimile/iiif/{ident}/{leaf}"
        try:
            doc = _iiif_info(settings.db_path.parent, ident, leaf, self_id)
        except ScanUnavailable:
            raise HTTPException(status_code=503, detail=NOT_YET,
                                headers=RETRY_AFTER)
        if not doc:
            raise HTTPException(status_code=404,
                                detail="Not a scanned page of this corpus.")
        return JSONResponse(doc, headers={
            "Cache-Control": "public, max-age=604800",
            # a IIIF client may be a different origin; the description is public
            "Access-Control-Allow-Origin": "*"})

    @app.get("/facsimile/iiif/{ident}/{leaf}/{region}/{size}/{rotation}/{quality}")
    def facsimile_tile(ident: str, leaf: int, region: str, size: str,
                       rotation: str, quality: str):
        """One tile of one scanned leaf, cut here from the leaf's own image.
        Every path segment is matched against the IIIF grammar in etl.iiif
        before anything is fetched, and the item must be one of ours, so this
        cannot be aimed elsewhere."""
        _iiif_guard(ident, leaf)
        try:
            data = _iiif_tile(settings.db_path.parent, ident, leaf, region, size,
                              rotation, quality)
        except ScanUnavailable:
            raise HTTPException(status_code=503, detail=NOT_YET,
                                headers=RETRY_AFTER)
        if data is None:
            raise HTTPException(status_code=404, detail="No such image region.")
        return Response(content=data, media_type=iiif.media_type(quality),
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})
