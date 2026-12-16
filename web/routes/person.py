"""The person pages: the people list, one person's page and their entries,
printed-index references, connections (the circle, as page and JSON), the
member and office sub-pages, /compare, and the person network JSON. The
identity-resolution helpers (serials, merges, resegmenting) live here with the
pages that need them. Handler bodies moved out of create_app unchanged.
"""
from __future__ import annotations

import json
import sqlite3
from urllib.parse import quote_plus, urlencode

from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import (HTMLResponse, JSONResponse, RedirectResponse,
                               Response)

from etl.canonical import canonical_sql
from ..people import entry_count
from etl.db import named_person_sql, table_exists
from etl.personsplit import lifespan_attribution, member_entries
from etl.textnorm import fold_name
from etl.urls import ia_details

from ..config import index_name
from .. import (analytics, circle as circlelib, seo,
                network as peoplenet, permalinks, searchlib, spine)
from ..constants import TYPE_LABELS
from ..offices import clean_titles, office_merges, office_resolver
from ..people import (dual_family_name, family_labels_for, person_splits,
                      whole_names)
from ..printed_index import (_drop_cut_pieces, _index_note, _index_summary,
                             _printed_index_groups, _repair_index_note)
from ..textfmt import sentence_case
from .. import family as familylib

from ..people import life_inputs, life_marks, life_scale



def register(app, ctx) -> None:
    """Attach the person routes."""
    get_conn = ctx.get_conn
    get_network = ctx.get_network
    render = ctx.render
    search_url = ctx.search_url
    settings = ctx.settings
    cite_page_as = ctx.cite_page_as

    @app.get("/people", response_class=HTMLResponse)
    def people_page(request: Request, q: str = "", page: str = "1",
                    min_entries: str = ""):
        q = (q or "").strip()[:120]
        try:
            pg = max(1, int(page))
        except (TypeError, ValueError):
            pg = 1
        pg = min(pg, settings.max_page)
        hide_singles = min_entries == "2"
        # Bare-forename people bucket unrelated individuals together (every
        # "John" lumped into one) and never carry useful evidence, so they are
        # always excluded from the directory. The test is etl.people's, shared:
        # the one this replaces read `surname <> ''` and passed "John Fitz",
        # whose surname field holds the connective and nothing else.
        size = 60
        conn = get_conn()
        try:
            where = [named_person_sql(conn, "")]
            args = []
            if q:
                like = f"%{q.lower()}%"
                where.append("(LOWER(canonical_name) LIKE ? OR id IN ("
                             "SELECT person_id FROM person_variants"
                             " WHERE LOWER(variant_name) LIKE ?))")
                args += [like, like]
            if hide_singles:
                where.append("entry_count >= 2")
            wsql = (" WHERE " + " AND ".join(where)) if where else ""
            total = conn.execute("SELECT COUNT(*) AS n FROM persons" + wsql,
                                 args).fetchone()["n"]
            # THE LAST PAGE THAT EXISTS, not the deepest a bot may ask for.
            # `pg` was clamped to max_page alone, so ?page=2 on a directory
            # holding one page of people served an empty table and called
            # itself page 2, and the canonical takes this number
            # (web/context.py). Clamped before the rows are asked for, so
            # the table, the pager and the canonical agree.
            pages = min(settings.max_page, max(1, (total + size - 1) // size))
            pg = min(pg, pages)
            # COUNTED FOR THE ROWS SHOWN, not read out of the column.
            # persons.entry_count is a build-time snapshot and it has drifted:
            # it says Hugh le Despenser is named in 3,187 entries, his own
            # page counts 2,325, and a reader who clicks the row watches the
            # number change by 862. Across the corpus the column sums to
            # 1,473,868. It is the third snapshot of this kind found this
            # week, after locations.entry_count and office_holders.entry_count.
            #
            # The ORDER BY still uses the column, deliberately: ranking 285,423
            # people by a correlated count would walk the whole table on every
            # page of the list. So the ordering is approximate and the number
            # printed is exact, which is the right way round. Only the sixty
            # rows actually shown are counted.
            rows = [dict(r) for r in conn.execute(
                "SELECT id, slug, canonical_name, display_name, status,"
                " entry_count, forename, surname_key, surname, name_inferred,"
                " titles, date_min, date_max"
                " FROM persons" + wsql +
                " ORDER BY entry_count DESC, canonical_name LIMIT ? OFFSET ?",
                args + [size, (pg - 1) * size]).fetchall()]
            if rows:
                _canon = canonical_sql(conn, "e")
                for _r in rows:
                    _r["entry_count"] = conn.execute(
                        "SELECT COUNT(DISTINCT e.id) FROM entry_persons ep"
                        " JOIN entries e ON e.id = ep.entry_id"
                        f" WHERE ep.person_id = ? AND {_canon}",
                        (_r["id"],)).fetchone()[0]
            # married women: show natal + married surname ("Margaret X / Y")
            dual = {}
            for r in rows:
                d = dual_family_name(conn, r["id"], r["forename"], r["surname"],
                                     r["surname_key"])
                if d:
                    dual[r["slug"]] = d
            # Every family reads under one name here, its best-attested one. A
            # bucket can hold genuinely different surnames, so where this
            # person's own spelling is far from that name the row says which
            # name the rolls actually give them. The bar is deliberately high:
            # flagging every variant would tag most of the table.
            labels = family_labels_for(conn, (r["surname_key"] for r in rows))
            fam_cell = {}
            for r in rows:
                lbl = labels.get(r["surname_key"]) or (r["surname"] or "").strip()
                if not r["surname_key"] or not lbl:
                    continue
                own = (r["surname"] or "").strip()
                fam_cell[r["slug"]] = {
                    "label": lbl,
                    "as": own if own and not analytics.same_name(lbl, own)
                    else None}
            # WHICH OF THESE RECORDS IS MORE THAN ONE MAN, said on the index
            # rather than only after a click.
            #
            # The site already knows: the person-separation queue flags them,
            # and the profile page opens with a warning. The directory did not,
            # so a reader picked "Hugh le Despenser, active 1221 to 1479" off a
            # list of individuals and only afterwards learned it pools several.
            # It is the plainest fact about a heavily-recorded name here, and
            # the column that carries "single mention" is exactly where the
            # opposite belongs. Asked once for the page, by primary key.
            pooled: set = set()
            if rows and table_exists(conn, "person_split_candidates"):
                ph = ",".join("?" * len(rows))
                pooled = {r["person_id"] for r in conn.execute(
                    f"SELECT person_id FROM person_split_candidates"
                    f" WHERE person_id IN ({ph})", [r["id"] for r in rows])}
            # ACTIVE, OR MERELY ATTESTED. No life covers 258 years, so a column
            # headed "Active" printing 1221 to 1479 is telling a reader
            # something untrue about a man in order to fill a cell. The profile
            # page already draws this line at 90 years and words it "entries
            # span"; the same measure, made in one place, decides the same
            # thing here. Years, not full ISO dates: the day of the month is
            # not what an index column is scanned for.
            LIFETIME = 90
            span_cell = {}
            # The person page's own years (spine.own_years): the stored
            # persons.date_min and date_max can reach past every entry.
            for r in rows:
                y0, y1 = spine.own_years(conn, r["id"])
                if not y0:
                    continue
                span_cell[r["slug"]] = {
                    "years": str(y0) if y0 == y1 else f"{y0} to {y1}",
                    "lifetime": y1 - y0 <= LIFETIME}
            # fuzzy name matches (medieval spellings) when a query is given
            fuzzy = searchlib.match_people(conn, q, limit=8) if q else []

            def people_url(n, toggle_min=False):
                me = "" if (hide_singles if toggle_min else not hide_singles) \
                    else "2"
                d = {"q": q or None, "page": n if n > 1 else None,
                     "min_entries": me or None}
                qs = urlencode({k: v for k, v in d.items() if v}, doseq=True)
                return "/people" + (("?" + qs) if qs else "")

            # "the few checked by hand" is a claim about a count, so it is
            # counted. A badge nobody wears must not be advertised as if the
            # site were part-verified.
            n_verified = conn.execute(
                "SELECT COUNT(*) FROM persons WHERE status = 'confirmed'"
            ).fetchone()[0]

            # Titles are read straight off the entry text, so one dignity
            # arrives spelled several ways and the column listed them as
            # several dignities: Hugh le Despenser held "Earl of Winchestef"
            # and "Earl of Winchester". Which spellings are one office is a
            # question etl.offices already answered and stored, so it is
            # asked here rather than guessed at. Resolved first, then passed
            # back through clean_titles so the existing prefix rule collapses
            # anything the resolution made redundant.
            office = office_resolver(conn)
            titles_cell = {
                r["slug"]: clean_titles(
                    "; ".join(office(t) or t for t in clean_titles(r["titles"])))
                for r in rows}
            return render(request, "dim_people.html", {
                "_conn": conn, "rows": rows, "q": q, "total": total,
                "titles_cell": titles_cell,
                "n_verified": n_verified,
                "dual": dual, "fam_cell": fam_cell,
                "pooled": pooled, "span_cell": span_cell,
                "page": pg, "pages": pages, "fuzzy": fuzzy,
                "hide_singles": hide_singles,
                "toggle_singles_url": people_url(1, toggle_min=True),
                "page_url": people_url,
                "page_title": index_name("people") + (f": {q}" if q else ""),
                "meta_description": "People named in the calendared rolls of "
                                    "medieval England, read from the text by "
                                    "machine and not verified."})
        finally:
            conn.close()

    @app.get("/person/{slug}/office/{title}")
    def person_office_entry(slug: str, title: str):
        """Jump to the earliest entry in which this person is recorded holding a
        given office/title, answering "where did they get this?". Falls back to
        the office directory if no entry text carries the term."""
        conn = get_conn()
        try:
            per = conn.execute("SELECT id FROM persons WHERE slug = ?",
                               (slug,)).fetchone()
            if not per:
                raise HTTPException(status_code=404, detail="Unknown person.")
            term = (title or "").strip()[:80]
            esc = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            row = conn.execute(
                "SELECT e.slug FROM entries e"
                " JOIN entry_persons ep ON ep.entry_id = e.id"
                " WHERE ep.person_id = ? AND e.entry_text LIKE ? ESCAPE '\\'"
                " COLLATE NOCASE ORDER BY e.entry_date IS NULL, e.entry_date, e.id"
                " LIMIT 1", (per["id"], f"%{esc}%")).fetchone()
        finally:
            conn.close()
        if row and term:
            return RedirectResponse(f"/entry/{row['slug']}?q={quote_plus(term)}",
                                    status_code=303)
        return RedirectResponse(f"/titles?q={quote_plus(term)}", status_code=303)

    @app.get("/person/{slug}/member/{member_key:path}", response_class=HTMLResponse)
    def person_member_page(request: Request, slug: str, member_key: str):
        """One individual behind a shared-name envelope: a lifespan-inclusive
        VIEW (soft attribution, years where another member's window overlaps
        are marked; the graph never mutates). Confirmed members only."""
        conn = get_conn()
        try:
            per = conn.execute("SELECT * FROM persons WHERE slug = ?",
                               (slug,)).fetchone()
            if not per:
                raise HTTPException(status_code=404, detail="Unknown person.")
            rows = person_splits().get(fold_name(per["canonical_name"])) or []
            confirmed = [r for r in rows
                         if (r.get("status") or "").lower() == "confirmed"]
            me = next((r for r in confirmed if r.get("member") == member_key), None)
            if me is None:
                raise HTTPException(status_code=404,
                                    detail="No confirmed member of that name.")
            entries = member_entries(conn, per["id"], me, confirmed)
            attr = lifespan_attribution(conn, per["id"], confirmed)
            return render(request, "dim_person_member.html", {
                "_conn": conn, "per": per, "m": me, "entries": entries,
                "attr": attr.get(member_key, {}),
                "n_members": len(confirmed),
                "page_title": me.get("label") or per["canonical_name"],
                "meta_description": (me.get("evidence") or "")[:150]})
        finally:
            conn.close()

    def person_serial(conn, ident: str):
        """(canonical ident, current slug) when `ident` names a minted serial.

        From 2026-08-22 a person is cited by serial (etl.identity): `p565` is
        the claim and the name after it is decoration, which a re-reading of
        the rolls may change. So the serial decides WHO this is, and the name
        beside it is corrected to whatever that person is called now rather
        than trusted. None when this is an ordinary slug.
        """
        m = permalinks.STABLE_PERSON_RE.match(ident)
        if not m:
            return None
        slug = permalinks.person_slug_for(conn, m.group(1))
        if not slug:
            return None
        return f"{m.group(1)}-{slug}", slug

    def _resegment(request: Request, was: str, now: str):
        """A 301 to the same page under a corrected first path segment."""
        url = request.url.path.replace(f"/{was}", f"/{now}", 1)
        if request.url.query:
            url += "?" + request.url.query
        return RedirectResponse(url, status_code=301)

    def merged_person_redirect(conn, slug: str, request: Request):
        """A 301 to the surviving record, where this slug was merged away.

        The index-merge pass writes every retired slug to person_name_merges,
        and until now nothing read it: all 69 retired slugs 404'd, which
        breaks every citation ever made to them (citability audit,
        2026-08-15). The path and query survive, only the slug changes.
        """
        try:
            row = conn.execute(
                "SELECT p.slug FROM person_name_merges m JOIN persons p"
                " ON p.id = m.person_id WHERE m.merged_slug = ? LIMIT 1",
                (slug,)).fetchone()
        except sqlite3.OperationalError:   # corpus built before the merge pass
            row = None
        if not row:
            raise HTTPException(status_code=404, detail="Unknown person.")
        url = request.url.path.replace(f"/{slug}", f"/{row['slug']}", 1)
        if request.url.query:
            url += "?" + request.url.query
        return RedirectResponse(url, status_code=301)

    def _resolve_person(conn, slug, request):
        """The person-slug prologue shared by /person/{slug} and its sub-routes:
        canonicalize the serial to the current name and load the row. Returns
        (per, slug, redirect); if redirect is not None the caller returns it,
        otherwise per is the row and slug the canonical name."""
        ident = person_serial(conn, slug)
        if ident is not None:
            canonical, current = ident
            if slug != canonical:
                return None, slug, _resegment(request, slug, canonical)
            slug = current
        per = conn.execute("SELECT * FROM persons WHERE slug = ?",
                           (slug,)).fetchone()
        if not per:
            return None, slug, merged_person_redirect(conn, slug, request)
        return per, slug, None

    @app.get("/person/{slug}", response_class=HTMLResponse)


    def person_page(request: Request, slug: str,
                    date_from: str = "", date_to: str = ""):
        conn = get_conn()
        try:
            # `p565` and `p565-andrew-de-sackville` name the same person. The
            # serial is authoritative and the name cosmetic, so an address
            # carrying no name, or a name the person no longer goes by, is
            # permanently the canonical one with the current name on it.
            per, slug, _redir = _resolve_person(conn, slug, request)
            if _redir is not None:
                return _redir

            # The person page IS the spine profile (web.spine): the redirect
            # prologue above resolves the slug, then this renders. The old ~960-line
            # page body was deleted in the simplify pass, with dim_person.html.
            _q = request.query_params
            _pg = _q.get("page") or "1"
            _ctx = spine.person_context(
                conn, per["id"], slug, date_from=date_from, date_to=date_to,
                app=_q.get("app") or None, sort=_q.get("sort") or "year",
                dir_=_q.get("dir") or "",
                act_type=(_q.get("type") or "")[:40] or None,
                page=int(_pg) if _pg.isdigit() else 1)
            _ctx["_conn"] = conn
            _ctx["cite"] = cite_page_as(
                conn, _ctx["id"].get("name", "Person"), f"/person/{slug}")
            # THE LIFE CHART HAS MOVED TO /connections. It was the page's
            # largest single block -- "Dated facts about this person", a
            # sub-nav of its own, and one card per reconstructed life -- and
            # every fact on it is a relationship, which is what the
            # connections page is. Stage 4 cut list; the two queries it cost
            # are no longer run here either.
            _ctx["slug"] = slug
            _ctx["jsonld"] = [
                seo.person_jsonld(settings.site_base_url, per,
                                  _ctx["id"].get("n_entries"),
                                  # the person's own years, as the title gives
                                  # them; "" where no entry is dated, so the
                                  # stored envelope is never the fallback
                                  date_min=str(_ctx["id"].get("y0") or ""),
                                  date_max=str(_ctx["id"].get("y1") or "")),
                seo.breadcrumb_jsonld(settings.site_base_url, (
                    ("People", "/people"), (_ctx["id"].get("name", "Person"), f"/person/{slug}")))]
            return render(request, "person_profile.html", _ctx)
        finally:
            conn.close()

    # ---- one person's entries, organised ---------------------------------
    #
    # 1,639 people here are named in a hundred entries or more, and a hundred
    # things in date order is not something a reader can use. They came for the
    # entries about the man they mean, and a heavily-recorded name is usually
    # several men pooled into one record, so ORGANISING THE ENTRIES AND
    # SEPARATING THE PEOPLE ARE THE SAME PROBLEM. The entries are therefore
    # offered under named ways in, each a real filter with a real count, and
    # each carrying what it rests on. Two footings, and the difference is the
    # whole point of saying it:
    #
    #   evidence     the entry itself says so. It names both people; the roll
    #                gives him that title in it; it was issued at that place.
    #   convenience  a slice of the calendar. Which king's roll an entry was
    #                enrolled on is a fact about the DOCUMENT, and a true one;
    #                using it to tell a father from a son is a convenience.
    #
    # Standing beside another person is the sharpest of them, because a father
    # and a son who share a name do not share their companions. That way in is
    # ranked by the built network (etl.network), which divides popularity out;
    # raw co-occurrence puts the same royal clerks at the head of every list.
    WAY_FOOTING = {
        "evidence": "the entry says so",
        "convenience": "a slice of the calendar, not a claim about which man",
    }

    def person_axes(conn, net, per, summary, assoc, active=None, decades=None,
                    skip=()):
        """The named ways into one person's entries, each with real counts.

        `active` is (key, value) for the way currently applied, so the panel
        can mark it and offer its removal. One way at a time, deliberately: a
        second filter would make every count in the panel an intersection with
        the first, and the numbers a reader reads would stop being the numbers
        they get. Stacking facets is what the search page is for, and each way
        that the search can express links onward to it.

        `decades` is an analytics.decade_index over the same entries, built by
        the caller because the profile page already has one.

        `skip` names ways the CALLING PAGE already sets out in full. The
        profile page prints "Offices held" and "Appears with" as sections of
        their own, with the dates, the kinship and the evidence on them, and
        then printed the same eleven offices and the same ten companions again
        as chips a few inches away, with the counts written a second way
        ("×334" against "334"). The entries page has neither section, so there
        the panel is the only route and nothing is skipped.
        """
        pid, slug = per["id"], per["slug"]
        base = f"/person/{slug}/entries"
        axes: list[dict] = []

        def axis(key, label, footing, note, items, total=None, all_href=None,
                 all_text=None):
            items = [i for i in items if i["n"]]
            if not items or key in skip:
                return
            axes.append({
                "key": key, "label": label, "footing": footing,
                "footing_note": WAY_FOOTING[footing], "note": note,
                "items": items, "total": total if total is not None else len(items),
                "all_href": all_href, "all_text": all_text,
                "active": active[1] if (active and active[0] == key) else None,
            })

        # Beside another person. The network chooses and ranks them; the corpus
        # counts them. The CHIPS are then ordered by that count, largest first,
        # like every other row of chips on the site: the panel is navigation,
        # and a row of numbers running 95, 47, 30, 104 reads as no order at all
        # when the reason for it (kin first) is not on the chip.
        axis("with", "Beside another person", "evidence",
             "Both names are in the entry. The surest way to tell same-named"
             " people apart: a father and a son do not keep the same company.",
             [{"label": a["name"], "value": a["slug"], "n": a["n"],
               "aside": a["role"], "conf": a["confidence"],
               "href": f"{base}?with={quote_plus(a['slug'])}"}
              for a in sorted(assoc, key=lambda d: -d["n"])],
             total=peoplenet.degree(net, pid) if net else len(assoc),
             all_href=f"/person/{slug}/connections",
             all_text="See all the people they stand beside")

        # In an office. The junction etl.offices builds is entry-level, so this
        # is the actual roll entries that title him, not a keyword match.
        if table_exists(conn, "office_holder_entries"):
            # Folded exactly as the profile folds them, so a chip's count and
            # the roster row it answers to are one measurement.
            offs = analytics.fold_offices(conn, [dict(r) for r in conn.execute(
                "SELECT o.id AS office_id, o.slug, o.canonical_name,"
                " MIN(e.entry_date) AS first_date, MAX(e.entry_date) AS last_date"
                " FROM office_holder_entries ohe JOIN offices o"
                " ON o.id = ohe.office_id JOIN entries e ON e.id = ohe.entry_id"
                " WHERE ohe.person_id = ? GROUP BY o.id", (pid,)).fetchall()],
                office_merges(), pid)
            offs.sort(key=lambda o: -o["entry_count"])
            axis("office", "Holding an office", "evidence",
                 "The roll gives this person the title in these entries.",
                 [{"label": sentence_case(o["canonical_name"]),
                   "value": o["slug"], "n": o["entry_count"],
                   "href": f"{base}?office={quote_plus(o['slug'])}"}
                  for o in offs[:12]],
                 total=len(offs), all_href=f"/person/{slug}#offices",
                 all_text="See every office")

        # Under which king. A real fact about the enrolment, offered as the
        # coarse period split, which is what the reader of a 246-year record
        # most often wants first.
        # TIME IS THE TIME BAR, NOT A ROW OF CHIPS.
        #
        # "i said to KEEP the time bar line for filtering and get rid of
        # decades/king". A sweep read "why filter by decade when we have the
        # little date thing?" as a complaint about filters and deleted the
        # slider, keeping the decade and king chips that WERE the redundancy.
        # Exactly backwards, and the third time this has happened: a thing
        # they liked, removed because a complaint about duplication was heard
        # as a complaint about the thing. scripts/houserules KEPT guards it now.
        #
        # Both chip runs are gone from here. The decade run's counts are not
        # lost -- they are the distribution the bar is drawn over, so the same
        # measurement now shows WHERE the entries fall instead of listing it,
        # and the bar can ask for any window rather than a ten-year one.
        # "Under which king" was three chips for two hundred years, which is
        # the calendar again, coarser.

        # Where it was issued, and what kind of act it is: both already counted
        # for this page by analytics.person_summary, so nothing is asked twice.
        axis("place", "Issued at", "evidence",
             "Where the chancery was when the entry was enrolled, which is"
             " where the king was, not where this person was.",
             [{"label": l["name"], "value": l["slug"], "n": l["n"],
               "href": f"{base}?place={quote_plus(l['slug'])}"}
              for l in (summary.get("locations") or [])[:10]],
             total=summary.get("locations_total"),
             # Onto the search's own facet panel, which is the thing that
             # actually lists every place these entries were issued at. It used
             # to land at the top of five hundred results, at the same address
             # this page already offers as "All entries", so one destination
             # carried two wordings and neither of them was quite true.
             all_href=search_url({"person": slug}) + "#facets",
             all_text="Every place, in the search")
        axis("type", "What kind of act", "evidence",
             "What the entry does, read from its opening words.",
             [{"label": TYPE_LABELS.get(a["type"], a["type"]),
               "value": a["type"], "n": a["n"],
               "href": f"{base}?type={quote_plus(a['type'])}"}
              for a in (summary.get("acts_by_type") or [])[:10] if a["type"]],
             all_href=search_url({"person": slug}),
             all_text="Every kind, in the search")
        return axes

    @app.get("/person/{slug}/entries", response_class=HTMLResponse)
    def person_entries_page(request: Request, slug: str, page: int = 1):
        """One person's entries, narrowed by one named way in.

        A separate page rather than more machinery on the profile: the profile
        answers "who is this", and this answers "which of these hundreds do I
        want". It pages, so no list here is cut, and every count on it is
        counted rather than limited.
        """
        conn = get_conn()
        try:
            # `p565` and `p565-andrew-de-sackville` name the same person. The
            # serial is authoritative and the name cosmetic, so an address
            # carrying no name, or a name the person no longer goes by, is
            # permanently the canonical one with the current name on it.
            per, slug, _redir = _resolve_person(conn, slug, request)
            if _redir is not None:
                return _redir
            qp = request.query_params
            # One way at a time, in a fixed order of sharpness, so a hand-typed
            # URL carrying two of them behaves the same way twice.
            key = val = None
            for k in ("with", "office", "king", "decade", "place", "type"):
                v = (qp.get(k) or "").strip()
                if v and searchlib.CODE_RE.match(v):
                    key, val = k, v
                    break
            where = ["ep.person_id = ?"]
            args: list = [per["id"]]
            chosen = None          # what the reader picked, in words
            if key == "with":
                other = conn.execute(
                    "SELECT id, slug, display_name, canonical_name FROM persons"
                    " WHERE slug = ?", (val,)).fetchone()
                if not other or other["id"] == per["id"]:
                    raise HTTPException(status_code=404, detail="Unknown person.")
                where.append("e.id IN (SELECT entry_id FROM entry_persons"
                             " WHERE person_id = ?)")
                args.append(other["id"])
                chosen = {"key": key, "label": other["display_name"]
                          or other["canonical_name"],
                          "href": f"/person/{other['slug']}"}
            elif key == "office":
                off = conn.execute("SELECT id, slug, canonical_name FROM offices"
                                   " WHERE slug = ?", (val,)).fetchone() \
                    if table_exists(conn, "offices") else None
                if not off:
                    raise HTTPException(status_code=404, detail="Unknown office.")
                # every spelling of the one office, so the list this opens is
                # the list the count on the link promised
                fam = analytics.office_family(conn, office_merges(), off["slug"])
                q = ",".join("?" * len(fam))
                where.append("e.id IN (SELECT entry_id FROM office_holder_entries"
                             f" WHERE office_id IN ({q}) AND person_id = ?)")
                args.extend([*fam, per["id"]])
                chosen = {"key": key,
                          "label": sentence_case(off["canonical_name"]),
                          "href": f"/office/{off['slug']}"}
            elif key == "king":
                m = conn.execute("SELECT id, name FROM monarchs WHERE"
                                 " short_code = ?", (val,)).fetchone()
                if not m:
                    raise HTTPException(status_code=404, detail="Unknown reign.")
                where.append("e.monarch_id = ?")
                args.append(m["id"])
                chosen = {"key": key, "label": m["name"],
                          "href": f"/king/{val}"}
            elif key == "decade":
                # Ten years of the calendar, matched on the same `year` column
                # the decade index counts, so the chip's number and this page's
                # total are the same measurement and cannot drift apart.
                #
                # The two residues are reachable by the same door. They are what
                # keeps the run addable: decades + undated + misread is the
                # whole record, and a reader who wants to fix an OCR'd numeral
                # has to be able to get at the entries carrying one.
                # `lead` is the half-sentence the page says this in; the residues
                # carry no link, because the only search that could stand behind
                # one cannot express "the OCR could not read this year", and a
                # link to a search that answers a different question is worse
                # than none.
                _rs = analytics.reign_span(conn)
                if val == "undated":
                    where.append("e.year IS NULL")
                    chosen = {"key": key, "lead": "Entries carrying",
                              "label": "no date at all", "href": None}
                elif val == "misread" and _rs:
                    where.append("e.year IS NOT NULL AND (e.year < ? OR e.year > ?)")
                    args.extend([_rs[0] - 9, _rs[1]])
                    chosen = {"key": key, "lead": "Entries carrying",
                              "label": "a year no reign in this corpus covers",
                              "href": None}
                elif val.isdigit() and len(val) == 4:
                    d0 = int(val) // 10 * 10
                    where.append("e.year BETWEEN ? AND ?")
                    args.extend([d0, d0 + 9])
                    chosen = {"key": key, "lead": "Entries dated in",
                              "label": f"the {d0}s",
                              "href": search_url({"person": slug,
                                                  "date_from": str(d0),
                                                  "date_to": str(d0 + 9)})}
                else:
                    raise HTTPException(status_code=404, detail="Unknown decade.")
            elif key == "place":
                loc = conn.execute("SELECT id, slug, canonical_name FROM locations"
                                   " WHERE slug = ?", (val,)).fetchone()
                if not loc:
                    raise HTTPException(status_code=404, detail="Unknown place.")
                where.append("e.location_id = ?")
                args.append(loc["id"])
                chosen = {"key": key, "label": loc["canonical_name"],
                          "href": f"/place/{loc['slug']}"}
            elif key == "type":
                if val not in TYPE_LABELS:
                    raise HTTPException(status_code=404, detail="Unknown act type.")
                where.append("e.id IN (SELECT entry_id FROM entry_items"
                             " WHERE item_type = ?)")
                args.append(val)
                chosen = {"key": key, "label": TYPE_LABELS[val],
                          "href": search_url({"person": slug, "etype": val})}
            where.append(canonical_sql(conn, "e"))
            # the same entries search counts, so a person page can no
            # longer claim more than searching for that person returns
            sql_where = " AND ".join(where)
            total = conn.execute(
                "SELECT COUNT(DISTINCT e.id) AS n FROM entry_persons ep"
                " JOIN entries e ON e.id = ep.entry_id"
                f" WHERE {sql_where}", args).fetchone()["n"]
            per_page = settings.page_size
            pages = max(1, -(-total // per_page))
            page = max(1, min(page, min(pages, settings.max_page)))
            rows = conn.execute(
                "SELECT DISTINCT e.slug, e.entry_date, e.year, e.date_confidence,"
                " e.primary_type, substr(e.entry_text, 1, 220) AS preview,"
                " l.canonical_name AS place_name"
                " FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
                " LEFT JOIN locations l ON l.id = e.location_id"
                f" WHERE {sql_where}"
                " ORDER BY e.entry_date IS NULL, e.entry_date, e.id"
                " LIMIT ? OFFSET ?",
                [*args, per_page, (page - 1) * per_page]).fetchall()
            net = get_network()
            try:
                assoc = peoplenet.associates(conn, net, per["id"], limit=10)
                summary = analytics.person_summary(conn, per["id"])
                # Over the WHOLE record, not the narrowed list: the panel is
                # how a reader leaves this way in for another, so its counts
                # have to be the counts they will get, and one way at a time is
                # the rule the panel is built on.
                decades = analytics.decade_index(
                    summary.get("per_decade"), summary.get("entries") or 0,
                    analytics.reign_span(conn))
                axes = person_axes(conn, net, per, summary, assoc,
                                   active=(key, val) if key else None,
                                   decades=decades)
            finally:
                if net is not None:
                    net.close()
            # The pair carries its own claim: where the editors state a kinship
            # these two entries are being read for, the page says so and links
            # the entry it was read out of, so the relationship and its evidence
            # arrive together.
            pair = None
            if key == "with":
                pair = next((a for a in assoc if a["slug"] == val), None)
                if pair is None:
                    # A pair outside the shortlist, or one the network never
                    # scored at all: the entries still exist and any kinship
                    # the editors state is still stated, so the page says what
                    # it can rather than falling silent on a real filter.
                    other_id = conn.execute(
                        "SELECT id FROM persons WHERE slug = ?",
                        (val,)).fetchone()["id"]
                    role = peoplenet.stated_roles(
                        conn, per["id"], [other_id]).get(other_id) or {}
                    edge = {}
                    net2 = get_network()
                    if net2 is not None:
                        try:
                            edge = peoplenet.edge_between(
                                net2, per["id"], other_id) or {}
                        finally:
                            net2.close()
                    pair = {"slug": val, "name": chosen["label"], "n": total,
                            "confidence": edge.get("confidence"),
                            "basis": edge.get("basis"),
                            "narrowed": bool(edge.get("narrowed")),
                            "window_first": edge.get("window_first"),
                            "window_last": edge.get("window_last"),
                            "role": role.get("role"),
                            "role_uncertain": role.get("uncertain", False),
                            "role_forward": role.get("forward", True),
                            "role_src": role.get("src_slug"),
                            "y0": None, "y1": None}
            name = per["display_name"] or per["canonical_name"]
            shown = whole_names(conn)["names"].get(name, name)

            def page_url(n: int) -> str:
                # Keep the chosen way in when turning a page: page 2 of "with
                # Eleanor" used to be page 2 of everything, which is the same
                # bug params_dict() exists to stop on the search page.
                q = {k: v for k, v in ((key, val), ("page", n if n > 1 else None))
                     if k and v}
                return (f"/person/{slug}/entries?{urlencode(q)}" if q
                        else f"/person/{slug}/entries")

            return render(request, "person_entries.html", {
                # A VIEW OF THE PERSON, NOT A SECOND PERSON. This page and the
                # printed-index page below were linked from every person page
                # and asked to be indexed: 587,410 addresses beside the
                # person's own, outside the sitemap, for Alice le Parker the
                # same 14 entries her page lists (SEO audit, 10 December
                # 2026, item 11). The links are still followed.
                "thin": True,
                "_conn": conn, "per": per, "shown_name": shown,
                "page_url": page_url,
                "entries": rows, "total": total, "page": page, "pages": pages,
                "axes": axes, "chosen": chosen, "pair": pair,
                "all_entries": entry_count(conn, per["id"]),
                "search_link": search_url({"person": slug}),
                "edge_help": peoplenet.EDGE_CONFIDENCE_HELP,
                "page_title": (f"{shown}: entries {chosen['label']}"
                               if chosen else f"{shown}: entries, organised"),
                "meta_description": (
                    f"Calendar entries naming {shown}, organised so a"
                    f" heavily recorded name can be read.")})
        finally:
            conn.close()

    @app.get("/people/connections", response_class=HTMLResponse)
    def people_connections(request: Request, q: str = ""):
        """The way into the maps: find a person, or take the fullest circles.

        This replaced a paged browse of the whole 123,259-edge set under four
        paragraphs of method. The owner on it: "the whole connections page
        should be completely rebuilt, i was interested in connection maps (eg.
        looking for X person, who shows up?)". That question is about one
        person, so the corpus-scale page's only job is to find that person.
        """
        q = (q or "").strip()[:120]
        conn = get_conn()
        try:
            return render(request, "people_circles.html", {
                "_conn": conn, "q": q,
                "rows": circlelib.biggest(conn, settings.db_path, q),
                "page_title": "Who is around them",
                "meta_description": (
                    "Find a person in the medieval calendars and see who the"
                    " rolls put around them: marriage, family, and the people"
                    " named in the same entries.")})
        finally:
            conn.close()

    @app.get("/person/{slug}/index", response_class=HTMLResponse)
    def person_printed_index(request: Request, slug: str):
        """Every printed-index citation for one name, volume by volume.

        The profile says what the citations amount to in a line; this is the
        line's evidence, and it is a list, so it lives on a page that can hold
        a list rather than seven rows above the entries. Nothing here is cut:
        the count on the way in is the length of what arrives.
        """
        conn = get_conn()
        try:
            # `p565` and `p565-andrew-de-sackville` name the same person. The
            # serial is authoritative and the name cosmetic, so an address
            # carrying no name, or a name the person no longer goes by, is
            # permanently the canonical one with the current name on it.
            per, slug, _redir = _resolve_person(conn, slug, request)
            if _redir is not None:
                return _redir
            if not table_exists(conn, "printed_index"):
                raise HTTPException(status_code=404, detail="No printed index.")
            folds = {fold_name(per["canonical_name"])}
            folds |= {fold_name(v["variant_name"]) for v in conn.execute(
                "SELECT variant_name FROM person_variants WHERE person_id=?",
                (per["id"],))}
            q = ",".join("?" * len(folds))
            rows = conn.execute(
                f"SELECT volume_ia_id, headword, forename, county, description,"
                f" page_refs FROM printed_index WHERE entry_type='person'"
                f" AND confidence='high' AND name_fold IN ({q})"
                f" ORDER BY headword, forename, volume_ia_id",
                tuple(folds)).fetchall()
            office = office_resolver(conn)
            groups = _printed_index_groups(rows, office)
            totals = _index_summary(groups, rows, office)
            # The volume each citation is printed in, named and reachable: a
            # citation whose source a reader cannot open is not a citation.
            # The corpus holds no ia_id column; the volume code carries the
            # identifier ("close/ia_calendarofclose04grea"), which is the only
            # place the two are written down together. Where the index was
            # harvested from a scan this corpus has no entries from, the
            # citation still reaches its source: the Internet Archive item.
            vols = {}
            for v in conn.execute("SELECT volume_code, title FROM volumes"):
                code = v["volume_code"] or ""
                if "ia_" in code:
                    vols[code.rsplit("ia_", 1)[1]] = v
            cites = []
            for r in rows:
                try:
                    pages = json.loads(r["page_refs"] or "[]")
                except ValueError:
                    pages = []
                note = _index_note(r["description"])
                # The citation list builds its own note and so missed the
                # shear filter the groups above get: this is where "son of
                # Henry de" and "of Long Petreston" were still printed as
                # things the editors called somebody. One test, three places.
                fixed = _repair_index_note(note, office) if note else ""
                fixed = _drop_cut_pieces(fixed) if fixed else ""
                v = vols.get(r["volume_ia_id"])
                cites.append({
                    "headword": r["headword"], "forename": r["forename"],
                    "county": r["county"], "pages": pages,
                    "note": fixed,
                    "unread": bool(note) and not fixed,
                    "volume": (v["title"] if v else r["volume_ia_id"]),
                    "volume_href": (f"/volume/{v['volume_code']}" if v
                                    else ia_details(r["volume_ia_id"])),
                    "ia_id": r["volume_ia_id"],
                    "scan_href": ia_details(r["volume_ia_id"])})
            name = per["display_name"] or per["canonical_name"]
            return render(request, "person_printed_index.html", {
                "thin": True,                  # a view of the person, above
                "_conn": conn, "per": per, "shown_name": name,
                "citations": cites, "totals": totals, "groups": groups,
                "page_title": f"{name}: how the editors indexed this name",
                "meta_description": (
                    f"Every General Index citation the printed calendars give"
                    f" {name}: {totals['citations']} across"
                    f" {totals['volumes']} volumes.")})
        finally:
            conn.close()

    def _circle_window(date_from: str, date_to: str):
        """The year window a reader asked for, or None.

        Taken through the site's one date validator and under the site's one
        pair of parameter names, so a band on this page narrows a record the
        same way the date bar narrows every list on the site. A half-open
        window is legal and is what a death mark opens: everything after the
        date the rolls state a man dead by."""
        df = date_from if searchlib.ISO_DATE_RE.match(date_from or "") else None
        dt = date_to if searchlib.ISO_DATE_RE.match(date_to or "") else None
        return (df, dt) if (df or dt) else None

    def _circle_width(w: str) -> float:
        """How wide the reader's page is, as `circle.js` measured it. Nobody
        says on a first paint, and nobody without JavaScript ever says."""
        try:
            return max(0.0, min(2400.0, float(w)))
        except (TypeError, ValueError):
            return 0.0

    @app.get("/person/{slug}/connections", response_class=HTMLResponse)
    def person_connections(request: Request, slug: str, kind: str = "",
                           date_from: str = "", date_to: str = "", w: str = ""):
        """Who the rolls put around one person, drawn (web.circle).

        This replaced a paged list of one row per stated clause, which drew
        Joan de Sakeville's single marriage thirteen times because the table
        holds a row per ENTRY. web.circle folds a pair to one edge; the page
        below is a diagram because the question ("who is around this person?")
        is about shape, and a list of 35 lines is not a shape.

        EVERY CONTROL ON IT IS A URL. The kinds, the lifetime bands and the
        death bounds are all real links with real counts behind them, so the
        page works with no JavaScript at all and any state of it can be
        bookmarked; `circle.js` then acts on the same links where they stand
        rather than fetching a page, which is the owner's rule for the site:
        "i prefer to make it simple and interactive rather than button -->
        click. which is really annoying".
        """
        conn = get_conn()
        net = get_network()
        try:
            per = conn.execute("SELECT * FROM persons WHERE slug = ?",
                               (slug,)).fetchone()
            if not per:
                raise HTTPException(status_code=404, detail="Unknown person.")
            window = _circle_window(date_from, date_to)
            ctx = circlelib.page(conn, net, per, kind, window,
                                 _circle_width(w))
            # A bucket of same-forename people has no circle: every edge on it
            # was read off the assumption that one record is one woman, and
            # "Joan" alone carries 153 of them. The page still answers, and the
            # entries are still one click away; what it stops doing is drawing
            # a family for somebody the rolls declined to name.
            if "unidentified" in per.keys() and per["unidentified"]:
                ctx["nodes"] = []
            name = ctx["shown_name"]
            # THE SAME TIMEBAR AS THE PROFILE. The owner: "i want the same
            # timeline (move the date things to filter thing) for the
            # connections too". Axis over the whole record (stable under any
            # window), per-year heights from the unwindowed summary.
            _sum = analytics.person_summary(conn, per["id"])
            _rspan = analytics.reign_span(conn)
            _ay = analytics.readable_span(per["date_min"], per["date_max"],
                                          _rspan)
            filter_span = ((_ay[0] or per["date_min"] or "")[:4],
                           (_ay[1] or per["date_max"] or "")[:4])
            # The life chart moved here from the profile page (Stage 4): the
            # bounds that cut a pooled record into lives, the offices and the
            # kin, on one bar against the record's own years. Every row on it
            # is a relationship, which is what this page is.
            _lives, _rels, _offs = life_inputs(conn, per["id"],
                                               spine.relations(conn, per["id"]))
            _marks = life_marks(_lives, _rels, _offs)
            ctx.update({
                "_conn": conn,
                "lives_old": _lives, "marks": _marks,
                "span": life_scale(_marks["marks"], per["date_min"],
                                   per["date_max"], _rspan),
                "per_year": _sum.get("per_year"),
                "filter_span": filter_span,
                "here": f"/person/{slug}/connections",
                "date_from": date_from or "", "date_to": date_to or "",
                # The way out when the ring is full. The owner's own answer to
                # what to do with the overflow: link them to a search. It
                # carries the years with it, so the number on the link and the
                # list it opens are counting the same people.
                "search_link": search_url(
                    {"person": slug,
                     "date_from": (window or ("", ""))[0] or "",
                     "date_to": (window or ("", ""))[1] or ""}),
                "page_title": f"{name}: who is around them",
                # Counted off the chips the page actually offers, rather than
                # off a key list written out beside them: the one "family"
                # count this read is now three (parents, children, other kin),
                # and a description naming a key the page had stopped
                # producing took the whole page down with a KeyError.
                "meta_description": (
                    f"The people the calendars name around {name}: "
                    + ", ".join(f"{ctx['counts'][k]} {w.lower()}"
                                for k, w in circlelib.CHIPS
                                if ctx["counts"].get(k))
                    + ".")})
            return render(request, "person_circle.html", ctx)
        finally:
            conn.close()
            if net is not None:
                net.close()

    @app.get("/person/{slug}/family", response_class=HTMLResponse)
    def person_family(request: Request, slug: str):
        """Two generations up and two down, as the rolls state them
        (web.family). Refused in robots.txt with /connections: it is a view
        of the same ties, and the person page is the one to index."""
        conn = get_conn()
        try:
            per = conn.execute("SELECT * FROM persons WHERE slug = ?",
                               (slug,)).fetchone()
            if not per:
                raise HTTPException(status_code=404, detail="Unknown person.")
            fam = familylib.family(conn, per)
            name = per["display_name"] or per["canonical_name"]
            return render(request, "person_family.html", {
                "per": per, "shown_name": name, "fam": fam,
                "page_title": f"{name}: family in the rolls",
                "meta_robots": "noindex, follow",
                "meta_description": f"{name}'s family as the calendars state"
                                    " it, every tie with its entry."})
        finally:
            conn.close()

    @app.get("/person/{slug}/family.ged")
    def person_family_gedcom(slug: str):
        """The family page as a GEDCOM 5.5.1 file, for genealogy software."""
        conn = get_conn()
        try:
            per = conn.execute("SELECT * FROM persons WHERE slug = ?",
                               (slug,)).fetchone()
            if not per:
                raise HTTPException(status_code=404, detail="Unknown person.")
            fam = familylib.family(conn, per)
            if not fam["cards"]:
                raise HTTPException(status_code=404,
                                    detail="The rolls state no family for this person.")
            text = familylib.gedcom(conn, per, fam, settings.site_base_url)
            return Response(text, media_type="text/plain; charset=utf-8",
                            headers={"Content-Disposition":
                                     f'attachment; filename="{slug}-family.ged"',
                                     "X-Robots-Tag": "noindex"})
        finally:
            conn.close()

    @app.get("/api/person-circle/{slug}")
    def api_person_circle(slug: str, kind: str = "", date_from: str = "",
                          date_to: str = "", w: str = ""):
        """One person's circle as JSON: the same nodes, in the same places.

        The shape follows `/api/place-network/<slug>` -- a focus and its
        neighbours -- because the person map is the location network's
        interaction about people and the two should answer alike. What it adds
        is the apparatus that belongs to whoever is in the middle: the bands of
        their record, their second readings, and how many people are left over,
        so centring on somebody redraws all of it and never leaves the last
        person's life standing under this one's name.

        NOTHING CORPUS-WIDE IS COMPUTED HERE. Every query behind it is indexed
        on this one person, and the answer is remembered against the corpus
        file's mtime (`web.circle.graph_for`), because every gesture on the page
        is a request and moving back and forth asks the same two questions over
        and over.
        """
        conn = get_conn()
        net = get_network()
        try:
            per = conn.execute("SELECT * FROM persons WHERE slug = ?",
                               (slug,)).fetchone()
            if not per:
                return JSONResponse({"error": "Unknown person."},
                                    status_code=404)
            data = circlelib.graph_for(
                conn, net, per, settings.db_path, kind,
                _circle_window(date_from, date_to), _circle_width(w))
            # The same half-Latin surnames the templates put right, put right
            # here too: "de Mortuo" is not a name, and the canvas would have
            # been the one surface on the site still printing it.
            try:
                names = whole_names(conn)["names"]
            except sqlite3.Error:
                names = {}
            if names:
                data = dict(data, focus=dict(
                    data["focus"],
                    name=names.get(data["focus"]["name"], data["focus"]["name"])))
                data["neighbours"] = [
                    dict(nb, name=names.get(nb["name"], nb["name"]))
                    for nb in data["neighbours"]]
            return JSONResponse(data)
        finally:
            conn.close()
            if net is not None:
                net.close()

    @app.get("/compare", response_class=HTMLResponse)
    def compare_people(request: Request):
        """Side-by-side comparison of selected people (chosen on a family page).

        ?people=slug1,slug2 (repeatable and/or comma-separated). Read-only; it
        reuses the profile summary, so nothing extra is precomputed."""
        raw = request.query_params.getlist("people")
        slugs: list[str] = []
        for chunk in raw:
            for s in chunk.split(","):
                s = s.strip()
                if s and s not in slugs:
                    slugs.append(s)
        slugs = slugs[:6]  # keep the table readable and queries bounded
        conn = get_conn()
        try:
            def people_url(sl):
                return "/compare" + (("?" + urlencode([("people", x) for x in sl]))
                                     if sl else "")
            people = []
            for s in slugs:
                per = conn.execute("SELECT * FROM persons WHERE slug = ?",
                                   (s,)).fetchone()
                if not per:
                    continue
                summ = analytics.person_summary(conn, per["id"])
                # A name printed with no way to reach it is a dead end, and
                # this page exists to move between people: where the related
                # person has a record of their own, carry its slug so the
                # name can be the link.
                # The linked person's OWN name, not the spelling this clause
                # happened to use, and canonical_name specifically because that
                # is what "often named with" on this same card calls them: one
                # destination offered in two spellings reads as two people.
                # Grouped by the person the clause RESOLVES to, not by the
                # spelling it used. Two spellings of one man used to make two
                # rows, which read as two sons until both became links to the
                # same record. Where nothing resolved, the name is still the
                # group, exactly as before. The count is entries, not clauses,
                # so one entry naming two spellings counts once.
                rels = conn.execute(
                    "SELECT pr.role, MIN(pr.related_name) AS related_name,"
                    " pr.event_type, COUNT(DISTINCT pr.entry_id) AS n,"
                    " p2.slug AS related_slug,"
                    " p2.canonical_name AS related_display"
                    " FROM person_relationships pr"
                    " LEFT JOIN persons p2 ON p2.id = pr.related_person_id"
                    " WHERE pr.person_id = ?"
                    " GROUP BY pr.role, COALESCE(p2.slug, pr.related_name),"
                    "          pr.event_type"
                    " ORDER BY n DESC LIMIT 8", (per["id"],)).fetchall()
                people.append({"per": per, "summary": summ,
                               "rels": [dict(r) for r in rels]})
            final_slugs = [p["per"]["slug"] for p in people]
            for i, p in enumerate(people):
                p["remove_url"] = people_url(
                    [s for j, s in enumerate(final_slugs) if j != i])
            compared_slugs = set(final_slugs)
            # places / associates shared by EVERY compared person
            shared_place_slugs: set = set()
            shared_people_slugs: set = set()
            place_names: dict = {}
            people_names: dict = {}
            if len(people) > 1:
                place_sets, cop_sets = [], []
                for p in people:
                    ps = set()
                    for l in p["summary"]["locations"]:
                        if l["slug"]:
                            ps.add(l["slug"]); place_names[l["slug"]] = l["name"]
                    place_sets.append(ps)
                    cs = set()
                    for c in p["summary"]["co_people"]:
                        if c["slug"]:
                            cs.add(c["slug"]); people_names[c["slug"]] = c["name"]
                    cop_sets.append(cs)
                shared_place_slugs = set.intersection(*place_sets)
                shared_people_slugs = set.intersection(*cop_sets) - compared_slugs
            shared_places = [{"slug": s, "name": place_names.get(s, s)}
                             for s in shared_place_slugs]
            shared_people = [{"slug": s, "name": people_names.get(s, s)}
                             for s in shared_people_slugs]
            back_url = back_label = None
            if people and people[0]["per"]["surname_key"]:
                back_url = f"/family/{people[0]['per']['surname_key']}"
                back_label = people[0]["per"]["surname"] or "family"
            return render(request, "compare.html", {
                "_conn": conn, "people": people,
                "shared_places": shared_places, "shared_people": shared_people,
                "shared_place_slugs": shared_place_slugs,
                "shared_people_slugs": shared_people_slugs,
                "compared_slugs": compared_slugs, "type_labels": TYPE_LABELS,
                "back_url": back_url, "back_label": back_label,
                "page_title": "Compare people",
                "meta_description": "Compare medieval people side by side: their "
                                    "entries, dates, places and associates."})
        finally:
            conn.close()

    @app.get("/api/person/{slug}/network")
    def api_person_network(slug: str):
        """One person's ego network as JSON.

        Fed by the built edge set where it is shipped, so this and the "Appears
        with" list on the page cannot rank the same people two different ways;
        analytics.person_network is the fallback it replaced (raw shared counts
        plus stated kin, computed per request).
        """
        conn = get_conn()
        try:
            per = conn.execute("SELECT * FROM persons WHERE slug=?",
                               (slug,)).fetchone()
            if not per:
                raise HTTPException(status_code=404, detail="Unknown person.")
            net = get_network()
            try:
                rows = peoplenet.associates(conn, net, per["id"], limit=14)
            finally:
                if net is not None:
                    net.close()
            if not rows:
                return JSONResponse(analytics.person_network(conn, per))
            pid = per["id"]
            nodes = [{"id": pid, "slug": per["slug"], "center": True,
                      "group": "self",
                      "name": per["display_name"] or per["canonical_name"]}]
            edges = []
            for i, a in enumerate(rows, start=1):
                nodes.append({"id": i, "slug": a["slug"], "name": a["name"],
                              "group": "family" if a["role"] else "person"})
                edges.append({"source": pid, "target": i,
                              "kind": "kin" if a["role"] else "cooccur",
                              "label": a["role"] or f"{a['n']} times",
                              "weight": a["n"],
                              "confidence": a["confidence"],
                              "uncertain": a["confidence"] == "uncertain",
                              "entries": f"/person/{per['slug']}/entries"
                                         f"?with={a['slug']}"})
            return JSONResponse({"nodes": nodes, "edges": edges})
        finally:
            conn.close()
