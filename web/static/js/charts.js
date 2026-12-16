// Builds charts on /viz and /topic from server-provided JSON (no client queries).
// Auto-detects whichever data element + canvases are present, so one file serves
// both pages. Editorial palette; PNG export; respects prefers-reduced-motion.
//
// The palette, the type and the ruled grid are the site's original editorial
// ones: ink line over a pale wash, the text face, a faint lattice on both axes.
// What is NOT reverted with them is the handful of reading fixes that arrived
// alongside: round-year ticks, the corpus window, and a sentence where a plate
// has nothing to draw. Those are marked where they appear.
(function () {
  "use strict";
  var dataEl = document.getElementById("viz-data") || document.getElementById("topic-data");
  if (!dataEl || typeof Chart === "undefined") return;
  var stats;
  try { stats = JSON.parse(dataEl.textContent); } catch (e) { return; }

  var P = window.RollsPalette;
  var INK = P.inkBlack, GOLD = P.accent, GOLD_SOFT = P.accentSoft,
      INK_SOFT = P.inkSoft, RED = P.red, MUTED = P.muted;
  var PAPER = P.surface;
  var SANS = P.sans;
  var months = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  // ---- axes ---------------------------------------------------------------
  // The ruled lattice on both axes, as before. axis() is kept from the rewrite
  // because it fixes a real bug: extra.ticks is merged INTO the default ticks
  // rather than replacing the scale, so passing a tick callback does not
  // silently land at scale level where Chart.js ignores it.
  function axis(defaults, extra) {
    extra = extra || {};
    var out = Object.assign({}, defaults, extra);
    out.ticks = Object.assign({}, defaults.ticks, extra.ticks || {});
    return out;
  }
  function xAxis(extra) {
    return axis({
      grid: { color: INK_SOFT, drawBorder: false },
      ticks: { color: MUTED, maxRotation: 0, autoSkip: true, maxTicksLimit: 12 }
    }, extra);
  }
  function yAxis(extra) {
    return axis({
      beginAtZero: true,
      grid: { color: INK_SOFT, drawBorder: false },
      ticks: { color: MUTED }
    }, extra);
  }
  // Round years only. Chart.js autoSkip picks evenly spaced INDICES, which on a
  // year axis produces ticks at 1247 and 1289; a reader wants 1250 and 1300.
  function roundYears(step) {
    return { ticks: { autoSkip: false, maxRotation: 0, color: MUTED, padding: 6,
      callback: function (value) {
        var label = this.getLabelForValue(value);
        var n = parseInt(label, 10);
        return (!isNaN(n) && n % step === 0) ? String(n) : "";
      } } };
  }

  // Bottom padding is where the attribution sits. Top padding is left thin here
  // and widened only by the coverage plugin, because only a plate that carries
  // boundary labels needs a shelf to set them on: reserving it on every chart
  // took a tenth of a short plate and gave it to nothing.
  var base = { responsive: true, maintainAspectRatio: false,
               layout: { padding: { top: 4, right: 2, bottom: 14 } },
               plugins: { legend: { display: false } },
               scales: { x: xAxis(), y: yAxis() } };

  // Coverage markers: the plugin lives in coverage.js (registered globally).
  // It sets its labels the right way up in the padding ABOVE the plot, and
  // reserves that shelf itself, for every chart that asks for the marks.
  function withCoverage(options, starts) {
    if (!stats.coverage) return options;
    var pl = Object.assign({}, options.plugins,
      { coverageMarks: { coverage: stats.coverage, starts: !!starts } });
    return Object.assign({}, options, { plugins: pl });
  }

  var charts = {};
  function el(id) { return document.getElementById(id); }
  function ctx(id) { var e = el(id); return e ? e.getContext("2d") : null; }

  // ---- say so when there is nothing to draw -------------------------------
  // A chart with no data used to render as a blank white rectangle, which a
  // reader cannot tell from a broken one.
  function empty(id, message) {
    var canvas = el(id);
    if (!canvas) return;
    var box = canvas.parentNode;
    if (!box || box.querySelector(".chart-empty")) return;
    box.classList.add("is-empty");
    var p = document.createElement("p");
    p.className = "chart-empty";
    p.textContent = message;
    box.appendChild(p);
  }
  function has(series) { return !!(series && series.length); }

  // A note printed under the plate, in the caption voice.
  function note(id, text) {
    var canvas = el(id);
    if (!canvas) return;
    var card = canvas.closest(".chart-card") || canvas.parentNode;
    if (!card || card.querySelector(".chart-note.js-note")) return;
    var p = document.createElement("p");
    p.className = "chart-note js-note";
    p.textContent = text;
    card.appendChild(p);
  }

  // ---- keep the plate on the corpus ---------------------------------------
  // A handful of entries carry a year the corpus cannot defend (1001, 1571),
  // and on a CATEGORY axis every one of those junk years takes the same width
  // as a real one: three hundred years of chancery business were being squeezed
  // into the middle third of the plate by about seventy stray labels.
  //
  // The rows are dropped from the drawing rather than the axis being bounded,
  // because bounding a category axis leaves the series indexed against the full
  // label list and slides the data sideways. Nothing is hidden: the caption
  // says how many years were set aside and why.
  function onCorpus(rows, yearOf) {
    var cv = stats.coverage || window.PRV_COVERAGE;
    if (!cv) return null;
    var lo = Infinity, hi = -Infinity;
    Object.keys(cv).forEach(function (k) {
      var c = cv[k]; if (!c) return;
      if (c.min != null) lo = Math.min(lo, c.min);
      if (c.max != null) hi = Math.max(hi, c.max);
    });
    if (!isFinite(lo) || !isFinite(hi) || hi <= lo) return null;
    var kept = [], dropped = 0;
    rows.forEach(function (r) {
      var n = parseInt(yearOf(r), 10);
      if (!isNaN(n) && (n < lo || n > hi)) { dropped += 1; return; }
      kept.push(r);
    });
    if (!dropped || kept.length < 4) return null;
    return { rows: kept, lo: lo, hi: hi, dropped: dropped };
  }
  function outsideNote(win) {
    return "Drawn over the years the corpus covers, " + win.lo + " to " + win.hi
      + ". " + win.dropped + (win.dropped === 1 ? " year falls" : " years fall")
      + " outside that range, on dates the reading could not defend; they are"
      + " left off this plate rather than stretching it.";
  }

  // ---- entries per period (year / decade / reign / month) -----------------
  var cPeriod = ctx("chart-period");
  if (cPeriod && stats.gran === "year" && (stats.period || []).length < 4) {
    var pc = cPeriod.canvas.closest(".chart-card") || cPeriod.canvas.closest("section");
    if (pc) pc.style.display = "none";
    cPeriod = null;
  }
  if (cPeriod && has(stats.period)) {
    var asBar = stats.gran === "reign" || stats.gran === "decade" || stats.gran === "month";
    var rows = stats.period;
    var opts = Object.assign({}, base);
    if (stats.gran === "year" || stats.gran === "decade") {
      var step = stats.gran === "year" ? 50 : 100;
      opts = Object.assign({}, base, {
        scales: { x: xAxis(roundYears(step)), y: yAxis() } });
      var win = onCorpus(rows, function (r) { return r.label; });
      if (win) { rows = win.rows; note("chart-period", outsideNote(win)); }
    }
    if (stats.gran === "year") { opts = withCoverage(opts, false); }
    var labels = rows.map(function (r) {
      return stats.gran === "month" ? (months[r.key] || r.label) : r.label;
    });
    charts["chart-period"] = new Chart(cPeriod, {
      type: asBar ? "bar" : "line",
      data: { labels: labels,
              datasets: [{ data: rows.map(function (r) { return r.n; }),
                           borderColor: INK, backgroundColor: asBar ? GOLD : GOLD_SOFT,
                           fill: !asBar, pointRadius: 0, tension: 0.18,
                           borderWidth: asBar ? 0 : 2 }] },
      options: opts
    });
  } else if (el("chart-period")) {
    empty("chart-period", "No dated entries in this selection.");
  }

  // ---- entries by month ---------------------------------------------------
  var cMonth = ctx("chart-month");
  if (cMonth && has(stats.per_month)) {
    charts["chart-month"] = new Chart(cMonth, {
      type: "bar",
      data: { labels: stats.per_month.map(function (r) { return months[r.month] || r.month; }),
              datasets: [{ data: stats.per_month.map(function (r) { return r.n; }),
                           backgroundColor: INK }] },
      options: Object.assign({}, base, {
        scales: { x: xAxis({ ticks: { color: MUTED, maxRotation: 0, autoSkip: false } }),
                  y: yAxis() } })
    });
  } else if (el("chart-month")) {
    empty("chart-month", "No entries in this selection carry a month.");
  }

  // ---- top feast days -----------------------------------------------------
  // Horizontal bars: the labels are phrases ("the morrow of St Martin"), and a
  // phrase set at 45 degrees under a bar is not a label, it is a decoration.
  var cFeast = ctx("chart-feast");
  if (cFeast && has(stats.top_feasts)) {
    charts["chart-feast"] = new Chart(cFeast, {
      type: "bar",
      data: { labels: stats.top_feasts.map(function (r) { return r.feast; }),
              datasets: [{ data: stats.top_feasts.map(function (r) { return r.n; }),
                           backgroundColor: GOLD, borderColor: INK, borderWidth: 1 }] },
      options: Object.assign({}, base, { indexAxis: "y",
        scales: { x: yAxis(), y: { ticks: { color: INK, autoSkip: false } } } })
    });
  } else if (el("chart-feast")) {
    empty("chart-feast", "No entries in this selection are dated by a feast. "
      + "Feast dating is recorded where the printed calendar gives it.");
  }

  // ---- acts by type -------------------------------------------------------
  var cActs = ctx("chart-acts");
  if (cActs && stats.items && has(stats.items.by_type)) {
    var top = stats.items.by_type.slice(0, 10);
    charts["chart-acts"] = new Chart(cActs, {
      type: "bar",
      data: { labels: top.map(function (r) { return r.label; }),
              datasets: [{ data: top.map(function (r) { return r.n; }),
                           backgroundColor: INK }] },
      options: Object.assign({}, base, { indexAxis: "y",
        scales: { x: yAxis(), y: { ticks: { color: INK, autoSkip: false } } } })
    });
  } else if (el("chart-acts")) {
    empty("chart-acts", "No acts have been segmented out of this selection yet.");
  }

  // ---- patent against close over time -------------------------------------
  // Two series on one axis: they are told apart by weight and dash, which
  // survives a monochrome printout and colour blindness, and only then by hue.
  var cRoll = ctx("chart-roll");
  if (cRoll && has(stats.roll_by_year)) {
    var years = [];
    stats.roll_by_year.forEach(function (r) { if (years.indexOf(r.year) === -1) years.push(r.year); });
    years.sort(function (a, b) { return a - b; });
    var rWin = onCorpus(years, function (y) { return y; });
    if (rWin) { years = rWin.rows; note("chart-roll", outsideNote(rWin)); }
    var series = function (roll) {
      var byY = {}; stats.roll_by_year.forEach(function (r) { if (r.roll === roll) byY[r.year] = r.n; });
      return years.map(function (y) { return byY[y] || 0; });
    };
    var rollTicks = roundYears(50);
    charts["chart-roll"] = new Chart(cRoll, {
      type: "line",
      data: { labels: years, datasets: [
        { label: "Patent", data: series("patent"), borderColor: INK,
          pointRadius: 0, tension: 0.18, borderWidth: 2 },
        { label: "Close", data: series("close"), borderColor: GOLD,
          borderDash: [6, 3], pointRadius: 0, tension: 0.18, borderWidth: 2 }] },
      options: withCoverage(
        Object.assign({}, base, {
          scales: { x: xAxis(rollTicks), y: yAxis() },
          plugins: { legend: { display: true, position: "bottom",
            labels: { color: MUTED } } } }),
        true)
    });
  } else if (el("chart-roll")) {
    empty("chart-roll", "This selection does not span both the Patent and Close rolls.");
  }

  // ---- PNG export ---------------------------------------------------------
  // Composited onto paper with a credit line: a transparent canvas PNG looks
  // broken on a dark viewer, and a chart that travels should say where it came
  // from. The credit is drawn UNDER the plate rather than across the data,
  // which is where the on-canvas watermark used to sit.
  var credit = (document.querySelector(".site-name-main") || {}).textContent
    || "Reading the Rolls";
  document.querySelectorAll("[data-dl]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var c = charts[btn.getAttribute("data-dl")];
      if (!c) return;
      var src = c.canvas;
      // The plate is copied at the canvas's own pixels, which are the screen's
      // (2 to a CSS pixel on most phones), so the credit is set in them too:
      // at a bare 12 it was 6px of a picture taken on a 2x screen (R-15).
      var k = c.currentDevicePixelRatio || window.devicePixelRatio || 1;
      var size = 14 * k, pad = 16 * k, foot = 26 * k;
      var out = document.createElement("canvas");
      out.width = src.width + pad * 2;
      out.height = src.height + pad + foot;
      var g = out.getContext("2d");
      g.fillStyle = PAPER;
      g.fillRect(0, 0, out.width, out.height);
      g.drawImage(src, pad, pad);
      g.fillStyle = MUTED;
      g.font = size + "px " + SANS;
      g.textBaseline = "middle";
      g.fillText(credit, pad, src.height + pad + foot / 2);
      g.textAlign = "right";
      g.fillText(location.host, out.width - pad, src.height + pad + foot / 2);
      var a = document.createElement("a");
      a.href = out.toDataURL("image/png");
      a.download = btn.getAttribute("data-dl") + ".png";
      a.click();
    });
  });
})();
