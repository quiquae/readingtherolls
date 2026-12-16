/* The AALT reader: one roll, moved through a membrane at a time.
   Reads the roll's map from #aalt-data, draws the frame, the ruler and the
   position line, and talks back only to /aalt/api/*. Paints with classes. */
(function () {
  "use strict";
  var dataEl = document.getElementById("aalt-data");
  if (!dataEl) return;
  var D = JSON.parse(dataEl.textContent);
  var $ = function (id) { return document.getElementById(id); };
  var view = $("aalt-view"), img = $("aalt-img"), loading = $("aalt-loading");
  var state = { side: D.side, frame: D.frame };
  var held = {}, heldOrder = [];
  var Z = { s: 1, x: 0, y: 0, w: 0, h: 0, fit: 1 };
  var CERT = { exact: "exact", proposed: "proposed", estimated: "estimated" };

  // ---- the map ------------------------------------------------------------
  function index() {
    Object.keys(D.sides).forEach(function (k) {
      D.sides[k].map.runs.forEach(function (run) {
        run.membranes.forEach(function (m) { m.i = run.frames.indexOf(m.start); });
      });
    });
  }
  function side(k) { return D.sides[k || state.side]; }

  function locate(k, frame) {
    var runs = side(k).map.runs;
    for (var r = 0; r < runs.length; r++) {
      var run = runs[r], i = run.frames.indexOf(frame);
      if (i < 0) continue;
      var cur = null;
      if (run.numbered) {
        for (var j = 0; j < run.membranes.length && run.membranes[j].i <= i; j++) {
          cur = run.membranes[j];
        }
      }
      return { run: run, r: r, m: cur, j: cur ? run.membranes.indexOf(cur) : -1 };
    }
    return null;
  }

  function cite(k, loc) {
    if (!loc) return D.roll;
    if (k === "x") return D.roll;
    if (!loc.m) return D.roll + ", " + (loc.run.section || "before m. 1");
    var sec = loc.run.section ? loc.run.section + " " : "";
    return D.roll + ", " + sec + "m. " + loc.m.n + (k === "d" ? "d" : "");
  }
  function certainty(loc) { return loc && loc.m ? CERT[loc.m.certainty] || "estimated" : null; }
  function copyText() {
    var loc = locate(state.side, state.frame), c = certainty(loc);
    var tail = state.side === "x" ? "; fronts and dorses not separated on AALT"
      : !c ? "; no membrane number" : c === "exact" ? "" : "; membrane " + c;
    return cite(state.side, loc) + " (AALT " + state.frame + tail + ")";
  }

  // ---- the viewer -----------------------------------------------------------
  function apply() {
    img.style.transform = "translate(" + Z.x + "px," + Z.y + "px) scale(" + Z.s + ")";
  }
  function fit() {
    if (!Z.w) return;
    var vw = view.clientWidth, vh = view.clientHeight;
    Z.s = Z.fit = Math.min(vw / Z.w, vh / Z.h);
    Z.x = (vw - Z.w * Z.s) / 2;
    Z.y = (vh - Z.h * Z.s) / 2;
    apply();
  }
  function zoomAt(f, cx, cy) {
    var ns = Math.max(Z.fit * 0.5, Math.min(Z.s * f, 8));
    f = ns / Z.s;
    Z.x = cx - (cx - Z.x) * f;
    Z.y = cy - (cy - Z.y) * f;
    Z.s = ns;
    apply();
  }
  function zoomCentre(f) { zoomAt(f, view.clientWidth / 2, view.clientHeight / 2); }
  function tone() {
    img.style.filter = "brightness(" + $("aalt-bright").value / 100 + ") contrast(" +
      $("aalt-contrast").value / 100 + ")";
  }

  view.addEventListener("wheel", function (e) {
    e.preventDefault();
    var r = view.getBoundingClientRect();
    zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  view.addEventListener("dblclick", function (e) {
    var r = view.getBoundingClientRect();
    zoomAt(2, e.clientX - r.left, e.clientY - r.top);
  });
  var pts = {};
  function spread() {
    var p = Object.keys(pts).map(function (k) { return pts[k]; });
    return p.length < 2 ? null : {
      d: Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y),
      x: (p[0].x + p[1].x) / 2, y: (p[0].y + p[1].y) / 2 };
  }
  view.addEventListener("pointerdown", function (e) {
    view.setPointerCapture(e.pointerId);
    var r = view.getBoundingClientRect();
    pts[e.pointerId] = { x: e.clientX - r.left, y: e.clientY - r.top };
    view.classList.add("dragging");
  });
  view.addEventListener("pointermove", function (e) {
    if (!pts[e.pointerId]) return;
    var r = view.getBoundingClientRect(), before = spread();
    var p = pts[e.pointerId], nx = e.clientX - r.left, ny = e.clientY - r.top;
    if (!before) { Z.x += nx - p.x; Z.y += ny - p.y; }
    p.x = nx; p.y = ny;
    var after = spread();
    if (before && after && before.d > 0) zoomAt(after.d / before.d, after.x, after.y);
    apply();
  });
  function lift(e) {
    delete pts[e.pointerId];
    if (!Object.keys(pts).length) view.classList.remove("dragging");
  }
  view.addEventListener("pointerup", lift);
  view.addEventListener("pointercancel", lift);
  window.addEventListener("resize", fit);

  // ---- frames -----------------------------------------------------------------
  function url(k, frame) {
    return "/aalt/img/" + D.series + "/" + D.piece + "/" + k + "/" + encodeURIComponent(frame);
  }
  function hold(u) {
    // The images are private, no-store: the browser keeps none, so this does.
    if (held[u]) return held[u];
    var im = new Image();
    im.alt = "";
    im.draggable = false;
    im.src = u;
    held[u] = im;
    heldOrder.push(u);
    while (heldOrder.length > 8) {
      var old = heldOrder.shift();
      if (held[old] !== img) delete held[old];
    }
    return im;
  }
  function prefetch() {
    var fr = side().frames, i = fr.indexOf(state.frame);
    if (i + 1 < fr.length) hold(url(state.side, fr[i + 1]));
    var other = flipTarget();
    if (other) hold(url(other.side, other.frame));
  }
  // The browser's history is the trail: a new membrane is a new entry, a
  // frame within the same membrane replaces the current one.
  var lastPlace = null;
  function remember(k, frame, how) {
    var place = cite(k, locate(k, frame)) + "|" + k;
    var here = "/aalt/r/" + D.series + "/" + D.piece + "?side=" + k + "&frame=" + encodeURIComponent(frame);
    if (how === "push" && lastPlace !== null && place !== lastPlace) {
      history.pushState({ side: k, frame: frame }, "", here);
    } else if (how !== "none") {
      history.replaceState({ side: k, frame: frame }, "", here);
    }
    lastPlace = place;
  }
  window.addEventListener("popstate", function (e) {
    var s = e.state || {};
    if (s.side && s.frame && D.sides[s.side]) show(s.side, s.frame, false, "none");
  });

  function show(k, frame, keepZoom, how) {
    state.side = k;
    state.frame = frame;
    var u = url(k, frame), im = hold(u);
    loading.hidden = false;
    loading.textContent = "Loading the frame from AALT…";
    var ready = function () {
      if (state.frame !== frame || state.side !== k) return;
      im.id = "aalt-img";
      im.style.filter = img.style.filter;
      if (im !== img) { view.replaceChild(im, img); img = im; }
      Z.w = im.naturalWidth;
      Z.h = im.naturalHeight;
      loading.hidden = true;
      if (keepZoom) apply(); else fit();
      prefetch();
    };
    if (im.complete && im.naturalWidth) ready();
    else {
      im.onload = ready;
      im.onerror = function () {
        if (state.frame === frame) loading.textContent = "AALT did not send this frame. Try again, or open it on AALT.";
      };
    }
    render();
    remember(k, frame, how || "push");
  }

  // ---- moving -------------------------------------------------------------------
  function step(n) {
    var fr = side().frames, i = fr.indexOf(state.frame) + n;
    if (i >= 0 && i < fr.length) show(state.side, fr[i], true);
  }
  function membrane(n) {
    var loc = locate(state.side, state.frame), runs = side().map.runs;
    if (!loc) return;
    if (loc.m) {
      var startHere = loc.m.start === state.frame;
      if (n < 0 && !startHere) return show(state.side, loc.m.start);
      var next = loc.run.membranes[loc.j + n];
      if (next) return show(state.side, next.start);
    }
    var r = loc.r + n;
    if (r >= 0 && r < runs.length && runs[r].frames.length) {
      var run = runs[r];
      if (n < 0 && run.membranes.length) return show(state.side, run.membranes[run.membranes.length - 1].start);
      show(state.side, run.frames[0]);
    }
  }
  function flipTarget() {
    if (state.side === "x") return null;
    var k = state.side === "f" ? "d" : "f";
    if (!D.sides[k]) return null;
    var loc = locate(state.side, state.frame), runs = D.sides[k].map.runs;
    if (loc && loc.m) {
      for (var r = 0; r < runs.length; r++) {
        if (runs[r].section !== loc.run.section) continue;
        for (var j = 0; j < runs[r].membranes.length; j++) {
          if (runs[r].membranes[j].n === loc.m.n) return { side: k, frame: runs[r].membranes[j].start };
        }
      }
    }
    if (loc) {
      for (var q = 0; q < runs.length; q++) {
        if (runs[q].section === loc.run.section && runs[q].frames.length) return { side: k, frame: runs[q].frames[0] };
      }
    }
    return D.sides[k].frames.length ? { side: k, frame: D.sides[k].frames[0] } : null;
  }
  function flip() {
    var t = flipTarget();
    if (t) show(t.side, t.frame);
  }

  // ---- drawing the page -------------------------------------------------------------
  function node(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function render() {
    var loc = locate(state.side, state.frame), c = certainty(loc), pos = $("aalt-pos");
    pos.textContent = "";
    pos.appendChild(document.createTextNode(cite(state.side, loc) + " (AALT " + state.frame + ") "));
    if (c) pos.appendChild(node("span", "aalt-c-" + c, c));
    else if (state.side === "x") pos.appendChild(node("span", "aalt-c-estimated", "fronts and dorses not separated"));
    else pos.appendChild(node("span", "aalt-c-estimated", "no membrane number"));
    $("aalt-out").href = D.sides[state.side].aalt_folder + state.frame + ".htm";
    $("aalt-flip").disabled = !flipTarget();
    ruler(loc);
    strip(loc);
    confirmBox(loc);
    facts();
  }

  function ruler(loc) {
    var box = $("aalt-ruler"), frag = document.createDocumentFragment();
    box.textContent = "";
    side().map.runs.forEach(function (run) {
      if (!run.numbered || !run.membranes.length) {
        if (!run.frames.length) return;
        var b = node("button", "aalt-band" + (loc && loc.run === run ? " cur" : ""),
          run.section || (state.side === "x" ? "frames" : "before m. 1"));
        b.type = "button";
        b.title = (run.section || "Frames") + ": " + run.frames.length + " frames, no membrane numbers";
        b.addEventListener("click", function () { show(state.side, run.frames[0]); });
        frag.appendChild(b);
        return;
      }
      if (run.section) {
        var label = node("button", "aalt-band" + (loc && loc.run === run ? " cur" : ""), run.section);
        label.type = "button";
        label.title = run.section + " section, numbered from m. 1";
        label.addEventListener("click", function () { show(state.side, run.membranes[0].start); });
        frag.appendChild(label);
      }
      run.membranes.forEach(function (m) {
        var cls = "aalt-cell" + (m.n % 50 === 0 ? " t50" : m.n % 10 === 0 ? " t10" : "") +
          (m.certainty === "exact" ? " exact" : m.certainty === "proposed" ? " proposed" : "") +
          (loc && loc.m === m ? " cur" : "");
        var b = node("button", cls);
        b.type = "button";
        b.title = (run.section ? run.section + " " : "") + "m. " + m.n + (state.side === "d" ? "d" : "") +
          " (" + m.certainty + ")";
        b.setAttribute("aria-label", b.title);
        b.addEventListener("click", function () { show(state.side, m.start); });
        frag.appendChild(b);
      });
    });
    box.appendChild(frag);
  }

  function strip(loc) {
    var box = $("aalt-strip"), fr = side().frames, list;
    box.textContent = "";
    if (loc && loc.m) list = loc.m.frames;
    else {
      var i = fr.indexOf(state.frame);
      list = fr.slice(Math.max(0, i - 2), i + 3);
    }
    list.forEach(function (f) {
      var b = node("button", "", f.replace(/^IMG_/, ""));
      b.type = "button";
      b.title = f;
      if (f === state.frame) b.setAttribute("aria-current", "true");
      b.addEventListener("click", function () { show(state.side, f, true); });
      box.appendChild(b);
    });
  }

  function confirmBox(loc) {
    var form = $("aalt-confirm");
    form.hidden = state.side === "x" || !loc || (!!loc.run.section && !loc.run.numbered);
    if (form.hidden) return;
    $("aalt-confirm-d").textContent = (state.side === "d" ? "d" : "") +
      (loc.run.section ? " (" + loc.run.section + ")" : "");
    if (document.activeElement !== $("aalt-confirm-n")) {
      $("aalt-confirm-n").value = loc.m ? loc.m.n : "";
    }
  }

  function facts() {
    var dl = $("aalt-facts"), done = D.progress[0], total = D.progress[1];
    dl.textContent = "";
    function row(k, v) {
      dl.appendChild(node("dt", "", k));
      var dd = node("dd");
      if (v instanceof Node) dd.appendChild(v); else dd.textContent = v;
      dl.appendChild(dd);
    }
    if (D.term || D.year) row("Term", [D.term, D.year].filter(Boolean).join(" "));
    var a = node("a", "", "On AALT");
    a.href = D.aalt_folder + "/";
    a.target = "_blank";
    a.rel = "noopener";
    row("Folder", a);
    if (D.also.length) row("Also", D.also.length + " more folder" + (D.also.length > 1 ? "s" : "") + " on AALT");
    row("Squares", total ? (done >= total ? "read, " + total + " frames" : "reading, " + done + " of " + total) : "none to read");
    var flags = side().map.flags;
    if (flags.length) row("Flags", flags.slice(0, 4).join("; ") + (flags.length > 4 ? "; and " + (flags.length - 4) + " more" : ""));
  }

  // ---- talking back ---------------------------------------------------------------------
  function note(text) { $("aalt-note").textContent = text; }
  function send(path, body) {
    return fetch(path, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-AALT": "1" },
      body: JSON.stringify(body) }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    });
  }
  function refresh() {
    return fetch("/aalt/api/roll/" + D.series + "/" + D.piece + "?side=" + state.side +
      "&frame=" + encodeURIComponent(state.frame), { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (fresh) {
        if (!fresh) return;
        D.sides = fresh.sides;
        D.progress = fresh.progress;
        D.busy = fresh.busy;
        index();
        render();
      });
  }

  $("aalt-confirm").addEventListener("submit", function (e) {
    e.preventDefault();
    var n = parseInt($("aalt-confirm-n").value, 10), loc = locate(state.side, state.frame);
    if (!(n > 0) || !loc) return;
    send("/aalt/api/confirm", { series: D.series, piece: D.piece, side: state.side,
      section: loc.run.section || "", membrane: n, frame: state.frame, status: "confirmed" })
      .then(function () { note("Saved: " + state.frame + " starts m. " + n + (state.side === "d" ? "d" : "") + "."); return refresh(); })
      .catch(function () { note("Not saved. Are you still logged in?"); });
  });
  function pin() {
    send("/aalt/api/pin", { series: D.series, piece: D.piece, side: state.side, frame: state.frame,
      citation: copyText(), note: $("aalt-pin-note").value })
      .then(function () { note("Pinned."); $("aalt-pin-note").value = ""; })
      .catch(function () { note("Not pinned. Are you still logged in?"); });
  }
  $("aalt-pin").addEventListener("submit", function (e) { e.preventDefault(); pin(); });
  function copy() {
    var t = copyText();
    if (navigator.clipboard) {
      navigator.clipboard.writeText(t).then(function () { note("Copied: " + t); },
        function () { note(t); });
    } else note(t);
  }
  $("aalt-copy").addEventListener("click", copy);
  $("aalt-bright").addEventListener("input", tone);
  $("aalt-contrast").addEventListener("input", tone);
  document.querySelectorAll("[data-go]").forEach(function (b) {
    b.addEventListener("click", function () {
      var g = b.getAttribute("data-go");
      if (g === "pm") membrane(-1); else if (g === "nm") membrane(1);
      else if (g === "pf") step(-1); else if (g === "nf") step(1); else flip();
    });
  });
  document.querySelectorAll("[data-zoom]").forEach(function (b) {
    b.addEventListener("click", function () {
      var z = b.getAttribute("data-zoom");
      if (z === "in") zoomCentre(1.4); else if (z === "out") zoomCentre(1 / 1.4); else fit();
    });
  });
  document.addEventListener("keydown", function (e) {
    var t = e.target.tagName;
    if (e.metaKey || e.ctrlKey || e.altKey || t === "INPUT" || t === "TEXTAREA" || t === "SELECT") return;
    var k = e.key, done = true;
    if (k === "ArrowLeft") membrane(-1);
    else if (k === "ArrowRight") membrane(1);
    else if (k === "ArrowUp") step(-1);
    else if (k === "ArrowDown") step(1);
    else if (k === "f" || k === "F") flip();
    else if (k === "/") $("aalt-c").focus();
    else if (k === "c" || k === "C") copy();
    else if (k === "p" || k === "P") pin();
    else if (k === "+" || k === "=") zoomCentre(1.4);
    else if (k === "-" || k === "_") zoomCentre(1 / 1.4);
    else if (k === "0") fit();
    else done = false;
    if (done) e.preventDefault();
  });

  // While the squares are being read, the numbering can still change: ask again.
  function poll() {
    if (!D.busy && D.progress[0] >= D.progress[1]) return;
    setTimeout(function () { refresh().then(poll, poll); }, 6000);
  }

  index();
  if (D.ask) note("You asked for " + D.ask + ".");
  show(state.side, state.frame);
  poll();
}());
