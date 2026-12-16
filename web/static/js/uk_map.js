// UK map for /viz and /topic: graduated circles by entry count, plus an
// optional decade slider that animates geographic movement over time.
// Reads the same #viz-data / #topic-data the charts use.
(function () {
  "use strict";
  var el = document.getElementById("uk-map") || document.getElementById("topic-map");
  var dataEl = document.getElementById("viz-data") || document.getElementById("topic-data");
  if (!el || !dataEl || typeof maplibregl === "undefined") return;
  var stats;
  try { stats = JSON.parse(dataEl.textContent); } catch (e) { return; }
  var geo = stats.geo || [];
  if (!geo.length) { el.textContent = "No mapped places in this selection."; return; }

  var P = window.RollsPalette;
  var GOLD = P.accent, INK = P.inkBlack;
  function fc(rows) {
    return { type: "FeatureCollection", features: rows.map(function (p) {
      return { type: "Feature",
               geometry: { type: "Point", coordinates: [p.lon, p.lat] },
               properties: { name: p.name, slug: p.slug || "", n: p.n || 0 } }; }) };
  }

  var map = new maplibregl.Map({
    container: el, style: window.PRV_OSM_STYLE,
    center: [-1.8, 53.0], zoom: 4.7, attributionControl: true
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }));

  map.on("load", function () {
    map.addSource("places", { type: "geojson", data: fc(geo) });
    map.addLayer({
      id: "places-heat", type: "circle", source: "places",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "n"]], 0, 4, 60, 34],
        "circle-color": ["interpolate", ["linear"], ["get", "n"],
                         0, P.mix(P.surface, GOLD, 0.3), 10, GOLD, 200, P.mix(GOLD, INK, 0.5), 1000, INK],
        "circle-opacity": 0.78,
        "circle-stroke-width": 1, "circle-stroke-color": INK
      }
    });
    map.on("click", "places-heat", function (e) {
      var f = e.features && e.features[0]; if (!f) return;
      var p = f.properties;
      var div = document.createElement("div");
      var a = document.createElement("a");
      if (p.slug) { a.href = "/place/" + encodeURIComponent(p.slug); }
      a.textContent = p.name + ", " + p.n + " entries";
      div.appendChild(a);
      new maplibregl.Popup().setLngLat(f.geometry.coordinates).setDOMContent(div).addTo(map);
    });
    map.on("mouseenter", "places-heat", function () { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "places-heat", function () { map.getCanvas().style.cursor = ""; });

    // ---- movement over time ----
    var slider = document.getElementById("decade-slider");
    var label = document.getElementById("decade-label");
    var playBtn = document.getElementById("play-btn");
    var gt = stats.geo_time || [];
    if (!slider || !gt.length) return;

    var decades = [];
    gt.forEach(function (r) { if (decades.indexOf(r.decade) === -1) decades.push(r.decade); });
    decades.sort(function (a, b) { return a - b; });
    // index 0 = "All", 1..n = each decade
    slider.min = 0; slider.max = decades.length; slider.value = 0; slider.step = 1;

    function render(idx) {
      if (idx === 0) {
        map.getSource("places").setData(fc(geo));
        label.textContent = "All years";
        return;
      }
      var d = decades[idx - 1];
      var rows = gt.filter(function (r) { return r.decade === d; });
      map.getSource("places").setData(fc(rows));
      label.textContent = d + "s";
    }
    slider.addEventListener("input", function () { render(parseInt(slider.value, 10)); });

    var timer = null;
    function stop() { if (timer) { clearInterval(timer); timer = null; playBtn.querySelector("span").textContent = "▶ Play"; } }
    if (playBtn) {
      playBtn.addEventListener("click", function () {
        if (timer) { stop(); return; }
        playBtn.querySelector("span").textContent = "❚❚ Pause";
        if (parseInt(slider.value, 10) >= decades.length) slider.value = 0;
        timer = setInterval(function () {
          var v = parseInt(slider.value, 10) + 1;
          if (v > decades.length) { stop(); return; }
          slider.value = v; render(v);
        }, 1100);
      });
    }
  });
})();
