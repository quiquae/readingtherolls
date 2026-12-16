// R-81: a reading page ships 60 KB of CSS and JS. MapLibre is 197 KB gzipped
// on its own, 206 KB with its stylesheet.
//
// An entry page with a located place used to pull the library eagerly with
// <script defer>. Measured, that page carried 256.9 KB against the 60 KB
// budget: four times over, paid by every reader whether or not they ever
// looked at the map. Search measured 47.5 KB and browse 46.9 KB, so the
// budget was never the problem. One library was.
//
// The map is worth keeping, so what changes is WHEN it arrives. Register an
// initialiser against its container and it is held until the container is
// about to come into view; the library is then fetched once and every held
// initialiser runs. A reader who never scrolls to the map never pays for it.
//
//   PRV_MAP_WHEN_NEEDED(el, function () { /* maplibregl is defined here */ });
//
// The container carries the hashed asset URLs, because only the template
// knows them:
//
//   <div id="entry-map" data-maplibre-js="..." data-maplibre-css="...">
(function (global) {
  "use strict";

  var state = "cold";        // cold -> loading -> ready
  var held = [];

  function runHeld() {
    while (held.length) {
      var init = held.shift();
      // One map failing must not strand the others still queued behind it.
      try { init(); } catch (e) { if (global.console) console.error(e); }
    }
  }

  function fetchLibrary(cssHref, jsSrc) {
    if (state !== "cold") return;
    state = "loading";
    if (cssHref) {
      var link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = cssHref;
      document.head.appendChild(link);
    }
    var script = document.createElement("script");
    script.src = jsSrc;
    script.onload = function () { state = "ready"; runHeld(); };
    script.onerror = function () {
      // A map that cannot load leaves the page it was on intact. Dropping the
      // queue is deliberate: an initialiser would only throw on undefined.
      state = "cold";
      held.length = 0;
    };
    document.head.appendChild(script);
  }

  global.PRV_MAP_WHEN_NEEDED = function (el, init) {
    if (!el || typeof init !== "function") return;
    var jsSrc = el.getAttribute("data-maplibre-js");
    // No URL means the template did not offer the library on this page, and
    // guessing a path here is how a hashed asset becomes a 404.
    if (!jsSrc) return;
    var cssHref = el.getAttribute("data-maplibre-css");

    if (state === "ready") { init(); return; }
    held.push(init);
    if (state === "loading") return;

    // Without IntersectionObserver, load now rather than never: a missing map
    // is worse than an early one.
    if (!("IntersectionObserver" in global)) { fetchLibrary(cssHref, jsSrc); return; }

    var io = new global.IntersectionObserver(function (entries) {
      for (var i = 0; i < entries.length; i++) {
        if (entries[i].isIntersecting) {
          io.disconnect();
          fetchLibrary(cssHref, jsSrc);
          return;
        }
      }
    }, { rootMargin: "200px" });   // begin the fetch before it is on screen
    io.observe(el);
  };
})(window);
