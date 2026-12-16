// Map of all geocoded places, marker radius scaled by entry count.
// Data comes from /api/places.json.
(function () {
  "use strict";
  var el = document.getElementById("places-map");
  if (!el || typeof maplibregl === "undefined") return;

  fetch("/api/places.json").then(function (r) { return r.json(); }).then(function (payload) {
    var places = (payload && payload.places) || [];
    if (!places.length) {
      el.textContent = "No geocoded places in this corpus yet.";
      return;
    }
    // Same one reading of a coordinate the rest of the site uses, and the
    // filter that goes with it: an ungeocoded row here used to become
    // `[undefined, undefined]`, which MapLibre takes as a real point.
    var features = places.filter(function (p) { return window.PRV_COORD(p); }).map(function (p) {
      return {
        type: "Feature",
        geometry: { type: "Point", coordinates: window.PRV_COORD(p) },
        properties: {
          name: p.canonical_name, county: p.county || "",
          slug: p.slug || "", n: p.entry_count || 0
        }
      };
    });
    var map = new maplibregl.Map({
      container: el,
      style: window.PRV_OSM_STYLE,
      center: [-1.5, 52.5],
      zoom: 5
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    map.on("load", function () {
      map.addSource("places", {
        type: "geojson",
        data: { type: "FeatureCollection", features: features }
      });
      // density heatmap (hidden until toggled): weight by entry count so the
      // busy regions read at a glance rather than as a field of dots
      map.addLayer({
        id: "places-heat",
        type: "heatmap",
        source: "places",
        layout: { visibility: "none" },
        paint: {
          "heatmap-weight": ["interpolate", ["linear"], ["sqrt", ["get", "n"]], 0, 0.05, 50, 1],
          "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 4, 14, 8, 34],
          "heatmap-opacity": 0.8,
          "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"],
            0, window.RollsPalette.clear, 0.2, window.RollsPalette.soft(window.RollsPalette.accent, 0.25),
            0.4, window.RollsPalette.soft(window.RollsPalette.accent, 0.55),
            0.7, window.RollsPalette.accent, 1, window.RollsPalette.ink]
        }
      });
      map.addLayer({
        id: "places-circles",
        type: "circle",
        source: "places",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "n"]],
                            0, 4, 40, 22],
          "circle-color": window.RollsPalette.link,
          "circle-opacity": 0.55,
          "circle-stroke-width": 1,
          "circle-stroke-color": window.RollsPalette.ink
        }
      });
      var heatToggle = document.getElementById("places-heatmap");
      if (heatToggle) heatToggle.addEventListener("change", function (ev) {
        var on = ev.target.checked;
        map.setLayoutProperty("places-heat", "visibility", on ? "visible" : "none");
        map.setLayoutProperty("places-circles", "visibility", on ? "none" : "visible");
      });
      map.on("click", "places-circles", function (e) {
        var f = e.features && e.features[0];
        if (!f) return;
        var p = f.properties;
        var link = document.createElement("a");
        link.href = "/place/" + encodeURIComponent(p.slug);
        link.textContent = p.name + " (" + p.n + " entries)";
        var div = document.createElement("div");
        div.appendChild(link);
        if (p.county) {
          var c = document.createElement("div");
          c.textContent = p.county;
          div.appendChild(c);
        }
        new maplibregl.Popup()
          .setLngLat(f.geometry.coordinates)
          .setDOMContent(div)
          .addTo(map);
      });
      // info on hover too (not only click), matching the other maps
      var hov = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
      map.on("mouseenter", "places-circles", function (e) {
        map.getCanvas().style.cursor = "pointer";
        var p = e.features[0].properties, div = document.createElement("div");
        var b = document.createElement("strong"); b.textContent = p.name; div.appendChild(b);
        div.appendChild(document.createTextNode(", " + p.n + (p.county ? ", " + p.county : "")));
        hov.setLngLat(e.features[0].geometry.coordinates).setDOMContent(div).addTo(map);
      });
      map.on("mouseleave", "places-circles", function () {
        map.getCanvas().style.cursor = ""; hov.remove();
      });
      // standard cited overlays + relief, same as the county/itinerary maps
      // (UK-wide here, so no bbox filter), beneath the place circles
      if (window.PRV_attachOverlays) window.PRV_attachOverlays(map, {
        idMap: { roads: "pl-roads", rivers: "pl-rivers",
                 bridges: "pl-bridges", monastic: "pl-monastic" },
        terrainId: "pl-terrain", beneath: "places-circles", prefix: "pl" });
    });
  }).catch(function () {
    el.textContent = "Map data could not be loaded.";
  });
})();
