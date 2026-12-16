"""Reading the Rolls: FastAPI application (server-rendered, SQLite).

Layout: create_app() below builds the settings, templates, shared context,
middleware and error pages, then hands the app to one router per part of the
site under web/routes/ (site, search, entry, person, family, dimensions, geo,
api, report, facsimile, admin, seo, pages). The helpers the pages share live in
topical modules beside this one: people, places, offices, entries, printed_index,
textfmt, facsimile, spine, searchlib, citations, analytics.

Security posture:
- every SQL statement is parameterized (see also web/searchlib.py);
- security headers middleware (CSP, XCTO, Referrer-Policy, XFO);
- request body size limit;
- in-memory rate limits on search, CSV export and flag submissions;
- honeypot + signed-timestamp anti-spam on the flag form;
- admin guarded by ADMIN_TOKEN (or loopback-only when unset) with CSRF tokens;
- custom 404/500 pages that leak no internals;
- Jinja autoescape on; source_proxy_url is never selected for rendering.
"""
from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
import logging
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

import anyio.to_thread
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import (JSONResponse, PlainTextResponse,
                               Response)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from etl import itemtypes

from . import (caching, citations, revision, searchlib, seo, staticmin)
from .config import CONTACT_EMAIL, SITE_NAME, SUPPORT_URL, WEB_ROOT, Settings, load_settings
from .db import connect
from .ratelimit import RateLimiter

from .constants import (CONFIDENCE_HELP, CONFIDENCE_ORDER,
                        ISSUE_LABELS,
                        ISSUE_TYPES, LIFE_HELP,
                        TYPE_LABELS)
from . import permalinks
from .routes import seo as seo_routes
from .routes import pages as pages_routes
from .routes import api as api_routes
from .routes import admin as admin_routes
from .routes import report as report_routes
from .routes import facsimile as facsimile_routes
from .routes import geo as geo_routes
from .routes import site as site_routes
from .routes import dimensions as dimensions_routes
from .routes import entry as entry_routes
from .routes import search as search_routes
from .routes import family as family_routes
from .routes import person as person_routes
from .routes import aalt as aalt_routes
from .context import (build_context, regnal_as_read,
                      _safe_json)  # noqa: F401)
from .entries import (fetch_entry)
from .offices import (clean_titles)
from .people import _refresh_whole_names, whole_name
from .places import mapped_places
from . import reading
from .textfmt import (long_date, long_dates, printed_date, _tna_class, plain_dashes, plural_title,
                      volume_title,
                      sentence_case)


log = logging.getLogger("uvicorn.error")


class _RedactToken(logging.Filter):
    """The admin token can arrive as ?token=; uvicorn's access line carries
    the full path, so take the value out before it is written."""

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(
                re.sub(r"(?i)(token=)[^&\s]*", r"\1[redacted]", a)
                if isinstance(a, str) else a for a in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactToken())


def _migrate_reports_out_of_corpus(reports: sqlite3.Connection,
                                   corpus_path) -> int:
    """Carry reports written before the split into the reports database.

    They used to live in the corpus, which a deploy replaces wholesale, so they
    were one rebuild away from being lost. This copies what is there and leaves
    the originals untouched: a corpus is disposable, and writing to it here
    would recreate the very coupling being removed. Rows already carried over
    are skipped, so it is safe to run on every start.
    """
    moved = 0
    try:
        corpus = connect(str(corpus_path))
    except sqlite3.OperationalError:
        return 0
    try:
        for table in ("flags", "merge_requests"):
            if not table_exists(corpus, table):
                continue
            there = [r[1] for r in corpus.execute(f"PRAGMA table_info({table})")]
            here = {r[1] for r in reports.execute(f"PRAGMA table_info({table})")}
            cols = [c for c in there if c in here and c != "id"]
            if not cols or "created_at" not in cols:
                continue
            names = ", ".join(cols)
            marks = ", ".join("?" for _ in cols)
            at = cols.index("created_at")
            for row in corpus.execute(f"SELECT {names} FROM {table}").fetchall():
                if reports.execute(
                        f"SELECT 1 FROM {table} WHERE created_at = ? LIMIT 1",
                        (row[at],)).fetchone():
                    continue
                reports.execute(f"INSERT INTO {table} ({names})"
                                f" VALUES ({marks})", tuple(row))
                moved += 1
    except sqlite3.OperationalError:
        pass                       # a corpus without these tables at all
    finally:
        corpus.close()
    if moved:
        reports.commit()
        log.info("reports: carried %d row(s) out of the corpus", moved)
    return moved


from etl.db import (ensure_flags,  # noqa: E402
                    ensure_merge_requests, table_exists)
from etl.aalt.ocr_tesseract import OCR_REVIEW_THRESHOLD  # noqa: E402
# the editors' cancellation note, read the one way the linking pass reads it





# Which Latin words open a compound surname, derived from the corpus by
# etl.latinheads, not typed: the one set the person parser uses.


# A county page draws ONE county. The whole file used to be parsed and kept
# so that one polygon could be found in it: 3.2 MB of text became 35.8 MB
# of resident Python (a few million floats), held for the life of the
# worker, in all four workers -- 143 MB to draw at most one shire per
# request. The two functions below take the same file apart in the two
# pieces that are actually wanted: the 56 NAMES (to decide which county),
# and then ONE GEOMETRY (to draw it).

_EXPENSIVE_PREFIXES = ("/api/itinerary", "/api/place-network",
                       # one person's circle: the same shape and the same cost
                       # as the location network's, asked per gesture
                       "/api/person-circle",
                       "/compare", "/viz", "/api/stats",
                       # a cache miss decodes and resizes a whole scan
                       "/facsimile/")

# WHY `/family/` IS NOT IN THAT LIST ANY MORE.
#
# It was, and it was the most expensive mistake on the site. A family page is
# a READING page: there are 100,000 of them, every one is advertised in
# sitemap-families, and robots.txt invites crawlers in. Throttled at
# rl_expensive - twenty a minute per IP - a crawler walking the sitemap
# exceeded it within seconds and was answered `429 Too Many Requests`.
#
# Google documents exactly what that costs:
#
#     "If the site slows down or responds with server errors (5xx HTTP status
#     codes) or rate-limiting signals (such as HTTP 429), the limit goes
#     down."
#
# So the site was asking Google to crawl less, on a hundred thousand of the
# URLs it was simultaneously asking Google to index, and the refusal was
# invisible from every page. Search Console's 971,054 "Discovered - currently
# not indexed" is the shape of that.
#
# The throttle was there for a real reason: a family page is the slowest
# thing here, 4.66s median measured as Googlebot. That reason is now
# addressed where it belongs - web/caching.py holds these pages at the edge
# for a build, so repeat and crawl traffic never reaches the origin, and
# scripts/warm_edge.py fills the edge once per build at a concurrency the
# operator picks rather than one a crawler picks. A cache is the right tool
# for "this is slow and the answer does not change"; a 429 to a search engine
# never is.
#
# What is left in the list is `/api/` compute and `/compare` and `/viz`, all
# of which robots.txt refuses, so no crawler should ever meet their throttle.


def _is_expensive_path(path: str) -> bool:
    """Compute-heavy routes that get the per-IP 'expensive' throttle."""
    return path.startswith(_EXPENSIVE_PREFIXES) or (
        path.startswith("/api/") and path.endswith("/network")) or (
        # the people network read as a page: a corpus-wide edge count and a
        # ranked page of it, both joins across two databases
        path.startswith("/person/") and path.endswith("/connections")) or (
        path == "/people/connections")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    settings.validate()          # refuse to boot a public site in an unsafe state
    import logging
    logging.getLogger("uvicorn.error").info("rolls posture: %s", settings.posture())

    # HOW MANY REQUESTS MAY BE IN A WORKER AT ONCE.
    #
    # Every route on this site is a sync `def`, so Starlette runs each one in a
    # threadpool thread, and anyio's default pool is FORTY. Nothing anywhere
    # limited it. That is the shape of the out-of-memory kills: no single route
    # is large -- /search over a half-million-row filter peaks at 34 MB, a
    # /family page costs 62 MB once and then nothing, the corpus walk is 25 MB
    # since it was fixed -- but forty of them at once are not, and 40 x 35 MB
    # is 1.4 GB arriving in one worker with nothing to stop it.
    #
    # It also explains why the log blamed innocent routes. The memory watch
    # named /search taking a worker 461 -> 881 MB; measured on its own, that
    # exact request allocates 0.3 MB. The 420 MB was thirty-odd other requests
    # in flight beside it, and the one that happened to finish wore the blame.
    #
    # THE SIZE. Origin traffic is 2.67 req/s and a request takes ~0.5s (2-3s
    # for a heavy place page), so by Little's Law about 1.3 to 2.1 requests are
    # actually in flight at any moment. Eight per worker is four to six times
    # the measured need, and two workers give sixteen. The ceiling that matters
    # is the other one: eight concurrent heavy requests can transiently want
    # ~280 MB, which an 8 GB box can hold and forty (1.4 GB) cannot.
    #
    # This BOUNDS, it does not DROP (etl/tests/test_caps_are_backstops.py):
    # nothing is truncated, and request forty waits for a thread instead of
    # being served in parallel with thirty-nine others until the kernel kills
    # all forty.
    #
    # It used to say "queueing is the thing to do here -- 96% of this traffic
    # is crawlers, which do not mind waiting". That was true of the traffic it
    # was measured against and false on 28 October 2026, when 730 distinct IPs
    # walked the corpus at three requests a second against two cores: the
    # queue grew without bound and an unbounded queue IS a dead page. A
    # crawler that does not mind waiting also does not mind a 503, and that
    # answer frees the thread for a reader.
    #
    # So the bound below is unchanged and shed_rather_than_queue, further
    # down, refuses what will not fit behind it. Both are needed: this one
    # keeps 40 x 35 MB out of one worker, that one keeps the wait finite.
    max_blocking = int(os.environ.get("ROLLS_MAX_CONCURRENCY", "8") or 8)

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        limiter_ = anyio.to_thread.current_default_thread_limiter()
        was = limiter_.total_tokens
        limiter_.total_tokens = max_blocking
        logging.getLogger("uvicorn.error").info(
            "rolls concurrency: %d blocking requests per worker (anyio "
            "default was %d)", max_blocking, was)
        yield

    app = FastAPI(title=SITE_NAME, docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=_lifespan)
    limiter = RateLimiter()

    templates = Jinja2Templates(directory=str(WEB_ROOT / "templates"))
    templates.env.autoescape = True  # explicit, though it is the default
    templates.env.globals["TYPE_LABELS"] = TYPE_LABELS
    # a GLOBAL, not per-render context: macros are imported without
    # 'with context' and cannot see render variables, which made the
    # report-form line render as "Or write to ." with an empty mailto
    templates.env.globals["contact_email"] = CONTACT_EMAIL
    templates.env.globals["support_url"] = SUPPORT_URL
    # every rendering of a page's citation, for the "Cite this" panel
    templates.env.globals["citation_formats"] = citations.formats
    templates.env.globals["issued_by_crown"] = itemtypes.issued_by_crown
    templates.env.globals["SHOW_CITATIONS"] = settings.show_citations
    templates.env.globals["GOOGLE_VERIFY"] = settings.google_site_verification
    templates.env.globals["BING_VERIFY"] = settings.bing_site_verification
    templates.env.globals["DEMO_MODE"] = settings.demo_mode
    templates.env.globals["TEXT_RESTRICTED"] = settings.text_restricted
    templates.env.globals["CONFIDENCE_ORDER"] = CONFIDENCE_ORDER
    templates.env.globals["CONFIDENCE_HELP"] = CONFIDENCE_HELP
    templates.env.globals["LIFE_HELP"] = LIFE_HELP
    # every bare king name gains its reign dates (one filter, used wherever a
    # king is named): "Edward I" -> "Edward I (1272 to 1307)". Data from the DB's
    # monarchs rows, loaded once at startup.
    _king_years: dict = {}
    try:
        with connect(settings.db_path, readonly=True) as _kc:
            for _n, _s, _e in _kc.execute(
                    "SELECT name, reign_start, reign_end FROM monarchs"):
                if _s:
                    _king_years[_n] = (_s[:4], (_e or "")[:4] or "…")
    except Exception:
        pass

    def king_dates(name):
        y = _king_years.get((name or "").strip())
        return f"{name} ({y[0]} to {y[1]})" if y else (name or "")
    templates.env.filters["king_dates"] = king_dates
    templates.env.globals["OCR_REVIEW_THRESHOLD"] = OCR_REVIEW_THRESHOLD
    templates.env.globals["ISSUE_TYPES"] = ISSUE_TYPES
    templates.env.globals["ISSUE_LABELS"] = ISSUE_LABELS
    templates.env.filters["county_slug"] = lambda c: re.sub(
        r"[^a-z0-9]+", "-", (c or "").lower()).strip("-")
    templates.env.filters["clean_titles"] = clean_titles
    templates.env.filters["sentence_case"] = sentence_case
    # "1 entry", "2,345 entries": one rule for every count a page prints
    templates.env.filters["count_of"] = seo.count_of
    templates.env.filters["plural_title"] = plural_title
    templates.env.filters["tna_class"] = _tna_class
    templates.env.filters["plain_dashes"] = plain_dashes
    templates.env.filters["volume_title"] = volume_title
    templates.env.filters["long_date"] = long_date
    templates.env.filters["long_dates"] = long_dates
    templates.env.filters["printed_date"] = printed_date
    # THE LISTS FOLD THE SAME FURNITURE /entry DOES. Until now
    # mark_furniture was called from one route, so a running head that
    # vanished on the entry page was still printed in every search
    # result, on every person, place, tag and year that quoted it.
    templates.env.filters["fold_pf"] = reading.fold_pf
    templates.env.globals["regnal_as_read"] = regnal_as_read
    templates.env.filters["whole_name"] = whole_name

    # Per-roll scanned-coverage bounds, computed once and injected on every page
    # (window.PRV_COVERAGE) so any year chart can flag where each roll's data
    # starts and ends. Recomputed at restart, so a rebuild refreshes it.
    try:
        _cc = connect(settings.db_path)
        _cov = searchlib.roll_coverage(_cc)
        _cc.close()
    except Exception:
        _cov = {}
    templates.env.globals["COVERAGE_JSON"] = _safe_json(_cov)

    # Lazily ensure the merge-request inbox table exists (user-submitted "these
    # are the same family/person" requests for the owner to review).
    try:
        _r = connect(settings.reports_db)
        ensure_merge_requests(_r)
        ensure_flags(_r)
        _migrate_reports_out_of_corpus(_r, settings.db_path)
        _r.commit()
        _r.close()
    except Exception:
        logging.getLogger("uvicorn.error").exception(
            "could not prepare the reports database at %s", settings.reports_db)

    static_dir = WEB_ROOT / "static"

    # A minute of browser cache, a week of edge cache served while the edge
    # revalidates behind the reader's back.
    #
    # This was `no-cache`, which is not "do not cache" but "revalidate every
    # time": every CSS, JS and font on every page view became a conditional
    # GET through the Cloudflare tunnel to a laptop. A page carries about ten
    # of them, and the site was taking 14.4 requests a second, so the round
    # trips cost more than the bytes ever did.
    #
    # It cannot go to the usual `max-age=31536000, immutable`, because the
    # templates reference `/static/css/site.css` with no version in the URL,
    # so a year-long cache would hide every edit. That is the real problem the
    # old header was written for -- "I'm not seeing the changes" on the
    # tunnelled site -- and it is a real problem, since this server edits
    # its own templates and CSS live.
    #
    # So: 60 seconds in the browser, and `stale-while-revalidate` lets the
    # edge answer instantly from cache while it fetches a fresh copy. An edit
    # is visible within a minute; a reader loading twenty pages fetches each
    # asset once. Versioned filenames would allow the year, and are the
    # better fix when someone wants to thread a build hash through the
    # templates.
    # A DEPLOY HAS TO REACH THE READER WITHOUT THEM DOING ANYTHING.
    #
    # The stylesheet is served `stale-while-revalidate=604800`, which lets a
    # browser keep showing the copy it already has for a WEEK while it
    # refreshes in the background. That is right for a file whose URL never
    # changes -- it makes the site fast -- and it means a design change lands
    # on the origin, lands at the edge, and still does not reach anyone who has
    # been to the site before. The owner had to be told to hard-refresh, which
    # is not something readers will ever do.
    #
    # So the URL changes when the FILE changes: /static/css/site.css?v=<hash of
    # its bytes>. A different URL is a different cache entry, so the new file
    # is fetched the first time it is asked for, and the old one keeps every
    # bit of its cacheability until it is genuinely superseded.
    #
    # Hashed once per file per process, on first use: these are read on every
    # page render and the files do not change under a running server.
    _asset_v: dict = {}

    def asset(path: str) -> str:
        """`path` with a cache-busting version of its own content appended.

        Hashed over what is SENT, not over what is on disk. A stylesheet goes
        out with its comments stripped (web/staticmin.py: 65% of the download
        was commentary), so hashing the source would let an edit inside a
        comment change the URL while the body stayed identical -- and, worse,
        let a change to the stripping leave every reader pinned to a stale
        copy under a version claiming to be fresh."""
        if path not in _asset_v:
            f = Path(__file__).resolve().parent / path.lstrip("/")
            try:
                import hashlib
                _asset_v[path] = hashlib.sha256(
                    staticmin.served(f)).hexdigest()[:8]
            except OSError:
                # A file we cannot read gets no version rather than an error:
                # a missing stylesheet is a bug, but it is not this one's.
                _asset_v[path] = ""
        v = _asset_v[path]
        return f"{path}?v={v}" if v else path

    templates.env.globals["asset"] = asset

    # WHICH BUILD IS THIS, computed here rather than on the request that
    # first asks for it. It reads 13.2 MB across 530 files, 272 ms warm,
    # and the one caller is /healthz -- a liveness check that takes a
    # quarter of a second the first time is a liveness check that flaps.
    # Startup already costs over fifteen seconds opening a 5.3 GB corpus
    # twice, so this is 2% of a cost already paid, once per worker.
    revision.code_revision()

    STATIC_CACHE = "public, max-age=60, stale-while-revalidate=604800"

    class _RevalidatingStatic(StaticFiles):
        async def get_response(self, path, scope):
            # A stylesheet is served without its comments. Everything else --
            # scripts, images, the vendored libraries -- goes through
            # StaticFiles untouched, which keeps Range and 304 handling where
            # it belongs.
            if path.endswith(".css"):
                f = (Path(self.directory) / path).resolve()
                root = Path(self.directory).resolve()
                if f.is_file() and root in f.parents:
                    return Response(
                        staticmin.served(f),
                        media_type="text/css; charset=utf-8",
                        headers={"Cache-Control": STATIC_CACHE})
            resp = await super().get_response(path, scope)
            resp.headers["Cache-Control"] = STATIC_CACHE
            return resp

    app.mount("/static", _RevalidatingStatic(directory=str(static_dir)),
              name="static")

    # ---------- shared helpers ----------------------------------------------

    # The shared state, built once and handed to every router. Aliased back
    # to the names the routes below already use, so a handler that has not
    # moved yet reads exactly as it did inside the closure.
    ctx = build_context(settings, templates, limiter, _refresh_whole_names)
    # entity fetchers the JSON API shares with the page handlers, put on the
    # context so web/routes/api.py can pull them off ctx like everything else
    ctx.fetch_entry = fetch_entry
    ctx.mapped_places = mapped_places
    permalinks.register(app, ctx)   # old and new addresses both answer
    render = ctx.render
    rl_key = ctx.rl_key
    make_flag_token = ctx.make_flag_token
    templates.env.globals["make_flag_token"] = make_flag_token

    # ---------- middleware ---------------------------------------------------

    # COMPRESSION, ADDED FIRST SO IT ENDS UP OUTERMOST.
    #
    # Starlette's add_middleware prepends, so the first one registered here
    # wraps every later one and sees the finished response. That is where
    # compression belongs: it should see the page after the security headers,
    # the caching policy and the error handlers have all had their say.
    #
    # WHAT IT WAS BEFORE. Measured 2026-09-22, the origin ignored
    # Accept-Encoding entirely: /people went out as 58,785 bytes, /browse as
    # 30,275, and the stylesheet as 160,463 before its comments were
    # stripped. Only Cloudflare compressed anything, so every edge MISS --
    # which is every crawler fetch of a cold URL, and there are 982,009 of
    # them -- pulled full-size bytes through a cloudflared tunnel off a
    # laptop. That is the cost the seven-day TTL exists to avoid paying
    # twice, and it was being paid once at full price.
    #
    # LEVEL 6, NOT STARLETTE'S DEFAULT 9. On text the last three levels buy
    # a percent or two for several times the CPU, and the CPU is the scarce
    # thing here: two workers, a 5 GB SQLite, and a crawl that has pinned
    # them before. minimum_size skips the small JSON replies, where a gzip
    # header is most of the payload.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)


    # WHAT AN OUT-OF-MEMORY KILL LOOKS LIKE FROM INSIDE, which until now was
    # nothing at all.
    #
    # The origin log carries 1,042 lines reading `INFO: Child process [N]
    # died` and not one traceback, because there cannot be one: the kernel
    # takes the worker mid-request and the worker never gets to say why. The
    # site was degraded for a day and the only evidence was a count of deaths
    # with no cause attached. (Even finding them needs `grep -a`: the log has
    # non-UTF8 bytes in it, so a plain grep calls the file binary and reports
    # nothing, which is its own way of being invisible.)
    #
    # A worker cannot log its own death. It CAN log the last thing that made
    # it bigger, which is the same information one request earlier. `ru_maxrss`
    # is the high-water mark the kernel already keeps, so this costs one
    # syscall per request and no bookkeeping: whenever a request pushes this
    # worker past its previous high, the route that did it is named.
    #
    # Read it as a ladder. Four workers climbing in 32 MB steps and stopping is
    # a site with a working set. One route appearing over and over as the cause
    # is the route that will be named on the next `Child process died`.
    #
    # HOW MUCH TO TRUST THE NAME. Every route on this site is a sync `def`, so
    # Starlette runs it in a threadpool and up to 40 of them are in flight at
    # once. The route named is the one that FINISHED as the new high was seen,
    # which is usually but not always the one that allocated. Treat a single
    # line as a lead and a repeated name as a cause. (Within an hour of being
    # switched on it named /search taking a worker from 461 MB to 881 MB, which
    # is a bigger jump than anything the corpus walk ever did.)
    import resource as _resource
    # ru_maxrss is bytes on Darwin/BSD and kilobytes on Linux.
    _RSS_DIV = (1024 * 1024) if os.uname().sysname == "Darwin" else 1024
    _RSS_STEP_MB = 32          # don't narrate every megabyte, only real growth
    _RSS_LOUD_MB = int(os.environ.get("ROLLS_RSS_WARN_MB", "700") or 700)
    _rss_high = [0]

    def _worker_peak_mb() -> int:
        return _resource.getrusage(_resource.RUSAGE_SELF).ru_maxrss // _RSS_DIV

    @app.middleware("http")
    async def memory_watch(request: Request, call_next):
        response = await call_next(request)
        try:
            peak = _worker_peak_mb()
            if peak >= _rss_high[0] + _RSS_STEP_MB:
                prev, _rss_high[0] = _rss_high[0], peak
                # ERROR once the worker is big enough to be the one the kernel
                # picks, so the last line before a death stands out from the
                # ordinary climb.
                (log.error if peak >= _RSS_LOUD_MB else log.warning)(
                    "memory: worker pid=%d peak %d -> %d MB serving %s%s%s",
                    os.getpid(), prev, peak, request.url.path,
                    "?" if request.url.query else "",
                    re.sub(r"(?i)(token=)[^&]*", r"\1[redacted]",
                           request.url.query)[:200])
        except (OSError, ValueError):
            pass                # never let the watch break the request
        return response

    @app.middleware("http")
    async def demo_password_gate(request: Request, call_next):
        """HTTP Basic gate for shared demos (DEMO_PASSWORD env). Constant-time
        compare; /healthz stays open for the host's checks."""
        if settings.demo_password and request.url.path != "/healthz":
            import base64
            ok = False
            auth = request.headers.get("authorization", "")
            if auth.startswith("Basic "):
                try:
                    raw = base64.b64decode(auth[6:]).decode()
                    _user, _, pw = raw.partition(":")
                    ok = hmac.compare_digest(pw, settings.demo_password)
                except Exception:
                    ok = False
            if not ok:
                return Response(
                    "Authentication required.", status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="Reading the Rolls demo"'})
        return await call_next(request)

    @app.middleware("http")
    async def security_and_limits(request: Request, call_next):
        # request size limit (this site only accepts small forms)
        cl = request.headers.get("content-length")
        if cl:
            try:
                if int(cl) > settings.max_body_bytes:
                    return PlainTextResponse("Request body too large.",
                                             status_code=413)
            except ValueError:
                return PlainTextResponse("Bad request.", status_code=400)
        # per-IP throttle on the compute-heavy endpoints (Dijkstra itineraries,
        # ego-network builds, family/compare/viz aggregations) so a bot loop can't
        # pin a single-core VM. Cheap GET routes are unaffected; the search/flag/
        # export routes keep their own dedicated buckets.
        if _is_expensive_path(request.url.path):
            if not limiter.allow(rl_key(request, "expensive"),
                                 settings.rl_expensive[0], settings.rl_expensive[1]):
                return PlainTextResponse(
                    "Too many requests, please slow down.", status_code=429,
                    headers={"Retry-After": str(settings.rl_expensive[1])})
        # per-request nonce so our own inline <script> blocks run under the
        # strict CSP without allowing arbitrary inline script ('unsafe-inline')
        nonce = secrets.token_urlsafe(16)
        request.state.csp_nonce = nonce
        response = await call_next(request)
        # raster basemap tile hosts the maps fetch directly: Esri's label-free
        # Light Gray base and its World Shaded Relief layer (one host), and OSM
        # streets for the optional modern-reference basemap. (A host missing
        # here means the browser silently blocks its tiles.)
        osm = ("https://tile.openstreetmap.org "
               "https://a.tile.openstreetmap.org "
               "https://b.tile.openstreetmap.org "
               "https://c.tile.openstreetmap.org "
               "https://server.arcgisonline.com")
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"img-src 'self' data: blob: {osm}; "
            f"connect-src 'self' {osm}; "
            f"script-src 'self' 'nonce-{nonce}'; "
            "style-src 'self' 'unsafe-inline'; "
            "worker-src 'self' blob:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        # HOW LONG A PAGE STAYS TRUE, said out loud.
        #
        # Every page was served `cf-cache-status: DYNAMIC` with no
        # Cache-Control at all, so all 1.24M requests a day reached a 5 GB
        # SQLite file on one laptop and the site 502'd. That is an SEO
        # problem before it is an operations one: Core Web Vitals are
        # measured on what a reader gets, and Google's crawl rate backs off
        # from a slow origin, so a slow corpus is a corpus that never gets
        # indexed.
        #
        # These pages are generated from a corpus file that is replaced
        # wholesale, perhaps daily. Nothing on them changes between builds.
        #
        #   max-age=0            a reader's browser always revalidates, so a
        #                        rebuild is visible immediately on reload.
        #   s-maxage / SWR       a shared cache (Cloudflare) may answer for an
        #                        hour and serve a stale copy for one more
        #                        while it refetches.
        #
        # The ceiling used to be two hours, because the entry page carries a
        # signed flag-form token and a copy cached past its life would hand
        # every reader a form that fails. That coupling is real, so it is now
        # STATED rather than guessed at: settings.flag_token_max_age is
        # derived from the cache TTL in web/config.py, and a test asserts the
        # invariant, so neither number can be raised into breaking the other.
        #
        # AN HOUR WAS THE WRONG UNIT, and this is the SEO half of the change.
        # A reader fetches a few pages and returns, so an hour serves them. A
        # CRAWLER fetches each of 982,009 addresses about once, and no
        # hour-long cache survives a visit that never repeats: a cold URL out
        # of sitemap-entries-7, asked for as Googlebot, came back
        # `cf-cache-status: MISS`. Every crawl fetch was a miss against a 5 GB
        # SQLite file on one laptop, at 3.63s median for an entry page and
        # 4.66s for a family page. web/caching.py holds the rule and the
        # reasoning; this is where it is applied.
        #
        # Cloudflare does not cache HTML on Cache-Control alone; it needs a
        # Cache Rule. This header is the half the origin owns, and it is
        # what browsers and any other shared cache honour meanwhile.
        # The owner's private AALT reader: its pages and AALT's images are hers
        # alone, so whatever a route set, they are never stored or indexed.
        # `Vary: *` because the edge's Cache Rule ignores Cache-Control: on
        # 2026-11-09 it served /aalt/, `private, no-store`, as a HIT (age 76 s).
        # Cloudflare documents `Vary: *` as bypassing cache whatever the rules.
        if request.url.path.startswith("/aalt"):
            response.headers["Cache-Control"] = "private, no-store"
            response.headers["Vary"] = "*"
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        if "cache-control" not in response.headers:
            path = request.url.path
            # HEAD counts as GET here. It is the same resource and it has
            # the same freshness; saying `no-store` to a HEAD and
            # `s-maxage=604800` to a GET describes two different pages. That
            # discrepancy cost real time on this project: `curl -I` showed
            # no-store on every page and edge caching was very nearly
            # reported as broken.
            if (request.method not in ("GET", "HEAD")
                    or response.status_code != 200
                    or path.startswith("/admin") or path.startswith("/report")
                    # A LIVENESS CHECK MUST REACH THE THING IT CHECKS. This
                    # fell through to the hour-long default, so the edge would
                    # answer `{"status":"ok"}` for an hour after the app
                    # stopped being able to say it - and /healthz is what the
                    # host restarts on. Caching it makes it a liveness check
                    # for the cache.
                    or path == "/healthz"):
                cc = "no-store"
            elif path.startswith("/static/") or path.startswith("/facsimile/"):
                # A stylesheet, a script, a scanned page. NOT `immutable`, and
                # no longer than an hour in the browser: these URLs carry no
                # content hash, so a long browser TTL is a CSS fix a reader
                # cannot see. The edge can hold them for a day, and a purge
                # there is one click.
                cc = "public, max-age=3600, s-maxage=86400"
            elif caching.cacheable(path, request.query_params.keys(),
                                   private=bool(settings.demo_password)):
                # A page the corpus alone decides. Held at the edge for a
                # build rather than an hour, and served stale rather than as
                # a 5xx when the origin is struggling, because Google lowers
                # its crawl limit for the whole host on a server error.
                cc = caching.cache_control()
            elif path == "/robots.txt" or (path.startswith("/sitemap")
                                           and path.endswith(".xml")):
                # What a crawler reads first. An hour, as before, but served
                # stale for a week rather than as an error: a 5xx here costs
                # the whole site its crawl, not one page.
                cc = ("public, max-age=0, s-maxage=3600, "
                      "stale-while-revalidate=3600, "
                      f"stale-if-error={caching.DEFAULT_ERROR_GRACE}")
            else:
                # Everything else that is still a readable GET: a filtered
                # view, a search, a route not opted in. An hour, as before.
                # These are `noindex, follow` or refused in robots.txt, so
                # the edge is protecting the origin here, not a crawl.
                cc = ("public, max-age=0, s-maxage=3600, "
                      "stale-while-revalidate=3600")
            response.headers["Cache-Control"] = cc
        response.headers["Permissions-Policy"] = (
            "geolocation=(), microphone=(), camera=(), interest-cohort=()")
        # HSTS is set by the TLS terminator (Caddy, see deploy/Caddyfile) because
        # this app serves plain HTTP on loopback and browsers ignore HSTS over HTTP.
        # Typed links (RFC 8288) so a program arriving at a page can find the
        # machine-readable side of the site without scraping it. Only relations
        # for things that genuinely exist are advertised.
        if request.url.path == "/":
            response.headers["Link"] = ", ".join((
                '</.well-known/api-catalog>; rel="api-catalog"; '
                'type="application/linkset+json"',
                '</about#api>; rel="service-doc"; type="text/html"',
                '</sitemap.xml>; rel="sitemap"; type="application/xml"',
            ))
        return response

    # ---------- shedding, so a scrape cannot cost the site its readers --------
    #
    # Registered last, so it runs first: a refusal should cost nothing.
    #
    # A bounded WAIT, not a ceiling. Refusing at a ceiling looks correct on
    # an idle box, where the ceiling is never reached, and refuses 100% of
    # arrivals under real load: that shipped on 28 October 2026 and was
    # rolled back the same hour (47 pages NOT-200). Capacity is finite, so
    # something must be refused under overload -- but "everything" and "the
    # excess" are different answers and only the second leaves a reader a
    # way in.
    #
    # No rate cap here, deliberately: an unkeyed cap refuses readers at the
    # same rate it refuses a botnet. Nothing the origin can see tells them
    # apart when each address makes two requests and vanishes. That is the
    # edge's job. See docs/review/2026-10-28-*.
    import asyncio

    slots = asyncio.Semaphore(settings.max_in_flight)
    # A PLAIN ADDRESS IS SURE OF A SLOT. One pool served every request, so in
    # the busy hours of 9 and 10 December plain pages were refused 90.3 to
    # 94.5% of the time, like the views around them, and Googlebot's 5 asks
    # for robots.txt all got 503 (docs/review/2026-12-10-what-the-site-sheds.md).
    # 85.8% of requests carried a query key other than `page`; plain pages
    # were 13.6%. So a request with such a key may hold at most three
    # quarters of the slots, and the last quarter is always free for the
    # pages themselves, which the sitemaps offer and the edge holds a build.
    views = asyncio.Semaphore(max(1, settings.max_in_flight
                                  - max(1, settings.max_in_flight // 4)))

    def _costs_a_page_build(path: str) -> bool:
        """Everything the corpus has to be opened for.

        /healthz is exempt because a liveness check that queues behind the
        work it reports on cannot tell a busy origin from a dead one.
        Static files, because refusing them breaks the pages that got through.
        /robots.txt, because it opens no corpus and Google stops crawling a
        site for twelve hours when it answers 5xx: the edge's copy expires
        hourly, and in the hour the SEO audit of 10 December measured the
        origin refused 87.5% of its requests.
        """
        return not (path == "/healthz" or path == "/favicon.ico"
                    or path == "/robots.txt" or path.startswith("/static/"))

    def _busy():
        # no-store: HTML here is s-maxage=604800, so a cached refusal would
        # make a two-minute spike a week-long outage.
        return PlainTextResponse(
            "The site is busy. Please retry shortly.", status_code=503,
            headers={"Retry-After": "5", "Cache-Control": "no-store"})

    @app.middleware("http")
    async def shed_rather_than_queue(request: Request, call_next):
        if not _costs_a_page_build(request.url.path):
            return await call_next(request)
        view = not caching.plain(request.query_params.keys())
        started = time.monotonic()
        if view:
            try:
                await asyncio.wait_for(views.acquire(),
                                       timeout=settings.max_wait_seconds)
            except (asyncio.TimeoutError, TimeoutError):
                return _busy()
        try:
            left = settings.max_wait_seconds - (time.monotonic() - started)
            await asyncio.wait_for(slots.acquire(), timeout=max(left, 0.001))
        except (asyncio.TimeoutError, TimeoutError):
            if view:
                views.release()
            return _busy()
        try:
            return await call_next(request)
        finally:
            slots.release()
            if view:
                views.release()

    # A TRAILING SLASH IS A MOVED PAGE, NOT A TEMPORARY ONE. The router sends
    # /about/ to /about with a 307, which tells a crawler to keep asking the
    # slashed address (SEO audit, 10 December 2026, item 23). Only a redirect
    # to this same path with its slash toggled is that one: every other 307
    # a route returns says what it means, and /aalt/ is a page of its own.
    @app.middleware("http")
    async def a_slash_is_a_moved_page(request: Request, call_next):
        response = await call_next(request)
        if response.status_code == 307:
            to = urlsplit(response.headers.get("location", "")).path
            here = request.url.path
            if to and to != here and to.rstrip("/") == here.rstrip("/"):
                response.status_code = 301
        return response

    # ---------- error pages ---------------------------------------------------

    def wants_json(request: Request) -> bool:
        return request.url.path.startswith("/api/")

    @app.exception_handler(RequestValidationError)
    async def validation_exc_handler(request: Request, exc: RequestValidationError):
        # A MANGLED QUERY STRING IS STILL A READER.
        #
        # Seven reader-facing routes type a query param as int (`page: int`),
        # and FastAPI answers a value it cannot parse with its own JSON before
        # the route runs. So /places?page=abc, /titles?page=abc and
        # /tag/<id>?page=abc put
        #   {"detail":[{"type":"int_parsing","loc":["query","page"], ...}]}
        # in the browser: no heading, no search box, no way back to the site.
        # /search says the same thing properly ("Bad request", 400, HTML)
        # because it validates its own params, and /people never trips at all
        # because it takes `page` as a string and reads it defensively.
        #
        # Handled here rather than by retyping seven signatures: it is one
        # rule for every route and every param, now and later.
        if wants_json(request):
            return JSONResponse({"error": "Bad request"}, status_code=400)
        return render(request, "error.html", {
            "status_code": 400, "title": "Bad request",
            "is_error": True, "meta_robots": "noindex, follow",
            "message": "That address carries a value this site cannot read.",
            "page_title": "Bad request",
        }, status_code=400)

    @app.exception_handler(StarletteHTTPException)
    async def http_exc_handler(request: Request, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else "Error"
        if wants_json(request):
            return JSONResponse({"error": detail}, status_code=exc.status_code,
                                headers=getattr(exc, "headers", None))
        titles = {404: "Page not found", 403: "Not allowed",
                  429: "Too many requests", 400: "Bad request"}
        # Starlette's default detail is the HTTP reason phrase, so a bare 404
        # printed "404", then "Page not found", then "Not Found" -- the same
        # fact three times, the last of it machine text. A detail a route
        # actually wrote ("No person by that name") still shows.
        from http import HTTPStatus
        try:
            if detail.strip().lower() == HTTPStatus(exc.status_code).phrase.lower():
                detail = ""
        except ValueError:
            pass
        resp = render(request, "error.html", {
            "status_code": exc.status_code,
            "is_error": True, "meta_robots": "noindex, follow",
            "title": titles.get(exc.status_code, "Error"),
            "message": detail,
            "page_title": titles.get(exc.status_code, "Error"),
        }, status_code=exc.status_code)
        # Retry-After is set where the refusal is decided, and was dropped
        # here: the handler rebuilds the response and only the status survived.
        for k, v in (getattr(exc, "headers", None) or {}).items():
            resp.headers[k] = v
        return resp

    @app.exception_handler(Exception)
    async def unhandled_exc_handler(request: Request, exc: Exception):
        # never leak internals
        if wants_json(request):
            return JSONResponse({"error": "Internal server error"}, status_code=500)
        try:
            return render(request, "error.html", {
                "status_code": 500, "title": "Something went wrong",
            "is_error": True, "meta_robots": "noindex, follow",
                "message": "An unexpected error occurred. The issue has been noted.",
                "page_title": "Server error",
            }, status_code=500)
        except Exception:
            return PlainTextResponse("Internal server error", status_code=500)

    # The routers, in the order their published helpers need: geo publishes
    # ctx.movement_network (county and place pages), entry publishes
    # ctx.random_readable_entry (the front door). seo last, as it always was.
    geo_routes.register(app, ctx)
    entry_routes.register(app, ctx)
    site_routes.register(app, ctx)
    pages_routes.register(app, ctx)
    search_routes.register(app, ctx)
    person_routes.register(app, ctx)
    family_routes.register(app, ctx)
    dimensions_routes.register(app, ctx)
    api_routes.register(app, ctx)
    report_routes.register(app, ctx)
    facsimile_routes.register(app, ctx)
    aalt_routes.register(app, ctx)
    admin_routes.register(app, ctx)
    seo_routes.register(app, ctx)

    # EVERY GET ROUTE ALSO ANSWERS HEAD, which FastAPI does not do for you.
    #
    # Starlette's own Route adds HEAD to any route that has GET. FastAPI's
    # APIRoute does not, so `@app.get("/about")` answers 405 Method Not
    # Allowed to a HEAD -- measured 2026-09-22 on every one of the 83 routes,
    # including /, /robots.txt and /sitemap.xml. RFC 9110 is explicit that a
    # server supporting GET on a resource supports HEAD on it.
    #
    # It went unseen because the edge hides it: Cloudflare answers a HEAD out
    # of its own cache, so `curl -I https://readingtherolls.com/` returned 200
    # while the origin behind it returned 405. Only an uncached path showed
    # the truth, and /healthz -- deliberately never cached -- was 405 at the
    # edge too. What pays for it: link checkers, uptime monitors, and the
    # `cf-cache-status` spot-check in this project's own deploy notes all ask
    # with HEAD, and a crawler that probes with HEAD before fetching reads a
    # 405 as "gone".
    #
    # Widening the matcher is the whole fix. The endpoint runs, the response
    # is built, and the server sends the headers without the body, so
    # content-length reports what a GET would return -- verified equal on
    # /, /about, /browse and /robots.txt -- which is what the RFC asks for
    # and what a HEAD is for.
    for route in app.routes:
        methods = getattr(route, "methods", None)
        if methods and "GET" in methods:
            methods.add("HEAD")

    app.state.settings = settings
    # EXPOSED SO A TEST CAN ASK WHAT A WORKER ACTUALLY HAS. Jinja loads
    # templates from disk on every render and filters from the process
    # that started, so a template saved with a filter this app never
    # registers is a 500 the moment the file is written, with nothing
    # failing until a page is fetched. See
    # web/tests/test_every_filter_a_template_uses_exists.py.
    app.state.templates = templates
    # The caches build lazily on first use, NOT at startup: warming both in
    # both workers at boot pinned the 2-core origin for minutes right after
    # every deploy, clients piled up behind it (575 open connections), and
    # the retries sustained the jam after the builds were done. The first
    # /families visitor per worker waits up to twelve seconds instead; the
    # first /random walks forward once.

    return app


app = create_app()
