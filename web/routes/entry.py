"""The entry page, /random, and the readable-entry sampler the front door also
uses (published as ctx.random_readable_entry). Handler bodies moved out of
create_app unchanged.
"""
from __future__ import annotations

import random
import sqlite3
import threading

from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from etl import iiif
from etl.aalt.ocr_tesseract import OCR_REVIEW_THRESHOLD
from etl.canonical import canonical_sql
from etl.db import table_exists

from .. import citations, glossary, searchlib, seo, reading, spine
from ..featured import card as featured_card
from ..inline import first_of_each, inline_candidates, marked_acts
from ..constants import (CITATION_LABELS, CONFIDENCE_HELP, ISSUE_LABELS,
                         ISSUE_TYPES, PAGE_CITE_WORDS, REPETITION_LABELS,
                         SAME_PLACE_MAX, SCOPE_WORDS, TYPE_LABELS)
from ..context import _safe_json
from ..entries import (_focus_terms, _item_matches, _tier, editors_marker,
                       fetch_entry)
from ..printed_index import _index_subjects
from ..textfmt import _highlight


def register(app, ctx) -> None:
    """Attach the entry routes."""
    get_conn = ctx.get_conn
    render = ctx.render
    search_url = ctx.search_url
    _built_day = ctx.built_day
    make_flag_token = ctx.make_flag_token
    settings = ctx.settings

    # The front door shows one entry from the rolls. Two things were wrong with
    # drawing it with ORDER BY RANDOM(): it read every one of the 468,950 rows,
    # including their text, to keep a single line (seconds, on every visit to
    # the busiest page on the site), and it was as likely to land on a mangled
    # margin as on a sentence. A reader meeting this site for the first time
    # was shown "p ipm Epm. , ,..HRzx Vié Norf salt".
    #
    # So: sample by id, which is the rowid and therefore an index seek, and ask
    # for an entry whose reading the corpus stands behind. The gates are the
    # ones the entry page itself uses to decide whether to flag a reading, so
    # the front door cannot show what an entry page would mark as suspect.
    # Nothing is hidden by this: /random and search still reach every entry.
    # Each gate names the column it needs, because not every corpus has every
    # one of them: ocr_confidence arrived with the OCR pipeline and the base
    # schema still does not declare it. A gate whose column is absent is
    # dropped rather than crashing the busiest page on the site.
    _FEATURE_GATES = (
        ("entry_text", "e.entry_text IS NOT NULL AND length(e.entry_text) >= 120"),
        # a fragment of a neighbouring entry, or a bare cross-reference
        ("entry_text", "e.entry_text NOT LIKE '[m.%'"),
        ("entry_text", "e.entry_text NOT LIKE 'The like%'"),
        # a date the corpus can defend, so the card can be honestly headed
        ("entry_date", "e.entry_date IS NOT NULL"),
        ("date_confidence", "COALESCE(e.date_confidence,'') <> 'uncertain'"),
        # the same threshold the entry page flags "needs review" below
        ("ocr_confidence",
         f"(e.ocr_confidence IS NULL OR"
         f" e.ocr_confidence >= {int(OCR_REVIEW_THRESHOLD)})"),
    )

    def _feature_where(conn: sqlite3.Connection) -> str:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
        parts = [sql for col, sql in _FEATURE_GATES if col in cols]
        # AND THE COPY THIS SITE COUNTS. Not a seventh hand-written gate:
        # `canonical_sql` is the one predicate the lists, the counts and the
        # search all use, and it degrades on its own for a corpus built
        # before `is_canonical`.
        #
        # Without it the serendipity button sent readers to pages the site
        # itself disowns. Measured through the domain on 2026-09-26, ONE IN
        # TWELVE /random clicks landed on an entry headed "Not counted here.
        # A second scan of a page this site already holds." Owner-reported,
        # and reported before this.
        parts.append(canonical_sql(conn, "e"))
        return " AND ".join(parts) or "1"

    # Every id that passes the gates, built once per worker in the background.
    # "Skews very slightly" was measured and was not slight: the qualifying
    # rows cluster in the top quarter of the id space, so walking forward from
    # a random point sent three clicks in four to the SAME entry -- the first
    # readable row after a 1.97-million-id dead zone. A uniform draw needs the
    # population, so the population is cached: ~400k ints, a few MB, built off
    # the request path. Until it is ready the walk-forward serves, honestly
    # skewed, rather than making the first visitor pay for the scan.
    _readable_cache: dict = {"ids": None, "building": False}
    _readable_lock = threading.Lock()

    def _build_readable_ids():
        conn = get_conn()
        try:
            where = _feature_where(conn)
            ids = [r[0] for r in
                   conn.execute(f"SELECT e.id FROM entries e WHERE {where}")]
            _readable_cache["ids"] = ids
        except sqlite3.Error:
            _readable_cache["building"] = False
        finally:
            conn.close()

    def _readable_ids():
        ids = _readable_cache["ids"]
        if ids is not None:
            return ids
        with _readable_lock:
            if not _readable_cache["building"]:
                _readable_cache["building"] = True
                threading.Thread(target=_build_readable_ids,
                                 daemon=True).start()
        return None

    def _random_readable_entry(conn: sqlite3.Connection, tries: int = 6):
        """One entry a stranger can read, drawn uniformly.

        Uniform over the cached qualifying ids once the cache is built; until
        then, a random point in the id range and the next qualifying entry.
        Falls back to the first qualifying entry, then to any entry at all, so
        the card is only ever empty on a corpus that has none.
        """
        where = _feature_where(conn)
        # The canonical place, not the raw margin string: an entry whose place
        # never resolved was heading the front page "1422-05-18, St gael Tons".
        # Where nothing resolved the card says no place at all, which is the
        # truth, rather than printing the misreading as if it were one.
        cols = ("SELECT e.slug, e.entry_date, l.canonical_name AS place,"
                " e.primary_type, substr(e.entry_text, 1, 280) AS preview"
                " FROM entries e LEFT JOIN locations l ON l.id = e.location_id")
        try:
            lo, hi = conn.execute("SELECT MIN(id), MAX(id) FROM entries").fetchone()
        except sqlite3.Error:
            return None
        if lo is None:
            return None
        ids = _readable_ids()
        if ids:
            row = conn.execute(f"{cols} WHERE e.id = ?",
                               (random.choice(ids),)).fetchone()
            if row:
                return row
        for _ in range(tries):
            row = conn.execute(
                f"{cols} WHERE e.id >= ? AND {where} ORDER BY e.id LIMIT 1",
                (random.randint(lo, hi),)).fetchone()
            if row:
                return row
        return conn.execute(f"{cols} WHERE {where} ORDER BY e.id LIMIT 1").fetchone() \
            or conn.execute(f"{cols} ORDER BY e.id LIMIT 1").fetchone()

    # THE SPECIMEN SEARCHES ARE GONE. "i really don't like the try a search
    # thing now --> maybe we get rid of the old suggestions? just looks weird
    # now" (2026-08-11).
    #
    # Removed, not repaired. All four worked: pardon westminster returns 1,374
    # entries, escheator kent 165, safe conduct 298. A check once reported the
    # three as finding nothing and the check had timed out, so nothing here was
    # ever broken -- the owner simply does not want the row, which settles it.
    # The search box keeps its own placeholder example, which is the one
    # invitation that costs no lines.

    # ---------- entry ---------------------------------------------------------

    def entry_standing(conn: sqlite3.Connection, entry_id: int,
                       other: dict | None = None) -> dict | None:
        """Why this entry is not counted, and where the counted reading is.

        An excluded entry still resolves at its own URL: a citation that
        pointed here must not break because the site later decided this scan
        was the second of two. What changes is that the page says so, and
        offers the reading it does count. None when the entry is a record the
        site counts, or when the corpus carries no such markers at all.
        """
        out: dict = {}
        if table_exists(conn, "entry_text_class"):
            row = conn.execute(
                "SELECT text_class FROM entry_text_class WHERE entry_id = ?",
                (entry_id,)).fetchone()
            if row and row["text_class"] != "record":
                out["text_class"] = row["text_class"]
        if table_exists(conn, "entry_identity"):
            row = conn.execute(
                "SELECT stable_id, is_primary FROM entry_identity"
                " WHERE entry_id = ?", (entry_id,)).fetchone()
            if row:
                out["stable_id"] = row["stable_id"]
                if not row["is_primary"]:
                    out["second_reading"] = True
                    if other:
                        out["kept_slug"] = other["slug"]
        return out or None


    def page_citations(conn: sqlite3.Connection, entry_id: int) -> list[dict]:
        """The footnotes this entry prints, and where each one leads.

        `etl.pagecites` did the judging; this only dresses its rows. One
        destination per row and never a second wording of it: an outcome that
        names an act links to the act, one that names a page links to the page,
        one that names neither is words only. A citation that landed nowhere
        still appears, because "we do not hold this book" is an answer and
        leaving it out would make the ones we do hold look like all of them."""
        if not table_exists(conn, "entry_page_citations"):
            return []
        out: list[dict] = []
        for r in conn.execute(
                "SELECT c.quoted, c.work, c.series, c.page_from, c.page_to,"
                " c.outcome, c.confidence, c.note, c.relation,"
                " v.volume_code, v.title AS volume_title,"
                " t.slug AS target_slug, t.entry_date AS target_date,"
                " rt.name AS series_name"
                " FROM entry_page_citations c"
                " LEFT JOIN volumes v ON v.id = c.volume_id"
                " LEFT JOIN entries t ON t.id = c.target_entry_id"
                " LEFT JOIN roll_types rt ON rt.code = c.series"
                " WHERE c.entry_id = ? ORDER BY c.page_from, c.id",
                (entry_id,)):
            d = dict(r)
            pages = (f"pp. {d['page_from']} to {d['page_to']}"
                     if d["page_to"] else f"p. {d['page_from']}")
            vol = (d["volume_title"] or d["volume_code"] or "")
            d["outcome_label"] = PAGE_CITE_WORDS.get(d["outcome"], d["outcome"])
            if d["outcome"] == "entry":
                d["href"] = f"/entry/{d['target_slug']}"
                d["dest"] = (f"{d['target_date'] or 'Undated'}, {vol},"
                             f" {pages}")
            elif d["outcome"] == "page":
                d["href"] = f"/volume/{d['volume_code']}?p={d['page_from']}"
                d["dest"] = f"{vol}, {pages}"
            elif d["outcome"] == "volume":
                d["href"] = f"/volume/{d['volume_code']}"
                d["dest"] = vol
            else:
                d["href"] = None
                d["dest"] = (d["work"] or d["series_name"]
                             or "A printed volume") + f", {pages}"
            out.append(d)
        return out

    @app.get("/api/random")
    def random_card(request: Request):
        """The featured card, as JSON, so "Show another" can replace it in
        place instead of navigating away.

        WHY THIS EXISTS. The home page is cached at the edge for seven days
        (`s-maxage=604800`, and measured serving with `age: 3433`,
        `cf-cache-status: HIT`). So the card headed "A random entry" is ONE
        frozen card for every reader for up to a week, and the control
        beside it could not change it: clicking went to `/random`, which
        navigates to a whole entry page, and coming back showed the same
        frozen card. Owner-reported, twice. **Do not answer it by shortening
        the home page's TTL** -- that was tried, and Search Console measured
        what it cost: 982,009 URLs discovered, 6,711 indexed, 0.68%.

        Shaped by `web.featured.card`, the same function the page itself
        uses. `no-store` for the same reason `/random` is: the CDN rule
        caches these, and a cached "random" is the bug.
        """
        conn = get_conn()
        try:
            data = featured_card(_random_readable_entry(conn))
            if not data:
                raise HTTPException(status_code=404, detail="No entries.")
            return JSONResponse(data,
                                headers={"Cache-Control": "no-store"})
        finally:
            conn.close()

    @app.get("/random")
    def random_entry(request: Request):
        """Jump to a random entry, a serendipity button. Prefers entries with
        a date and text so the landing page is interesting, falling back to any."""
        # The front page's readable-entry picker, not a second implementation:
        # ORDER BY RANDOM() scanned all 584,660 rows per click and had no
        # quality filter, so the button was slow AND landed on OCR residue.
        # no-store, because the CDN rule caches redirects: without it every
        # reader shared one "random" entry for an hour.
        conn = get_conn()
        try:
            row = _random_readable_entry(conn)
            if not row:
                raise HTTPException(status_code=404, detail="No entries.")
            return RedirectResponse(f"/entry/{row['slug']}", status_code=303,
                                    headers={"Cache-Control": "no-store"})
        finally:
            conn.close()

    @app.get("/entry/{slug}", response_class=HTMLResponse)
    def entry_page(request: Request, slug: str, flagged: str | None = None,
                   q: str = "", person: str = ""):
        conn = get_conn()
        try:
            e = fetch_entry(conn, slug)
            persons = conn.execute(
                "SELECT p.slug, p.canonical_name, p.display_name, p.status,"
                " p.entry_count, ep.confidence, ep.method"
                " FROM entry_persons ep JOIN persons p ON p.id = ep.person_id"
                " WHERE ep.entry_id = ? ORDER BY p.canonical_name", (e["id"],)
            ).fetchall()
            items = conn.execute(
                "SELECT item_order, item_type, type_source, item_text,"
                " char_start, char_end"
                " FROM entry_items WHERE entry_id = ? ORDER BY item_order",
                (e["id"],)).fetchall()

            # Focus terms: name(s)/words to mark and (optionally) filter to.
            focus_terms = _focus_terms(conn, q, person)
            item_views = []
            relevant_n = 0
            for it in items:
                rel = _item_matches(it["item_text"], focus_terms) \
                    if focus_terms else False
                if rel:
                    relevant_n += 1
                item_views.append({
                    "order": it["item_order"], "type": it["item_type"],
                    "type_label": TYPE_LABELS.get(it["item_type"], it["item_type"]),
                    "type_source": it["type_source"],
                    "html": _highlight(it["item_text"], focus_terms),
                    "marked": False,
                    "relevant": rel})

            # Cross-links within the same volume (neighbors) and same place.
            # A link labelled only by date says nothing about where it leads,
            # so carry the act and the place too.
            # entry_text comes along because the editors' cancellation note is
            # often segmented as the entry next door (editors_marker).
            _NEIGHBOUR = ("SELECT e.slug, e.entry_date, e.primary_type,"
                          " e.entry_text,"
                          " l.canonical_name AS location_name FROM entries e"
                          " LEFT JOIN locations l ON l.id = e.location_id"
                          " WHERE e.volume_id = ? AND e.id {} ?"
                          " ORDER BY e.id {} LIMIT 1")
            prev_e = conn.execute(_NEIGHBOUR.format("<", "DESC"),
                                  (e["volume_id"], e["id"])).fetchone()
            next_e = conn.execute(_NEIGHBOUR.format(">", "ASC"),
                                  (e["volume_id"], e["id"])).fetchone()
            # "Also at Westminster" tells a reader nothing: the seal sat there
            # for most of the corpus. The same list for a village of three
            # entries is the whole of what happened in that place. So the
            # section only appears where the place is small enough for it to
            # mean something, and says how many there are in total.
            same_place, same_place_n = [], 0
            if e["location_id"] is not None:
                same_place_n = conn.execute(
                    "SELECT COUNT(*) FROM entries WHERE location_id = ?"
                    " AND id <> ?", (e["location_id"], e["id"])).fetchone()[0]
                if 0 < same_place_n <= SAME_PLACE_MAX:
                    # The whole of it, not a first six: the paragraph above the
                    # list says these are "few enough to read as a whole", and
                    # a LIMIT of 6 under a count of up to 40 made that untrue.
                    # The entry either side on the roll is left out, because the
                    # reading nav at the foot of the page already offers it and
                    # words it differently: one destination, one link.
                    same_place = [
                        r for r in conn.execute(
                            "SELECT slug, entry_date FROM entries"
                            " WHERE location_id = ? AND id <> ?"
                            " ORDER BY entry_date IS NULL, entry_date LIMIT ?",
                            (e["location_id"], e["id"], SAME_PLACE_MAX))
                        if r["slug"] not in {n["slug"] for n
                                             in (prev_e, next_e) if n}]

            # Related enrolments, judged by etl.entrylinks. Two passes own two
            # kinds of row and they answer different questions, so they are two
            # sections: `related` is the chancery repeating itself, `cited` is
            # the earlier act this entry says it acts on. Absent on DBs built
            # before the judging pass added its columns -> simply no block.
            related, cited = [], []
            try:
                for r in conn.execute(
                        "SELECT l.kind, l.built_by, l.scope, l.direction,"
                        " l.confidence, l.note, l.editor_attested, l.entry_id,"
                        " o.id AS other_id, o.slug, o.entry_date, v.volume_code,"
                        " substr(o.entry_text, 1, 200) AS snippet"
                        " FROM entry_links l"
                        " JOIN entries o ON o.id = CASE WHEN l.entry_id = ?1"
                        "   THEN l.other_id ELSE l.entry_id END"
                        " LEFT JOIN volumes v ON v.id = o.volume_id"
                        " WHERE ?1 IN (l.entry_id, l.other_id)"
                        " ORDER BY l.built_by, l.confidence DESC, o.entry_date",
                        (e["id"],)):
                    d = dict(r)
                    if d["built_by"] == "citation":
                        # `direction` and the note's opening verb are both
                        # written against the row's entry_id, which is only
                        # whichever id is smaller, not the page being read. The
                        # reader is the citer when those two agree; on the other
                        # end of the same link every word turns round.
                        fwd, back = CITATION_LABELS.get(
                            d["kind"], (d["kind"], d["kind"]))
                        mine = d["entry_id"] == e["id"]
                        cites = (d["direction"] == "entry_cites_other") == mine
                        d["kind_label"] = fwd if cites else back
                        if not mine and d["note"]:
                            # swap that one verb rather than drop the sentence:
                            # the quoted words after it are the evidence
                            for a, b in ((fwd, back), (back, fwd)):
                                if d["note"].startswith(a):
                                    d["note"] = b + d["note"][len(a):]
                                    break
                        cited.append(d)
                    else:
                        d["kind_label"] = REPETITION_LABELS.get(
                            d["kind"], d["kind"])
                        d["scope_label"] = SCOPE_WORDS.get(d["scope"])
                        related.append(d)
            except sqlite3.OperationalError:
                related, cited = [], []
            # The commonest surviving repetition is an act re-entered days
            # later on the same roll, which is very often the entry the
            # prev/next nav already leads to. Offering one destination twice,
            # in two wordings, asks the reader to choose between two ways of
            # saying one thing, so here it is named and the nav keeps the link.
            _adjacent = {r["slug"] for r in (prev_e, next_e) if r}
            for d in related + cited:
                d["adjacent"] = d["slug"] in _adjacent
            # The editors' own note that this enrolment was cancelled because
            # the same instrument is entered again: 1,766 entries carry one and
            # the site said nothing on 1,765 of them, because the machine
            # reading segments the marginal note as an entry of its own and a
            # note alone can never be half of a text-similarity pair. Read here
            # from the text, so the reader is told what the editors said even
            # where the pass has not found the twin.
            vacated = editors_marker(e, prev_e, next_e)
            # The editors' own footnotes, resolved by etl.pagecites: a printed
            # volume and a page rather than a date. Absent on a corpus built
            # before that pass -> simply no block.
            page_cites = page_citations(conn, e["id"])

            # Other entries sharing this entry's primary act type, same reign.
            if e["primary_type"]:
                same_type_url = search_url({"etype": e["primary_type"],
                                            "king": [e["king_code"]]})
            else:
                same_type_url = None

            # The keyword themes are no longer shown on an entry: they were
            # our buckets, not a source's, and a chip reading "Land & property
            # - lands" restated its own label. They survive as a search filter
            # only, which is where a coarse net is worth having.
            themes = []
            index_subjects = _index_subjects(conn, e["id"])
            _built = _built_day(conn)
            cite = citations.Citation(
                citations.entry_citation_text(
                    e, settings.site_base_url, built=_built),
                citations.entry_citation_record(
                    e, settings.site_base_url, built=_built))
            map_data = None
            if e["latitude"] is not None and e["longitude"] is not None:
                map_data = {"lat": e["latitude"], "lon": e["longitude"],
                            "name": e["location_name"]}
            # Facsimile: what this entry's reading can be checked against. Where
            # the OCR recorded the leaf it read, that is the page, and it is put
            # beside the text. Where it did not, the volume is still known and
            # says so; the leaf is never guessed from the membrane. etl.iiif
            # holds the rule, this only dresses it for the template.
            ek = e.keys()
            facsimile = iiif.page_evidence(
                e["source"], e["source_url"],
                e["leaf"] if "leaf" in ek else None,
                e["page_number"] if "page_number" in ek else None)
            if facsimile["state"] == "page":
                facsimile["img_url"] = f"/facsimile/{e['slug']}"
                facsimile["tiles_url"] = (
                    f"/facsimile/iiif/{facsimile['identifier']}"
                    f"/{facsimile['leaf']}/info.json")
                facsimile["ocr_confidence"] = (
                    e["ocr_confidence"] if "ocr_confidence" in ek else None)
            # a machine-read text ending mid-sentence lost its last line(s) to
            # the OCR, say so honestly and point at the scanned page
            _tail = (e["entry_text"] or "").rstrip()
            text_stops_short = bool(
                e["source"] == "ia" and _tail
                and _tail[-1] not in ".]!?');:’\"")
            # "The like of X" repeats a base grant's terms, link both ways
            like_base, like_children, n_like_children = None, [], 0
            try:
                lo = conn.execute("SELECT like_of_entry_id FROM entries"
                                  " WHERE id = ?", (e["id"],)).fetchone()[0]
                if lo:
                    like_base = conn.execute(
                        "SELECT slug, entry_date, substr(entry_text, 1, 110)"
                        " AS head FROM entries WHERE id = ?", (lo,)).fetchone()
                like_children = conn.execute(
                    "SELECT slug, entry_date FROM entries"
                    " WHERE like_of_entry_id = ? ORDER BY entry_order LIMIT 6",
                    (e["id"],)).fetchall()
                if like_children:
                    n_like_children = conn.execute(
                        "SELECT COUNT(*) FROM entries"
                        " WHERE like_of_entry_id = ?", (e["id"],)).fetchone()[0]
            except sqlite3.OperationalError:
                pass   # corpus without the likelinks pass
            # THE PRINTED PAGE'S FURNITURE, MARKED AND FOLDED, NEVER CUT.
            # entry_furniture holds proposed spans (etl.pagefurniture); the
            # reading itself is untouched, and web.reading checks each span's
            # offsets against the text before marking it, so an annotation
            # left over from an older reading is ignored rather than trusted.
            try:
                _spans = conn.execute(
                    "SELECT span_start, span_end, span_text FROM entry_furniture"
                    " WHERE entry_slug=? AND status IN ('proposed','confirmed')"
                    " ORDER BY span_start", (e["slug"],)).fetchall()
            except sqlite3.Error:
                _spans = []          # a corpus built before the table existed
            # THE OFFICES AND PLACES THE TEXT NAMES, found once over the whole
            # reading (web.inline), for whichever of its two forms the page
            # shows: the reading, or an entry's list of acts. An entry of
            # several acts never renders through mark_reading, so each act is
            # folded, corrected and linked by the reading's own offsets. A page
            # reached from a search marks the searched words in its acts
            # instead, and a restricted page shows neither.
            _corr = reading.corrections_for(e["slug"])
            _acts = len(items) > 1
            _cands = (inline_candidates(conn, e["id"], e["entry_text"] or "",
                                        e["location_id"])
                      if not settings.text_restricted
                      and not (_acts and focus_terms) else [])
            if _acts and not focus_terms and not settings.text_restricted:
                for _v, _m in zip(item_views, marked_acts(
                        e["entry_text"] or "", items, _cands, _spans, _corr)):
                    if _m is not None:
                        _v["html"], _v["marked"] = _m, True
            # THE PAGE CATMuS READ, and the scan of that leaf beside it, by
            # the same rule as the facsimile above.
            catmus_pages = reading.catmus_pages(conn, e["id"])
            for _p in catmus_pages:
                _ev = iiif.page_evidence(e["source"], e["source_url"], _p["leaf"], None)
                _p["scan_url"] = _ev.get("reader_url") if _ev.get("state") == "page" else None
            # THE OTHER SCAN OF THIS WRIT, on whichever page the reader is on.
            try:
                other_reading = reading.the_other_reading(
                    conn, e["id"], e["entry_text"])
            except sqlite3.Error:
                other_reading = None     # a corpus without entry_identity
            # Beyond the twins: entries about the same sort of matter, found
            # by the rare words they share. The words are shown, and repeated
            # in a search link, so the reader can see why these five and go
            # find the rest.
            # ONE DESTINATION, ONE LINK. An entry the page already links (the
            # other scan, the place list, the neighbours, "the like", the
            # pages it cites) is not offered here again, and is left out of
            # the query so the card still holds its five: 10 of 200 random
            # multi-act pages named one entry two ways (12 December 2026).
            _linked = ({r["slug"] for r in same_place}
                       | {n["slug"] for n in (prev_e, next_e) if n}
                       | {c["target_slug"] for c in page_cites
                          if c.get("target_slug")}
                       | {r["slug"] for r in like_children}
                       | ({like_base["slug"]} if like_base else set())
                       | ({other_reading["slug"]} if other_reading else set()))
            _linked_ids = [r[0] for r in conn.execute(
                "SELECT id FROM entries WHERE slug IN"
                f" ({','.join('?' * len(_linked))})", list(_linked))] \
                if _linked else []
            similar, similar_terms = searchlib.similar_entries(
                conn, e["id"], e["entry_text"] or "",
                exclude=[r["other_id"] for r in related + cited] + _linked_ids)
            # Two of these five read "Licence at Chester, 1309-06-30", because
            # the label is act, place and date and two entries can share all
            # three: the roll enrolled one act twice, or two scans of one page
            # were both read. Neither is deleted here (a reading is never
            # thrown away), so the pair has to be told apart on the page. Where
            # a label repeats, and only there, the printed volume is added: it
            # is what actually differs, and it is what a reader would cite.
            _label_key: dict = {}
            for r in similar:
                k = (r["primary_type"], r["location_name"], r["entry_date"])
                _label_key[k] = _label_key.get(k, 0) + 1
            similar = [{
                "slug": r["slug"], "entry_date": r["entry_date"],
                "primary_type": r["primary_type"],
                "location_name": r["location_name"],
                # Carried so an untyped, unplaced, undated neighbour can be
                # named by its opening words instead of the bare "Entry".
                # This dict is a whitelist, so a column added to the query
                # and used in the macro still arrives as undefined without it.
                "head": r["head"],
                "volume_code": r["volume_code"] if _label_key.get(
                    (r["primary_type"], r["location_name"],
                     r["entry_date"]), 0) > 1 else None,
            } for r in similar]
            similar_url = search_url({"q": " OR ".join(similar_terms)}) \
                if similar else None
            # The record's own words without the printed page's furniture,
            # and its title: the page, its description and its JSON-LD all
            # say the same, so each is computed once.
            _words = ("" if settings.text_restricted else
                      reading.without_furniture(e["entry_text"] or "", _spans))
            _title = seo.entry_title(
                TYPE_LABELS.get(e["primary_type"], "")
                if e["primary_type"] != "other" else "",
                e["entry_date"], e["raw_date_text"] or "",
                e["location_name"] or e["raw_location_text"] or "", _words)
            standing = entry_standing(conn, e["id"], other_reading)
            kept = (standing or {}).get("kept_slug")
            return render(request, "entry_profile.html", {
                # A SECOND READING POINTS AT THE FIRST. Every one of the
                # 92,327 named itself the original and asked to be indexed,
                # the same writ offered twice (SEO audit, 10 December 2026);
                # the sitemap already left them out. A damaged reading or the
                # publisher's matter with no counted reading to name is kept
                # and readable, and not offered; one with a counted reading
                # names it, and says nothing else (noindex beside a canonical
                # to another page is two answers).
                "canonical_path": f"/entry/{kept}" if kept else None,
                "thin": bool(standing and not kept and (
                    standing.get("text_class") or standing.get("second_reading"))),
                "_conn": conn,
                # THE SUBJECTS THIS ENTRY IS FILED UNDER. 865,410 tag rows
                # cover 74% of the corpus and, until today, appeared on no
                # page a reader visits: /entry, /search, /person, /place,
                # /browse and the front page each held zero links to a
                # subject, and tag.html was the only template that could
                # render one.
                "subjects": spine.subjects_of_entry(conn, e["id"]),
                # Furniture AND confirmed corrections in one pass: both are
                # offsets into the same text, and with no confirmed row this
                # is mark_furniture byte for byte.
                "reading_html": reading.mark_reading(
                    e["entry_text"], _spans, _corr,
                    links=first_of_each(reading.links_clear_of(
                        _cands, reading.fixed_marks(
                            e["entry_text"] or "", _spans, _corr))))
                if not _acts and not settings.text_restricted else "",
                "n_furniture": reading.furniture_count(e["entry_text"], _spans),
                # THE PAGE CATMuS READ, shown before the reading above: the
                # owner's "keep both but put CATMUS first" (1 December 2026).
                "catmus_pages": catmus_pages,
                # Where the same MEMBRANE is calendared in full elsewhere.
                "membrane_elsewhere": reading.membrane_elsewhere(e["slug"]),
                "e": e, "persons": persons, "prev_e": prev_e, "next_e": next_e,
                "like_base": like_base, "like_children": like_children,
                "n_like_children": n_like_children,
                "text_stops_short": text_stops_short,
                "items": item_views, "n_items": len(items),
                "relevant_n": relevant_n, "focus_active": bool(focus_terms),
                "focus_label": (q or "").strip() or (
                    persons[0]["canonical_name"] if person and persons else ""),
                "same_place": same_place, "same_place_n": same_place_n,
                "same_type_url": same_type_url,
                "related": related, "cited": cited, "page_cites": page_cites,
                "vacated": vacated,
                "similar": similar, "similar_terms": similar_terms,
                "similar_url": similar_url,
                "themes": themes, "facsimile": facsimile,
                # A heading the editors filed carries its own evidence word,
                # because the two cases are genuinely different: a cited page
                # holding one entry can only mean THIS entry, and a page
                # holding six may mean a neighbour.
                "index_subjects": index_subjects,
                "act_term": bool(e["primary_type"]
                                 and glossary.term(e["primary_type"])),
                "index_subjects_tier": _tier(index_subjects),
                "cite": cite,
                # An entry the site does not count still answers here, and
                # says which it is rather than pretending to be a record.
                "standing": standing,
                # The twin, named on BOTH pages. It used to be named on one.
                "other_reading": other_reading,
                "map_data_json": _safe_json(map_data) if map_data else None,
                "issue_types": ISSUE_TYPES, "issue_labels": ISSUE_LABELS,
                "confidence_help": CONFIDENCE_HELP,
                "flag_token": make_flag_token(),
                "flagged": flagged == "1",
                # WHERE THIS RECORD SITS IN THE LIST THE READER CAME FROM, if
                # they came from one. None for a record reached by permalink,
                # by a crumb or from a footnote, which is most of them, and the
                # page then looks exactly as it did before.
                "cursor": searchlib.result_cursor(request.query_params),
                # WHAT ACT, WHERE, WHAT YEAR. It read "1388-07-13 at
                # Westminster, Close Rolls": the roll and an ISO date, which is
                # the shape of a database key, not of anything anybody types.
                # `primary_type` is set on all 577,718 entries and is the one
                # thing that says what the record IS, so it leads; the roll
                # moves into the description, where there is room for it.
                "page_title": _title,
                # Restricted mode withholds the record's words from the page,
                # so it must withhold them from the description too: an entry
                # shorter than the 200-character clip was published whole in a
                # meta tag while the page above it said it was not reproduced.
                # THE DESCRIPTION IS NOT THE READING, so the furniture comes
                # out of it rather than being marked in it. 7,779 of the
                # 13,233 entries with a span carry it inside the first 200
                # characters -- the whole description -- and one description
                # IS a band: "54 HENRY III. 143 1 2T0 Membrane 8 - cont."
                # Nothing is written; see web.reading.without_furniture.
                "meta_description": seo.entry_description(
                    _words, e["roll_name"] or "",
                    e["entry_date"], e["raw_date_text"] or "",
                    e["location_name"] or ""),
                # The reign and the printed volume are this entry's real
                # ancestors on this site, and both have pages of their own.
                "jsonld": [
                    seo.entry_jsonld(settings.site_base_url, e,
                                     settings.text_restricted, name=_title,
                                     words=_words, people=persons),
                    seo.breadcrumb_jsonld(settings.site_base_url, tuple(
                        t for t in (
                            ((e["king_name"], f"/king/{e['king_code']}")
                             if e["king_name"] and e["king_code"] else None),
                            ((e["volume_title"] or e["volume_code"],
                              f"/volume/{e['volume_code']}")
                             if e["volume_code"] else None),
                        ) if t)),
                ],
            })
        finally:
            conn.close()

    ctx.random_readable_entry = _random_readable_entry
