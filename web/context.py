"""The state every route shares, in one place.

`create_app` used to hold all of this in a 7,000-line closure, so nothing
inside it could be imported or tested. `build_context` is that same closure,
moved: the helper bodies are unchanged and `settings`, `templates` and
`limiter` are now parameters rather than enclosing locals.

Routers take the returned `AppContext` and alias what they need::

    def register(app, ctx):
        get_conn, render = ctx.get_conn, ctx.render

which keeps the handler bodies identical to the ones that lived in the closure.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable
from urllib.parse import urlencode

from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from etl import iiif
from etl.aalt.reigns import reign_year as _reign_year

from . import reading
from . import analytics, citations
from . import coverage as coveragelib
from . import network as peoplenet
from . import searchlib, seo
from .config import CONTACT_EMAIL, SITE_NAME, Settings
from .constants import TYPE_LABELS
from .db import connect, corpus_key, load_meta
from .ratelimit import RateLimiter, hash_ip
from .searchlib import SearchParamError, SearchParams


@dataclass
class AppContext:
    """Everything a router needs that it cannot build for itself."""

    settings: Settings
    templates: Jinja2Templates
    limiter: RateLimiter
    admin_csrf: str

    # connections
    get_conn: Callable[[], sqlite3.Connection]
    get_network: Callable[[], sqlite3.Connection | None]
    get_reports_conn: Callable[[], sqlite3.Connection]

    # corpus-wide facts, cached against the database file
    family_index: Callable[[sqlite3.Connection], Any]
    coverage_facts: Callable[[sqlite3.Connection], dict]
    corpus_facts: Callable[[sqlite3.Connection], dict]
    site_meta: Callable[[sqlite3.Connection], dict]
    built_day: Callable[[sqlite3.Connection], str]
    monarch_names: Callable[[sqlite3.Connection], dict]

    # rendering
    render: Callable[..., HTMLResponse]
    cite_page_as: Callable[..., str]
    snippet_html: Callable[[Any], Markup]
    item_snip_html: Callable[[str | None], Markup | None]
    serialize_entry_row: Callable[..., dict]

    # search plumbing
    parse_or_400: Callable[[Request], SearchParams]
    search_url: Callable[[dict], str]
    params_dict: Callable[..., dict]
    hidden_pairs: Callable[..., list]

    # who is asking, and may they
    client_ip: Callable[[Request], str]
    rl_key: Callable[[Request, str], str]
    enforce_rate: Callable[[Request, str, tuple], None]
    admin_guard: Callable[..., None]
    make_flag_token: Callable[..., str]
    check_flag_token: Callable[[str], bool]


def _safe_json(obj) -> Markup:
    """``json.dumps`` for safe embedding inside an HTML ``<script>`` block.

    ``json.dumps`` does not escape ``<``/``>``/``&``, so a value containing
    ``</script>`` (or a raw U+2028/U+2029 in a non-ASCII dump) could terminate
    the surrounding script element early, a stored-XSS footgun. Neutralise
    those sequences without changing the parsed value: ``<\\/`` still decodes to
    ``/`` (a valid JSON escape) and ``\\uXXXX`` is the JSON escape for the line
    and paragraph separators. Mirrors what Jinja's ``tojson`` filter does.
    """
    return Markup(
        json.dumps(obj)
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _served_span(conn) -> dict:
    """Every date the corpus hands out, and how many sit outside their reign.

    The advertised span is computed over the entries the corpus can defend, so
    a misread numeral cannot put "1001 to 1597" on the masthead. That is the
    right span to quote and the wrong span to stop at: the entries carrying
    those dates are still served, and a reader met "Earl of Gloucester,
    Gilbert de Clare, 1001 to 1478" with nothing anywhere to say what had
    happened.

    An entry is measured against the reign it is FILED under, which is the
    corpus's own test and needs no constant: a date the named king could not
    have enrolled is either a misreading or a series that runs earlier than
    the reigns, and the two are told apart by which series they are in. The
    Papal Registers begin with Innocent III in 1198, eighteen years before
    Henry III, and their early entries are right, not broken.
    """
    out = {"date_min_served": "", "date_max_served": "",
           "n_outside_reign": 0, "outside_by_series": []}
    try:
        row = conn.execute(
            "SELECT MIN(entry_date) AS a, MAX(entry_date) AS b FROM entries"
            " WHERE entry_date IS NOT NULL").fetchone()
        out["date_min_served"] = (row["a"] or "") if row else ""
        out["date_max_served"] = (row["b"] or "") if row else ""
        rows = conn.execute(
            "SELECT rt.name AS series, COUNT(*) AS n,"
            " MIN(e.entry_date) AS a, MAX(e.entry_date) AS b"
            " FROM entries e"
            " JOIN monarchs m ON m.id = e.monarch_id"
            " JOIN roll_types rt ON rt.id = e.roll_type_id"
            " WHERE e.entry_date IS NOT NULL"
            " AND (substr(e.entry_date,1,4) < substr(m.reign_start,1,4)"
            "   OR substr(e.entry_date,1,4) > substr(m.reign_end,1,4))"
            " GROUP BY rt.name ORDER BY n DESC").fetchall()
        out["outside_by_series"] = [
            {"series": r["series"], "n": r["n"], "from": (r["a"] or "")[:4],
             "to": (r["b"] or "")[:4]} for r in rows]
        out["n_outside_reign"] = sum(r["n"] for r in rows)
    except sqlite3.OperationalError:
        pass                                 # a minimal fixture schema
    return out


def regnal_as_read(king_code, regnal_year):
    """The marginal regnal figure, or None when that reign never had one.

    The small figure in the margin of a calendar page is the hardest thing on
    it for a machine to read, and the corpus proves it: entries carry a regnal
    year their own king could not have reached, "Regnal year 99 Henry III" for
    a reign of 57. The misreadings are a leading digit, not a wild guess, 3
    read as 8 and 2 as 9: 88 stands for 38 (722 entries), 87 for 37, 92 for
    22, 80 for 30.

    The entry's DATE is a separate reading and it survives -- `etl.aalt.parse_djvu`
    falls back to the AD year printed in the page margin precisely when the
    regnal figure is out of span, so the two numbers have different
    provenance. Measured on the served corpus of 2026-09-29, before and after
    the repair below: **not one entry carrying an impossible figure carries a
    date outside the stated reign**, 0 of 8,830 and 0 of 3,997, and 0 of
    3,876 after the margin-year re-dating of 2026-09-30. So the date is
    kept and the figure is dropped: the page says the reign, the date and that
    the figure was not read, and never asserts a year that cannot exist.

    THIS FUNCTION'S OWN FINDING IS NOW ALSO A REPAIR, and the counts above are
    why the figure moved. `etl.regnalmisread` writes the number this docstring
    describes wherever the recorded one is a single character from the regnal
    year the entry's own date falls in, where the entry's whole run agrees:
    4,833 entries on 2026-09-29, of which 3,729 are a 3 read as 8. Those now
    print their regnal year here instead of "Regnal year not read", and on
    2026-09-30 the same module's re-dating gave 121 more the figure their run
    settled on. The suppression still stands for the 3,876 that remain --
    2,123 undated, and 1,753 the repair refused -- so this function is
    unchanged in behaviour and smaller in reach. Both sides refuse through `etl.aalt.reigns.reign_year`, so the site
    and the pipeline cannot come to disagree about which figures a reign can
    carry.

    The judgement is `etl.aalt.reigns.reign_year`, the same guard the OCR date
    pass uses to refuse a fabricated date, so the site and the pipeline can
    never disagree about which figures a reign can carry.
    """
    if not regnal_year or not king_code:
        return regnal_year or None
    try:
        n = int(regnal_year)
    except (TypeError, ValueError):
        return None
    return n if _reign_year(str(king_code), n, None) is not None else None


def build_context(settings: Settings, templates: Jinja2Templates,
                  limiter: RateLimiter,
                  refresh_names: Callable[[sqlite3.Connection], None],
                  ) -> AppContext:
    """The shared helpers, built once per app.

    `refresh_names` is app.py's rebind of the whole-name substitution table:
    it is injected rather than moved because the Jinja filter that reads that
    global lives beside it in app.py.
    """
    def get_conn() -> sqlite3.Connection:
        return connect(settings.db_path)

    def get_network() -> sqlite3.Connection | None:
        """The built people network (etl.network), or None where it was not
        shipped. Separate file, opened read-only with the corpus attached;
        web.network owns the whole of that arrangement, including the check
        that the edge set was built for the corpus we are serving."""
        return peoplenet.open_network(settings.db_path)

    def get_reports_conn() -> sqlite3.Connection:
        """Reader input: problem reports and merge requests. A separate
        database, because the corpus is replaced wholesale on every deploy and
        must never carry anything a visitor sent."""
        c = connect(settings.reports_db)
        c.row_factory = sqlite3.Row
        return c

    _facts_cache: dict = {}
    _cov_cache: dict = {}
    _family_index_cache: dict = {}

    def _family_index(conn: sqlite3.Connection):
        """analytics.family_label_index(conn), cached against the corpus
        file: same idea and same reason as _coverage_facts below. Every
        surname_key's member count and best-attested spelling is one corpus-
        wide fact, not something that varies by which family or person page
        is asking, so it should be computed once per corpus rather than once
        per request. Un-cached this ran on EVERY /family/* and /person/*
        request (~1.3-1.5s on the served corpus, all of it before the actual
        per-request comparison even starts), exactly the "expensive work
        that should happen once" shape /coverage was already fixed for.
        Swapping the corpus changes its mtime, which changes the cache key,
        so this cannot serve a stale index across a rebuild."""
        key = corpus_key(_family_index_cache, settings.db_path)
        if key not in _family_index_cache:
            _family_index_cache[key] = analytics.family_label_index(conn)
        return _family_index_cache[key]

    def _coverage_facts(conn: sqlite3.Connection) -> dict:
        """What /coverage measures, cached against the corpus file.

        The home page now states what the corpus holds and what it does not,
        and /coverage states the same thing at length. Two pages counting the
        same facts by two routes is how a site starts contradicting itself, so
        both read this, and neither can drift from the other.

        coveragelib.corpus_coverage groups over every entry, which is seconds
        on the full corpus and was being paid on every single /coverage
        request. Keyed on the database file's modification time, the way
        _corpus_facts is: replacing the database is how this site deploys, so
        a swap invalidates the cache by itself and no restamping is needed.
        """
        key = corpus_key(_cov_cache, settings.db_path)
        if key not in _cov_cache:
            _cov_cache[key] = coveragelib.corpus_coverage(conn, settings.db_path)
        return _cov_cache[key]

    def _corpus_facts(conn: sqlite3.Connection) -> dict:
        """What the corpus actually contains: roll series (largest first) and
        textual sources, how many entries and the span they cover, all counted
        from the data rather than declared in copy or trusted from a stamp
        written at build time. A stored count goes stale the moment any pass
        adds or removes entries, and it silently did: the site advertised
        365,970 entries while serving 361,510.

        Cached against the database file's modification time, so replacing the
        database (which is how this site deploys) invalidates the cache by
        itself and no restart or manual restamping is needed."""
        key = corpus_key(_facts_cache, settings.db_path)
        if key not in _facts_cache:
            try:
                # Count every entry, but quote only a span the corpus can
                # defend: one misread numeral had the masthead announcing
                # "1001-1597" for a corpus of royal calendars.
                span = conn.execute(
                    "SELECT (SELECT COUNT(*) FROM entries) AS n,"
                    " MIN(entry_date) AS d0, MAX(entry_date) AS d1 FROM entries"
                    " WHERE COALESCE(date_confidence,'') <> 'uncertain'").fetchone()
                _facts_cache[key] = {
                    "series": [
                        {"name": r["name"], "n": r["n"]} for r in conn.execute(
                            "SELECT rt.name AS name, COUNT(*) AS n FROM entries e"
                            " JOIN roll_types rt ON rt.id = e.roll_type_id"
                            " GROUP BY rt.name ORDER BY n DESC")],
                    # act types the corpus actually contains, commonest
                    # first: offering a filter for a type with no entries is
                    # offering a dead end
                    "act_types": [
                        {"code": r["t"], "n": r["n"]} for r in conn.execute(
                            "SELECT item_type AS t, COUNT(*) AS n"
                            " FROM entry_items GROUP BY item_type"
                            " ORDER BY n DESC")],
                    "series_codes": [
                        {"code": r["code"], "name": r["name"], "n": r["n"]}
                        for r in conn.execute(
                            "SELECT rt.code AS code, rt.name AS name,"
                            " COUNT(*) AS n FROM entries e"
                            " JOIN roll_types rt ON rt.id = e.roll_type_id"
                            " GROUP BY rt.code, rt.name ORDER BY n DESC")],
                    "sources": {r["source"]: r["n"] for r in conn.execute(
                        "SELECT source, COUNT(*) AS n FROM entries"
                        " GROUP BY source")},
                    # the confidences and the feast days the corpus really
                    # records, for the same reason as the act types above: the
                    # date menu offered "Exact" to a corpus holding none, and
                    # picking it returned nothing, every time
                    "confidences": [
                        r["c"] for r in conn.execute(
                            "SELECT date_confidence AS c, COUNT(*) AS n"
                            " FROM entries WHERE date_confidence IS NOT NULL"
                            " AND date_confidence <> '' GROUP BY c"
                            " ORDER BY n DESC")],
                    "has_feasts": bool(conn.execute(
                        "SELECT 1 FROM entries WHERE feast_day IS NOT NULL"
                        " AND feast_day <> '' LIMIT 1").fetchone()),
                    "entry_count": span["n"] or 0,
                    "date_min": span["d0"] or "",
                    "date_max": span["d1"] or "",
                    # What the corpus SERVES, beside what it quotes. The span
                    # above is the one it can defend, and hiding the rest
                    # behind it was its own kind of untruth: the masthead said
                    # 1216 to 1508 while search, person pages and office
                    # rosters were handing out dates from 1001 to 1597. These
                    # are counted so /coverage can say how many and where.
                    **_served_span(conn),
                    # The reign the corpus actually starts in. /about said "from
                    # the reign of Henry III" in hardcoded prose, and went on
                    # saying it beside "(1199 to 1509)" after the volumes that
                    # reach back to John were read: the span was measured and
                    # the reign beside it was not.
                    "first_reign": (conn.execute(
                        "SELECT m.name FROM monarchs m WHERE EXISTS"
                        " (SELECT 1 FROM entries e WHERE e.monarch_id = m.id)"
                        " ORDER BY m.reign_start LIMIT 1").fetchone()
                        or [""])[0],
                }
            except sqlite3.OperationalError:      # minimal fixture schemas
                _facts_cache[key] = {"series": [], "series_codes": [],
                                     "act_types": [], "confidences": [],
                                     "has_feasts": False,
                                     "sources": {}, "entry_count": 0,
                                     "date_min": "", "date_max": "",
                                     "date_min_served": "", "date_max_served": "",
                                     "n_outside_reign": 0, "first_reign": "",
                                     "outside_by_series": []}
        return _facts_cache[key]

    def site_meta(conn: sqlite3.Connection) -> dict:
        meta = load_meta(conn)
        facts = _corpus_facts(conn)
        # Counted from the data. The stored values are a fallback for a corpus
        # too minimal to query, never the source of truth.
        entries_n = facts["entry_count"]
        if not entries_n:
            try:
                entries_n = int(meta.get("entry_count") or 0)
            except (TypeError, ValueError):     # a corrupt value must not 500
                entries_n = 0                   # every page renders this
        # The footer of every page carried a raw ISO timestamp with a UTC
        # offset. A reader wants a date; the exact instant is in /healthz.
        built = meta.get("build_date", "unknown")
        built_day = built
        try:
            built_day = date.fromisoformat(built[:10]).strftime(
                "%-d %B %Y")
        except (TypeError, ValueError):
            pass
        return {
            "entry_count": entries_n,
            "build_date": built,
            "build_day": built_day,
            "date_min": facts["date_min"] or meta.get("date_min", ""),
            "date_max": facts["date_max"] or meta.get("date_max", ""),
            "first_reign": facts.get("first_reign", ""),
            "is_fixture": meta.get("corpus", "") == "fixture"
            or settings.db_path.name == "fixture.db",
            "data_report": meta.get("data_report", ""),
            "series": facts["series"],
            "sources": facts["sources"],
            "has_ref": "ref" in facts["sources"],
            # The archives this corpus was actually read from, biggest first.
            # /about and /cite said "public-domain Internet Archive scans" in
            # hardcoded prose, which was true of 168 volumes and false of the
            # fifteen read from the University of Iowa Libraries. Counted, so
            # adding a source can never leave those two pages lying.
            "scan_archives": [citations.provider_name(src) for src, _ in
                              sorted(facts["sources"].items(),
                                     key=lambda kv: -kv[1])
                              if src in iiif.SCAN_READ],
            # a field a filter is offered over, counted so the copy that
            # documents that filter can say when it matches nothing
            "has_feasts": facts["has_feasts"],
            # the whole of what is served, beside the span that is quoted
            "date_min_served": facts["date_min_served"],
            "date_max_served": facts["date_max_served"],
            "n_outside_reign": facts["n_outside_reign"],
            "outside_by_series": facts["outside_by_series"],
        }

    def _built_day(conn: sqlite3.Connection) -> str:
        """The day this corpus was stamped, as the footer prints it.

        Every citation on the site carries it, because an access date says
        when somebody looked and not what they looked at: the dates, places
        and people are rebuilt with the corpus. site_meta is cached against
        the corpus file, so asking for it per citation costs nothing."""
        return (site_meta(conn) or {}).get("build_day") or ""

    def cite_page_as(conn: sqlite3.Connection, label: str, path: str,
                     derived_from: str | None = None) -> str:
        """The one "Cite as" sentence, for any page of this site that stands
        for a record. Written here so no route grows its own."""
        built = _built_day(conn)
        return citations.Citation(
            citations.page_citation_text(
                label, path, settings.site_base_url, built=built,
                derived_from=derived_from),
            citations.citation_record(label, path, settings.site_base_url,
                                      built=built))

    def _cite_as_file(cite, want: str):
        """A page's citation as a file, for ?cite=bib|ris|json.

        Answered here so every citable page offers the same three formats
        without a route of its own. Unknown formats fall through to the
        page. noindex: these are three more URLs per page and a crawler has
        no use for them.
        """
        rec = getattr(cite, "record", None)
        if rec is None or want not in citations.FILES:
            return None
        _label, media, build = citations.FILES[want]
        name = (rec["url"].rstrip("/").rsplit("/", 1)[-1] or "citation")
        return Response(
            build(rec), media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{name}.{want}"',
                     "X-Robots-Tag": "noindex"})

    def render(request: Request, template: str, ctx: dict,
               status_code: int = 200) -> HTMLResponse:
        conn = ctx.pop("_conn", None)
        owns = conn is None
        if owns:
            conn = get_conn()
        try:
            qp = request.query_params
            # the half-Latin surname table the whole_name filter reads,
            # refreshed per render exactly as before (app.py owns the
            # global, because the Jinja filter beside it reads it)
            refresh_names(conn)
            # AN ALIAS ROUTE NAMES ITS OWN CANONICAL.
            #
            # The canonical was always request.url.path, so every alias
            # self-canonicalised by construction. /name/<headword> and
            # /family/<key> render the same page -- measured 2026-09-23,
            # 135,244 bytes each and four differing lines out of 1,086, all
            # four being the canonical and og:url -- and each told a crawler
            # it was the original. 100,204 surnames, so 100,204 duplicate
            # pairs, on a site whose measured indexing rate is 0.68%.
            #
            # A route sets canonical_path when the page it serves lives at
            # another address. The sitemap carries /family/ and every
            # template links /family/, so that is the address; the docstring
            # on name_page describes the reverse, and describes a redirect
            # that does not exist.
            canonical_path = (ctx.pop("canonical_path", None)
                              or request.scope.get("canonical_path")
                              or request.url.path)
            base = {
                "request": request,
                "site_name": SITE_NAME,
                "contact_email": CONTACT_EMAIL,
                "meta": site_meta(conn),
                "today": date.today().isoformat(),
                "site_base": settings.site_base_url,
                "csp_nonce": getattr(request.state, "csp_nonce", ""),
                # one canonical address per page, and no crawling of the
                # endless filter combinations (web.seo states the rules)
                # AN OUT-OF-RANGE PAGE NUMBER IS NOT A NEW ADDRESS.
                # Every paginated route clamps (page = min(max(1, page),
                # pages)) and hands the template the clamped number, and the
                # pagination widget renders from it: /people?page=99999 shows
                # page 200 with Previous pointing at 199. Only the canonical
                # still read the raw query, so that page announced page=99999
                # as its own original, and so would page=100000, without end.
                "canonical": seo.canonical_url(settings.site_base_url,
                                               canonical_path, qp,
                                               served_page=ctx.get("page")),
                "meta_robots": seo.crawl_directive(qp, ctx.pop("thin", False)),
            }
            if "jsonld" in ctx:
                # A route may build a record conditionally and hand back None
                # for "this page cannot support that claim" - a volume with
                # no entries is not a dataset. Dropping them here means a
                # caller can write the condition as a None rather than as a
                # list comprehension at every call site, and a null node
                # never reaches the page.
                jl = ctx.pop("jsonld")
                if isinstance(jl, list):
                    jl = [x for x in jl if x]
                base["jsonld_json"] = _safe_json(jl)
        finally:
            if owns:
                conn.close()
        base.update(ctx)
        want = (qp.get("cite") or "").lower()
        if want:
            served = _cite_as_file(base.get("cite"), want)
            if served is not None:
                return served
        return templates.TemplateResponse(request, template, base,
                                          status_code=status_code)

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def rl_key(request: Request, bucket: str) -> str:
        return f"{bucket}:{hash_ip(client_ip(request), settings.app_secret)}"

    def enforce_rate(request: Request, bucket: str, limit: tuple[int, int]) -> None:
        if not limiter.allow(rl_key(request, bucket), limit[0], limit[1]):
            # WHEN to come back, not just "no". A 429 with no Retry-After is
            # read as a server fault: a crawler meeting a run of them stops
            # trusting the address and drops it, which on this site would mean
            # dropping family and comparison pages from the index rather than
            # fetching them more slowly. The window is exactly how long the
            # bucket takes to refill, so the number is true.
            raise HTTPException(status_code=429,
                                detail="Too many requests, please slow down.",
                                headers={"Retry-After": str(limit[1])})

    # signed timestamp for the flag form (min render-to-submit delay)
    def make_flag_token(now: int | None = None) -> str:
        ts = str(now if now is not None else int(time.time()))
        sig = hmac.new(settings.app_secret.encode(), f"flag:{ts}".encode(),
                       hashlib.sha256).hexdigest()
        return f"{ts}.{sig}"

    def check_flag_token(token: str) -> bool:
        try:
            ts_s, sig = token.split(".", 1)
            ts = int(ts_s)
        except (ValueError, AttributeError):
            return False
        good = hmac.new(settings.app_secret.encode(), f"flag:{ts_s}".encode(),
                        hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good.encode(), sig.encode()):
            return False
        age = int(time.time()) - ts
        return settings.flag_min_seconds <= age <= settings.flag_token_max_age

    admin_csrf = hmac.new(settings.app_secret.encode(), b"admin-csrf",
                          hashlib.sha256).hexdigest()

    def admin_guard(request: Request, form_token: str | None = None) -> None:
        if settings.admin_token:
            supplied = (request.headers.get("x-admin-token")
                        or request.query_params.get("token")
                        or form_token or "")
            if not hmac.compare_digest(supplied.encode(), settings.admin_token.encode()):
                raise HTTPException(status_code=403, detail="Admin token required.")
        else:
            # No token configured: only a genuine loopback client may pass.
            # Behind a tunnel/reverse-proxy (cloudflared/ngrok) EVERY visitor
            # arrives as 127.0.0.1, so loopback alone is not proof of locality,
            # the presence of any proxy-injected forwarding header means the
            # request came from outside, so fail closed. (A real local browser
            # never sends these, and a remote client can't strip what the proxy
            # adds.)
            proxied = any(h in request.headers for h in (
                "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto",
                "x-real-ip", "forwarded", "cf-connecting-ip", "cf-ray",
                "ngrok-trace-id", "ngrok-version"))
            if proxied or client_ip(request) not in (
                    "127.0.0.1", "::1", "localhost"):
                raise HTTPException(
                    status_code=403,
                    detail="Admin is restricted to local (127.0.0.1) access "
                           "because ADMIN_TOKEN is not set.")

    def snippet_html(row) -> Markup:
        # THE RESULT A READER ACTUALLY COMPLAINED ABOUT. "so many obvious
        # problems still (search returning page furniture" -- the marking
        # existed and /entry was the only route that called it, so a running
        # head folded away on the entry page and was printed in full in the
        # result that led there. Both branches below go through the same
        # fold, by literal rather than offset, because an FTS snippet is cut
        # from the middle of the reading and nothing knows where it began.
        slug = row["slug"] if "slug" in row.keys() else None
        snip = row["snip"] if "snip" in row.keys() else None
        if snip:
            esc = str(escape(snip))
            esc = esc.replace(searchlib.SNIP_OPEN, "<mark>")
            esc = esc.replace(searchlib.SNIP_CLOSE, "</mark>")
            return reading.fold_pf(Markup(esc), slug)
        text = row["entry_text"] or ""
        if len(text) > 280:
            text = text[:280].rsplit(" ", 1)[0] + " …"
        return reading.fold_pf(text, slug)

    def item_snip_html(snip: str | None) -> Markup | None:
        """Render a focus-mode item snippet (SNIP markers -> <mark>)."""
        if not snip:
            return None
        esc = str(escape(snip))
        esc = esc.replace(searchlib.SNIP_OPEN, "<mark>")
        esc = esc.replace(searchlib.SNIP_CLOSE, "</mark>")
        return Markup(esc)

    def search_url(params: dict) -> str:
        clean = {}
        for k, v in params.items():
            if v in (None, "", [], False):
                continue
            clean[k] = v
        if not clean:
            return "/search"
        return "/search?" + urlencode(clean, doseq=True)

    def params_dict(p: SearchParams, **overrides) -> dict:
        # every filter parse_params accepts, or a link built here quietly drops
        # one: page 2 of "naming Westminster" was page 2 of the whole corpus.
        d = {"q": p.q, "king": list(p.kings), "roll": p.roll,
             "date_from": p.date_from, "date_to": p.date_to,
             "location": p.location, "mentions": p.mentions,
             "county": p.county, "feast": p.feast,
             "person": p.person, "volume": p.volume, "tag": p.tag,
             "office": p.office,
             "etype": p.etype, "conf": p.conf, "theme": p.theme,
             "mode": p.mode if p.mode != "auto" else None,
             "whole_word": "1" if p.whole_word else None,
             "advanced": "1" if p.advanced else None}
        d.update(overrides)
        return d

    def monarch_names(conn: sqlite3.Connection) -> dict[str, str]:
        """{short_code: name}, for saying "under Edward I" not "under edw1"."""
        return {r["short_code"]: r["name"] for r in conn.execute(
            "SELECT short_code, name FROM monarchs")}

    def hidden_pairs(params: dict, skip=()) -> list[tuple[str, str]]:
        """(name, value) for every set parameter, one pair per value.

        A GET form that lists its hidden fields by hand forgets the ones added
        after it was written, and a forgotten filter is a silently broader
        search. Taking them from params_dict means one place to add a filter.
        """
        out: list[tuple[str, str]] = []
        for k, v in params.items():
            if k in skip or v in (None, "", [], False):
                continue
            if isinstance(v, list):
                out.extend((k, x) for x in v)
            else:
                out.append((k, v))
        return out

    def serialize_entry_row(r, full_text: bool = False) -> dict:
        keys = r.keys()
        out = {
            "slug": r["slug"],
            # relative path: correct under any host/port; SITE_BASE_URL is used
            # only where an absolute URL is required (citations, sitemap, CSV).
            "url": f"/entry/{r['slug']}",
            "entry_date": r["entry_date"],
            "date_confidence": r["date_confidence"],
            "source": r["source"] if "source" in keys else "ref",
            "source_url": r["source_url"] if "source_url" in keys else None,
            "source_ref": r["source_ref"] if "source_ref" in keys else None,
        }
        for k in ("regnal_year", "feast_day", "membrane", "location_name",
                  "county", "king_name", "king_code", "roll_code", "roll_name",
                  "volume_code", "volume_title", "raw_date_text", "year", "month",
                  "primary_type", "n_items", "regnal_year_from_date"):
            if k in keys:
                out[k] = r[k]
        # one rule everywhere (see regnal_as_read): a regnal figure the reign
        # cannot have had was misread, and is served as absent rather than as
        # a number a consumer would take for the roll's own
        if "regnal_year" in keys:
            out["regnal_year"] = regnal_as_read(
                r["king_code"] if "king_code" in keys else None,
                r["regnal_year"])
        if "primary_type" in keys and r["primary_type"]:
            out["primary_type_label"] = TYPE_LABELS.get(r["primary_type"],
                                                        r["primary_type"])
        # in text-restricted mode the full transcribed text is never served
        # via the API; a short snippet stands in
        if full_text and "entry_text" in keys:
            if settings.text_restricted:
                txt = r["entry_text"] or ""
                out["entry_text_snippet"] = (txt[:200] + "…") if len(txt) > 200 else txt
                out["text_restricted"] = True
            else:
                out["entry_text"] = r["entry_text"]
        return out

    def parse_or_400(request: Request) -> SearchParams:
        try:
            return searchlib.parse_params(request.query_params, settings.max_page)
        except SearchParamError as e:
            raise HTTPException(status_code=400, detail=str(e))

    return AppContext(
        settings=settings, templates=templates, limiter=limiter,
        admin_csrf=admin_csrf,
        get_conn=get_conn, get_network=get_network,
        get_reports_conn=get_reports_conn,
        family_index=_family_index, coverage_facts=_coverage_facts,
        corpus_facts=_corpus_facts, site_meta=site_meta,
        built_day=_built_day, monarch_names=monarch_names,
        render=render, cite_page_as=cite_page_as,
        snippet_html=snippet_html, item_snip_html=item_snip_html,
        serialize_entry_row=serialize_entry_row,
        parse_or_400=parse_or_400, search_url=search_url,
        params_dict=params_dict, hidden_pairs=hidden_pairs,
        client_ip=client_ip, rl_key=rl_key, enforce_rate=enforce_rate,
        admin_guard=admin_guard, make_flag_token=make_flag_token,
        check_flag_token=check_flag_token,
    )
