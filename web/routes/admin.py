"""The admin console: the flag queue and the curation review pages.

Localhost-only (token-gated off localhost) tools for the site author to work the
reader reports and the curation ledgers. Moved out of create_app unchanged; the
guard, the two connections and the renderer come off the AppContext.
"""
from __future__ import annotations

import hmac
import os
from urllib.parse import urlencode

from fastapi import Form, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import analytics, curate
from ..constants import FLAG_LOOKUP, ISSUE_LABELS




def register(app, ctx) -> None:
    """Attach the /admin routes."""
    admin_guard = ctx.admin_guard
    get_conn = ctx.get_conn
    get_reports_conn = ctx.get_reports_conn
    render = ctx.render
    admin_csrf = ctx.admin_csrf
    settings = ctx.settings

    @app.get("/admin/flags", response_class=HTMLResponse)
    def admin_flags(request: Request, status: str = "open"):
        admin_guard(request)
        if status not in ("open", "resolved", "dismissed", "all"):
            status = "open"
        conn = get_conn()          # corpus: for the page furniture
        try:
            q = "SELECT * FROM flags"
            args: tuple = ()
            if status != "all":
                q += " WHERE status = ?"
                args = (status,)
            with get_reports_conn() as rc:            # reader input lives here
                rows = rc.execute(q + " ORDER BY created_at DESC LIMIT 500",
                                  args).fetchall()
            flags = [{**dict(r),
                      "url": FLAG_LOOKUP[r["kind"]][2] + r["target_slug"]}
                     for r in rows]
            return render(request, "admin_flags.html", {
                "_conn": conn, "flags": flags, "status": status,
                "csrf": admin_csrf,
                "token": settings.admin_token and request.query_params.get("token"),
                "localhost_mode": settings.admin_token is None,
                "issue_labels": ISSUE_LABELS,
                "page_title": "Admin: flags"})
        finally:
            conn.close()

    @app.post("/admin/flags/{flag_id}", response_class=HTMLResponse)
    def admin_flag_action(request: Request, flag_id: int,
                          action: str = Form(...), csrf: str = Form(""),
                          token: str = Form("")):
        admin_guard(request, form_token=token or None)
        if not hmac.compare_digest(csrf.encode(), admin_csrf.encode()):
            raise HTTPException(status_code=403, detail="Bad CSRF token.")
        new_status = {"resolve": "resolved", "dismiss": "dismissed",
                      "reopen": "open"}.get(action)
        if not new_status:
            raise HTTPException(status_code=400, detail="Unknown action.")
        with get_reports_conn() as rc:
            cur = rc.execute("UPDATE flags SET status = ? WHERE id = ?",
                             (new_status, flag_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Flag not found.")
        dest = "/admin/flags"
        if settings.admin_token and token:
            dest += "?" + urlencode({"token": token})
        return RedirectResponse(dest, status_code=303)

    # ---------- admin: the curation queue -----------------------------------------
    # "Machine proposes, human disposes" had only its proposing half: passes
    # write data/aalt/*.csv with status=proposed, and the only way to dispose
    # of a row was a spreadsheet. These pages are the other half. What each
    # file MEANS, what a decision on it does, and which rows may honestly be
    # ruled on together all live in web/curate.py; this is the plumbing.

    CURATE_PAGE = 20          # rows per page, evidence-sized not table-sized

    def curate_links(token: str | None):
        """A link builder for one request, carrying the admin token when there
        is one: an admin page whose own links log you out is unusable."""
        tok = settings.admin_token and (token or "")

        def link(name: str = "", **params) -> str:
            p = {kk: vv for kk, vv in params.items() if vv not in (None, "")}
            if p.get("page") in (1, "1"):
                p.pop("page")
            if tok:
                p["token"] = tok
            base = "/admin/curate" + (f"/{name}" if name else "")
            return base + ("?" + urlencode(p) if p else "")
        return link

    def curate_who(request: Request, given: str = "") -> str:
        """Who is deciding. No accounts exist on this site, so the name is
        typed once and carried in the URL; it is written into decided_by, so
        every row this tool settles says a person settled it."""
        who = (given or request.query_params.get("by") or "").strip()
        return (who or os.environ.get("CURATOR") or "curator")[:60]

    @app.get("/admin/curate", response_class=HTMLResponse)
    def admin_curate(request: Request):
        admin_guard(request)
        curate_link = curate_links(request.query_params.get("token"))
        files, waiting, settled = [], 0, 0
        for spec in curate.SPECS:
            _f, rows = curate.read_rows(str(spec.path()))
            by_status = curate.counts(rows)
            open_n = by_status.get(curate.PROPOSED, 0)
            waiting += open_n
            settled += len(rows) - open_n
            impact = (sum(spec.impact(r) for r in rows if curate.is_open(r))
                      if spec.impact_label else 0)
            files.append({
                "spec": spec, "total": len(rows), "open": open_n,
                "settled": len(rows) - open_n, "by_status": by_status,
                "impact": impact, "href": curate_link(spec.name)})
        # What acts first: deciding a row in a file with no wired applier
        # changes nothing but the record, whatever its size, so every file
        # that DOES something on a decision sorts before it. Within each
        # half, the biggest stake first; a file with no honest number to
        # give falls back to its open count, never a fabricated one.
        files.sort(key=lambda f: (f["spec"].inert, -f["impact"], -f["open"],
                                  f["spec"].title))
        return render(request, "admin_curate.html", {
            "files": files, "waiting": waiting, "settled": settled,
            "not_decisions": sorted(curate.NOT_DECISIONS.items()),
            "aalt_dir": str(curate.decisions_dir()),
            "who": curate_who(request), "curate_link": curate_link,
            "localhost_mode": settings.admin_token is None,
            "meta_robots": "noindex, nofollow",
            "page_title": "Admin: the curation queue"})

    @app.get("/admin/curate/{name}", response_class=HTMLResponse)
    def admin_curate_file(request: Request, name: str, group: str = "",
                          page: int = 1, q: str = "", show: str = "open"):
        admin_guard(request)
        curate_link = curate_links(request.query_params.get("token"))
        spec = curate.BY_NAME.get(name)
        if spec is None:
            raise HTTPException(status_code=404, detail="Unknown decision file.")
        if show not in ("open", "settled", "all"):
            show = "open"
        _fields, rows = curate.read_rows(str(spec.path()))

        conn = get_conn()
        try:
            # enrich_rows is a no-op for every spec but "places": it stuffs a
            # live corpus count onto rows for the one file whose weight has
            # no column of its own. Done before grouping, so both the group
            # totals and the row order below see the same numbers.
            rows = curate.enrich_rows(conn, spec, rows)
            groups = curate.groups_of(spec, rows)
            gmap = {g["gid"]: g for g in groups}
            here = gmap.get(group) if group else None
            if group and here is None:
                raise HTTPException(status_code=404, detail="Unknown group.")

            picked = [r for r in rows
                      if not group or spec.group_of(r)[0] == group]
            if show == "open":
                picked = [r for r in picked if curate.is_open(r)]
            elif show == "settled":
                picked = [r for r in picked if not curate.is_open(r)]
            needle = q.strip().lower()
            if needle:
                picked = [r for r in picked
                          if needle in " ".join(str(v or "")
                                                for v in r.values()).lower()]
            # The consequential rows first. A stable sort, so rows of equal
            # weight (most files: no wired number, everything reads 0) keep
            # the order they were already in rather than jittering.
            picked.sort(key=lambda r: -spec.impact(r))
            total = len(picked)              # a real count of what matched
            pages = max(1, (total + CURATE_PAGE - 1) // CURATE_PAGE)
            page = max(1, min(page, pages))
            window = picked[(page - 1) * CURATE_PAGE: page * CURATE_PAGE]

            shown, refs = [], []
            for r in window:
                rrefs = curate.resolve_refs(conn, spec.refs(r))
                refs.extend(rrefs)
                shown.append({
                    "row": r, "key": curate.keyof(r, spec.key),
                    "keyvals": [r.get(k, "") for k in spec.key],
                    "subject": curate.plain(spec.subject(r)),
                    "status": curate.status_of(r),
                    "open": curate.is_open(r),
                    "impact": spec.impact(r),
                    # curate.plain: the decision files are written by some
                    # thirty passes and several reach for a dash, which the
                    # house style bans and the guard in test_no_dashes cannot
                    # see inside data/. Normalised for display only.
                    "facts": [(lbl, curate.plain(r.get(col)))
                              for lbl, col in spec.facts
                              if (r.get(col) or "").strip()],
                    "quotes": [(lbl, curate.plain(r.get(col)))
                               for lbl, col in spec.quotes
                               if (r.get(col) or "").strip()],
                    "refs": rrefs})
            missing = sum(1 for r in refs if not r["href"])
            open_impact = sum(spec.impact(r) for r in rows if curate.is_open(r))
            return render(request, "admin_curate_file.html", {
                "_conn": conn, "spec": spec, "groups": groups, "here": here,
                "rows": shown, "total": total, "page": page, "pages": pages,
                "q": q, "show": show, "group": group,
                "counts": curate.counts(rows), "file_total": len(rows),
                "open_total": sum(1 for r in rows if curate.is_open(r)),
                "open_impact": open_impact,
                "refs_missing": missing, "refs_shown": len(refs),
                "csrf": admin_csrf, "who": curate_who(request),
                "curate_link": curate_link,
                "page_url": lambda n: curate_link(
                    spec.name, group=group, show=show, q=q, page=n),
                "token": settings.admin_token and request.query_params.get("token"),
                "meta_robots": "noindex, nofollow",
                "page_title": f"Admin: {spec.title}"})
        finally:
            conn.close()

    @app.post("/admin/curate/{name}", response_class=HTMLResponse)
    def admin_curate_decide(request: Request, name: str,
                            decision: str = Form(...), csrf: str = Form(""),
                            token: str = Form(""), by: str = Form(""),
                            note: str = Form(""), scope: str = Form("row"),
                            group: str = Form(""), expect: int = Form(0),
                            k: list[str] = Form([]), page: int = Form(1),
                            show: str = Form("open"), q: str = Form("")):
        admin_guard(request, form_token=token or None)
        if not hmac.compare_digest(csrf.encode(), admin_csrf.encode()):
            raise HTTPException(status_code=403, detail="Bad CSRF token.")
        spec = curate.BY_NAME.get(name)
        if spec is None:
            raise HTTPException(status_code=404, detail="Unknown decision file.")
        if decision not in ("accept", "reject"):
            raise HTTPException(status_code=400, detail="Unknown decision.")
        status = spec.accept_status if decision == "accept" else spec.reject_status
        who = curate_who(request, by)
        curate_link = curate_links(token)
        note = (note or "").strip()[:400]

        if scope == "group":
            # Re-read the file and re-derive the group HERE: rows an agent
            # appended since the page was drawn must not be swept up in a
            # decision nobody saw. If the count has moved, refuse and say so.
            _f, rows = curate.read_fresh(str(spec.path()))
            live = [r for r in rows
                    if spec.group_of(r)[0] == group and curate.is_open(r)]
            bulk = spec.judge(group, [r for r in rows
                                      if spec.group_of(r)[0] == group])
            allowed = bulk.accept if decision == "accept" else bulk.reject
            if not allowed:
                raise HTTPException(
                    status_code=400,
                    detail="This group is not one that may be ruled in a"
                           " single action.")
            if expect and expect != len(live):
                dest = curate_link(spec.name, group=group, show=show,
                                   changed=len(live), seen=expect)
                return RedirectResponse(dest, status_code=303)
            keys = [curate.keyof(r, spec.key) for r in live]
        else:
            key = curate.posted_key(spec, k)
            if key is None:
                raise HTTPException(status_code=400, detail="Bad row key.")
            keys = [key]

        done, left = curate.decide(spec, keys, status, who, note,
                                   only_open=(scope == "group"))
        dest = curate_link(spec.name, group=group, show=show, q=q, page=page,
                           by=who, done=done, was=status, kept=left or None)
        return RedirectResponse(dest, status_code=303)

    @app.get("/admin/family-suggestions", response_class=HTMLResponse)
    def admin_family_suggestions(request: Request):
        """Iterate every similar-family pair the algorithm proposes, so the
        owner (or an assistant) can decide case-by-case: preview combines the
        two on screen; the JSON snippet makes the merge permanent via
        data/person_overrides.json."""
        admin_guard(request)
        conn = get_conn()
        try:
            fams = conn.execute(
                "SELECT surname_key AS k, COUNT(*) AS n,"
                " (SELECT surname FROM persons p2 WHERE p2.surname_key=p.surname_key"
                "  AND surname IS NOT NULL AND surname<>'' ORDER BY entry_count DESC"
                "  LIMIT 1) AS label"
                " FROM persons p WHERE surname_key IS NOT NULL AND surname_key<>''"
                " GROUP BY surname_key HAVING label IS NOT NULL").fetchall()
            # BUCKETING BY FIRST LETTER DOES NOT AVOID THE O(n^2) SWEEP.
            #
            # The comment here used to say it did. It divides the work by 26
            # and leaves the order alone: 100,204 families in 26 buckets, the
            # largest holding 11,272, is **309,824,091 pairs**. The page never
            # finished. A request left for seven minutes returned nothing
            # while the worker stayed at 101% CPU, and it does not stop when
            # the reader gives up, so two accidental hits pin both workers for
            # good. That is the whole reason this page had never been looked
            # at in any review.
            #
            # The bound is a floor on family size, NOT a different bucket.
            # Two bucketings were tried and both were worse: a three-letter
            # prefix guarantees `pre >= 3`, which is one of the two ways
            # _name_match accepts a pair, so it scored nearly every pair it
            # saw and proposed 6,657,768 "suggestions"; the phonetic skeleton
            # is fast but drops Molis/Molyns and Newcastle/Neweastle, the
            # exact OCR pairs worth finding. A floor changes which families
            # are considered and nothing about how a pair is judged.
            #
            # Measured on the served corpus, and measured rather than
            # reasoned about: _name_match runs at about 66,000 pairs a second
            # inside a real bucket, not the 1,000,000 a second a benchmark on
            # random pairs suggests, because random pairs fail the
            # first-letter test and return at once while every pair in a
            # bucket has already passed it. At that rate the original sweep
            # was 78 minutes, which is why it never returned.
            #
            #   n >= 1    100,204 families   309,824,091 pairs   78 min
            #   n >= 3     18,385 families    10,958,731 pairs   166 s
            #   n >= 10     4,938 families       808,844 pairs    12 s
            #
            # Ten, so the page answers. The right fix is not a floor at all:
            # generate candidates instead of scoring every pair, since the
            # two ways _name_match accepts a pair (a shared prefix of three,
            # a ratio of 0.82) can both be blocked on directly. That is a
            # bigger change than this page's hang deserved today.
            MIN_FAMILY = 10
            # Folded once per family, not once per pair: _name_match folds
            # both arguments on every call, and the pairs outnumber the
            # families by three orders of magnitude.
            rows = []
            for f in fams:
                if (f["n"] or 0) < MIN_FAMILY:
                    continue
                lbl = (f["label"] or "").strip().lower()
                if lbl:
                    rows.append((f, analytics.fold_name(lbl)))
            buckets: dict[str, list] = {}
            for r in rows:
                buckets.setdefault(r[1][0], []).append(r)
            pairs = []
            for group in buckets.values():
                for i in range(len(group)):
                    for j in range(i + 1, len(group)):
                        (a, af), (b, bf) = group[i], group[j]
                        score = analytics.name_match_folded(af, bf)
                        if score is not None:
                            pairs.append({
                                "a_key": a["k"], "a_label": a["label"], "a_n": a["n"],
                                "b_key": b["k"], "b_label": b["label"], "b_n": b["n"],
                                "score": round(score, 3)})
            pairs.sort(key=lambda p: -p["score"])
            return render(request, "admin_family_suggestions.html", {
                "_conn": conn, "pairs": pairs[:200], "total": len(pairs),
                "min_family": MIN_FAMILY,
                "page_title": "Admin: family suggestions"})
        finally:
            conn.close()

    @app.get("/admin/merge-requests", response_class=HTMLResponse)
    def admin_merge_requests(request: Request):
        admin_guard(request)
        conn = get_conn()
        try:
            with get_reports_conn() as rc:            # reader input lives here
                reqs = rc.execute(
                    "SELECT * FROM merge_requests"
                    " ORDER BY created_at DESC LIMIT 500").fetchall()
            return render(request, "admin_merges.html", {
                "_conn": conn, "reqs": reqs, "page_title": "Admin: merge requests"})
        finally:
            conn.close()
