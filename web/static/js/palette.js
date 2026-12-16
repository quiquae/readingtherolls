// The drawn palette, read from the stylesheet rather than copied from it.
//
// Charts, maps and network graphs paint onto canvas and SVG, which inherit
// nothing from CSS, so each of seven files kept its own copy of the colours.
// The copies went stale: long after the site had left the gold palette, every
// chart on it was still drawing #D4AF37. This reads the same custom properties
// the page is painted with, so changing a token in site.css moves the drawings
// with it and there is one palette on the site, not eight.
//
// It held for the charts and not for the maps. On 2026-11-01 the scripts still
// named 54 colours of their own and the county page's inline script 10 more,
// and /map's key drew a religious house as a vermilion square (`.dot-relig`,
// var(--accent)) over a map that painted every one purple. The old hues now
// map by ROLE, and nothing else on the site is chromatic (R-02):
//
//   the record itself, a line or a point     ink
//   a second series, water, a place          link (ink-blue)
//   the current state, a mark, a focus       accent (vermilion)
//   context under the record (roads, trails) ruleStrong, muted
//   the ring round a point                   surface (R-11: never pure white)
//   an estimate, not a record                inferred (the evidence language)
//
// The hex beside each name is a fallback for a page whose stylesheet did not
// load, and web/tests/test_no_script_names_a_colour.py holds it to the token
// it stands for. This file is the only script allowed to name a colour.
window.RollsPalette = (function () {
  "use strict";
  var css = window.getComputedStyle(document.documentElement);

  function tok(name, fallback) {
    var v = css.getPropertyValue(name);
    return (v && v.trim()) || fallback;
  }

  function rgb(hex) {
    var h = String(hex).trim().replace("#", "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    if (h.length !== 6) return null;
    var n = parseInt(h, 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  // #rgb or #rrggbb to "rgba(r,g,b,a)", for the washes under a line.
  function soft(hex, alpha) {
    var c = rgb(hex);
    if (!c) return hex;
    return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + alpha + ")";
  }

  // The colour t of the way from a to b, so a sequential scale is drawn
  // between two tokens instead of being a list of hexes nobody can audit.
  function mix(a, b, t) {
    var x = rgb(a), y = rgb(b);
    if (!x || !y) return a;
    var out = "#";
    for (var i = 0; i < 3; i++) {
      var v = Math.round(x[i] + (y[i] - x[i]) * t);
      out += (v < 16 ? "0" : "") + v.toString(16);
    }
    return out;
  }

  // n steps from a to b, both ends included.
  function ramp(a, b, n) {
    var out = [];
    for (var i = 0; i < n; i++) out.push(mix(a, b, n > 1 ? i / (n - 1) : 0));
    return out;
  }

  var ink = tok("--ink", "#191512");
  var accent = tok("--accent", "#D12B1D");
  var muted = tok("--ink-muted", "#6E645A");
  var link = tok("--link", "#2A4C9B");
  var ruleStrong = tok("--rule-strong", "#918470");
  var paper = tok("--paper", "#FCFBF8");

  // n colours for the parts of one whole, in rank order. Neighbours
  // alternate between the ink and the ink-blue, each stepping toward its
  // light end (the strong rule; the ink-blue at half strength), so thirteen
  // parts need no third hue (R-02) and no two neighbours look alike. One
  // ramp of thirteen was tried first: its first four legend swatches,
  // Westminster to Avignon, could not be told apart.
  function series(n) {
    var a = ramp(ink, ruleStrong, Math.ceil(n / 2)),
        b = ramp(link, mix(link, paper, 0.5), Math.max(1, Math.floor(n / 2)));
    var out = [];
    for (var i = 0; i < n; i++) out.push(i % 2 ? b[(i - 1) / 2] : a[i / 2]);
    return out;
  }

  return {
    ink: ink,
    inkBlack: ink,
    accent: accent,
    accentDark: accent,
    muted: muted,
    link: link,
    rule: tok("--rule", "#E6E0D4"),
    ruleStrong: ruleStrong,
    sunk: tok("--paper-sunk", "#F4F0E7"),
    surface: paper,
    canvas: paper,
    red: tok("--evidence-uncertain", "#8A1C1C"),
    inferred: tok("--evidence-inferred", "#8A6100"),
    soft: soft,
    mix: mix,
    ramp: ramp,
    series: series,
    inkSoft: soft(ink, 0.10),
    accentSoft: soft(accent, 0.18),
    // The bottom of a heat scale: the accent at no strength, so the ramp
    // fades into the map instead of through a black fringe.
    clear: soft(accent, 0),
    // The name is older than the rule: the site has one family (DESIGN-RULES
    // §19, 2026-09-09), and a canvas draws in it like everything else.
    sans: tok("--font-ui", "Georgia, serif")
  };
})();
