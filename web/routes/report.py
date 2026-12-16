"""The report-a-problem endpoints: one POST for every public entity, plus the
legacy /entry/{slug}/flag alias. Reader input goes to the reports database, never
the corpus. Moved out of create_app unchanged; the connections, renderer, rate
limiter and flag-token check come off the AppContext.
"""
from __future__ import annotations

from fastapi import Form, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import HTMLResponse

from etl.db import FLAG_KINDS
from ..constants import EMAIL_RE, FLAG_LOOKUP, ISSUE_TYPES
from ..ratelimit import hash_ip


def register(app, ctx) -> None:
    """Attach the report / flag routes."""
    get_conn = ctx.get_conn
    get_reports_conn = ctx.get_reports_conn
    render = ctx.render
    enforce_rate = ctx.enforce_rate
    settings = ctx.settings
    check_flag_token = ctx.check_flag_token
    client_ip = ctx.client_ip

    @app.post("/report/{kind}/{slug}", response_class=HTMLResponse)
    def report_problem(request: Request, kind: str, slug: str,
                       issue_type: str = Form(""), note: str = Form(""),
                       contact: str = Form(""), website: str = Form(""),
                       flag_token: str = Form("")):
        """ONE report endpoint for every public entity (task #27)."""
        if kind not in FLAG_KINDS:
            raise HTTPException(status_code=404, detail="Unknown report target.")
        table, col, prefix = FLAG_LOOKUP[kind]
        conn = get_conn()
        try:
            if table:
                if not conn.execute(f"SELECT 1 FROM {table} WHERE {col} = ?",
                                    (slug,)).fetchone():
                    raise HTTPException(status_code=404, detail="Unknown target.")
            elif not slug or len(slug) > 120:
                raise HTTPException(status_code=404, detail="Unknown target.")
            back = {"back_url": prefix + slug, "kind": kind,
                    "page_title": "Thank you"}
            # Honeypot: bots fill the hidden 'website' field. Reject silently
            # (pretend success, write nothing).
            if website.strip():
                return render(request, "flag_thanks.html", {"_conn": conn, **back})
            enforce_rate(request, "flag", settings.rl_flag)
            if not check_flag_token(flag_token):
                raise HTTPException(
                    status_code=400,
                    detail="The form was submitted too quickly or has expired, "
                           "please go back and try again.")
            issue_type = issue_type.strip()
            if issue_type not in ISSUE_TYPES:
                raise HTTPException(status_code=400, detail="Choose an issue type.")
            note = note.strip()
            if len(note) > 2000:
                raise HTTPException(status_code=400,
                                    detail="Note is too long (2000 characters max).")
            contact = contact.strip()
            if contact and (len(contact) > 200 or not EMAIL_RE.match(contact)):
                raise HTTPException(status_code=400,
                                    detail="Contact must be a valid email address.")
            with get_reports_conn() as rc:      # never the corpus: see config
                rc.execute(
                    "INSERT INTO flags (kind, target_slug, issue_type, note,"
                    " contact, status, ip_hash)"
                    " VALUES (?, ?, ?, ?, ?, 'open', ?)",
                    (kind, slug, issue_type, note or None, contact or None,
                     hash_ip(client_ip(request), settings.app_secret)))
            return render(request, "flag_thanks.html", {"_conn": conn, **back})
        finally:
            conn.close()

    @app.post("/entry/{slug}/flag", response_class=HTMLResponse)
    def flag_entry(request: Request, slug: str,
                   issue_type: str = Form(""), note: str = Form(""),
                   contact: str = Form(""), website: str = Form(""),
                   flag_token: str = Form("")):
        # legacy route: same machinery, kind fixed
        return report_problem(request, "entry", slug, issue_type, note,
                              contact, website, flag_token)

    @app.post("/merge-request", response_class=HTMLResponse)
    def merge_request(request: Request, kind: str = Form(""),
                      subject: str = Form(""), target: str = Form(""),
                      note: str = Form(""), contact: str = Form(""),
                      website: str = Form("")):
        # honeypot: silently accept bots, write nothing
        if website.strip():
            return render(request, "flag_thanks.html",
                          {"e": None, "page_title": "Thank you"})
        enforce_rate(request, "flag", settings.rl_flag)
        if kind not in ("family", "person", "location", "spelling") \
                or not subject.strip():
            raise HTTPException(status_code=400, detail="Invalid merge request.")
        if contact and (len(contact) > 200 or not EMAIL_RE.match(contact)):
            raise HTTPException(status_code=400, detail="Invalid email.")
        conn = get_conn()
        try:
            with get_reports_conn() as rc:      # never the corpus: see config
                rc.execute(
                    "INSERT INTO merge_requests (kind, subject, target, note,"
                    " contact, ip_hash) VALUES (?,?,?,?,?,?)",
                    (kind, subject.strip()[:200], target.strip()[:200] or None,
                     note.strip()[:1000] or None, contact.strip() or None,
                     hash_ip(client_ip(request), settings.app_secret)))
            return render(request, "flag_thanks.html",
                          {"_conn": conn, "e": None, "page_title": "Thank you",
                           "merge": True})
        finally:
            conn.close()
