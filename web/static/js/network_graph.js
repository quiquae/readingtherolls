// Interactive location network on Cytoscape.js (vendored). The focus place and
// its strongest movement neighbours; tap a node to pull in its own connections
// (the web grows), double-tap to open a place, scroll to zoom, drag to pan or
// rearrange. A companion bar chart ranks the busiest seats.
(function () {
  "use strict";
  var cyEl = document.getElementById("net-cy");
  var optsEl = document.getElementById("net-opts");
  if (!cyEl || !optsEl || typeof fetch === "undefined") return;
  if (typeof cytoscape === "undefined") {
    cyEl.innerHTML = '<p class="muted" style="padding:1rem">Network needs JavaScript.</p>';
    return;
  }
  var head = document.getElementById("net-head");
  var input = document.getElementById("net-place");
  var opts = [], focus0 = "";
  try { opts = JSON.parse(optsEl.textContent || "[]"); } catch (e) {}
  try { focus0 = JSON.parse(document.getElementById("net-focus0").textContent || "\"\""); } catch (e) {}

  var nameToSlug = {}, dl = document.getElementById("net-place-list");
  opts.forEach(function (o) {
    nameToSlug[o.name.toLowerCase()] = o.slug;
    if (dl) { var op = document.createElement("option"); op.value = o.name; dl.appendChild(op); }
  });
  function resolve(v) {
    v = (v || "").trim().toLowerCase();
    if (!v) return null;
    if (nameToSlug[v]) return nameToSlug[v];
    for (var k in nameToSlug) { if (k.indexOf(v) === 0) return nameToSlug[k]; }
    return null;
  }
  function sizeFor(total) {
    return Math.max(12, Math.min(40, 10 + 18 * Math.sqrt((total || 1) / 300)));
  }

  // minimal palette: the accent for the focus, warm neutrals for the rest.
  // An edge sits three tenths of the way from the rule to the strong rule,
  // which is where its old literal stood; a node is the strong rule, the
  // lightest grey that clears 3:1 against the paper (WCAG 1.4.11).
  var P = window.RollsPalette, INK = P.ink, RED = P.accent, NODE = P.ruleStrong,
      EDGE = P.mix(P.rule, P.ruleStrong, 0.3), MUTE = P.muted, PAPER = P.surface;
  // match the site's actual sans stack (so canvas labels don't fall back to
  // Cytoscape's default Helvetica, which looked off against the rest of the site)
  var FONT = (document.body && getComputedStyle(document.body).fontFamily)
             || "Georgia, serif";
  // A WORD IS SET AT 14PX OR NOT AT ALL (R-15). Cytoscape sizes a label in the
  // graph's own units and draws it at that size times the zoom, so a name was
  // 10 units: 8.4px at the zoom /network opened at on a desktop, and 3.8px on
  // a phone, where it was hidden, so a phone showed 15 dots and no names. Now
  // a name is 14 units, the layout spaces for it at that size
  // (nodeDimensionsIncludeLabels), and frame() never opens the web zoomed out
  // past READ, so the first view always carries its names. A reader who asks
  // for the whole web (Fit, or a pinch) can still have it, as dots.
  //
  // `min-zoomed-font-size` cannot keep that floor: it compares a label's size
  // with the zoom times the pixel ratio rounded UP to a power of two. Asked in
  // Chrome on 2026-11-03, the journey counts (8 units, "min 14") were drawn
  // at 8.8px from zoom 1.1, and the names (10 units, min 6) at 5.1px at zoom
  // 0.51. So legible() asks the zoom itself, every time it changes.
  var FLOOR = 14, NAME = 14, COUNT = 8, READ = FLOOR / NAME;

  var cy = cytoscape({
    container: cyEl,
    minZoom: 0.25, maxZoom: 4, wheelSensitivity: 0.3,
    pixelRatio: window.devicePixelRatio || 1,
    style: [
      { selector: "node", style: {
        "background-color": "data(color)",
        "width": "data(size)", "height": "data(size)",
        "border-width": 1.5, "border-color": PAPER, "border-opacity": 1,
        "label": "data(label)", "text-wrap": "wrap", "line-height": 1.2,
        "font-family": FONT,
        "font-size": NAME, "font-weight": 500, "color": INK,
        "text-valign": "bottom", "text-halign": "center", "text-margin-y": 3,
        "text-outline-color": PAPER, "text-outline-width": 2.2,
        "transition-property": "border-color background-color opacity",
        "transition-duration": "0.15s" } },
      { selector: "node[role = 'focus']", style: {
        "border-color": RED, "border-width": 2,
        "font-weight": 600, "color": RED, "z-index": 30 } },
      { selector: "node.hl", style: {
        "border-color": RED, "border-width": 2, "z-index": 20 } },
      { selector: "node.faded", style: { "opacity": 0.2 } },
      { selector: "node.unnamed", style: { "text-opacity": 0 } },
      // thin neutral edges; the journey count rides on each edge and surfaces as
      // you zoom in, from 14px on screen (legible()), so the graph stays
      // readable when out. It is set level, not turned along its edge
      // ("autorotate" set every count at its edge's angle, the one way the
      // house style forbids setting a word).
      { selector: "edge", style: {
        "width": "data(w)", "line-color": EDGE, "opacity": 0.75,
        "curve-style": "bezier",
        "label": "data(n)", "font-family": FONT, "font-size": COUNT, "color": MUTE,
        "text-outline-color": PAPER, "text-outline-width": 1.6 } },
      { selector: "edge.hl", style: {
        "line-color": INK, "opacity": 0.9, "color": INK, "width": "data(wh)", "z-index": 10 } },
      { selector: "edge.faded", style: { "opacity": 0.05, "text-opacity": 0 } },
      { selector: "edge.uncounted", style: { "text-opacity": 0 } }
    ]
  });
  // Every word on the graph, shown only where it is drawn at the floor or more.
  function legible() {
    var z = cy.zoom();
    cy.batch(function () {
      cy.nodes().toggleClass("unnamed", NAME * z < FLOOR);
      cy.edges().toggleClass("uncounted", COUNT * z < FLOOR);
    });
  }
  cy.on("zoom", legible);

  // NOTHING MOVES ON LOAD (R-86). The first layout is set where it lands: the
  // graph used to ease every node into place over 550ms each time the page
  // opened, which shows a reader the drawing before the argument. Only a
  // layout the reader asked for, by pulling in a place, eases there
  // (animate:"end" computes it off-screen and moves once, not the physics on
  // screen), and not even that for a reader who has asked for less motion.
  var STILL = !!(window.matchMedia
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var LAYOUT = { name: "cose", animate: false, animationDuration: 550,
    animationEasing: "ease-in-out",
    nodeRepulsion: function () { return 9000; }, idealEdgeLength: function () { return 95; },
    edgeElasticity: function () { return 90; }, gravity: 0.35, numIter: 1000,
    padding: 40, fit: false, randomize: false, nodeDimensionsIncludeLabels: true };
  var MOVE = STILL ? 0 : 300;

  var focusSlug = null, lastFocus = null, lastNeighbours = [], laidOut = false;
  function relayout() {
    var eased = laidOut && !STILL;
    laidOut = true;
    var run = cy.layout(Object.assign({}, LAYOUT, { animate: eased ? "end" : false }));
    run.one("layoutstop", function () { frame(eased); });
    run.run();
  }
  // The view a layout opens at: the whole web where it fits at a zoom its names
  // can be read at, and otherwise the place in focus at READ, the rest a drag
  // away. `fit: true` would zoom out as far as the web needs and lose the names.
  function frame(eased) {
    var vp = cy.getFitViewport(cy.elements(), LAYOUT.padding);
    if (!vp) return;
    if (vp.zoom < READ) {
      var f = cy.getElementById(focusSlug);
      var at = f.nonempty() ? f.position() : { x: 0, y: 0 };
      vp = { zoom: READ, pan: { x: cy.width() / 2 - at.x * READ,
                                y: cy.height() / 2 - at.y * READ } };
    }
    if (eased) cy.animate({ zoom: vp.zoom, pan: vp.pan }, { duration: MOVE });
    else cy.viewport({ zoom: vp.zoom, pan: vp.pan });
    legible();
  }
  function netMode() {
    var t = document.getElementById("net-adjust");
    return t && t.checked ? "adjusted" : "raw";
  }

  function setHead(f) {
    if (!head) return;
    head.innerHTML = "";
    var s = document.createElement("strong"); s.textContent = f.name; head.appendChild(s);
    head.appendChild(document.createTextNode(
      ", " + f.total.toLocaleString("en-GB") + " recorded move" + (f.total === 1 ? "" : "s") + ", "));
    var a = document.createElement("a"); a.href = "/place/" + f.slug;
    a.textContent = "open place page →"; head.appendChild(a);
    head.appendChild(document.createTextNode(
      "  (click a place to centre it, click the centre again to open its page)"));
  }

  // each node is numbered by its OWN total moves (place importance), looked up
  // from the place list, so the figure is stable however you reach the node
  var totalBySlug = {};
  opts.forEach(function (o) { totalBySlug[o.slug] = o.total; });
  function nodeTotal(slug, fallback) {
    return totalBySlug[slug] != null ? totalBySlug[slug] : (fallback || 0);
  }
  function fmtLabel(name, total) { return name + "\n" + (total || 0).toLocaleString(); }

  function upsertNode(slug, name, total, role) {
    var t = nodeTotal(slug, total);
    var n = cy.getElementById(slug);
    var color = role === "focus" ? RED : NODE;
    if (n.nonempty()) {
      if (role) n.data("role", role);
      n.data("color", color);
      return n;
    }
    return cy.add({ group: "nodes", data: { id: slug, name: name,
      label: fmtLabel(name, t), total: t, size: sizeFor(t),
      color: color, role: role || "leaf" } });
  }
  function upsertEdge(a, b, n, adjFrac) {
    var id = a < b ? a + "~" + b : b + "~" + a;
    if (cy.getElementById(id).nonempty()) return;
    // width tracks the active measure: association share when adjusted, else
    // raw journeys. Lines stay thin either way.
    var w = adjFrac != null ? Math.max(0.6, Math.min(3.4, 0.5 + 3 * adjFrac))
                            : Math.max(0.5, Math.min(3.2, 0.4 + (n || 1) / 45));
    cy.add({ group: "edges", data: { id: id, source: a, target: b,
      n: n || 0, w: w, wh: w + 1.4 } });
  }

  function expand(slug) {
    var mode = netMode();
    fetch("/api/place-network/" + encodeURIComponent(slug) + "?mode=" + mode)
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) { if (head) head.textContent = "No network for that place."; return; }
        var added = cy.getElementById(data.focus.slug).empty();
        // demote the old focus, promote the new
        if (focusSlug && focusSlug !== data.focus.slug) {
          var prev = cy.getElementById(focusSlug);
          if (prev.nonempty()) { prev.data("role", "expanded"); prev.data("color", NODE); }
        }
        focusSlug = data.focus.slug;
        lastFocus = data.focus; lastNeighbours = data.neighbours || [];
        var maxAdj = lastNeighbours.reduce(function (m, x) { return Math.max(m, x.adj || 0); }, 0.0001);
        upsertNode(data.focus.slug, data.focus.name, data.focus.total, "focus");
        lastNeighbours.forEach(function (nb) {
          if (cy.getElementById(nb.slug).empty()) added = true;
          upsertNode(nb.slug, nb.name, nb.n, "leaf");
          upsertEdge(data.focus.slug, nb.slug, nb.n,
                     mode === "adjusted" ? (nb.adj || 0) / maxAdj : null);
        });
        setHead(data.focus);
        if (input) input.value = data.focus.name;
        renderBars();
        legible();
        if (added) relayout(); else cy.animate({ center: { eles: cy.getElementById(focusSlug) } }, { duration: MOVE });
      });
  }
  function recenter(slug) {
    cy.elements().remove(); focusSlug = null; expand(slug);
  }

  // click a neighbour to centre the web on it; click the already-centred place
  // again to open its full page ("a Westminster page if you click Westminster").
  // By default a new focus REPLACES the graph; tick "build up the web" to keep
  // the previous places and accumulate instead.
  cy.on("tap", "node", function (e) {
    var id = e.target.id();
    if (id === focusSlug) { location.href = "/place/" + id; return; }
    var acc = document.getElementById("net-accumulate");
    if (acc && acc.checked) expand(id); else recenter(id);
  });
  // hover: highlight the node and its links, fade the rest
  cy.on("mouseover", "node", function (e) {
    var n = e.target, nhood = n.closedNeighborhood();
    cy.elements().addClass("faded");
    nhood.removeClass("faded").addClass("hl");
    cyEl.style.cursor = "pointer";
  });
  cy.on("mouseout", "node", function () {
    cy.elements().removeClass("faded hl"); cyEl.style.cursor = "";
  });

  // ---- companion bar chart: most-used seats (each bar re-focuses) ----------
  function renderBars() {
    var box = document.getElementById("net-bars"); if (!box) return;
    var title = document.getElementById("net-bars-title");
    var cap = document.getElementById("net-bars-cap");
    var adjusted = netMode() === "adjusted" && lastFocus && lastNeighbours.length;
    var rows;
    if (adjusted) {
      if (title) title.textContent = "Distinctive partners of " + lastFocus.name;
      if (cap) cap.textContent = "Ranked by association: journeys ÷ √(both"
        + " places' totals), so links strong relative to each place's overall"
        + " traffic rise above sheer volume. The figure is the journey count.";
      var maxAdj = lastNeighbours.reduce(function (m, x) { return Math.max(m, x.adj || 0); }, 0.0001);
      rows = lastNeighbours.map(function (nb) {
        return { name: nb.name, slug: nb.slug, num: nb.n,
                 pct: 100 * (nb.adj || 0) / maxAdj, top: false };
      });
    } else {
      if (title) title.textContent = "Most-used seats";
      if (cap) cap.textContent = "By recorded moves. Click a bar to focus it in the network.";
      var list = opts.slice().sort(function (a, b) { return b.total - a.total; }).slice(0, 20);
      var max = list.reduce(function (m, o) { return Math.max(m, o.total); }, 1);
      rows = list.map(function (o, i) {
        return { name: o.name, slug: o.slug, num: o.total,
                 pct: 100 * o.total / max, top: i === 0 };
      });
    }
    box.textContent = "";
    rows.forEach(function (r) {
      var row = document.createElement("button");
      row.type = "button"; row.title = "Focus " + r.name + " in the network";
      // .rank-row in site.css resets the global <button> styling so the
      // place names read normally; only the bar's length is set here.
      row.className = "rank-row";
      var lab = document.createElement("span"); lab.textContent = r.name;
      lab.className = "rank-row__name";
      var track = document.createElement("span");
      track.className = "rank-row__track";
      var fill = document.createElement("span");
      fill.className = "rank-row__fill" + (r.top ? " is-top" : "");
      fill.style.width = Math.max(2, Math.round(r.pct)) + "%";
      track.appendChild(fill);
      var n = document.createElement("span"); n.textContent = (r.num || 0).toLocaleString();
      n.className = "rank-row__n";
      row.appendChild(lab); row.appendChild(track); row.appendChild(n);
      row.addEventListener("click", function () {
        recenter(r.slug);
        if (cyEl.scrollIntoView) cyEl.scrollIntoView({ behavior: "smooth", block: "center" });
      });
      box.appendChild(row);
    });
  }
  var adjEl = document.getElementById("net-adjust");
  if (adjEl) adjEl.addEventListener("change", function () {
    if (focusSlug) recenter(focusSlug); else renderBars();
  });
  renderBars();

  // controls
  var form = document.getElementById("netjump");
  if (form && input) {
    form.addEventListener("submit", function (e) { e.preventDefault(); var s = resolve(input.value); if (s) recenter(s); });
    input.addEventListener("change", function () { var s = resolve(input.value); if (s) recenter(s); });
  }
  var resetBtn = document.getElementById("net-reset");
  if (resetBtn) resetBtn.addEventListener("click", function () { if (focusSlug) recenter(focusSlug); });
  var fitBtn = document.getElementById("net-fit");
  if (fitBtn) fitBtn.addEventListener("click", function () { cy.animate({ fit: { padding: 36 } }, { duration: MOVE }); });

  var qp = new URLSearchParams(location.search).get("focus");
  expand(qp || focus0);
})();
