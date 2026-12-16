// Following the seal, one stop at a time.
//
// This replaces a year-by-year playthrough. That drew a whole year in one
// frame: up to twelve circles sized by each place's SHARE of the year, five of
// them carrying a text label, and up to twelve month-to-month lines across the
// same 480 pixels. Two of the five labels overlapped in 207 of its 278 frames,
// the circles were drawn as separate markers so a later one printed over an
// earlier one's text, and nothing said which stop came first. It also opened
// on the year 1025, a misread numeral on four entries, drawn as the largest
// circle on the map because one place held all of that year's share.
//
// A journey is a sequence, so it is read as one: the whole year faint, ONE leg
// solid, at most TWO labels on screen, and a dated list beside the map that
// says the same thing in words. Data: /api/journey.json?year=YYYY, one indexed
// query per year.
(function () {
  "use strict";
  var mapEl = document.getElementById("itinerary-map");
  var yearSel = document.getElementById("journey-year");
  if (!mapEl || !yearSel || typeof maplibregl === "undefined") return;

  // The trail and the year's other stops are context, in the strong rule. The
  // accent is the pin of the stop being read (.j-mark-now), and a vermilion
  // trail leaves it nothing to stand out from.
  var P = window.RollsPalette, INK = P.ink, TRAIL = P.ruleStrong, SLATE = P.link;
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July",
                "August", "September", "October", "November", "December"];
  var stillMotion = window.matchMedia
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var nowEl = document.getElementById("journey-now");
  var sumEl = document.getElementById("journey-summary");
  var listEl = document.getElementById("journey-stops");
  var scrub = document.getElementById("journey-scrub");
  var prevBtn = document.getElementById("journey-prev");
  var nextBtn = document.getElementById("journey-next");
  var playBtn = document.getElementById("itin-play");
  var speedSel = document.getElementById("itin-speed");
  var heatCb = document.getElementById("itin-heatmap");

  var data = null, idx = 0, playing = false, timer = null, heatOn = false;
  var here = null, before = null;   // the two DOM markers we ever put on screen

  function fmtDate(s) {
    if (!s || s.length < 10) return s || "";
    var m = parseInt(s.slice(5, 7), 10);
    return parseInt(s.slice(8, 10), 10) + " " + (MONTHS[m - 1] || "") + " "
      + s.slice(0, 4);
  }
  // "13 to 14 January 1300" when a stop spans days, one date when it does not
  function fmtSpan(a, b) {
    if (!b || a === b) return fmtDate(a);
    if (a.slice(0, 7) === b.slice(0, 7)) {
      return parseInt(a.slice(8, 10), 10) + " to " + fmtDate(b);
    }
    return fmtDate(a) + " to " + fmtDate(b);
  }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  // ---- the map -------------------------------------------------------------
  var map = new maplibregl.Map({ container: mapEl, style: window.PRV_OSM_STYLE,
    center: [-1.8, 53.0], zoom: 4.7 });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
  var ready = false;

  function src(id) { return map.getSource(id); }
  function empty() { return { type: "FeatureCollection", features: [] }; }

  map.on("load", function () {
    ["j-trail", "j-leg", "j-dots"].forEach(function (id) {
      map.addSource(id, { type: "geojson", data: empty() });
    });
    // the whole year, faint: the shape of the itinerary behind the current leg
    map.addLayer({ id: "j-trail-l", type: "line", source: "j-trail",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": TRAIL, "line-opacity": 0.35, "line-width": 1.5 } });
    // every stop of the year, small and unlabelled
    map.addLayer({ id: "j-dots-l", type: "circle", source: "j-dots",
      paint: { "circle-radius": ["case", ["==", ["get", "cur"], 1], 7, 4],
        "circle-color": ["case", ["==", ["get", "cur"], 1], INK, TRAIL],
        "circle-opacity": ["case", ["==", ["get", "cur"], 1], 1, 0.45],
        "circle-stroke-width": 1, "circle-stroke-color": P.surface } });
    // heat: density of sealing across the year, weighted by writs
    map.addLayer({ id: "j-heat", type: "heatmap", source: "j-dots",
      layout: { visibility: "none" },
      paint: {
        "heatmap-weight": ["interpolate", ["linear"], ["sqrt", ["get", "w"]], 0, 0.08, 30, 1],
        "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 4, 18, 8, 44],
        "heatmap-opacity": 0.8,
        "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"],
          0, P.clear, 0.2, window.RollsPalette.soft(window.RollsPalette.accent, 0.25), 0.4, window.RollsPalette.soft(window.RollsPalette.accent, 0.55), 0.7, window.RollsPalette.accent, 1, INK] } });
    // the one leg being read, on top. Dashed when either end is a pin we are
    // not sure of, so an uncertain journey never draws as a confident one.
    // TWO layers, filtered on `dash`, because MapLibre 3.6.2 refuses a
    // line-dasharray that is a data expression: until 2026-11-02 this was one
    // layer with a `case` dasharray, MapLibre logged "data expressions not
    // supported" and never added it, and the leg being read was drawn on no
    // journey at all, certain or not.
    var legPaint = { "line-color": ["case", ["==", ["get", "bad"], 1], SLATE, INK],
      "line-width": 3, "line-opacity": 0.9 };
    map.addLayer({ id: "j-leg-l", type: "line", source: "j-leg",
      filter: ["!=", ["get", "dash"], 1],
      layout: { "line-cap": "round" }, paint: legPaint });
    map.addLayer({ id: "j-leg-dash", type: "line", source: "j-leg",
      filter: ["==", ["get", "dash"], 1],
      layout: { "line-cap": "round" },
      paint: Object.assign({ "line-dasharray": [2, 1.6] }, legPaint) });
    map.on("click", "j-dots-l", function (e) {
      var i = e.features[0].properties.i;
      if (i != null) { setPlaying(false); show(i, true); }
    });
    map.on("mouseenter", "j-dots-l", function () {
      map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "j-dots-l", function () {
      map.getCanvas().style.cursor = "";
    });
    ready = true;
    if (data) paint();
  });

  function marker(stop, isCurrent) {
    var wrap = el("div", "j-mark" + (isCurrent ? " j-mark-now" : " j-mark-prev"));
    wrap.appendChild(el("span", "j-mark-dot"));
    var lab = el("span", "j-mark-label");
    lab.appendChild(el("strong", null, stop.name));
    if (isCurrent) {
      lab.appendChild(el("span", "j-mark-sub",
        " " + stop.writs.toLocaleString()
        + (stop.writs === 1 ? " writ" : " writs")));
    }
    wrap.appendChild(lab);
    return new maplibregl.Marker({ element: wrap, anchor: "bottom" })
      .setLngLat([stop.lon, stop.lat]).addTo(map);
  }

  function paint() {
    if (!ready || !data) return;
    var stops = data.stops, legs = data.legs;
    if (!stops.length) {
      src("j-trail").setData(empty());
      src("j-leg").setData(empty());
      src("j-dots").setData(empty());
      if (here) { here.remove(); here = null; }
      if (before) { before.remove(); before = null; }
      return;
    }
    src("j-trail").setData({ type: "FeatureCollection",
      features: legs.filter(function (g) { return g.drawn; }).map(function (g) {
        return { type: "Feature", properties: {},
          geometry: { type: "LineString",
            coordinates: [[g.lon1, g.lat1], [g.lon2, g.lat2]] } };
      }) });
    src("j-dots").setData({ type: "FeatureCollection",
      features: stops.map(function (s, i) {
        return { type: "Feature",
          properties: { i: i, w: s.writs, cur: i === idx ? 1 : 0 },
          geometry: { type: "Point", coordinates: [s.lon, s.lat] } };
      }) });
    var leg = idx > 0 ? legs[idx - 1] : null;
    src("j-leg").setData(leg && leg.drawn ? { type: "FeatureCollection",
      features: [{ type: "Feature",
        properties: { dash: leg.uncertain_end ? 1 : 0,
                      bad: leg.uncertain_end ? 1 : 0 },
        geometry: { type: "LineString",
          coordinates: [[leg.lon1, leg.lat1], [leg.lon2, leg.lat2]] } }] }
      : empty());

    if (here) { here.remove(); here = null; }
    if (before) { before.remove(); before = null; }
    here = marker(stops[idx], true);
    if (idx > 0 && stops[idx - 1].slug !== stops[idx].slug) {
      before = marker(stops[idx - 1], false);
    }
    // The camera holds still and the highlight moves: a view that jumped on
    // every step was its own kind of confusion. It only follows when the stop
    // being read has gone off the edge.
    var b = map.getBounds();
    var pad = 0.12 * (b.getEast() - b.getWest());
    var s = stops[idx];
    if (s.lon < b.getWest() + pad || s.lon > b.getEast() - pad
        || s.lat < b.getSouth() + pad || s.lat > b.getNorth() - pad) {
      map[stillMotion ? "jumpTo" : "easeTo"]({ center: [s.lon, s.lat],
        duration: 600 });
    }
  }

  function legWords(leg) {
    if (!leg) return "";
    if (!leg.drawn) {
      return "after a break in the record of " + leg.gap_words.replace(" later", "")
        + ", the next dateline is";
    }
    var t = leg.km.toLocaleString() + " km straight-line from " + leg.from
      + ", " + leg.gap_words;
    if (leg.crosses_water) t += ", across water";
    return t;
  }

  function describe() {
    var stops = data.stops;
    if (!stops.length) {
      nowEl.textContent = "No dated, mappable entries survive for this year.";
      return;
    }
    var s = stops[idx], leg = idx > 0 ? data.legs[idx - 1] : null;
    nowEl.textContent = "";
    nowEl.appendChild(el("span", "j-now-count",
      "Stop " + (idx + 1) + " of " + stops.length));
    nowEl.appendChild(document.createTextNode(" "));
    var a = el("a", "j-now-place", s.name);
    a.href = "/place/" + s.slug;
    nowEl.appendChild(a);
    nowEl.appendChild(el("span", "j-now-when", " " + fmtSpan(s.first, s.last)));
    nowEl.appendChild(el("span", "j-now-meta",
      ", " + s.writs.toLocaleString() + (s.writs === 1 ? " writ" : " writs")
      + " sealed here" + (leg ? ", " + legWords(leg) : "")));
    if (s.certainty === "uncertain") {
      nowEl.appendChild(el("span", "j-flag j-flag-warn", "uncertain pin"));
    }
    if (leg && leg.impossible) {
      nowEl.appendChild(el("span", "j-flag j-flag-warn", "too fast to ride"));
    }
  }

  function show(i, fromList) {
    if (!data || !data.stops.length) return;
    idx = Math.max(0, Math.min(data.stops.length - 1, i));
    scrub.value = String(idx);
    describe();
    paint();
    Array.prototype.forEach.call(listEl.children, function (li, k) {
      var on = k === idx;
      li.classList.toggle("on", on);
      var btn = li.querySelector(".j-row");
      if (btn) btn.setAttribute("aria-current", on ? "true" : "false");
    });
    var cur = listEl.children[idx];
    if (cur && !fromList && cur.scrollIntoView) {
      cur.scrollIntoView({ block: "nearest",
                           behavior: stillMotion ? "auto" : "smooth" });
    }
  }

  // ---- the dated strip -----------------------------------------------------
  function buildList() {
    listEl.textContent = "";
    data.stops.forEach(function (s, i) {
      var li = el("li", "j-stop");
      var row = el("button", "j-row");
      row.type = "button";
      row.appendChild(el("span", "j-when", fmtSpan(s.first, s.last)));
      row.appendChild(el("span", "j-where", s.name));
      var bits = s.writs.toLocaleString() + (s.writs === 1 ? " writ" : " writs");
      var leg = i > 0 ? data.legs[i - 1] : null;
      if (leg && leg.drawn) {
        bits += ", " + leg.km.toLocaleString() + " km, " + leg.gap_words;
      } else if (leg) {
        bits += ", after a break in the record";
      }
      row.appendChild(el("span", "j-what", bits));
      if (leg && leg.impossible) {
        row.appendChild(el("span", "j-flag j-flag-warn", "too fast to ride"));
      }
      if (leg && leg.crosses_water) {
        row.appendChild(el("span", "j-flag", "across water"));
      }
      if (s.certainty === "uncertain") {
        row.appendChild(el("span", "j-flag j-flag-warn", "uncertain pin"));
      }
      row.addEventListener("click", function () {
        setPlaying(false); show(i, true);
      });
      li.appendChild(row);
      listEl.appendChild(li);
    });
  }

  function summarise() {
    var n = data.stops.length;
    var seats = {};
    data.stops.forEach(function (s) { seats[s.slug] = 1; });
    var imp = data.legs.filter(function (g) { return g.impossible; }).length;
    var brk = data.legs.filter(function (g) { return !g.drawn; }).length;
    var bits = [n + (n === 1 ? " stop" : " stops"),
                Object.keys(seats).length + " seats",
                data.writs.toLocaleString() + " writs",
                data.days + " dated days"];
    sumEl.textContent = data.year + ", " + bits.join(", ");
    var extra = [];
    if (imp) extra.push(imp + (imp === 1 ? " leg" : " legs") + " too fast to ride");
    if (brk) extra.push(brk + (brk === 1 ? " break" : " breaks") + " in the record");
    if ((data.elsewhere || []).length) {
      extra.push(data.elsewhere.length + " days with the seal in two places");
    }
    if (extra.length) sumEl.textContent += ", " + extra.join(", ");
  }

  // ---- playback ------------------------------------------------------------
  function frameMs() {
    return Math.round(1000 / (parseFloat(speedSel && speedSel.value) || 1));
  }
  function setPlaying(on) {
    playing = on;
    playBtn.textContent = on ? "Pause" : "Play";
    playBtn.setAttribute("aria-pressed", on ? "true" : "false");
    if (timer) { clearInterval(timer); timer = null; }
    if (on) {
      timer = setInterval(function () {
        if (!data || !data.stops.length) { setPlaying(false); return; }
        show(idx >= data.stops.length - 1 ? 0 : idx + 1);
      }, frameMs());
    }
  }

  // ---- loading a year ------------------------------------------------------
  function fillYears(years, selected) {
    yearSel.textContent = "";
    var group = null, last = null;
    years.forEach(function (y) {
      if (y.reign !== last) {
        group = document.createElement("optgroup");
        group.label = y.reign;
        yearSel.appendChild(group);
        last = y.reign;
      }
      var o = document.createElement("option");
      o.value = String(y.year);
      o.textContent = y.year + "  (" + y.seats + " seats, "
        + y.writs.toLocaleString() + " writs)";
      if (y.year === selected) o.selected = true;
      group.appendChild(o);
    });
  }

  function load(year) {
    nowEl.textContent = "Loading " + (year || "the year") + "…";
    // The span rides with the year: one request, one journey, however many
    // years it covers.
    var spanEl = document.getElementById("journey-span");
    var span = spanEl ? spanEl.value : "1";
    var q = [];
    if (year) q.push("year=" + encodeURIComponent(year));
    if (span && span !== "1") q.push("span=" + encodeURIComponent(span));
    var url = "/api/journey.json" + (q.length ? "?" + q.join("&") : "");
    fetch(url).then(function (r) { return r.json(); }).then(function (d) {
      data = d;
      if (d.years && d.years.length && !yearSel.options.length) {
        fillYears(d.years, d.year);
      } else if (d.year != null) {
        yearSel.value = String(d.year);
      }
      idx = 0;
      scrub.min = "0";
      scrub.max = String(Math.max(0, data.stops.length - 1));
      buildList();
      summarise();
      show(0);
      // Fit the year once, then hold: the reader keeps one mental map.
      if (data.stops.length) {
        var b = new maplibregl.LngLatBounds();
        data.stops.forEach(function (s) { b.extend([s.lon, s.lat]); });
        map[stillMotion ? "fitBounds" : "fitBounds"](b,
          { padding: 60, duration: stillMotion ? 0 : 700, maxZoom: 8 });
      }
    }).catch(function () {
      nowEl.textContent = "The journey for this year could not be loaded.";
    });
  }

  prevBtn.addEventListener("click", function () {
    setPlaying(false); show(idx - 1);
  });
  nextBtn.addEventListener("click", function () {
    setPlaying(false); show(idx + 1);
  });
  playBtn.addEventListener("click", function () { setPlaying(!playing); });
  speedSel.addEventListener("change", function () {
    if (playing) setPlaying(true);
  });
  scrub.addEventListener("input", function () {
    setPlaying(false);
    show(parseInt(scrub.value, 10) || 0);
  });
  yearSel.addEventListener("change", function () {
    setPlaying(false);
    load(parseInt(yearSel.value, 10));
  });
  if (heatCb) heatCb.addEventListener("change", function () {
    heatOn = heatCb.checked;
    if (map.getLayer("j-heat")) {
      map.setLayoutProperty("j-heat", "visibility", heatOn ? "visible" : "none");
    }
  });

  load(0);
})();

/* THE STOP LIST FOLDS AWAY. "the side part with info should be deletable eg. i
 * can minimize if not interested." The map is the thing on this page; the list
 * beside it is one reader's way in and another reader's clutter.
 */
(function () {
  "use strict";
  var btn = document.getElementById("journey-hide");
  var list = document.getElementById("journey-stops");
  if (!btn || !list) return;
  btn.addEventListener("click", function () {
    var hidden = list.hasAttribute("hidden");
    if (hidden) { list.removeAttribute("hidden"); }
    else { list.setAttribute("hidden", ""); }
    btn.textContent = hidden ? "Hide list" : "Show list";
    btn.setAttribute("aria-expanded", hidden ? "true" : "false");
  });
})();
