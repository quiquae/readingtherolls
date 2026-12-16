// The /map corpus map: every located place, religious houses drawn apart.
//
// This lived inline in map.html and never ran. An inline script executes while
// the document is being parsed, and maplibre-gl.js is loaded with `defer`, so
// `typeof maplibregl` was still "undefined" when the guard below was reached
// and the whole map bailed out: the page drew a bordered empty box. Moving it
// to a deferred file of its own puts it after maplibre in the same queue,
// which is what every other map on this site already does.
(function () {
  "use strict";
  var el = document.getElementById("mapview");
  if (!el || typeof maplibregl === "undefined") return;

  // client-side fallback for the religious flag (name-based), used only when
  // the server data island didn't supply `relig`.
  var RELIG_RE = /\b(abbey|priory|minster|friar|friars|nunnery|convent|charterhouse|preceptory|hospital)\b/i;

  // Shared with every other map on the site; see PRV_COORD in maps_common.js
  // for why reading a coordinate is not allowed to be local to one file.
  var coord = window.PRV_COORD;

  function toFeatures(list) {
    return list.filter(function (p) {
      return coord(p) != null;
    }).map(function (p) {
      var relig = (p.relig != null) ? !!p.relig : RELIG_RE.test(p.name || p.canonical_name || "");
      return {
        type: "Feature",
        geometry: { type: "Point", coordinates: coord(p) },
        properties: {
          name: p.name || p.canonical_name || "",
          slug: p.slug || "",
          county: p.county || "",
          n: p.n != null ? p.n : (p.entry_count || 0),
          relig: relig ? 1 : 0,
          // the server sends geocoding_confidence; reading p.conf meant every
          // pin fell back to the same 0.7 and the hide-low-confidence control
          // could not hide a single one
          conf: p.geocoding_confidence != null ? p.geocoding_confidence
                : (p.conf != null ? p.conf : 0.7),
          // one of the project's three words for how this place was matched
          // (etl.geofill restate_certainty, or the same rule applied on read
          // for a corpus built before that pass). Never a bare score.
          certainty: p.geocoding_certainty || "inferred"
        }
      };
    });
  }

  function draw(features) {
    if (!features.length) { el.textContent = "No geocoded places yet."; return; }
    var map = new maplibregl.Map({
      container: el, style: window.PRV_OSM_STYLE, center: [-1.8, 52.9], zoom: 5.2,
      maxZoom: 12, minZoom: 4
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    map.addControl(new maplibregl.ScaleControl({ maxWidth: 120, unit: "metric" }));

    // filter state
    var religOnly = false, hideLow = true;
    function filterFor(layer) {
      var f = ["all"];
      if (layer === "relig") f.push(["==", ["get", "relig"], 1]);
      if (layer === "place") f.push(["==", ["get", "relig"], 0]);
      if (religOnly && layer === "place") return ["==", ["get", "relig"], -1]; // hide all
      // Filtered on the word, not the score. The score was a constant on most
      // rows, so a threshold could not hide a single pin; the word is derived
      // from what the geocoder actually did and is the same vocabulary the
      // popup and the itinerary use.
      if (hideLow) f.push(["!=", ["get", "certainty"], "uncertain"]);
      return f;
    }
    function applyFilters() {
      ["mv-place", "mv-relig", "mv-heat"].forEach(function (id) {
        if (!map.getLayer(id)) return;
        var kind = id === "mv-relig" ? "relig" : (id === "mv-place" ? "place" : "all");
        map.setFilter(id, filterFor(kind));
      });
    }

    map.on("load", function () {
      map.addSource("places", { type: "geojson",
        data: { type: "FeatureCollection", features: features } });

      map.addLayer({ id: "mv-heat", type: "heatmap", source: "places",
        layout: { visibility: "none" },
        paint: {
          "heatmap-weight": ["interpolate", ["linear"], ["sqrt", ["get", "n"]], 0, 0.05, 50, 1],
          "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 4, 14, 8, 34],
          "heatmap-opacity": 0.75,
          "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"],
            0, window.RollsPalette.clear, 0.2, window.RollsPalette.soft(window.RollsPalette.accent, 0.25), 0.4, window.RollsPalette.soft(window.RollsPalette.accent, 0.55), 0.7, window.RollsPalette.accent, 1, window.RollsPalette.ink]
        } });

      // ordinary places
      map.addLayer({ id: "mv-place", type: "circle", source: "places",
        filter: filterFor("place"),
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "n"]], 0, 3, 40, 20],
          "circle-color": window.RollsPalette.link, "circle-opacity": 0.5,
          "circle-stroke-width": 1, "circle-stroke-color": window.RollsPalette.ink
        } });
      // religious houses on top, in the accent the key gives them + heavier ring
      map.addLayer({ id: "mv-relig", type: "circle", source: "places",
        filter: filterFor("relig"),
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "n"]], 0, 4, 40, 20],
          "circle-color": window.RollsPalette.accent, "circle-opacity": 0.85,
          "circle-stroke-width": 1.6, "circle-stroke-color": window.RollsPalette.ink
        } });

      // popups (click) + hover, for both circle layers
      function wire(layer) {
        map.on("click", layer, function (e) {
          var p = e.features[0].properties, div = document.createElement("div");
          var a = document.createElement("a");
          a.href = "/place/" + encodeURIComponent(p.slug);
          a.textContent = p.name; div.appendChild(a);
          // the popup's own size, 14px, in the caption's ink: at .85em it was
          // 11.9px, under the floor (R-15), set by an inline style no sheet sees
          var meta = document.createElement("div"); meta.className = "muted";
          meta.textContent = (p.county ? p.county + ", " : "") + p.n + " entries"
            + (String(p.relig) === "1" ? ", religious house" : "")
            + (p.certainty ? ", " + p.certainty + " match" : "");
          div.appendChild(meta);
          new maplibregl.Popup().setLngLat(e.features[0].geometry.coordinates)
            .setDOMContent(div).addTo(map);
        });
        var hov = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
        map.on("mouseenter", layer, function (e) {
          map.getCanvas().style.cursor = "pointer";
          var p = e.features[0].properties, d = document.createElement("div");
          var b = document.createElement("strong"); b.textContent = p.name; d.appendChild(b);
          d.appendChild(document.createTextNode(", " + p.n + (p.county ? ", " + p.county : "")));
          hov.setLngLat(e.features[0].geometry.coordinates).setDOMContent(d).addTo(map);
        });
        map.on("mouseleave", layer, function () {
          map.getCanvas().style.cursor = ""; hov.remove();
        });
      }
      wire("mv-place"); wire("mv-relig");

      // controls
      var heat = document.getElementById("mv-heatmap");
      if (heat) heat.addEventListener("change", function (ev) {
        var on = ev.target.checked;
        map.setLayoutProperty("mv-heat", "visibility", on ? "visible" : "none");
        map.setLayoutProperty("mv-place", "visibility", on ? "none" : "visible");
        map.setLayoutProperty("mv-relig", "visibility", on ? "none" : "visible");
      });
      var ro = document.getElementById("mv-relig-only");
      if (ro) ro.addEventListener("change", function (ev) {
        religOnly = ev.target.checked; applyFilters();
      });
      var hl = document.getElementById("mv-hidelow");
      if (hl) hl.addEventListener("change", function (ev) {
        hideLow = ev.target.checked; applyFilters();
      });

      // shared cited overlays (roads / rivers / bridges / monastic) + relief,
      // drawn beneath the corpus points, same helper every other map uses
      if (window.PRV_attachOverlays) window.PRV_attachOverlays(map, {
        idMap: { roads: "mv-roads", rivers: "mv-rivers",
                 bridges: "mv-bridges", monastic: "mv-monastic" },
        terrainId: "mv-terrain", beneath: "mv-place", prefix: "mv" });
    });
  }

  // 1) prefer the server data island; 2) else fall back to the existing API
  var island = document.getElementById("map-places");
  var embedded = null;
  try { embedded = JSON.parse(island && island.textContent || "null"); } catch (e) { embedded = null; }
  // the island is {"places": [...]}, an object, so .length was always
  // undefined and the page fetched /api/places.json a second time on every
  // load, having already been handed the data
  var rows = embedded && (embedded.places || (embedded.length ? embedded : null));
  if (rows && rows.length) {
    draw(toFeatures(rows));
  } else {
    fetch("/api/places.json").then(function (r) { return r.json(); })
      .then(function (payload) { draw(toFeatures((payload && payload.places) || [])); })
      .catch(function () { el.textContent = "Map data could not be loaded."; });
  }
})();
