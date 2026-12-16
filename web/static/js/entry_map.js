// Renders a small single-pin map on entry and place pages.
//
// The MapLibre library is not on the page when this runs: it is fetched only
// once the map is about to be seen (R-81, see maps_lazy.js). So the work is
// handed over as a callback rather than done here. Where the loader is absent
// the old eager behaviour still applies, so a page that has not been moved
// over yet keeps working.
(function () {
  "use strict";
  var el = document.getElementById("entry-map");
  var dataEl = document.getElementById("map-data");
  if (!el || !dataEl) return;
  var data;
  try { data = JSON.parse(dataEl.textContent); } catch (e) { return; }
  if (!data || data.lat == null || data.lon == null) return;

  function draw() {
    if (typeof maplibregl === "undefined") return;
    var map = new maplibregl.Map({
      container: el,
      style: window.PRV_OSM_STYLE,
      center: [data.lon, data.lat],
      zoom: 9
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    new maplibregl.Marker({ color: window.RollsPalette.link })
      .setLngLat([data.lon, data.lat])
      .setPopup(new maplibregl.Popup().setText(data.name || ""))
      .addTo(map);
  }

  if (typeof window.PRV_MAP_WHEN_NEEDED === "function") {
    window.PRV_MAP_WHEN_NEEDED(el, draw);
  } else {
    draw();
  }
})();
