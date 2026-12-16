// Shared Chart.js plugin: draws dashed lines where each roll's *scanned*
// coverage starts/ends, so a year chart that dips after Patent stops (~1343)
// reads as a data boundary, not as history. Registered globally; a chart opts
// in with options.plugins.coverageMarks = { starts: bool } (or {coverage:{…}}).
// Coverage falls back to window.PRV_COVERAGE (injected on every page).
(function () {
  "use strict";
  if (typeof Chart === "undefined" || !Chart.register) return;

  // Global hover default: time-series points are drawn with pointRadius 0, so
  // the stock "intersect" tooltip only fires on an invisible point. Index mode
  // (no intersect) fires anywhere along the x-axis and the tooltip title is the
  // label, so hovering a spike on any chart always names its year.
  Chart.defaults.interaction = { mode: "index", intersect: false };

  var ROLL_NAMES = { patent: "Patent", close: "Close" };
  var P = window.RollsPalette;
  // One face on every plate. charts.js set this for /viz and /topic alone, so
  // a chart built by hand on /county or /king was drawn in Chart.js's Helvetica.
  Chart.defaults.font.family = P.sans;
  // And one floor (R-15): no text below 14px, on a canvas as in the page. It
  // was 12, and legends asked for 11 and the war bands 9; a plate is read at
  // the same distance as the caption under it.
  Chart.defaults.font.size = 14;
  // And no word on its side, the axis's included: Chart.js turns a year axis
  // up to 50 degrees when its labels crowd, which the house style forbids and
  // which, at 14px on a phone, took 45px of a 272px plate. charts.js already
  // asked this of /viz and /topic; the plates built by hand now take it too,
  // and autoSkip thins the years instead. A year can be thinned, and a word
  // cannot: an axis of words lies on its side (indexAxis: "y") with autoSkip
  // off, or Chart.js drops names and says nothing. It did, on /kings.
  Chart.defaults.scale.ticks.maxRotation = 0;
  // And one ink. Chart text, gridlines and an unstyled series took Chart.js's
  // own greys, #666 and black at 10%, on every page but /viz and /topic.
  Chart.defaults.color = P.muted;
  Chart.defaults.borderColor = P.inkSoft;
  Chart.defaults.backgroundColor = P.inkSoft;
  // The tooltip is drawn on the canvas too, in black and pure white (R-11).
  var tip = Chart.defaults.plugins.tooltip;
  tip.backgroundColor = P.ink;
  tip.titleColor = tip.bodyColor = tip.footerColor = P.surface;
  tip.multiKeyBackground = P.surface;
  // And nothing animates on load (R-86): a plate that draws itself in over
  // most of a second shows a reader the argument last. charts.js turned this
  // off only under reduced motion, and only for its own charts.
  Chart.defaults.animation = false;
  // A pie and a doughnut carry an animation of their own (animateRotate) in
  // Chart.overrides, which outranks the default, so the itinerary's pie still
  // spun in. Named here so every chart type takes the same answer.
  ["doughnut", "pie", "polarArea", "radar"].forEach(function (t) {
    if (Chart.overrides && Chart.overrides[t]) Chart.overrides[t].animation = false;
  });
  var INK = P.inkBlack, GOLD = P.accent, MUTED = P.muted;
  // THE SHELF THE LABELS STAND ON. Two lines of them, and only a plate that
  // carries them pays for it. charts.js reserved this for its own charts, and
  // /county, /king, /kings and /itinerary, which build theirs by hand, reserved
  // nothing, so the top of every label was cut off by the edge of the canvas.
  // A line is the 14px face and its leading; the shelf is two of them and
  // the gap to the plot.
  var LINE = 17, SHELF = 2 * LINE + 4;
  var plugin = {
    id: "coverageMarks",
    beforeInit: function (chart) {
      var o = chart.config.options || {};
      if (!o.plugins || !o.plugins.coverageMarks) return;
      var layout = o.layout = o.layout || {};
      var p = (typeof layout.padding === "object" && layout.padding) || {};
      layout.padding = Object.assign({}, p, { top: Math.max(p.top || 0, SHELF) });
      // THE SHELF IS DIRECTLY ABOVE THE PLOT, AND NOTHING ELSE MAY STAND ON
      // IT. The labels are set upward from the top of the chart area, and a
      // legend at the top (Chart.js's default) is laid out between the
      // padding and the plot, so it stood exactly where they print: on
      // /itinerary "Close ends 1395" was set over "Liberate Rolls". A plate
      // that carries the marks puts its legend at the foot instead. Copied,
      // not edited, because a legend's options are often shared with a chart
      // that carries no marks (itinerary.js's BASE_OPTS).
      var lg = o.plugins.legend || {};
      if (lg.display !== false && (lg.position || "top") === "top") {
        o.plugins = Object.assign({}, o.plugins,
          { legend: Object.assign({}, lg, { position: "bottom" }) });
      }
    },
    afterDatasetsDraw: function (chart, _a, opts) {
      // NOT ENABLED HERE, asked of the chart's own options. `opts` cannot
      // say: Chart.js resolves a registered plugin's options to {} for a
      // chart that never named it, so `if (!opts)` never returned, and every
      // year chart drew the marks, with no shelf reserved for them, on the
      // line of its legend (the wartime plate on /itinerary, 2026-11-02).
      var own = chart.config.options && chart.config.options.plugins;
      if (!own || !own.coverageMarks) return;
      var coverage = opts.coverage || window.PRV_COVERAGE;
      if (!coverage) return;
      var xs = chart.scales.x, area = chart.chartArea, g = chart.ctx;
      if (!xs || !area) return;
      var labels = (chart.data.labels || []).map(String);
      function xForYear(y) {
        var i = labels.indexOf(String(y));
        if (i >= 0) return xs.getPixelForValue(i);
        var best = -1, bd = 1e9;          // nearest numeric label fallback
        labels.forEach(function (l, idx) {
          var n = parseInt(l, 10);
          if (!isNaN(n) && Math.abs(n - y) < bd) { bd = Math.abs(n - y); best = idx; }
        });
        // only fall back when the year sits within the plotted range
        return (best >= 0 && bd <= 12) ? xs.getPixelForValue(best) : null;
      }
      // A boundary annotation: a hairline rule down the plate and a label along
      // the top of it, printed the right way up.
      //
      // These labels used to be turned on their side, which is the one thing the
      // house style forbids outright, and rotating them did not even buy space:
      // a 90 degree label needs its width in PLOT HEIGHT, so on a short plate it
      // ran down over the data it was meant to qualify and then had to be
      // clamped. Set horizontally in the top padding the chart already reserves,
      // it costs no plot at all. The only real constraint is the right-hand
      // edge, so a label that would overrun hangs to the left of its rule
      // instead, which is what a compositor would do.
      // Labels are stacked only where they would otherwise collide. Each line
      // remembers what has been set on it, and a new label takes the lowest line
      // with room, so two boundaries a century apart share one line instead of
      // being stepped for no reason.
      var lines = [];
      function freeLine(x0, x1) {
        for (var i = 0; i < lines.length; i += 1) {
          var clash = lines[i].some(function (r) {
            return x0 < r[1] + 6 && x1 + 6 > r[0];
          });
          if (!clash) { lines[i].push([x0, x1]); return i; }
        }
        lines.push([[x0, x1]]);
        return lines.length - 1;
      }
      function mark(x, color, text) {
        if (x == null) return;
        g.save();
        g.strokeStyle = color; g.globalAlpha = 0.45; g.lineWidth = 1;
        g.setLineDash([3, 3]);
        g.beginPath(); g.moveTo(x, area.top); g.lineTo(x, area.bottom); g.stroke();
        g.setLineDash([]); g.globalAlpha = 1;
        g.font = Chart.defaults.font.size + "px " + Chart.defaults.font.family;
        var w = g.measureText(text).width;
        // Hang left of the rule when there is not room to the right of it.
        var right = (x + 4 + w > area.right);
        var x0 = right ? x - 4 - w : x + 4;
        // Upward into the padding, never down into the drawing.
        var ty = area.top - 4 - freeLine(x0, x0 + w) * LINE;
        g.globalAlpha = 0.88;
        g.fillStyle = P.surface;
        g.fillRect(x0 - 1, ty - LINE + 4, w + 2, LINE);
        g.globalAlpha = 1;
        g.fillStyle = color;
        g.textAlign = "left";
        g.textBaseline = "alphabetic";
        g.fillText(text, x0, ty);
        g.restore();
      }
      // Only the two great Chancery series are marked. The corpus carries six,
      // and marking all of them put up to twelve dashed rules and twelve
      // rotated labels on one plate, which buried the data they were meant to
      // qualify. Patent and Close are the ones the captions name and the ones
      // whose ends actually explain a cliff in the counts; the rest are stated
      // in prose on /coverage, where there is room to state them properly.
      ["patent", "close"].forEach(function (roll) {
        var cv = coverage[roll];
        if (!cv) return;
        var name = ROLL_NAMES[roll] || roll;
        var color = roll === "close" ? GOLD : INK;
        if (cv.max != null) mark(xForYear(cv.max), color, name + " ends " + cv.max);
        if (opts.starts && cv.min != null)
          mark(xForYear(cv.min), color, name + " begins " + cv.min);
      });
    }
  };
  Chart.register(plugin);
})();
