"""The geography of the rolls: the corpus map, the seal's movement network and
itinerary (JSON + pages), and the journey and place-network endpoints. The
movement network is computed once per app and cached here; the county and
place pages read it through ctx.movement_network, so this router registers
before them. Handler bodies moved out of create_app unchanged.
"""
from __future__ import annotations

import math as _math
from datetime import date as _netdate
from urllib.parse import quote_plus

from etl.canonical import place_canonical_sql, place_join_sql
from fastapi import Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import analytics
from ..context import _safe_json

def register(app, ctx) -> None:
    """Attach the map / itinerary / network routes and publish movement_network."""
    get_conn = ctx.get_conn
    render = ctx.render
    mapped_places = ctx.mapped_places

    @app.get("/map", response_class=HTMLResponse)
    def map_page(request: Request):
        """A full-corpus map of the places, with the religious houses marked distinctly
        (task #18). Serves the point data inline so the map is self-contained; the
        template falls back to /api/places.json if the island is empty."""
        conn = get_conn()
        try:
            rows = mapped_places(conn)
            places_json = _safe_json({"places": [dict(r) for r in rows]})
            # OUT OF HOW MANY. The deck read "729 located places" and the
            # corpus names 2,902, so the map draws a quarter of them and the
            # headline did not say so. The caveat box below it already says
            # "only places with coordinates are plotted", which is true and
            # unquantified -- and this page's own neighbours, /coverage and
            # /viz, both give the denominator. One COUNT on a 2,902-row table.
            n_all = conn.execute(
                "SELECT COUNT(*) FROM locations l WHERE "
                + place_canonical_sql(conn)).fetchone()[0]
            return render(request, "map.html", {
                "_conn": conn, "places_json": places_json, "n_places": len(rows),
                "n_all_places": n_all,
                "page_title": "Map",
                "meta_description": "The places named in the Patent and Close Rolls, "
                                    "with the religious houses marked."})
        finally:
            conn.close()

    # ---------- the movement network + itinerary ------------------------------

    _itinerary_cache: dict = {}
    _move_cache: dict = {}
    _itin_cache: list = []

    NET_WINDOW_DAYS = 60   # a move joins entries at most this far apart in time

    def _hav(a, b):
        la1, lo1, la2, lo2 = map(_math.radians, (a[0], a[1], b[0], b[1]))
        h = (_math.sin((la2 - la1) / 2) ** 2 + _math.cos(la1)
             * _math.cos(la2) * _math.sin((lo2 - lo1) / 2) ** 2)
        return 6371 * 2 * _math.asin(_math.sqrt(h))

    def _net_day(d):
        try:
            return _netdate.fromisoformat(d[:10])
        except (ValueError, TypeError):
            return None

    def _seq_rows(conn, date_from=None, date_to=None):
        """Every dated, mapped entry in corpus order, as an open CURSOR.

        A cursor, not a list, and the difference is the largest single piece of
        memory this site was using. `.fetchall()` here built all 331,087
        `sqlite3.Row` objects before the first was looked at. Measured on the
        served corpus, same query, same output:

            .fetchall() -> peak 146 MB, and 144 MB still resident afterwards
            cursor      -> peak  25 MB, and  26 MB still resident afterwards

        The second number is the one that mattered. CPython does not hand a
        freed arena back to the operating system, so the 120 MB did not go away
        when the rows did: it stayed on that worker's RSS for the rest of its
        life. Four workers each paid it the first time anyone opened a place
        page, and /place is the third-busiest route on the site. That is most
        of a gigabyte of a 9 GB box spent holding rows nobody was reading, and
        it is why the log carries 1,042 `Child process died` lines.

        Both consumers walk these rows exactly once, in order, which is all a
        cursor allows and all either ever needed.

        NO LIMIT, deliberately. A cap here would be one that DROPS (see
        etl/tests/test_caps_are_backstops.py): the network and the itinerary
        are aggregates over the whole corpus, so a truncated scan does not
        return less, it returns WRONG -- corridors that quietly lose their
        weight and a royal itinerary that stops early while still looking
        complete. The memory is fixed by not holding the rows, not by
        reading fewer of them.

        Caller contract: the connection must stay open until the caller has
        finished iterating.
        """
        # A FOLDED READING IS ITS HEAD'S PLACE. Joined on its own row, West
        # Minster (Westminster read with a space, which a gazetteer put in
        # Kent) drew eight 61 km "journeys" to and from Westminster, and
        # each misreading at Westminster's own dot a move of 0 km. Measured
        # on the served corpus: 386 ms without the join, 409 ms with it.
        sql = ("SELECT l.slug AS slug, l.canonical_name AS name,"
               " l.latitude AS lat, l.longitude AS lon, e.entry_date AS d"
               " FROM entries e" + place_join_sql(conn) +
               " WHERE e.entry_date IS NOT NULL AND l.latitude IS NOT NULL"
               " AND l.geocoding_source IS NOT 'os_gazetteer_disputed'")
        args = []
        if date_from:
            sql += " AND e.entry_date >= ?"
            args.append(date_from)
        if date_to:
            sql += " AND e.entry_date <= ?"
            args.append(date_to)
        return conn.execute(sql + " ORDER BY e.entry_date, e.id", args)

    def _network_from_rows(rows, min_deg=3, min_edge=2):
        """Build the consecutive-entry movement network from ordered rows.
        Two entries link only if their places differ and they fall within
        NET_WINDOW_DAYS, so long jumps across gaps in coverage are excluded."""
        nodes: dict = {}
        dirc: dict = {}
        prev_slug = prev_day = None
        last_raw = last_day = None
        # This walks every dated, mapped entry in the corpus (331,090 of them),
        # so anything done per row is done a third of a million times. Two
        # things were: `setdefault` built a fresh six-key dict for EVERY row to
        # register 702 places, and every row's date string was parsed even
        # though the rows arrive in date order and a single day carries dozens
        # of entries. Same nodes, same corridors, measured: 0.97s -> 0.19s.
        for cur in rows:
            slug = cur["slug"]
            if slug not in nodes:
                nodes[slug] = {
                    "name": cur["name"], "lat": round(cur["lat"], 4),
                    "lon": round(cur["lon"], 4), "out": {}, "in": {}, "deg": 0}
            raw = cur["d"]
            if raw != last_raw:
                last_raw, last_day = raw, _net_day(raw)
            cur_day = last_day
            if (prev_slug is not None and prev_slug != slug
                    and prev_day and cur_day
                    and abs((cur_day - prev_day).days) <= NET_WINDOW_DAYS):
                k = (prev_slug, slug)
                dirc[k] = dirc.get(k, 0) + 1
            prev_slug, prev_day = slug, cur_day

        kmcache: dict = {}

        def km_between(a, b):
            key = tuple(sorted((a, b)))
            if key not in kmcache:
                na, nb = nodes[a], nodes[b]
                kmcache[key] = round(_hav((na["lat"], na["lon"]),
                                          (nb["lat"], nb["lon"])))
            return kmcache[key]

        undirected: dict = {}
        for (a, b), n in dirc.items():
            km = km_between(a, b)
            nodes[a]["out"][b] = {"slug": b, "name": nodes[b]["name"],
                                  "n": n, "km": km}
            nodes[b]["in"][a] = {"slug": a, "name": nodes[a]["name"],
                                 "n": n, "km": km}
            nodes[a]["deg"] += n
            nodes[b]["deg"] += n
            uk = tuple(sorted((a, b)))
            undirected[uk] = undirected.get(uk, 0) + n

        # full undirected adjacency (summed both-direction weights, uncapped) so
        # the place-network API can rank a place's ENTIRE neighbour set, not just
        # its top 12, needed for the popularity-adjusted "distinctive partners"
        adj_full: dict = {}
        for (a, b), n in undirected.items():
            adj_full.setdefault(a, {})[b] = n
            adj_full.setdefault(b, {})[a] = n

        place_moves = {}
        for slug, nd in nodes.items():
            outl = sorted(nd["out"].values(), key=lambda x: -x["n"])
            inl = sorted(nd["in"].values(), key=lambda x: -x["n"])
            place_moves[slug] = {"name": nd["name"], "total": nd["deg"],
                                 "out": outl[:12], "in": inl[:12]}
        place_options = sorted(
            ({"slug": s, "name": v["name"], "total": v["total"]}
             for s, v in place_moves.items() if v["total"] >= 2),
            key=lambda x: -x["total"])
        net_nodes = [
            {"slug": s, "name": nd["name"], "lat": nd["lat"],
             "lon": nd["lon"], "deg": nd["deg"]}
            for s, nd in nodes.items() if nd["deg"] >= min_deg]
        keep = {n["slug"] for n in net_nodes}
        net_edges = sorted(
            ({"a": a, "b": b, "n": n, "km": km_between(a, b)}
             for (a, b), n in undirected.items()
             if a in keep and b in keep and n >= min_edge),
            key=lambda e: -e["n"])[:600]
        return {
            "place_moves": place_moves, "place_options": place_options,
            "network": {"nodes": net_nodes, "edges": net_edges},
            "adj": {s: {nb["slug"]: nb["n"] for nb in
                        list(nd["out"].values()) + list(nd["in"].values())}
                    for s, nd in nodes.items()},
            "adj_full": adj_full,
            "nodemeta": {s: {"name": nd["name"], "lat": nd["lat"],
                             "lon": nd["lon"]} for s, nd in nodes.items()}}

    def movement_network():
        """Process-cached full-corpus movement network. Powers the itinerary
        stats, the route-finder and per-place panels from one scan."""
        if _move_cache:
            return _move_cache
        conn = get_conn()
        try:
            _move_cache.update(_network_from_rows(_seq_rows(conn)))
        finally:
            conn.close()
        return _move_cache

    def seal_itinerary():
        """The seal's *actual* path through time: the date-ordered list of
        distinct consecutive stops (runs of the same place collapsed), each with
        its first/last date and whether it links to the previous stop within the
        movement window. Cached. This is what lets the route tool show journeys
        that really happened, rather than stitching unrelated corridors."""
        if _itin_cache:
            return _itin_cache
        conn = get_conn()
        # The walk happens INSIDE the connection now. `_seq_rows` hands back an
        # open cursor rather than a third of a million materialised rows, and a
        # cursor read after its connection is closed raises. Same stops, same
        # dates, ~120 MB less on this worker forever after.
        try:
            prev_day = None
            for r in _seq_rows(conn):
                day = _net_day(r["d"])
                if _itin_cache and _itin_cache[-1]["slug"] == r["slug"]:
                    _itin_cache[-1]["last"] = r["d"]  # extend the current stay
                    if day:
                        prev_day = day
                    continue
                linked = bool(_itin_cache and prev_day and day
                              and abs((day - prev_day).days) <= NET_WINDOW_DAYS)
                _itin_cache.append({
                    "slug": r["slug"], "name": r["name"],
                    "lat": round(r["lat"], 4), "lon": round(r["lon"], 4),
                    "first": r["d"], "last": r["d"], "linked": linked})
                if day:
                    prev_day = day
        finally:
            conn.close()
        return _itin_cache

    @app.get("/api/itinerary/network")
    def api_network(from_: str = Query("", alias="from"), to: str = "",
                    min: str = "2"):
        """Movement network for a date window (finer than a year): pass
        from/to as YYYY or YYYY-MM-DD, and `min` = minimum journeys per
        corridor (to declutter). No window → the cached full network."""
        df = (from_ or "").strip()[:10] or None
        dt = (to or "").strip()[:10] or None
        try:
            mn = max(1, int(min))
        except (TypeError, ValueError):
            mn = 2
        if not df and not dt and mn == 2:
            mv = movement_network()
            return JSONResponse({"network": mv["network"],
                                 "place_options": mv["place_options"]})
        if df and len(df) == 4:
            df += "-01-01"
        if dt and len(dt) == 4:
            dt += "-12-31"
        conn = get_conn()
        try:
            built = _network_from_rows(_seq_rows(conn, df, dt),
                                       min_deg=2, min_edge=mn)
            return JSONResponse({"network": built["network"],
                                 "place_options": built["place_options"],
                                 "from": df, "to": dt})
        finally:
            conn.close()

    @app.get("/api/itinerary.json")
    def api_itinerary():
        """Generated statistics for the itinerary page, computed once per
        process (the corpus is read-only): the Westminster centralization
        curve, an itinerancy index (km between successive monthly seats),
        protections/pardons per year (the war-on-paper series), chancery
        output by roll, top dating places per reign, and record months."""
        if _itinerary_cache:
            return JSONResponse(dict(_itinerary_cache))
        import math
        conn = get_conn()
        try:
            reigns = [dict(r) for r in conn.execute(
                "SELECT name, reign_start, reign_end FROM monarchs"
                " ORDER BY reign_start")]

            westminster = {}
            for r in conn.execute(
                    "SELECT substr(e.entry_date,1,4) AS y,"
                    " SUM(CASE WHEN l.canonical_name = 'Westminster'"
                    " THEN 1 ELSE 0 END) AS w, COUNT(*) AS n"
                    " FROM entries e" + place_join_sql(conn) + ""
                    " WHERE e.entry_date IS NOT NULL"
                    " GROUP BY y HAVING n >= 20"):
                westminster[r["y"]] = round(100.0 * r["w"] / r["n"], 1)

            # The same share split by source roll. The combined curve can jump
            # simply because the Patent rolls (loaded only through ~1343) drop
            # out of the mix, leaving the Close-roll share (which sits at
            # Westminster far more often) to dominate. Plotting each roll
            # separately shows whether a rise is real or just this mix shift.
            westm_roll = {"patent": {}, "close": {}}
            for r in conn.execute(
                    "SELECT substr(e.entry_date,1,4) AS y, rt.code AS roll,"
                    " SUM(CASE WHEN l.canonical_name = 'Westminster'"
                    " THEN 1 ELSE 0 END) AS w, COUNT(*) AS n"
                    " FROM entries e" + place_join_sql(conn) + ""
                    " JOIN roll_types rt ON rt.id = e.roll_type_id"
                    " WHERE e.entry_date IS NOT NULL"
                    " AND rt.code IN ('patent', 'close')"
                    " GROUP BY y, roll HAVING n >= 20"):
                westm_roll[r["roll"]][r["y"]] = round(100.0 * r["w"] / r["n"], 1)

            # busiest dating place per month -> itinerancy (km/year) and the
            # record-months list
            seats = conn.execute(
                "SELECT ym, name, slug, lat, lon, n FROM ("
                " SELECT substr(e.entry_date,1,7) AS ym,"
                " l.canonical_name AS name, l.slug AS slug,"
                " l.latitude AS lat, l.longitude AS lon, COUNT(*) AS n,"
                " ROW_NUMBER() OVER (PARTITION BY substr(e.entry_date,1,7)"
                "   ORDER BY COUNT(*) DESC) AS rk"
                " FROM entries e" + place_join_sql(conn) + ""
                " WHERE e.entry_date IS NOT NULL AND l.latitude IS NOT NULL"
                " AND l.geocoding_source IS NOT 'os_gazetteer_disputed'"
                " GROUP BY ym, l.id) WHERE rk = 1 ORDER BY ym").fetchall()

            def hav_km(a, b):
                la1, lo1, la2, lo2 = map(math.radians,
                                         (a["lat"], a["lon"], b["lat"], b["lon"]))
                h = (math.sin((la2 - la1) / 2) ** 2 + math.cos(la1)
                     * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
                return 6371 * 2 * math.asin(math.sqrt(h))

            travel: dict[str, float] = {}
            for prev, cur in zip(seats, seats[1:]):
                travel[cur["ym"][:4]] = travel.get(cur["ym"][:4], 0.0) \
                    + hav_km(prev, cur)
            travel = {y: round(km) for y, km in travel.items()}

            records = [
                {"ym": s["ym"], "name": s["name"], "slug": s["slug"],
                 "n": s["n"]}
                for s in sorted(seats, key=lambda s: -s["n"])
                if s["name"] != "Westminster"][:8]

            output: dict[str, dict] = {}
            for r in conn.execute(
                    "SELECT substr(e.entry_date,1,4) AS y, rt.name AS roll,"
                    " COUNT(*) AS n FROM entries e"
                    " JOIN roll_types rt ON rt.id = e.roll_type_id"
                    " WHERE e.entry_date IS NOT NULL GROUP BY y, rt.name"):
                output.setdefault(r["y"], {})[r["roll"]] = r["n"]

            wartime: dict[str, dict] = {}
            for r in conn.execute(
                    "SELECT substr(e.entry_date,1,4) AS y, i.item_type AS t,"
                    " COUNT(*) AS n FROM entry_items i"
                    " JOIN entries e ON e.id = i.entry_id"
                    " WHERE e.entry_date IS NOT NULL"
                    " AND i.item_type IN ('protection','pardon')"
                    " GROUP BY y, t"):
                wartime.setdefault(r["y"], {})[r["t"]] = r["n"]

            reign_places = []
            for rg in reigns:
                rows = conn.execute(
                    "SELECT l.canonical_name AS name, l.slug AS slug,"
                    " COUNT(*) AS n FROM entries e" + place_join_sql(conn) + ""
                    " WHERE e.entry_date BETWEEN ? AND ?"
                    " GROUP BY l.id ORDER BY n DESC LIMIT 6",
                    (rg["reign_start"], rg["reign_end"])).fetchall()
                tot = conn.execute(
                    "SELECT COUNT(*) FROM entries e WHERE e.entry_date"
                    " BETWEEN ? AND ? AND e.location_id IS NOT NULL",
                    (rg["reign_start"], rg["reign_end"])).fetchone()[0] or 1
                crows = conn.execute(
                    "SELECT l.county AS name, COUNT(*) AS n FROM entries e"
                    + place_join_sql(conn) +
                    " WHERE e.entry_date BETWEEN ? AND ? AND l.county IS NOT NULL"
                    " AND l.county <> '' GROUP BY l.county ORDER BY n DESC LIMIT 6",
                    (rg["reign_start"], rg["reign_end"])).fetchall()
                reign_places.append({
                    "reign": rg["name"],
                    "places": [{"name": r["name"], "slug": r["slug"],
                                "n": r["n"],
                                "pct": round(100.0 * r["n"] / tot, 1)}
                               for r in rows],
                    "counties": [{"name": r["name"], "n": r["n"],
                                  "pct": round(100.0 * r["n"] / tot, 1)}
                                 for r in crows]})

            # year frames for the animation: top dating places of each year
            years_anim: dict[str, list] = {}
            for r in conn.execute(
                    "SELECT y, name, slug, lat, lon, n FROM ("
                    " SELECT substr(e.entry_date,1,4) AS y,"
                    " l.canonical_name AS name, l.slug AS slug,"
                    " l.latitude AS lat, l.longitude AS lon, COUNT(*) AS n,"
                    " ROW_NUMBER() OVER (PARTITION BY substr(e.entry_date,1,4)"
                    "   ORDER BY COUNT(*) DESC) AS rk"
                    " FROM entries e" + place_join_sql(conn) + ""
                    " WHERE e.entry_date IS NOT NULL AND l.latitude IS NOT NULL"
                    " AND l.geocoding_source IS NOT 'os_gazetteer_disputed'"
                    " GROUP BY y, l.id) WHERE rk <= 12 ORDER BY y, n DESC"):
                years_anim.setdefault(r["y"], []).append(
                    [round(r["lat"], 4), round(r["lon"], 4), r["n"],
                     r["name"], r["slug"]])

            # seal movements: transitions between successive monthly seats,
            # per year (animation arrows) and aggregated per reign (corridor
            # map + ranked list)
            year_flows: dict[str, list] = {}
            reign_flow_counts: dict[str, dict] = {rg["name"]: {}
                                                  for rg in reigns}

            def reign_of(ym):
                for rg in reigns:
                    if rg["reign_start"][:7] <= ym <= rg["reign_end"][:7]:
                        return rg["name"]
                return None

            for prev, cur in zip(seats, seats[1:]):
                if prev["slug"] == cur["slug"]:
                    continue
                y = cur["ym"][:4]
                yf = year_flows.setdefault(y, {})
                k = (prev["slug"], cur["slug"])
                if k in yf:
                    yf[k][4] += 1
                else:
                    yf[k] = [round(prev["lat"], 4), round(prev["lon"], 4),
                             round(cur["lat"], 4), round(cur["lon"], 4), 1]
                rn = reign_of(cur["ym"])
                if rn:
                    rf = reign_flow_counts[rn]
                    # undirected corridor: the road is the same both ways
                    uk = tuple(sorted((prev["slug"], cur["slug"])))
                    if uk in rf:
                        rf[uk]["n"] += 1
                    else:
                        rf[uk] = {"n": 1, "a": prev["name"], "b": cur["name"],
                                  "lat1": round(prev["lat"], 4),
                                  "lon1": round(prev["lon"], 4),
                                  "lat2": round(cur["lat"], 4),
                                  "lon2": round(cur["lon"], 4),
                                  "km": round(hav_km(prev, cur))}
            year_flows = {y: list(v.values()) for y, v in year_flows.items()}
            reign_flows = []
            for rg in reigns:
                fl = sorted(reign_flow_counts[rg["name"]].values(),
                            key=lambda f: -f["n"])
                reign_flows.append({"reign": rg["name"],
                                    "flows": fl[:60]})

            # the full place-movement network (consecutive-entry adjacency)
            # is built once and shared with the route-finder and place pages
            mv = movement_network()
            place_moves = mv["place_moves"]
            place_options = mv["place_options"]
            network = mv["network"]

            # coverage facts for the honesty notes
            cov = {}
            cov["entries_total"] = conn.execute(
                "SELECT COUNT(*) FROM entries").fetchone()[0]
            cov["entries_dated"] = conn.execute(
                "SELECT COUNT(*) FROM entries WHERE entry_date IS NOT NULL"
            ).fetchone()[0]
            cov["entries_placed_geo"] = conn.execute(
                "SELECT COUNT(*) FROM entries e" + place_join_sql(conn) +
                " WHERE l.latitude IS NOT NULL"
                " AND l.geocoding_source IS NOT 'os_gazetteer_disputed'"
            ).fetchone()[0]
            cov["patent_last_year"] = conn.execute(
                "SELECT MAX(substr(entry_date,1,4)) FROM entries e"
                " JOIN roll_types rt ON rt.id = e.roll_type_id"
                " WHERE rt.name = 'Patent Rolls' AND entry_date IS NOT NULL"
            ).fetchone()[0]
            cov["close_last_year"] = conn.execute(
                "SELECT MAX(substr(entry_date,1,4)) FROM entries e"
                " JOIN roll_types rt ON rt.id = e.roll_type_id"
                " WHERE rt.name = 'Close Rolls' AND entry_date IS NOT NULL"
            ).fetchone()[0]

            _itinerary_cache.update(
                reigns=reigns, westminster=westminster,
                westminster_patent=westm_roll["patent"],
                westminster_close=westm_roll["close"], travel=travel,
                output=output, wartime=wartime, reign_places=reign_places,
                records=records, years=years_anim, year_flows=year_flows,
                reign_flows=reign_flows, place_moves=place_moves,
                place_options=place_options, coverage=cov, network=network)
            return JSONResponse(dict(_itinerary_cache))
        finally:
            conn.close()

    @app.get("/api/itinerary/route")
    def api_route(from_: str = Query("", alias="from"), to: str = "",
                  mode: str = "travelled"):
        """Best path between two seats plus a few alternatives, so the user
        can see whether one corridor dominates or the traffic is spread.

        mode='travelled' (default): edge cost = 1/journeys, so Dijkstra favours
        the well-trodden corridors, literally where the seal went (Westminster
        and all). mode='characteristic': cost = sqrt(tot_u·tot_v)/journeys, an
        association measure that divides out how busy each end already is, so a
        route stops funnelling through Westminster merely because Westminster is
        on everything; only links stronger than the two places' base popularity
        survive. Alternatives: ban each best-path edge in turn and re-route."""
        import heapq, math
        f = (from_ or "").strip()
        t = (to or "").strip()
        mode = mode if mode in ("travelled", "characteristic") else "travelled"
        mv = movement_network()
        adj = mv["adj"]
        meta = mv["nodemeta"]
        if f not in adj or t not in adj:
            return JSONResponse({"ok": False, "error": "unknown place"})
        # total journeys touching each node, the "general popularity" we divide
        # out in characteristic mode (Westminster's is huge).
        tot = {u: sum(nbrs.values()) or 1 for u, nbrs in adj.items()}

        def cost(u, v, n):
            if mode == "characteristic":
                return math.sqrt(tot[u] * tot[v]) / n
            return 1.0 / n

        def dijkstra(banned):
            dist = {f: 0.0}
            prev: dict[str, str] = {}
            pq = [(0.0, f)]
            while pq:
                dcur, u = heapq.heappop(pq)
                if u == t:
                    break
                if dcur > dist.get(u, 1e18):
                    continue
                for v, n in adj.get(u, {}).items():
                    if (u, v) in banned or (v, u) in banned:
                        continue
                    nd = dcur + cost(u, v, n)
                    if nd < dist.get(v, 1e18):
                        dist[v] = nd
                        prev[v] = u
                        heapq.heappush(pq, (nd, v))
            if t not in dist:
                return None
            p = [t]
            while p[-1] != f:
                p.append(prev[p[-1]])
            p.reverse()
            return p

        def legs_of(path):
            out = []
            for a, b in zip(path, path[1:]):
                out.append({
                    "from": meta[a]["name"], "to": meta[b]["name"],
                    "from_slug": a, "to_slug": b, "n": adj[a][b],
                    "lat1": meta[a]["lat"], "lon1": meta[a]["lon"],
                    "lat2": meta[b]["lat"], "lon2": meta[b]["lon"]})
            return out

        best = dijkstra(set())
        if not best:
            return JSONResponse({"ok": False, "error": "no route"})
        best_legs = legs_of(best)
        # "strength" of a path = its bottleneck (fewest-journeys leg): a path
        # is only as well-trodden as its weakest link
        def strength(legs):
            return min((lg["n"] for lg in legs), default=0)
        # alternatives: ban one best-path edge at a time, re-route, dedupe
        seen = {tuple(best)}
        alts = []
        for a, b in zip(best, best[1:]):
            alt = dijkstra({(a, b)})
            if alt and tuple(alt) not in seen:
                seen.add(tuple(alt))
                alts.append(legs_of(alt))
        alts.sort(key=lambda lg: -strength(lg))
        alts = alts[:3]
        best_str = strength(best_legs)
        # dominance: best bottleneck vs the strongest alternative's bottleneck
        alt_str = max((strength(a) for a in alts), default=0)
        if not alts:
            dominance = "only route found"
        elif best_str >= 2 * max(alt_str, 1):
            dominance = "clearly dominant"
        elif best_str > alt_str:
            dominance = "preferred, but alternatives exist"
        else:
            dominance = "one of several comparable routes"

        # Real journeys: contiguous date-ordered runs the seal ACTUALLY made
        # from f to t (each consecutive stop within the movement window). This
        # is the honest answer to "did it ever travel this way?", often it's
        # "no", and the stitched path above is then only a hypothetical.
        itin = seal_itinerary()
        MAX_HOPS = 8
        real_runs: dict = {}
        for i in range(len(itin)):
            if itin[i]["slug"] != f:
                continue
            for j in range(i + 1, min(i + 1 + MAX_HOPS, len(itin))):
                if not itin[j]["linked"]:
                    break                       # itinerary broke (a gap), stop
                if itin[j]["slug"] == t:
                    seq = tuple(itin[k]["slug"] for k in range(i, j + 1))
                    # require a simple path: a run that loops back through a place
                    # (York→Newcastle→York→Kings Langley) is really just the tail
                    # from the last visit (York→Kings Langley), which a later
                    # start index records, so skip the looping one.
                    if len(set(seq)) != len(seq):
                        break
                    rec = real_runs.get(seq)
                    if rec is None:
                        real_runs[seq] = {
                            "stops": [{"name": itin[k]["name"], "slug": itin[k]["slug"],
                                       "date": itin[k]["first"],
                                       "lat": itin[k]["lat"], "lon": itin[k]["lon"]}
                                      for k in range(i, j + 1)],
                            "dates": [itin[i]["first"]], "times": 1}
                    else:
                        rec["times"] += 1
                        rec["dates"].append(itin[i]["first"])
                    break
        for rec in real_runs.values():        # first/last time the seal ran it
            ds = sorted(d for d in rec.pop("dates") if d)
            rec["first"] = ds[0][:7] if ds else None
            rec["last"] = ds[-1][:7] if ds else None
        real = sorted(real_runs.values(),
                      key=lambda r: (len(r["stops"]), -r["times"]))[:6]
        return JSONResponse({
            "ok": True, "legs": best_legs, "mode": mode,
            "stops": [meta[s]["name"] for s in best],
            "strength": best_str, "alternatives": alts,
            "dominance": dominance, "real": real,
            "from_name": meta[f]["name"], "to_name": meta[t]["name"]})

    _journey_years: list = []

    def _journey_year_list(conn):
        """Every year that has an itinerary, computed once per process."""
        if not _journey_years:
            _journey_years.extend(analytics.itinerary_years(conn))
        return _journey_years

    @app.get("/api/journey.json")
    def api_journey(year: int = 0, span: int = 1):
        """One year of the seal's travels, stop by stop.

        Deliberately per-year and small. The page this feeds used to load the
        whole corpus's animation frames in one 800 KB payload that took over a
        minute to build cold; a year costs one indexed query and arrives in
        milliseconds, which is what lets a reader step through it.
        """
        conn = get_conn()
        try:
            years = _journey_year_list(conn)
            if not years:
                return JSONResponse({"year": None, "years": [], "stops": [],
                                     "legs": [], "elsewhere": []})
            known = {y["year"] for y in years}
            if year not in known:
                # The year the seal visited the most different seats, which is
                # what makes a year a journey: 1344 holds more writs than any
                # other but spends them on 22 seats around London, while 1300
                # runs through 44 and reads as a progress. The old animation
                # opened on 1025 instead, a misread numeral on four entries.
                year = max(years, key=lambda y: (y["seats"], y["days"]))["year"]
            # `span` is how many years to walk as one journey: 1 to read a
            # year, more to follow the seal across a reign. Bounded to the
            # years the corpus holds so a big number cannot ask for a
            # thousand-year scan.
            span = max(1, min(int(span or 1), 400))
            last = min(year + span - 1, max(known))
            out = analytics.king_itinerary(conn, year, last)
            out["span"] = last - year + 1
            out["years"] = years
            return JSONResponse(out)
        finally:
            conn.close()

    @app.get("/itinerary", response_class=HTMLResponse)
    def itinerary_page(request: Request):
        return render(request, "itinerary.html", {
            "page_title": "The Royal Itinerary",
            "meta_description": "Where royal government dated its documents,"
                                " month by month across the corpus."})

    @app.get("/api/place-network/{slug}")
    def api_place_network(slug: str, mode: str = "raw"):
        """Undirected ego-network for one place: its strongest movement
        neighbours, merged across arrivals and departures.

        mode=raw ranks by journey count. mode=adjusted ranks by association
        strength = journeys / sqrt(total_a * total_b), which controls for how
        busy each place already is: a link is only strong if it exceeds what the
        two places' overall popularity would predict, so distinctive pairings
        surface and links that exist merely because a place is popular recede."""
        mv = movement_network()
        moves = mv["place_moves"]
        pm = moves.get(slug)
        if not pm:
            return JSONResponse({"error": "No movement network for this place."},
                                status_code=404)
        focus_total = pm["total"] or 1
        meta = mv.get("nodemeta", {})
        # the FULL neighbour set (uncapped, summed both directions), so adjusted
        # mode can surface distinctive low-volume partners, not just the top 12
        adj_full = mv.get("adj_full", {}).get(slug, {})
        nb = []
        for s_b, n in adj_full.items():
            tb = (moves.get(s_b) or {}).get("total") or n or 1
            nb.append({"slug": s_b, "name": (meta.get(s_b) or {}).get("name", s_b),
                       "n": n, "nb_total": tb,
                       "adj": round(n / ((focus_total * tb) ** 0.5), 4)})
        key = (lambda x: -x["adj"]) if mode == "adjusted" else (lambda x: -x["n"])
        neighbours = sorted(nb, key=key)[:14]
        return JSONResponse({
            "focus": {"slug": slug, "name": pm["name"], "total": pm["total"]},
            "neighbours": neighbours, "mode": mode})

    @app.get("/places/network")
    def places_network_alias(focus: str = ""):
        """One page, one URL: the old alias forwards to /network."""
        dest = "/network" + (f"?focus={quote_plus(focus)}" if focus else "")
        return RedirectResponse(dest, status_code=301)

    @app.get("/network", response_class=HTMLResponse)
    def places_network_page(request: Request, focus: str = ""):
        """Non-geographic, explorable web of which seats led onto which."""
        mv = movement_network()
        opts = mv["place_options"]            # [{slug,name,total}], busiest first
        focus = (focus or "").strip()
        if focus not in mv["place_moves"]:
            focus = opts[0]["slug"] if opts else ""
        return render(request, "places_network.html", {
            "page_title": "Location network",
            "meta_description": "An explorable web of which seats of government "
                                "led onto which: connections, not geography.",
            "place_options": opts[:500], "focus": focus})

    ctx.movement_network = movement_network
