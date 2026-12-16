// The Itinerant Crown: labelled year-by-year animation of the dating
// places, the seal-road corridor map, and the statistical series with war
// bands. Data: /api/itinerary.json.
(function () {
  "use strict";
  var holder = document.getElementById("itin-data");
  if (!holder || typeof Chart === "undefined") return;

  var P = window.RollsPalette, INK = P.ink, SLATE = P.link, MARK = P.accent;

  // ---- wars and crises, shaded behind every year-axis chart -------------
  var WARS = [
    { from: 1264, to: 1267, label: "Barons' War" },
    { from: 1277, to: 1283, label: "Welsh wars" },
    { from: 1294, to: 1298, label: "France & Wales" },
    { from: 1306, to: 1314, label: "Scotland: Bruce" },
    { from: 1321, to: 1322, label: "Despenser war" },
    { from: 1326, to: 1327, label: "deposition" },
    { from: 1333, to: 1338, label: "Scotland again" },
    { from: 1338, to: 1347, label: "Hundred Years' War: Crécy" },
    { from: 1355, to: 1360, label: "Poitiers" },
    { from: 1369, to: 1375, label: "war renewed" }
  ];
  var warBands = {
    id: "warBands",
    beforeDatasetsDraw: function (chart) {
      var x = chart.scales.x, area = chart.chartArea, ctx = chart.ctx;
      if (!x || !area || !chart.config.options.warBands) return;
      var labels = chart.data.labels;
      function px(year) {
        var i = labels.indexOf(String(year));
        if (i < 0) {
          i = year < parseInt(labels[0], 10) ? 0 : labels.length - 1;
        }
        return x.getPixelForValue(i);
      }
      ctx.save();
      WARS.forEach(function (w) {
        var a = Math.max(area.left, px(w.from));
        var b = Math.min(area.right, px(w.to));
        if (b <= area.left || a >= area.right || b <= a) return;
        ctx.fillStyle = P.soft(INK, 0.06);
        ctx.fillRect(a, area.top, b - a, area.bottom - area.top);
      });
      ctx.restore();
    }
  };
  Chart.register(warBands);

  // THE BANDS ARE NAMED IN WORDS, NOT ON THE PLATE. Each name used to be set
  // up the band's left edge, turned on its side at 9px: under the floor
  // (R-15), set the one way the house style forbids (coverage.js), and at a
  // phone's width ten names in 135px of plot, over the data. Upright at 14px
  // they do not fit either: "Hundred Years' War: Crecy" alone is wider than
  // its nine years on a desktop plate. So a year's band is named in its
  // tooltip, on every plate that shades them, and the ten are listed once,
  // with their years, in the note above the first plate, from this list, so
  // the words and the shading cannot disagree.
  function warsOf(year) {
    var y = parseInt(year, 10);
    return WARS.filter(function (w) { return y >= w.from && y <= w.to; })
      .map(function (w) { return w.label; }).join("; ");
  }
  Chart.defaults.plugins.tooltip.callbacks.afterTitle = function (items) {
    var c = items && items.length && items[0].chart;
    if (!c || !c.config.options.warBands) return "";
    return warsOf(items[0].label);
  };
  var warKey = document.getElementById("war-key");
  if (warKey) warKey.textContent = " They are: " + WARS.map(function (w) {
    return w.label + ", " + w.from + " to " + w.to;
  }).join("; ") + ". A year's band is named when you point at it.";

  function yearRange(keysets) {
    var ys = [];
    keysets.forEach(function (o) { ys = ys.concat(Object.keys(o || {})); });
    ys.sort();
    var out = [];
    for (var y = parseInt(ys[0], 10); y <= parseInt(ys[ys.length - 1], 10); y++) {
      out.push(String(y));
    }
    return out;
  }
  function series(years, obj, pick) {
    return years.map(function (y) {
      var v = obj ? obj[y] : null;
      if (v == null) return null;
      return pick ? (v[pick] || 0) : v;
    });
  }
  var BASE_OPTS = {
    maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: { legend: { display: true, labels: { boxWidth: 12 } } },
    scales: { x: { ticks: { maxTicksLimit: 17 } } },
    spanGaps: true,
    warBands: true
  };

  fetch(holder.getAttribute("data-api")).then(function (r) { return r.json(); }).then(function (d) {
    var years = yearRange([d.westminster, d.travel, d.wartime, d.output,
      d.westminster_patent, d.westminster_close]);

    // ---- coverage line + patent-end wording ------------------------------
    var cov = d.coverage || {};
    var covEl = document.getElementById("coverage-line");
    if (covEl && cov.entries_total) {
      var datedPct = Math.round(100 * cov.entries_dated / cov.entries_total);
      var geoPct = Math.round(100 * cov.entries_placed_geo / cov.entries_total);
      covEl.textContent = "In this corpus, " + datedPct + "% of entries carry"
        + " a firm date and " + geoPct + "% sit at a place we could map; the"
        + " Patent Rolls run to " + (cov.patent_last_year || "the 1340s")
        + " and the Close Rolls to " + (cov.close_last_year || "1377") + ".";
    }
    Array.prototype.forEach.call(document.querySelectorAll(".patent-end"),
      function (s) { if (cov.patent_last_year) s.textContent = cov.patent_last_year; });
    var pw = document.getElementById("patent-warn");
    if (pw && cov.patent_last_year) {
      pw.textContent = "Protections and pardons are Patent-roll acts, and the "
        + "Patent Rolls in this corpus stop at " + cov.patent_last_year
        + ", so this chart ends there rather than showing a false fall to zero.";
    }

    // ---- charts ----------------------------------------------------------
    var cw = document.getElementById("chart-westminster");
    if (cw) new Chart(cw, { type: "line",
      data: { labels: years, datasets: [
        { label: "All rolls", data: series(years, d.westminster),
          borderColor: INK, backgroundColor: P.soft(INK, 0.08),
          fill: true, pointRadius: 0, borderWidth: 1.5, tension: 0.25 },
        { label: "Patent rolls", data: series(years, d.westminster_patent),
          borderColor: SLATE, backgroundColor: "transparent", fill: false,
          pointRadius: 0, borderWidth: 1.5, borderDash: [5, 3], tension: 0.25 },
        { label: "Close rolls", data: series(years, d.westminster_close),
          borderColor: MARK, backgroundColor: "transparent", fill: false,
          pointRadius: 0, borderWidth: 1.5, tension: 0.25 }] },
      options: Object.assign({}, BASE_OPTS, {
        plugins: { legend: { display: true, position: "bottom",
                             labels: { boxWidth: 16 } },
                   coverageMarks: { starts: false } },
        scales: { y: { min: 0, max: 100,
                       ticks: { callback: function (v) { return v + "%"; } } },
                  x: BASE_OPTS.scales.x } }) });

    var ct = document.getElementById("chart-travel");
    if (ct) new Chart(ct, { type: "bar",
      data: { labels: years, datasets: [{
        label: "km between monthly seats", data: series(years, d.travel),
        backgroundColor: P.soft(SLATE, 0.55), borderWidth: 0 }] },
      options: Object.assign({}, BASE_OPTS, {
        plugins: { legend: { display: false }, coverageMarks: { starts: false } },
        scales: { y: { beginAtZero: true,
                       ticks: { callback: function (v) { return v + " km"; } } },
                  x: BASE_OPTS.scales.x } }) });

    var cv = document.getElementById("chart-wartime");
    // Protections and pardons are Patent-roll acts, so the series is meaningless
    // once the Patent Rolls stop (~1343). Cut the empty tail rather than draw a
    // cliff to zero that reads as a collapse in activity.
    var patLast = cov.patent_last_year ? parseInt(cov.patent_last_year, 10) : null;
    var warYears = patLast ? years.filter(function (y) { return y <= patLast; }) : years;
    if (cv) new Chart(cv, { type: "line",
      data: { labels: warYears, datasets: [
        { label: "letters of protection",
          data: series(warYears, d.wartime, "protection"),
          borderColor: INK, pointRadius: 0, borderWidth: 1.5, tension: 0.25 },
        { label: "pardons", data: series(warYears, d.wartime, "pardon"),
          borderColor: SLATE, pointRadius: 0, borderWidth: 1.5, tension: 0.25 }
      ] },
      // The marks, asked for: protections and pardons are Patent-roll acts,
      // so where the Patent Rolls end is the first thing this plate must say.
      // It drew them before without asking, on its legend's line, through a
      // guard in coverage.js that could not refuse (see there).
      options: Object.assign({}, BASE_OPTS, {
        plugins: Object.assign({}, BASE_OPTS.plugins, { coverageMarks: { starts: false } }),
        scales: { y: { beginAtZero: true }, x: BASE_OPTS.scales.x } }) });

    var co = document.getElementById("chart-output");
    if (co) {
      var rolls = {};
      Object.keys(d.output || {}).forEach(function (y) {
        Object.keys(d.output[y]).forEach(function (k) { rolls[k] = 1; });
      });
      // One colour per roll: a cycle of three gave the first and the fourth
      // roll one colour, side by side in the same stack.
      var rollNames = Object.keys(rolls).sort();
      var colors = P.series(rollNames.length);
      new Chart(co, { type: "bar",
        data: { labels: years, datasets: rollNames.map(function (roll, i) {
          return { label: roll, data: series(years, d.output, roll),
                   backgroundColor: colors[i], stack: "s" };
        }) },
        options: Object.assign({}, BASE_OPTS, {
          plugins: Object.assign({}, BASE_OPTS.plugins, { coverageMarks: { starts: false } }),
          scales: { y: { beginAtZero: true, stacked: true },
                    x: Object.assign({ stacked: true }, BASE_OPTS.scales.x) } }) });
    }

    // ---- reign columns + record months ------------------------------------
    var rp = document.getElementById("reign-places");
    if (rp) (d.reign_places || []).forEach(function (rg) {
      var col = document.createElement("div");
      col.className = "itin-reign-col";
      var h = document.createElement("h3"); h.textContent = rg.reign;
      col.appendChild(h);
      var ul = document.createElement("ul"); ul.className = "mini-list";
      rg.places.forEach(function (p) {
        var li = document.createElement("li");
        var a = document.createElement("a");
        a.href = "/place/" + p.slug; a.textContent = p.name;
        li.appendChild(a);
        var s = document.createElement("span"); s.className = "muted";
        s.textContent = ", " + p.n.toLocaleString() + " (" + p.pct + "%)";
        li.appendChild(s); ul.appendChild(li);
      });
      col.appendChild(ul); rp.appendChild(col);
    });

    // "Where government sat" pie, toggling between top places and top counties
    // (aggregated across the whole corpus from the per-reign breakdown).
    var pieCanvas = document.getElementById("sat-pie");
    var reignSel = document.getElementById("sat-reign");
    if (pieCanvas && (d.reign_places || []).length) {
      // populate the reign selector from the per-reign breakdown
      if (reignSel) (d.reign_places || []).forEach(function (rg) {
        var o = document.createElement("option"); o.value = rg.reign;
        o.textContent = rg.reign; reignSel.appendChild(o);
      });
      // aggregate places/counties, optionally for a single reign; keep the top
      // 12 and roll everything else into one "Other places" slice so the pie
      // still represents 100% without a hundred unreadable slivers
      function agg(mode, reign) {
        var by = {};
        (d.reign_places || []).forEach(function (rg) {
          if (reign && reign !== "all" && rg.reign !== reign) return;
          (rg[mode] || []).forEach(function (p) { by[p.name] = (by[p.name] || 0) + p.n; });
        });
        var rows = Object.keys(by).map(function (n) { return { name: n, n: by[n] }; })
          .sort(function (a, b) { return b.n - a.n; });
        if (rows.length > 12) {
          var rest = rows.slice(12).reduce(function (s, r) { return s + r.n; }, 0);
          rows = rows.slice(0, 12);
          if (rest) rows.push({ name: "Other places", n: rest });
        }
        return rows;
      }
      var satPie = null;
      function drawPie() {
        var mode = (document.querySelector("#sat-toggle a.on") || {}).getAttribute
          ? document.querySelector("#sat-toggle a.on").getAttribute("data-mode") : "places";
        var reign = reignSel ? reignSel.value : "all";
        var rows = agg(mode, reign);
        if (satPie) satPie.destroy();
        satPie = new Chart(pieCanvas, { type: "doughnut",
          data: { labels: rows.map(function (r) { return r.name; }),
            datasets: [{ data: rows.map(function (r) { return r.n; }),
              backgroundColor: P.series(rows.length),
              borderColor: P.surface,
              borderWidth: 1.5 }] },
          options: { maintainAspectRatio: false,
            plugins: { legend: { position: "right", labels: { boxWidth: 12 } } } } });
      }
      drawPie();
      var tog = document.getElementById("sat-toggle");
      if (tog) tog.querySelectorAll("a").forEach(function (a) {
        a.addEventListener("click", function (e) {
          e.preventDefault();
          tog.querySelectorAll("a").forEach(function (x) { x.classList.remove("on"); });
          a.classList.add("on");
          drawPie();
        });
      });
      if (reignSel) reignSel.addEventListener("change", drawPie);
    }

    var rm = document.getElementById("record-months");
    var MONTHS = ["January", "February", "March", "April", "May", "June", "July",
                  "August", "September", "October", "November", "December"];
    if (rm) (d.records || []).forEach(function (s) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = "/place/" + s.slug; a.textContent = s.name;
      li.appendChild(a);
      var sp = document.createElement("span"); sp.className = "muted";
      sp.textContent = ", " + MONTHS[parseInt(s.ym.slice(5, 7), 10) - 1] + " " +
        s.ym.slice(0, 4) + ", " + s.n + " instruments";
      li.appendChild(sp); rm.appendChild(li);
    });

    // The year-by-year animation that stood here has moved to journey.js and
    // become a step-through: it drew a whole year at once, twelve circles
    // sized by share with five overlapping labels and up to twelve crossing
    // lines, and a reader could not tell which stop came first. The maps
    // below still need maplibre.
    if (typeof maplibregl === "undefined") return;

    // ---- "from a place" moves explorer -------------------------------------
    var movesSel = document.getElementById("moves-place");
    var movesIn = document.getElementById("moves-in");
    var movesOut = document.getElementById("moves-out");
    if (movesSel && d.place_moves) {
      (d.place_options || []).forEach(function (o) {
        var opt = document.createElement("option");
        opt.value = o.slug;
        opt.textContent = o.name + " (" + o.total + ")";
        movesSel.appendChild(opt);
      });
      function renderMoves(slug) {
        var nd = d.place_moves[slug];
        movesIn.innerHTML = ""; movesOut.innerHTML = "";
        function fill(ul, list, verb) {
          if (!list.length) {
            var li = document.createElement("li");
            li.className = "muted";
            li.textContent = "None";
            ul.appendChild(li);
            return;
          }
          list.forEach(function (m) {
            var li = document.createElement("li");
            var a = document.createElement("a");
            a.href = "/place/" + m.slug; a.textContent = m.name;
            li.appendChild(a);
            var sp = document.createElement("span"); sp.className = "muted";
            sp.textContent = ", " + m.n + (m.n === 1 ? " time" : " times")
              + ", " + m.km + " km";
            li.appendChild(sp);
            ul.appendChild(li);
          });
        }
        fill(movesIn, nd.in, "from");
        fill(movesOut, nd.out, "to");
      }
      if (d.place_options && d.place_options.length) {
        movesSel.value = d.place_options[0].slug;
        renderMoves(d.place_options[0].slug);
      }
      movesSel.addEventListener("change", function () {
        renderMoves(movesSel.value);
      });
    }

    // ---- shared, cited GIS overlays (used by route map + network map) ------
    var OVERLAYS = {
      roads:    { url: "/static/geo/gough_routes.geojson", kind: "line",
                  paint: { "line-color": P.ruleStrong, "line-width": 1.6, "line-opacity": 0.75 } },
      rivers:   { url: "/static/geo/rivers.geojson", kind: "line",
                  paint: { "line-color": P.link, "line-width": ["interpolate", ["linear"], ["zoom"], 5, 1, 10, 2.4], "line-opacity": ["match", ["get", "evidence"], "indirect", 0.4, 0.72] } },
      bridges:  { url: "/static/geo/bridges_1250.geojson", kind: "circle",
                  paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 4, 9, 8], "circle-color": P.muted, "circle-opacity": 0.85, "circle-stroke-color": P.surface, "circle-stroke-width": 1 } },
      monastic: { url: "/static/geo/monastic_houses.geojson", kind: "circle",
                  paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 3, 9, 7], "circle-color": P.accent, "circle-opacity": 0.8, "circle-stroke-color": P.surface, "circle-stroke-width": 0.8 } }
    };
    var POPUP_FIELDS = {
      roads: function (p) { return "Gough Map road" + (p.margary ? " (Margary " + p.margary + ")" : "") + (p.name ? "<br>" + p.name : ""); },
      rivers: function (p) { return "<strong>" + (p.head || "head of navigation") + "</strong><br>river " + (p.waterway || "?") + (p.last_date ? ", to " + p.last_date : ""); },
      bridges: function (p) { return "<strong>" + (p.name || "bridge") + "</strong>" + (p.river ? "<br>R. " + p.river : "") + (p.attested ? ", " + p.attested : ""); },
      monastic: function (p) { return "<strong>" + (p.name || "house") + "</strong><br>" + [p.order, p.type].filter(Boolean).join(", "); }
    };
    // wire overlay + terrain checkboxes for a given map; layers lazy-load and
    // are inserted beneath `beneath` so corpus data stays on top. ids are
    // namespaced by `prefix` so two maps can each carry the same overlays.
    function attachOverlays(map, idMap, terrainId, beneath, prefix) {
      var loaded = {};
      function toggle(key, on) {
        var cfg = OVERLAYS[key], sid = prefix + "-ov-" + key, lid = sid + "-l";
        if (on && !loaded[key]) {
          loaded[key] = true;
          fetch(cfg.url).then(function (r) { return r.json(); }).then(function (gj) {
            if (!map.getSource(sid)) map.addSource(sid, { type: "geojson", data: gj });
            map.addLayer({ id: lid, type: cfg.kind, source: sid, paint: cfg.paint },
                         map.getLayer(beneath) ? beneath : undefined);
            var pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
            map.on("mouseenter", lid, function (e) {
              map.getCanvas().style.cursor = "pointer";
              var c = e.lngLat;
              if (cfg.kind === "circle" && e.features[0].geometry.type === "Point") c = e.features[0].geometry.coordinates;
              pop.setLngLat(c).setHTML(POPUP_FIELDS[key](e.features[0].properties)).addTo(map);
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
      var t = terrainId && document.getElementById(terrainId);
      if (t && window.PRV_setBasemap) t.addEventListener("change", function (ev) {
        window.PRV_setBasemap(map, ev.target.checked ? "terrain" : "plain"); });
    }
    var OV_IDS_NET = { roads: "layer-roads", rivers: "layer-rivers",
                       bridges: "layer-bridges", monastic: "layer-monastic" };
    var OV_IDS_ROUTE = { roads: "route-roads", rivers: "route-rivers",
                         bridges: "route-bridges", monastic: "route-monastic" };

    // ---- route finder ------------------------------------------------------
    var rFrom = document.getElementById("route-from");
    var rTo = document.getElementById("route-to");
    var rGo = document.getElementById("route-go");
    var rStops = document.getElementById("route-stops");
    var rLegs = document.getElementById("route-legs");
    var rMapEl = document.getElementById("route-map");
    if (rFrom && rTo && typeof maplibregl !== "undefined") {
      // type-to-search via a shared datalist (the list is long; scrolling is slow)
      var nameToSlug = {};
      var dl = document.getElementById("route-places");
      (d.place_options || []).forEach(function (o) {
        nameToSlug[o.name.toLowerCase()] = o.slug;
        if (dl) { var op = document.createElement("option"); op.value = o.name; dl.appendChild(op); }
      });
      function resolvePlace(v) {
        v = (v || "").trim().toLowerCase();
        if (!v) return null;
        if (nameToSlug[v]) return nameToSlug[v];
        for (var k in nameToSlug) { if (k.indexOf(v) === 0) return nameToSlug[k]; }
        return null;
      }
      var opts = d.place_options || [];
      if (opts.length) {
        rFrom.value = opts[0].name;
        rTo.value = (opts.find(function (o) { return /carlisle|york|berwick/i.test(o.name); }) || opts[Math.min(5, opts.length - 1)]).name;
      }
      var rMap = new maplibregl.Map({ container: rMapEl,
        style: window.PRV_OSM_STYLE, center: [-2.5, 54.0], zoom: 4.4 });
      rMap.addControl(new maplibregl.NavigationControl({ showCompass: false }));
      rMap.on("load", function () {
        rMap.addSource("route-alts", { type: "geojson",
          data: { type: "FeatureCollection", features: [] } });
        rMap.addSource("route", { type: "geojson",
          data: { type: "FeatureCollection", features: [] } });
        rMap.addSource("route-pts", { type: "geojson",
          data: { type: "FeatureCollection", features: [] } });
        // alternatives first (under): muted dashed lines so the top
        // few options read clearly, with the best route drawn dark on top
        rMap.addLayer({ id: "route-alts-l", type: "line", source: "route-alts",
          paint: { "line-color": P.muted, "line-width": 2.5, "line-opacity": 0.6,
            "line-dasharray": [1.5, 1.5] } });
        rMap.addLayer({ id: "route-l", type: "line", source: "route",
          paint: { "line-color": INK, "line-width": 3.5, "line-opacity": 0.9 } });
        rMap.addLayer({ id: "route-p", type: "circle", source: "route-pts",
          paint: { "circle-radius": 5, "circle-color": MARK,
            "circle-stroke-color": P.surface, "circle-stroke-width": 1.5 } });
      });
      // same cited GIS overlays + terrain as the network map, beneath the route
      attachOverlays(rMap, OV_IDS_ROUTE, "route-terrain", "route-alts-l", "route");
      function legsToLine(legs) {
        var c = [];
        legs.forEach(function (lg, i) {
          if (i === 0) c.push([lg.lon1, lg.lat1]);
          c.push([lg.lon2, lg.lat2]);
        });
        return c;
      }
      var rMode = document.getElementById("route-mode");
      function findRoute() {
        var fromSlug = resolvePlace(rFrom.value), toSlug = resolvePlace(rTo.value);
        if (!fromSlug || !toSlug) { rStops.textContent = "Type or pick both places from the list."; return; }
        if (fromSlug === toSlug) { rStops.textContent = "Pick two different places."; return; }
        var mode = rMode ? rMode.value : "travelled";
        fetch("/api/itinerary/route?from=" + encodeURIComponent(fromSlug) +
              "&to=" + encodeURIComponent(toSlug) + "&mode=" + mode)
          .then(function (r) { return r.json(); }).then(function (res) {
          rLegs.innerHTML = "";
          var altWrap = document.getElementById("route-alts-wrap");
          var altList = document.getElementById("route-alts-list");
          function clearMap() {
            rMap.getSource("route").setData({ type: "FeatureCollection", features: [] });
            rMap.getSource("route-alts").setData({ type: "FeatureCollection", features: [] });
            rMap.getSource("route-pts").setData({ type: "FeatureCollection", features: [] });
          }
          if (!res.ok) { rStops.textContent = "No recorded route between these two.";
            clearMap(); if (altWrap) altWrap.hidden = true; return; }
          function lineOf(stops) { return stops.map(function (s) { return [s.lon, s.lat]; }); }
          var real = res.real || [];

          if (real.length) {
            // The seal ACTUALLY travelled this, in time order, so lead with it.
            rMap.setPaintProperty("route-l", "line-color", INK);
            rMap.setPaintProperty("route-l", "line-opacity", 0.9);
            rStops.textContent = "Recorded: the seal actually went " + res.from_name +
              " → " + res.to_name + " in sequence, " +
              (real.length === 1 ? "1 route" : real.length + " distinct routes") + ".";
            var rb = new maplibregl.LngLatBounds();
            real.forEach(function (j) {
              j.stops.forEach(function (s) { rb.extend([s.lon, s.lat]); });
              var li = document.createElement("li");
              var st = document.createElement("strong");
              st.textContent = j.stops.map(function (s) { return s.name; }).join(" → ");
              li.appendChild(st);
              var sp = document.createElement("span"); sp.className = "muted";
              var span = (j.first && j.last && j.first !== j.last)
                ? j.first + " to " + j.last : (j.first || "");
              sp.textContent = ", " + j.times + (j.times === 1 ? " time" : " times") +
                (span ? ", " + span : "");
              li.appendChild(sp); rLegs.appendChild(li);
            });
            rMap.getSource("route").setData({ type: "Feature", properties: {},
              geometry: { type: "LineString", coordinates: lineOf(real[0].stops) } });
            rMap.getSource("route-alts").setData({ type: "FeatureCollection",
              features: real.slice(1).map(function (j) { return { type: "Feature", properties: {},
                geometry: { type: "LineString", coordinates: lineOf(j.stops) } }; }) });
            rMap.getSource("route-pts").setData({ type: "FeatureCollection",
              features: real[0].stops.map(function (s) { return { type: "Feature", properties: {},
                geometry: { type: "Point", coordinates: [s.lon, s.lat] } }; }) });
            if (!rb.isEmpty()) rMap.fitBounds(rb, { padding: 60, maxZoom: 8, duration: 600 });
            if (altWrap) altWrap.hidden = true;
            return;
          }

          // No continuous journey exists: say so, and show the stitched path
          // only as an explicitly-hypothetical estimate, in the evidence language's
          // inferred ink, the same as the chain of names below it.
          rMap.setPaintProperty("route-l", "line-color", P.inferred);
          rMap.setPaintProperty("route-l", "line-opacity", 0.55);
          // lead with the full hypothetical chain (stops clickable);
          // the leg-by-leg explanation follows beneath
          rStops.innerHTML = "";
          var chain = document.createElement("span");
          chain.className = "route-estimate";
          [res.legs[0].from].concat(res.legs.map(function (l) { return l.to; }))
            .forEach(function (nm, i) {
              if (i) chain.appendChild(document.createTextNode(" → "));
              var s = nameToSlug[(nm || "").toLowerCase()];
              if (s) { var a = document.createElement("a"); a.href = "/place/" + s;
                a.textContent = nm; chain.appendChild(a); }
              else chain.appendChild(document.createTextNode(nm));
            });
          rStops.appendChild(chain);
          var note = document.createElement("span");
          note.className = "muted route-estimate-note";
          note.textContent = "No continuous journey from " + res.from_name + " to " +
            res.to_name + " is recorded: they were never consecutive stops on the seal's"
            + " itinerary. This is a hypothetical route, stitched from the busiest"
            + " separate corridors (not one trip). Leg by leg:";
          rStops.appendChild(note);
          var coords = legsToLine(res.legs), pts = [], bounds = new maplibregl.LngLatBounds();
          res.legs.forEach(function (lg, i) {
            if (i === 0) pts.push([lg.lon1, lg.lat1]);
            pts.push([lg.lon2, lg.lat2]);
            bounds.extend([lg.lon1, lg.lat1]); bounds.extend([lg.lon2, lg.lat2]);
            var li = document.createElement("li");
            var st = document.createElement("strong");
            st.textContent = lg.from + " → " + lg.to;
            li.appendChild(st);
            var sp = document.createElement("span"); sp.className = "muted";
            sp.textContent = ", " + lg.n + (lg.n === 1 ? " journey" : " journeys") +
              " on this corridor (across the whole corpus, separate trips)";
            li.appendChild(sp); rLegs.appendChild(li);
          });
          var altFeats = (res.alternatives || []).map(function (legs) {
            legs.forEach(function (lg) { bounds.extend([lg.lon1, lg.lat1]); bounds.extend([lg.lon2, lg.lat2]); });
            return { type: "Feature", properties: {},
              geometry: { type: "LineString", coordinates: legsToLine(legs) } };
          });
          rMap.getSource("route-alts").setData({ type: "FeatureCollection", features: altFeats });
          if (altWrap && altList) {
            altList.innerHTML = "";
            var alts = (res.alternatives || []).slice(0, 3);
            alts.forEach(function (legs) {
              if (!legs.length) return;
              var stops = [legs[0].from].concat(legs.map(function (lg) { return lg.to; }));
              var bottleneck = Math.min.apply(null, legs.map(function (lg) { return lg.n; }));
              var li = document.createElement("li");
              li.appendChild(document.createTextNode(stops.join(" → ")));
              var sp = document.createElement("span"); sp.className = "muted";
              sp.textContent = ", bottleneck " + bottleneck +
                (bottleneck === 1 ? " journey" : " journeys");
              li.appendChild(sp); altList.appendChild(li);
            });
            altWrap.hidden = alts.length === 0;
          }
          rMap.getSource("route").setData({ type: "Feature", properties: {},
            geometry: { type: "LineString", coordinates: coords } });
          rMap.getSource("route-pts").setData({ type: "FeatureCollection",
            features: pts.map(function (c) { return { type: "Feature", properties: {},
              geometry: { type: "Point", coordinates: c } }; }) });
          rMap.fitBounds(bounds, { padding: 60, maxZoom: 8, duration: 600 });
        });
      }
      rGo.addEventListener("click", findRoute);
      if (rMode) rMode.addEventListener("change", findRoute);
      rMap.on("load", findRoute);
    }

    // ---- the whole network -------------------------------------------------
    var netEl = document.getElementById("network-map");
    if (netEl && d.network && typeof maplibregl !== "undefined") {
      var nodes = d.network.nodes, edges = d.network.edges;
      var maxDeg = Math.max.apply(null, nodes.map(function (n) { return n.deg; })) || 1;
      var bySlug = {}; nodes.forEach(function (n) { bySlug[n.slug] = n; });
      var nmap = new maplibregl.Map({ container: netEl,
        style: window.PRV_OSM_STYLE, center: [-2.2, 53.4], zoom: 4.6 });
      nmap.addControl(new maplibregl.NavigationControl({ showCompass: false }));
      var focusEl = document.getElementById("net-focus");

      // adjacency for click-to-focus; label the ~14 busiest places always
      var neighbors = {};
      edges.forEach(function (e) {
        (neighbors[e.a] = neighbors[e.a] || {})[e.b] = 1;
        (neighbors[e.b] = neighbors[e.b] || {})[e.a] = 1;
      });
      var degSorted = nodes.map(function (n) { return n.deg; }).sort(function (a, b) { return b - a; });
      var labelMin = degSorted[Math.min(13, degSorted.length - 1)] || 1;
      var focusSlug = null;
      function isNbr(slug) { return !!(focusSlug && neighbors[focusSlug] && neighbors[focusSlug][slug]); }

      function edgeFC() {
        var feats = [];
        edges.forEach(function (e) {
          var on = focusSlug && (e.a === focusSlug || e.b === focusSlug);
          if (focusSlug && !on) return;     // focused: show only that node's links
          var A = bySlug[e.a], B = bySlug[e.b];
          if (!A || !B) return;
          feats.push({ type: "Feature", properties: { n: e.n, on: on ? 1 : 0 },
            geometry: { type: "LineString", coordinates: [[A.lon, A.lat], [B.lon, B.lat]] } });
        });
        return { type: "FeatureCollection", features: feats };
      }
      function nodeFC() {
        return { type: "FeatureCollection", features: nodes.map(function (n) {
          var foc = focusSlug ? (n.slug === focusSlug ? 2 : (isNbr(n.slug) ? 1 : 0)) : 0;
          return { type: "Feature",
            properties: { name: n.name, slug: n.slug, deg: n.deg, foc: foc,
              dim: (focusSlug && foc === 0) ? 1 : 0,
              r: Math.max(2.5, 2 + 9 * Math.sqrt(n.deg / maxDeg)) },
            geometry: { type: "Point", coordinates: [n.lon, n.lat] } }; }) };
      }

      // labels via HTML markers (the raster basemap has no glyphs): the big
      // places always, plus the focused place + its neighbours on click
      var labelMarkers = [];
      function renderLabels() {
        labelMarkers.forEach(function (m) { m.remove(); }); labelMarkers = [];
        nodes.forEach(function (n) {
          var foc = focusSlug ? (n.slug === focusSlug ? 2 : (isNbr(n.slug) ? 1 : 0)) : 0;
          if (focusSlug ? foc === 0 : n.deg < labelMin) return;
          var el = document.createElement("div");
          el.className = "net-label" + (foc === 2 ? " sel" : "");
          el.textContent = n.name;
          var mk = new maplibregl.Marker({ element: el, anchor: "left", offset: [7, 0] })
            .setLngLat([n.lon, n.lat]).addTo(nmap);
          mk.rank = (foc === 2 ? 1e9 : 0) + n.deg;
          labelMarkers.push(mk);
        });
        declutter();
      }
      // NO NAME IS SET OVER ANOTHER. These names are markers, so the collision
      // test MapLibre keeps a symbol layer's words apart with never sees them:
      // at 390 the south-east's names printed over each other, on main too.
      // After every move each is asked in order, the place in focus first and
      // then the busiest, and one that would touch a name already set waits
      // until the reader zooms in far enough to part them. The place keeps its
      // circle, and its name on hover; the page's note says so.
      function declutter() {
        var kept = [], GAP = 2;
        labelMarkers.slice().sort(function (a, b) { return b.rank - a.rank; })
          .forEach(function (m) {
            var el = m.getElement(), r = el.getBoundingClientRect();
            var clash = kept.some(function (k) {
              return r.left < k.right + GAP && k.left < r.right + GAP
                  && r.top < k.bottom + GAP && k.top < r.bottom + GAP; });
            el.classList.toggle("is-crowded", clash);
            if (!clash) kept.push(r);
          });
      }
      nmap.on("moveend", declutter);
      function refresh() {
        nmap.getSource("net-edges").setData(edgeFC());
        nmap.getSource("net-nodes").setData(nodeFC());
        renderLabels();
      }

      nmap.on("load", function () {
        nmap.addSource("net-edges", { type: "geojson", data: edgeFC() });
        nmap.addLayer({ id: "net-edges-l", type: "line", source: "net-edges",
          paint: {
            "line-color": ["case", ["==", ["get", "on"], 1], INK, SLATE],
            "line-opacity": ["case", ["==", ["get", "on"], 1], 0.85, 0.14],
            "line-width": ["case", ["==", ["get", "on"], 1],
              ["min", 5, ["+", 1, ["*", 0.5, ["get", "n"]]]],
              ["min", 1.5, ["+", 0.3, ["*", 0.2, ["get", "n"]]]]] } });
        nmap.addSource("net-nodes", { type: "geojson", data: nodeFC() });
        nmap.addLayer({ id: "net-nodes-l", type: "circle", source: "net-nodes",
          paint: {
            "circle-radius": ["case", ["==", ["get", "foc"], 2], ["*", ["get", "r"], 2.0],
              ["==", ["get", "foc"], 1], ["*", ["get", "r"], 1.4], ["get", "r"]],
            "circle-color": INK,
            "circle-opacity": ["case", ["==", ["get", "dim"], 1], 0.12, 0.72],
            "circle-stroke-color": P.surface,
            "circle-stroke-width": ["case", [">", ["get", "foc"], 0], 1.6, 0.6],
            "circle-stroke-opacity": ["case", ["==", ["get", "dim"], 1], 0.2, 1] } });
        // density heatmap of seats (hidden until toggled), weighted by how many
        // moves touch each place; swaps in for the node/edge layers when on
        nmap.addLayer({ id: "net-heat", type: "heatmap", source: "net-nodes",
          layout: { visibility: "none" }, paint: {
            "heatmap-weight": ["interpolate", ["linear"], ["sqrt", ["max", 1, ["get", "deg"]]], 0, 0.05, 30, 1],
            "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 4, 18, 8, 44],
            "heatmap-opacity": 0.8,
            "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"],
              0, P.clear, 0.2, P.soft(MARK, 0.25), 0.4, P.soft(MARK, 0.55),
              0.7, MARK, 1, INK] } }, "net-nodes-l");
        var heatCb = document.getElementById("net-heatmap");
        if (heatCb) heatCb.addEventListener("change", function () {
          var on = heatCb.checked;
          nmap.setLayoutProperty("net-heat", "visibility", on ? "visible" : "none");
          // edges off under the heatmap; node circles stay rendered (so hover
          // tooltips + click-through keep working) but go transparent so only
          // the heatmap shows.
          if (nmap.getLayer("net-edges-l"))
            nmap.setLayoutProperty("net-edges-l", "visibility", on ? "none" : "visible");
          if (nmap.getLayer("net-nodes-l")) {
            nmap.setPaintProperty("net-nodes-l", "circle-opacity", on ? 0 : 0.85);
            nmap.setPaintProperty("net-nodes-l", "circle-stroke-opacity", on ? 0 : 1);
          }
        });
        var pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
        nmap.on("mouseenter", "net-nodes-l", function (e) {
          nmap.getCanvas().style.cursor = "pointer";
          var p = e.features[0].properties;
          pop.setLngLat(e.features[0].geometry.coordinates)
             .setHTML("<strong>" + p.name + "</strong>, " + p.deg + " moves").addTo(nmap);
        });
        nmap.on("mouseleave", "net-nodes-l", function () {
          nmap.getCanvas().style.cursor = ""; pop.remove();
        });
        nmap.on("click", "net-nodes-l", function (e) {
          var p = e.features[0].properties;
          focusSlug = p.slug; refresh();
          focusEl.textContent = "Showing " + p.name + "'s connections. Click empty map to reset.";
          // ease to the place + its neighbours so nearby roads/houses show
          var b = new maplibregl.LngLatBounds();
          b.extend([bySlug[p.slug].lon, bySlug[p.slug].lat]);
          Object.keys(neighbors[p.slug] || {}).forEach(function (s) {
            if (bySlug[s]) b.extend([bySlug[s].lon, bySlug[s].lat]); });
          if (!b.isEmpty()) nmap.fitBounds(b, { padding: 90, maxZoom: 8, duration: 600 });
        });
        nmap.on("click", function (e) {
          var hits = nmap.queryRenderedFeatures(e.point, { layers: ["net-nodes-l"] });
          if (!hits.length) { focusSlug = null; refresh(); focusEl.textContent = ""; }
        });
        renderLabels();
        // deep-link from a place page: /itinerary?focus=<slug> opens the network
        // already centred on that place ("from here, where next?")
        var qf = new URLSearchParams(location.search).get("focus");
        if (qf && bySlug[qf]) {
          focusSlug = qf; refresh(); renderLabels();
          focusEl.textContent = "Showing " + bySlug[qf].name +
            "'s connections. Click an empty part of the map to reset.";
          nmap.flyTo({ center: [bySlug[qf].lon, bySlug[qf].lat], zoom: 6, duration: 800 });
          var sec = document.getElementById("network");
          if (sec) sec.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });

      // cited GIS overlays + terrain, drawn beneath the network nodes
      attachOverlays(nmap, OV_IDS_NET, "net-terrain", "net-nodes-l", "net");

      // ---- date-window + declutter controls -------------------------------
      function redrawNetwork(net) {
        nodes = net.nodes; edges = net.edges;
        maxDeg = Math.max.apply(null, nodes.map(function (n) { return n.deg; })) || 1;
        bySlug = {}; nodes.forEach(function (n) { bySlug[n.slug] = n; });
        neighbors = {};
        edges.forEach(function (e) {
          (neighbors[e.a] = neighbors[e.a] || {})[e.b] = 1;
          (neighbors[e.b] = neighbors[e.b] || {})[e.a] = 1;
        });
        var ds = nodes.map(function (n) { return n.deg; }).sort(function (a, b) { return b - a; });
        labelMin = ds[Math.min(13, ds.length - 1)] || 1;
        focusSlug = null;
        if (nmap.getSource("net-edges")) refresh();
        focusEl.textContent = "";
      }
      var fromEl = document.getElementById("net-from"),
          toEl = document.getElementById("net-to"),
          minEl = document.getElementById("net-min"),
          minVal = document.getElementById("net-min-val"),
          winEl = document.getElementById("net-window");
      if (minEl && minVal) minEl.addEventListener("input", function () { minVal.textContent = minEl.value; });
      function applyWindow() {
        var qs = [];
        if (fromEl && fromEl.value) qs.push("from=" + encodeURIComponent(fromEl.value));
        if (toEl && toEl.value) qs.push("to=" + encodeURIComponent(toEl.value));
        if (minEl) qs.push("min=" + encodeURIComponent(minEl.value));
        fetch("/api/itinerary/network?" + qs.join("&"))
          .then(function (r) { return r.json(); }).then(function (res) {
            redrawNetwork(res.network);
            if (winEl) {
              var n = res.network.nodes.length, e = res.network.edges.length;
              var span = (fromEl && fromEl.value ? fromEl.value : "1216") + " to " +
                         (toEl && toEl.value ? toEl.value : "1377");
              winEl.textContent = span + ": " + n + " places, " + e + " links" +
                (n === 0 ? " (no recorded moves in this window)" : "");
            }
          });
      }
      var applyBtn = document.getElementById("net-apply");
      if (applyBtn) applyBtn.addEventListener("click", applyWindow);
      var resetBtn = document.getElementById("net-reset");
      if (resetBtn) resetBtn.addEventListener("click", function () {
        if (fromEl) fromEl.value = ""; if (toEl) toEl.value = "";
        if (minEl) { minEl.value = 2; minVal.textContent = "2"; }
        redrawNetwork(d.network);
        if (winEl) winEl.textContent = "";
      });
    }

    // ---- corridor map -------------------------------------------------------
    var corEl = document.getElementById("corridor-map");
    var corSel = document.getElementById("corridor-reign");
    var corList = document.getElementById("corridor-list");
    if (corEl && (d.reign_flows || []).length) {
      d.reign_flows.forEach(function (rf, i) {
        var o = document.createElement("option");
        o.value = String(i); o.textContent = rf.reign;
        corSel.appendChild(o);
      });
      var cmap = new maplibregl.Map({ container: corEl,
        style: window.PRV_OSM_STYLE, center: [-1.8, 53.0], zoom: 4.7 });
      cmap.addControl(new maplibregl.NavigationControl({ showCompass: false }));

      function showReign(i) {
        var rf = d.reign_flows[i];
        var feats = rf.flows.map(function (f) {
          return { type: "Feature",
            properties: { n: f.n, a: f.a, b: f.b, km: f.km },
            geometry: { type: "LineString",
              coordinates: [[f.lon1, f.lat1], [f.lon2, f.lat2]] } };
        });
        cmap.getSource("cor").setData({ type: "FeatureCollection", features: feats });
        corList.innerHTML = "";
        rf.flows.slice(0, 10).forEach(function (f) {
          var li = document.createElement("li");
          var strong = document.createElement("strong");
          strong.textContent = f.a + " ⇄ " + f.b;
          li.appendChild(strong);
          var sp = document.createElement("span"); sp.className = "muted";
          sp.textContent = ", " + f.n + (f.n === 1 ? " journey" : " journeys") +
            ", " + f.km + " km direct";
          li.appendChild(sp);
          corList.appendChild(li);
        });
      }
      cmap.on("load", function () {
        cmap.addSource("cor", { type: "geojson",
          data: { type: "FeatureCollection", features: [] } });
        cmap.addLayer({ id: "cor-l", type: "line", source: "cor",
          paint: { "line-color": SLATE, "line-opacity": 0.55,
            "line-width": ["min", 10, ["+", 0.6, ["*", 0.9, ["get", "n"]]]] } });
        var pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
        cmap.on("mouseenter", "cor-l", function (e) {
          cmap.getCanvas().style.cursor = "pointer";
          var p = e.features[0].properties;
          pop.setLngLat(e.lngLat)
             .setHTML("<strong>" + p.a + " ⇄ " + p.b + "</strong>, " + p.n +
                      " journeys, " + p.km + " km")
             .addTo(cmap);
        });
        cmap.on("mouseleave", "cor-l", function () {
          cmap.getCanvas().style.cursor = ""; pop.remove();
        });
        showReign(0);
      });
      corSel.addEventListener("change", function () {
        showReign(parseInt(corSel.value, 10));
      });
      // the corridor map lives inside a <details>; MapLibre renders blank if
      // it was sized while hidden, so resize when the panel first opens
      var det = corEl.closest("details");
      if (det) det.addEventListener("toggle", function () {
        if (det.open) setTimeout(function () { cmap.resize(); }, 50);
      });
    }
  });
})();
