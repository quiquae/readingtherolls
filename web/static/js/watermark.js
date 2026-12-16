// Watermark every chart canvas so screenshots stay attributed.
// Registered globally; must load after chart.umd.js and before any chart is
// created (script order in the templates guarantees both).
//
// It used to be drawn inside chartArea, at the bottom right, which put the
// credit line ON TOP OF the data: on the entries-per-year plate it sat across
// the fifteenth century. It now sits below the plot in the canvas margin
// reserved for it, and it is faint enough to read as a printer's imprint rather
// than as a label on the chart. The margin is reserved HERE, by beforeInit:
// charts.js reserved it for its own charts, and those built by hand on /county,
// /king, /kings and /itinerary had none, so the imprint printed over the last
// label of the x-axis.
(function () {
  "use strict";
  if (typeof Chart === "undefined") return;
  var siteEl = document.querySelector(".site-name-main");
  var TEXT = "readingtherolls";
  // 14px, the floor every other word on the site keeps (R-15); it was 10, and
  // the margin it sits in grows with it.
  var SIZE = 14, MARGIN = SIZE + 4;
  Chart.register({
    id: "rollsWatermark",
    beforeInit: function (chart) {
      var o = chart.config.options;
      if (!o) return;
      var layout = o.layout = o.layout || {};
      var p = (typeof layout.padding === "object" && layout.padding) || {};
      layout.padding = Object.assign({}, p, { bottom: Math.max(p.bottom || 0, MARGIN) });
    },
    afterDraw: function (chart) {
      var ctx = chart.ctx, area = chart.chartArea;
      if (!ctx || !area) return;
      // Small plates (sparklines, the trace charts on person pages) have no
      // room for an imprint and are not what anyone screenshots.
      if (area.bottom - area.top < 90 || chart.width < 260) return;
      ctx.save();
      ctx.font = SIZE + "px " + window.RollsPalette.sans;
      ctx.fillStyle = window.RollsPalette.soft(window.RollsPalette.ink, 0.38);
      ctx.textAlign = "right";
      ctx.textBaseline = "bottom";
      ctx.fillText(TEXT, chart.width - 2, chart.height - 1);
      ctx.restore();
    }
  });
})();
