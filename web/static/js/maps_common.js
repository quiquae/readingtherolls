// Shared MapLibre helpers: OSM raster tiles with attribution, no API key.
(function (global) {
  "use strict";
  // Tile sets the basemap can switch between. The DEFAULT ("plain") is Esri's
  // Light Gray Canvas base: a pale coastline/water base with no modern road or
  // place-name clutter behind the historical data, served without a key. (It
  // replaced CARTO's Positron in September 2026, when CARTO began stamping
  // "API KEY REQUIRED" across every free tile.) "terrain" is Esri's World
  // Shaded Relief, clean relief, also without roads or labels. "streets" keeps
  // the full OSM map for anyone who wants modern reference points.
  global.PRV_BASEMAPS = {
    plain: ["https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"],
    terrain: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Shaded_Relief/MapServer/tile/{z}/{y}/{x}"],
    streets: ["https://a.tile.openstreetmap.org/{z}/{x}/{y}.png",
              "https://b.tile.openstreetmap.org/{z}/{x}/{y}.png",
              "https://c.tile.openstreetmap.org/{z}/{x}/{y}.png"]
  };
  // ONE READING OF A COORDINATE, for every map on the site.
  //
  // The corpus speaks two dialects: `/api/places.json` sends
  // `latitude`/`longitude`, and the data islands rendered into pages send
  // `lat`/`lon`. /map's filter tested only the short pair while its reader
  // accepted both, so all 729 located places were dropped before the map was
  // built and the page said "No geocoded places yet" over a corpus that has a
  // coordinate for every one of them. Two readings of one fact is the bug; one
  // reading is the fix.
  //
  // Returns [lon, lat] in GeoJSON order, or null where there is genuinely no
  // coordinate -- so "absent" and "spelled the other way" cannot look alike.
  global.PRV_COORD = function (p) {
    if (!p) return null;
    var lon = p.lon != null ? p.lon : p.longitude;
    var lat = p.lat != null ? p.lat : p.latitude;
    return (lon != null && lat != null) ? [lon, lat] : null;
  };
  global.PRV_BASEMAP_ATTR = {
    plain: "Basemap: <a href=\"https://www.esri.com/\">Esri</a>, HERE, Garmin, © <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors",
    terrain: "Relief: <a href=\"https://www.esri.com/\">Esri</a> World Shaded Relief",
    streets: "© <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors"
  };
  global.PRV_OSM_STYLE = {
    version: 8,
    sources: {
      osm: {
        type: "raster",
        tiles: global.PRV_BASEMAPS.plain,
        tileSize: 256,
        attribution: global.PRV_BASEMAP_ATTR.plain
      }
    },
    layers: [{ id: "osm", type: "raster", source: "osm" }]
  };

  // Swap the basemap by rebuilding the 'osm' raster source/layer at the
  // bottom of the stack (more reliable than setTiles across versions). Data
  // layers keep their own sources and stay on top.
  global.PRV_setBasemap = function (map, kind) {
    if (!map || !map.getStyle) return;
    var tiles = global.PRV_BASEMAPS[kind] || global.PRV_BASEMAPS.plain;
    var attr = global.PRV_BASEMAP_ATTR[kind] || global.PRV_BASEMAP_ATTR.plain;
    var layers = (map.getStyle() && map.getStyle().layers) || [];
    var firstOther = null;
    for (var i = 0; i < layers.length; i++) {
      if (layers[i].id !== "osm") { firstOther = layers[i].id; break; }
    }
    if (map.getLayer("osm")) map.removeLayer("osm");
    if (map.getSource("osm")) map.removeSource("osm");
    map.addSource("osm", { type: "raster", tiles: tiles, tileSize: 256,
                           attribution: attr });
    map.addLayer({ id: "osm", type: "raster", source: "osm" },
                 firstOther || undefined);
  };

  // ---- shared, cited GIS overlays -----------------------------------------
  // Single source of truth for the external context datasets and how each is
  // drawn. The itinerary route/network maps keep an inline copy of this config;
  // the county maps use PRV_attachOverlays below so they can filter each layer
  // down to the features in/near one shire.
  // Context, not record: roads in the strong rule, rivers in ink-blue,
  // bridges in muted ink, religious houses in the accent /map's key gives
  // them. Each paint is a function of the palette, asked when a layer is
  // attached and not when this file loads: PRV_COORD, the coordinate reader
  // every map uses, lives here too, and a palette that failed to load must
  // not take it down with the overlays (2026-11-02, the first draft did).
  global.PRV_OVERLAYS = {
    roads: { url: "/static/geo/gough_routes.geojson", kind: "line",
      paint: function (P) { return { "line-color": P.ruleStrong, "line-width": 1.6, "line-opacity": 0.75 }; },
      popup: function (p) { return "Gough Map road" + (p.margary ? " (Margary " + p.margary + ")" : "") + (p.name ? "<br>" + p.name : ""); } },
    rivers: { url: "/static/geo/rivers.geojson", kind: "line",
      paint: function (P) { return { "line-color": P.link,
        "line-width": ["interpolate", ["linear"], ["zoom"], 5, 1, 10, 2.4],
        "line-opacity": ["match", ["get", "evidence"], "indirect", 0.4, 0.72] }; },
      popup: function (p) { return "<strong>R. " + (p.name || "river") + "</strong>" + (p.head ? "<br>head of navigation: " + p.head : "") + "<br>navigable (" + (p.evidence || "") + " evidence)"; } },
    bridges: { url: "/static/geo/bridges_1250.geojson", kind: "circle",
      paint: function (P) { return { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 4, 9, 8], "circle-color": P.muted, "circle-opacity": 0.85, "circle-stroke-color": P.surface, "circle-stroke-width": 1 }; },
      popup: function (p) { return "<strong>" + (p.name || "bridge") + "</strong>" + (p.river ? "<br>R. " + p.river : "") + (p.attested ? ", " + p.attested : ""); } },
    monastic: { url: "/static/geo/monastic_houses.geojson", kind: "circle",
      paint: function (P) { return { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 3, 9, 7], "circle-color": P.accent, "circle-opacity": 0.8, "circle-stroke-color": P.surface, "circle-stroke-width": 0.8 }; },
      popup: function (p) { return "<strong>" + (p.name || "house") + "</strong><br>" + [p.order, p.type].filter(Boolean).join(", "); } }
  };

  // bbox = [west, south, east, north]. Walk every coordinate of any geometry.
  function eachCoord(coords, fn) {
    if (typeof coords[0] === "number") { fn(coords); return; }
    for (var i = 0; i < coords.length; i++) eachCoord(coords[i], fn);
  }
  global.PRV_bboxOfGeometry = function (geom) {
    var bb = [Infinity, Infinity, -Infinity, -Infinity];
    if (geom && geom.coordinates) eachCoord(geom.coordinates, function (c) {
      if (c[0] < bb[0]) bb[0] = c[0]; if (c[0] > bb[2]) bb[2] = c[0];
      if (c[1] < bb[1]) bb[1] = c[1]; if (c[1] > bb[3]) bb[3] = c[1];
    });
    return bb;
  };
  global.PRV_padBbox = function (bb, pad) {
    return [bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad];
  };
  function featureInBbox(f, bb) {
    var hit = false;
    if (f.geometry && f.geometry.coordinates) eachCoord(f.geometry.coordinates, function (c) {
      if (!hit && c[0] >= bb[0] && c[0] <= bb[2] && c[1] >= bb[1] && c[1] <= bb[3]) hit = true;
    });
    return hit;
  }

  // Wire overlay + terrain checkboxes onto a map. opts:
  //   idMap     {overlayKey: checkboxElementId}, keys ∈ PRV_OVERLAYS
  //   terrainId checkbox id that flips the basemap to relief (optional)
  //   beneath   layer id to insert overlay layers under (corpus data stays on top)
  //   prefix    namespaces source/layer ids so several maps can share overlays
  //   bbox      optional [w,s,e,n]; features wholly outside are dropped (county maps)
  global.PRV_attachOverlays = function (map, opts) {
    opts = opts || {};
    var idMap = opts.idMap || {}, prefix = opts.prefix || "ov", loaded = {};
    function toggle(key, on) {
      var cfg = global.PRV_OVERLAYS[key]; if (!cfg) return;
      var sid = prefix + "-ov-" + key, lid = sid + "-l";
      if (on && !loaded[key]) {
        loaded[key] = true;
        fetch(cfg.url).then(function (r) { return r.json(); }).then(function (gj) {
          if (opts.bbox && gj && gj.features) {
            gj = { type: "FeatureCollection",
              features: gj.features.filter(function (f) { return featureInBbox(f, opts.bbox); }) };
          }
          if (!map.getSource(sid)) map.addSource(sid, { type: "geojson", data: gj });
          map.addLayer({ id: lid, type: cfg.kind, source: sid,
                         paint: cfg.paint(global.RollsPalette) },
            map.getLayer(opts.beneath) ? opts.beneath : undefined);
          var pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
          map.on("mouseenter", lid, function (e) {
            map.getCanvas().style.cursor = "pointer";
            var c = e.lngLat;
            if (cfg.kind === "circle" && e.features[0].geometry.type === "Point") c = e.features[0].geometry.coordinates;
            pop.setLngLat(c).setHTML(cfg.popup(e.features[0].properties)).addTo(map);
          });
          map.on("mouseleave", lid, function () { map.getCanvas().style.cursor = ""; pop.remove(); });
        });
      } else if (map.getLayer(lid)) {
        map.setLayoutProperty(lid, "visibility", on ? "visible" : "none");
      }
    }
    Object.keys(idMap).forEach(function (key) {
      var el = document.getElementById(idMap[key]);
      if (el) el.addEventListener("change", function (ev) { toggle(key, ev.target.checked); });
    });
    var t = opts.terrainId && document.getElementById(opts.terrainId);
    if (t && global.PRV_setBasemap) t.addEventListener("change", function (ev) {
      global.PRV_setBasemap(map, ev.target.checked ? "terrain" : "plain"); });
  };
})(window);
