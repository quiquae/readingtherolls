"""The /aalt reader: the owner's password-only way through AALT's photographs
of the plea rolls.

PRIVATE BY CONSTRUCTION. AALT's terms allow its images "only for purposes of
research, private study or education", and on 2026-11-03 the owner chose a
private reader that shows them in its own zoomable viewer, a public one linking
out. So every /aalt response is `private, no-store` and `noindex` (set once for
the prefix in web/app.py's header middleware), `/aalt` is refused in
robots.txt, an image or API request without the cookie gets a bare 401, and the
proxy serves only frames already in a walked roll's index, so it can never be
pointed at anything else. The password is AALT_PASSWORD, else ADMIN_TOKEN; with
neither, loopback only, as /admin.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

from fastapi import Form, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from ..aalt.catalogue import load_catalogue
from ..aalt.cite import canonical, format_tna, membrane_label, parse_citation, series_display
from ..aalt.concord import build_face_map, certainty, locate, membrane_of
from ..aalt.fetch import Fetcher, prune
from ..aalt.store import SquareWorker, Store, ensure_roll

COOKIE = "aalt_auth"
MAX_AGE = 30 * 24 * 3600
IMG_CACHE_BYTES = int(os.environ.get("AALT_IMG_CACHE_BYTES") or 4 * 1024 ** 3)
SIDE_NAMES = {"f": "fronts", "d": "dorses", "x": "frames"}


class AaltState:
    """The store, fetcher and worker one app shares. Tests replace `fetcher`."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.store = Store(self.data_dir / "aalt_reader.db")
        self.fetcher = Fetcher(self.data_dir / "aalt_cache", log=self.store.log_fetch)
        self.worker = SquareWorker(self.store, self.fetcher)
        self.writes = 0
        self.lock = threading.Lock()

    def use_fetcher(self, fetcher) -> None:
        self.fetcher = fetcher
        self.worker = SquareWorker(self.store, fetcher)


def _text(message: str, status: int) -> Response:
    return Response(message, status_code=status, media_type="text/plain")


def register(app, ctx) -> None:
    settings = ctx.settings
    state = AaltState(settings.aalt_data_dir or settings.db_path.parent)
    app.state.aalt = state

    def password() -> str | None:
        return settings.aalt_password or settings.admin_token

    def _sign(exp: str) -> str:
        # The password's hash is part of what is signed: change the password
        # and every cookie issued under the old one stops working.
        pw_hash = hashlib.sha256((password() or "").encode()).hexdigest()
        return hmac.new(settings.app_secret.encode(),
                        f"aalt:{exp}:{pw_hash}".encode(),
                        hashlib.sha256).hexdigest()

    def authed(request: Request) -> bool:
        if password() is None:
            try:
                ctx.admin_guard(request)
                return True
            except HTTPException:
                return False
        exp, _, sig = request.cookies.get(COOKIE, "").partition(".")
        return (exp.isdigit() and int(exp) > time.time()
                and hmac.compare_digest(sig.encode(), _sign(exp).encode()))

    def page(request: Request, template: str, data: dict, status: int = 200) -> Response:
        data = {"page_title": "AALT reader", "meta_robots": "noindex, nofollow", **data}
        return ctx.render(request, template, data, status_code=status)

    def home(request: Request, message: str = "", status: int = 200) -> Response:
        if not authed(request):
            return page(request, "aalt_login.html", {"message": message}, status)
        return page(request, "aalt_home.html", {"message": message,
                                                "pins": state.store.pins()[:30]}, status)

    def roll_row(series: str, piece: str):
        return load_catalogue().get((series, piece))

    def face_maps(series: str, piece: str, idx) -> dict:
        cards = state.store.cards(series, piece)
        squares = state.store.squares(series, piece)
        return {s.key: build_face_map(s, cards, squares,
                                      state.store.anchors(series, piece, s.key))
                for s in idx.sides}

    def frame_of(series: str, piece: str, side: str, name: str):
        idx = state.store.load_index(series, piece)
        return idx.frame(side, name) if idx and roll_row(series, piece) else None

    # Home answers at /aalt, /aalt/ and /aalt/home. Before every /aalt response
    # said `Vary: *` (web/app.py), the edge stored /aalt as a 404 and /aalt/ as
    # the login page (2026-11-09, age 2,506 s and counting); /aalt/home never
    # was, so every redirect and link lands there.
    @app.get("/aalt/home", response_class=HTMLResponse)
    @app.get("/aalt/", response_class=HTMLResponse)
    @app.get("/aalt", response_class=HTMLResponse)
    def aalt_home(request: Request):
        return home(request)

    @app.post("/aalt/login")
    def aalt_login(request: Request, password_: str = Form("", alias="password")):
        ctx.enforce_rate(request, "aalt_login", settings.rl_flag)
        pw = password()
        if pw is None:
            # No password configured: the reader is loopback-only, and a
            # cookie issued now would outlive that rule.
            return home(request, "Sign-in is off until a password is set.", status=403)
        if not hmac.compare_digest(password_.encode(), pw.encode()):
            return home(request, "That password is not right.", status=403)
        resp = RedirectResponse("/aalt/home", status_code=303)
        exp = str(int(time.time()) + MAX_AGE)
        resp.set_cookie(COOKIE, f"{exp}.{_sign(exp)}", max_age=MAX_AGE, path="/aalt",
                        httponly=True, samesite="lax",
                        secure=settings.site_base_url.startswith("https"))
        return resp

    @app.post("/aalt/logout")
    def aalt_logout():
        resp = RedirectResponse("/aalt/home", status_code=303)
        resp.delete_cookie(COOKIE, path="/aalt")
        return resp

    @app.get("/aalt/go")
    def aalt_go(request: Request, c: str = ""):
        if not authed(request):
            return home(request, status=401)
        cit = parse_citation(c)
        if cit is None:
            return home(request, f"Could not read “{c[:80]}” as a citation.", 400)
        row = roll_row(cit.series, cit.piece)
        if row is None:
            return home(request, f"{series_display(cit.series)}/{cit.piece} is not in "
                                 "AALT's reign tables.", 404)
        idx = ensure_roll(state.store, state.fetcher, row.series, row.piece, row.url)
        if idx is None:
            return home(request, f"AALT did not answer in full for {format_tna(cit)}. "
                                 "Try again in a minute.", 502)
        state.worker.enqueue(row.series, row.piece)
        key = "d" if cit.dorse else "f"
        if idx.side(key) is None:
            key = idx.sides[0].key
        frame = None
        if cit.membrane is not None and key in ("f", "d"):
            loc = locate(face_maps(row.series, row.piece, idx)[key], cit.section, cit.membrane)
            if loc is None:
                where = f"{cit.section} section" if cit.section else "roll"
                return home(request, f"{membrane_label(cit.membrane, cit.dorse, cit.section)} "
                                     f"is not among the membranes worked out for this {where}.", 404)
            frame = loc.frames[0]
        frame = frame or next(f.name for f in idx.side(key).frames if f.kind == "photo")
        qs = urlencode({"side": key, "frame": frame, "ask": canonical(cit)})
        return RedirectResponse(f"/aalt/r/{row.series}/{row.piece}?{qs}", status_code=303)

    @app.get("/aalt/r/{series}/{piece}", response_class=HTMLResponse)
    def aalt_reader(request: Request, series: str, piece: str, side: str = "f",
                    frame: str = "", ask: str = ""):
        if not authed(request):
            return home(request, status=401)
        row = roll_row(series, piece)
        if row is None:
            return home(request, "That roll is not in AALT's reign tables.", 404)
        idx = ensure_roll(state.store, state.fetcher, row.series, row.piece, row.url)
        if idx is None:
            return home(request, "AALT did not answer in full. Try again in a minute.", 502)
        if idx.side(side) is None:
            side = idx.sides[0].key
        frames = [f.name for f in idx.side(side).frames if f.kind == "photo"]
        if not frames:
            return home(request, "AALT lists no photographs on that side.", 404)
        if frame not in frames:
            frame = frames[0]
        state.worker.enqueue(row.series, row.piece)
        data = reader_data(row, idx, side, frame, ask)
        return page(request, "aalt_reader.html", {
            "roll_name": data["roll"], "page_title": f"{data['roll']}: AALT reader",
            # Inside a <script> block a "</" would end it early.
            "reader": data, "reader_json": json.dumps(data).replace("</", "<\\/")})

    def reader_data(row, idx, side: str, frame: str, ask: str) -> dict:
        maps = face_maps(row.series, row.piece, idx)
        done, total = state.worker.progress(row.series, row.piece)
        here = membrane_of(maps[side], frame)
        f = idx.frame(side, frame)
        return {"series": row.series, "piece": row.piece,
                "roll": f"{series_display(row.series)}/{row.piece}",
                "year": row.year, "term": row.term, "aalt_folder": row.url,
                "also": list(row.also), "side": side, "frame": frame, "ask": ask,
                "aalt_page": f.folder + f.name + ".htm",
                "here": {"section": here[0], "membrane": here[1], "how": here[2],
                         "certainty": certainty(here[2])} if here else None,
                "sides": {s.key: {"name": SIDE_NAMES[s.key],
                                  "frames": [x.name for x in s.frames if x.kind == "photo"],
                                  "map": maps[s.key].to_dict()} for s in idx.sides},
                "progress": [done, total],
                "busy": state.worker.busy(row.series, row.piece)}

    @app.get("/aalt/api/roll/{series}/{piece}")
    def aalt_api_roll(request: Request, series: str, piece: str, side: str = "f",
                      frame: str = ""):
        if not authed(request):
            return _text("Log in at /aalt first.", 401)
        row = roll_row(series, piece)
        idx = state.store.load_index(series, piece) if row else None
        if idx is None:
            return JSONResponse({"error": "not read yet"}, status_code=404)
        if idx.side(side) is None:
            side = idx.sides[0].key
        frame = frame if idx.frame(side, frame) else idx.side(side).frames[0].name
        return JSONResponse(reader_data(row, idx, side, frame, ""))

    def image(request: Request, series, piece, side, name, small: bool) -> Response:
        if not authed(request):
            return _text("Log in at /aalt first.", 401)
        fr = frame_of(series, piece, side, name)
        if fr is None:
            return _text("Not a frame of a roll read here.", 404)
        data = state.fetcher.bytes(fr.folder + (fr.thumb if small else fr.image), small=small)
        if data is None:
            return _text("AALT did not send that image.", 502)
        if not small:
            with state.lock:
                state.writes += 1
                if state.writes % 50 == 0:
                    prune(state.data_dir / "aalt_cache" / "images", IMG_CACHE_BYTES)
        return Response(data, media_type="image/jpeg")

    @app.get("/aalt/img/{series}/{piece}/{side}/{name}")
    def aalt_image(request: Request, series: str, piece: str, side: str, name: str):
        return image(request, series, piece, side, name, small=False)

    @app.get("/aalt/thumb/{series}/{piece}/{side}/{name}")
    def aalt_thumb(request: Request, series: str, piece: str, side: str, name: str):
        return image(request, series, piece, side, name, small=True)

    async def writable(request: Request) -> tuple[dict | None, Response | None]:
        """The JSON body of a write the owner may make, or the refusal."""
        if not authed(request):
            return None, _text("Log in at /aalt first.", 401)
        if request.headers.get("x-aalt") != "1":
            return None, _text("Missing X-AALT header.", 403)
        b = await request.json()
        if frame_of(b.get("series", ""), b.get("piece", ""), b.get("side", ""),
                    b.get("frame", "")) is None:
            return None, JSONResponse({"error": "bad request"}, status_code=400)
        return b, None

    @app.post("/aalt/api/confirm")
    async def aalt_confirm(request: Request):
        b, refused = await writable(request)
        if refused:
            return refused
        status = b.get("status", "confirmed")
        if status not in ("confirmed", "rejected") or not str(b.get("membrane", "")).isdigit():
            return JSONResponse({"error": "bad request"}, status_code=400)
        state.store.confirm(b["series"], b["piece"], b["side"], b.get("section") or None,
                            int(b["membrane"]), b["frame"], by="owner (AALT reader)",
                            status=status)
        return JSONResponse({"ok": True})

    @app.post("/aalt/api/pin")
    async def aalt_pin(request: Request):
        b, refused = await writable(request)
        if refused:
            return refused
        state.store.add_pin(b["series"], b["piece"], b["side"], b["frame"],
                            str(b.get("citation", ""))[:200], str(b.get("note", "")))
        return JSONResponse({"ok": True})

    @app.get("/aalt/export.csv")
    def aalt_export(request: Request):
        if not authed(request):
            return _text("Log in at /aalt first.", 401)
        return Response(state.store.export_csv(), media_type="text/csv",
                        headers={"Content-Disposition":
                                 'attachment; filename="aalt-reader-decisions.csv"'})
