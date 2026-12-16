"""Itinerary statistics page + API shape."""


def test_itinerary_page_renders(client):
    r = client.get("/itinerary")
    assert r.status_code == 200
    assert "The Itinerant Crown" in r.text
    for cid in ("chart-westminster", "chart-travel", "chart-wartime",
                "chart-output", "reign-places", "record-months",
                "itinerary-map", "corridor-map", "corridor-list",
                "moves-place", "moves-in", "moves-out", "coverage-line",
                "route-from", "route-to", "route-map", "network-map",
                "layer-roads", "layer-rivers", "layer-bridges",
                "layer-monastic"):
        assert f'id="{cid}"' in r.text
    assert "/static/js/itinerary.js" in r.text
    # every map carries the on-page watermark badge
    assert r.text.count("map-watermark") >= 2


def test_itinerary_attribution_and_caveats(client):
    t = client.get("/itinerary").text
    # The attribution line was removed from the pages at the owner's
    # request; it survives on /about, which is the page for it.
    assert "A digital humanities project by" not in t
    assert "the reference edition" in t
    assert "estimates, not a census" in t
    # per-chart data notes present
    assert t.count("data-note") >= 5
    # the protections coverage explanation
    assert "Patent Roll" in t and "coverage gap" in t


def test_watermark_plugin_loaded_globally(client):
    assert "/static/js/watermark.js" in client.get("/about").text


def test_itinerary_api_shape(client):
    d = client.get("/api/itinerary.json").json()
    assert set(d) >= {"reigns", "westminster", "travel", "wartime",
                      "output", "reign_places", "records", "years",
                      "year_flows", "reign_flows", "place_moves",
                      "place_options", "coverage", "network"}
    # server-only adjacency must not leak into the JSON
    assert "_adj" not in d and "_nodemeta" not in d
    net = d["network"]
    slugs = {n["slug"] for n in net["nodes"]}
    assert len(slugs) == len(net["nodes"])          # unique nodes
    for n in net["nodes"]:
        assert n["deg"] >= 3 and n["name"]
    for e in net["edges"]:
        assert e["a"] in slugs and e["b"] in slugs and e["n"] >= 2
    cov = d["coverage"]
    assert cov["entries_total"] >= cov["entries_dated"] >= 0
    assert cov["entries_total"] >= cov["entries_placed_geo"] >= 0
    # directed moves: each option resolves and in/out are sorted by count
    for o in d["place_options"][:5]:
        nd = d["place_moves"][o["slug"]]
        assert nd["name"]
        for lst in (nd["out"], nd["in"]):
            ns = [m["n"] for m in lst]
            assert ns == sorted(ns, reverse=True)
            for m in lst:
                assert m["n"] >= 1 and m["km"] >= 0 and m["slug"]
    for y, places in list(d["years"].items())[:5]:
        assert len(y) == 4
        assert len(places) <= 12
        for lat, lon, n, name, slug in places:
            assert -90 <= lat <= 90 and n >= 1 and name
    for y, flows in list(d["year_flows"].items())[:5]:
        for f in flows:
            assert len(f) == 5 and f[4] >= 1
    for rf in d["reign_flows"]:
        assert rf["reign"]
        for f in rf["flows"]:
            assert f["n"] >= 1 and f["km"] >= 0 and f["a"] and f["b"]
    for rg in d["reigns"]:
        assert rg["reign_start"] <= rg["reign_end"]
    for y, pct in d["westminster"].items():
        assert len(y) == 4 and 0 <= pct <= 100
    for y, km in d["travel"].items():
        assert len(y) == 4 and km >= 0
    for y, counts in d["wartime"].items():
        assert set(counts) <= {"protection", "pardon"}
    for rp in d["reign_places"]:
        assert rp["reign"]
        for p in rp["places"]:
            assert p["name"] and p["n"] >= 1 and 0 <= p["pct"] <= 100
    for s in d["records"]:
        assert s["name"] != "Westminster" and s["n"] >= 1
        assert len(s["ym"]) == 7


def test_route_finder(client):
    opts = client.get("/api/itinerary.json").json()["place_options"]
    if not opts:
        import pytest
        pytest.skip("fixture corpus has no multi-place movement network")
    by_name = {o["name"]: o["slug"] for o in opts}
    frm = by_name.get("Westminster") or opts[0]["slug"]
    to = (by_name.get("York") or by_name.get("Carlisle")
          or opts[-1]["slug"])
    res = client.get("/api/itinerary/route",
                     params={"from": frm, "to": to}).json()
    # a path may or may not exist in the tiny fixture; shape must hold
    assert "ok" in res
    if res["ok"]:
        assert res["stops"][0] and res["stops"][-1]
        for lg in res["legs"]:
            assert lg["n"] >= 1 and lg["from"] and lg["to"]


def test_route_finder_unknown_place(client):
    res = client.get("/api/itinerary/route",
                     params={"from": "nowhere-xyz", "to": "also-nowhere"}).json()
    assert res["ok"] is False


def test_itinerary_api_cached_consistent(client):
    a = client.get("/api/itinerary.json").json()
    b = client.get("/api/itinerary.json").json()
    assert a == b


def test_nav_links_itinerary(client):
    # The itinerary is reachable, and now from /browse rather than from the
    # masthead on every page. The masthead went from eight items to five: a
    # first-time reader chooses from five, and reads eight. The itinerary is
    # the most specialist of the four that moved (it answers "where was the
    # king in March 1324", which is a question you have to already have), so
    # it is the fairest of them to demote. It is one click away, on the page
    # that pivots this corpus every other way, and carries a description there
    # rather than a bare word.
    assert 'href="/itinerary"' in client.get("/browse").text


def test_places_fuzzy_search(client):
    # exact and substring should work on the fixture
    r = client.get("/places", params={"q": "west"})
    assert r.status_code == 200
    assert "matching" in r.text


def test_place_page_moves_section_optional(client):
    # the moves panel renders only when the place has movement data; the page
    # must load either way
    import re
    slug = re.search(r'href="/place/([a-z0-9-]+)"', client.get("/places").text)
    if slug:
        assert client.get(f"/place/{slug.group(1)}").status_code == 200


def test_about_has_author(client):
    """Full credit: name, portrait and bio, restored at the owner's request
    on 1 November 2026 (trimmed to a name-only line on 25 July, 7e289e65)."""
    t = client.get("/about").text
    assert "Creagh Factor" in t
    assert "creagh-factor.webp" in t
    assert "Oxford University" in t and "Stanford" in t
    # Contact stays the project address, never a personal one.
    assert "gmail" not in t
    assert "help@readingtherolls.com" in t


def test_no_unbacked_citations_or_false_window(client):
    """Honesty guards: real overlay datasets are cited (no hand-drawn fakes
    or unbacked citations), and no move-window is claimed that code skips."""
    t = client.get("/itinerary").text
    # overlays are now real, cited datasets, not author sketches
    assert "sketched by hand" not in t
    assert "Archaeology Data Service" in t
    assert "Gough Map" in t
    assert "courses follow the standard" not in t   # the old false Margary claim
    # the 40-day claim (never enforced) must be gone; 60 is enforced in code
    assert "forty days" not in t
    assert "within 60 days" in t
    # dating-place vs king is made explicit in the visible caption
    assert "usually but not always where" in t


def test_geojson_overlays_served(client):
    import json
    for name in ("gough_routes", "heads_of_navigation", "bridges_1250",
                 "monastic_houses"):
        r = client.get(f"/static/geo/{name}.geojson")
        assert r.status_code == 200, name
        gj = json.loads(r.content)
        assert gj["type"] == "FeatureCollection"
        assert gj.get("attribution")          # every layer is attributed
        assert gj["features"]
        # coordinates land in/near the British Isles
        g = gj["features"][0]["geometry"]
        c = g["coordinates"][0] if g["type"] == "LineString" else g["coordinates"]
        assert -11 <= c[0] <= 4 and 49 <= c[1] <= 61


def test_place_geocoding_provenance_shown(client):
    import re
    m = re.search(r'href="/place/([a-z0-9-]+)"', client.get("/places").text)
    if m:
        t = client.get(f"/place/{m.group(1)}").text
        # either it has coords (shows provenance) or it doesn't, if it does,
        # the provenance line must appear
        if "Coordinates:" in t:
            assert ("gazetteer" in t or "by hand" in t
                    or "cross-reference" in t or "unattributed" in t)


def test_network_window_endpoint(client):
    # no window -> full cached network
    full = client.get("/api/itinerary/network").json()
    assert "network" in full and "nodes" in full["network"]
    # a date window returns a (sub)network with the same shape
    win = client.get("/api/itinerary/network",
                     params={"from": "1300", "to": "1310", "min": 1}).json()
    assert "network" in win
    for n in win["network"]["nodes"]:
        assert n["deg"] >= 1 and n["name"]
    for e in win["network"]["edges"]:
        assert e["n"] >= 1
    # min-journeys declutter is monotonic: higher min => no more edges
    lo = client.get("/api/itinerary/network", params={"min": 1}).json()
    hi = client.get("/api/itinerary/network", params={"min": 5}).json()
    assert len(hi["network"]["edges"]) <= len(lo["network"]["edges"])
