// Small progressive enhancements; the site works fully without JavaScript.
(function () {
  "use strict";
  // The mobile navigation toggle is CSS now (a checkbox and its label in
  // base.html), so it works with this file switched off. The listener that
  // used to be here queried a .nav-toggle no template rendered, found null,
  // and did nothing for as long as it existed; leaving it in place beside
  // the label would be worse than nothing, because a click would toggle the
  // checkbox AND add .open, and the two would cancel.
  // "Cite this": Copy takes the format whose tab is checked. Without this
  // file the button stays hidden and the text is still there to select.
  document.querySelectorAll(".cite-panel").forEach(function (panel) {
    var btn = panel.querySelector(".copy-btn");
    var status = panel.parentNode.querySelector(".copy-feedback");
    var timer;
    if (!btn) return;
    btn.hidden = false;
    function say(msg) { if (status) status.textContent = msg; }
    function reset() { btn.classList.remove("is-copied"); say(""); }
    btn.addEventListener("click", function () {
      var shown = panel.querySelector(".cite-pick:checked + .cite-tab + *");
      if (!shown) return;
      function copied() {
        btn.classList.add("is-copied");
        say("Copied.");
        clearTimeout(timer);
        timer = setTimeout(reset, 2000);
      }
      function failed() {
        // leave it selected, so Ctrl+C finishes the job
        var range = document.createRange();
        range.selectNodeContents(shown);
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(range);
        say("Copy failed. The citation is selected.");
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(shown.textContent.trim()).then(copied, failed);
      } else {
        failed();
      }
    });
    panel.addEventListener("change", reset);
  });
})();

// Scrape-resistant email: assemble mailto from data-* parts at runtime so the
// plain address never appears in the served HTML. Markup:
//   <span class="email-obf" data-user="x" data-domain="y.com">x at y dot com</span>
(function () {
  "use strict";
  document.querySelectorAll(".email-obf").forEach(function (el) {
    var user = el.getAttribute("data-user");
    var domain = el.getAttribute("data-domain");
    if (!user || !domain) return;
    var addr = user + "@" + domain;
    var a = document.createElement("a");
    a.href = "mailto:" + addr;
    a.textContent = addr;
    el.replaceWith(a);
  });
})();

// THE TIME BAR. The control is a pair of native range inputs and it filters
// with this file switched off: the handles drag, the form GETs, the route
// re-queries. What is added here is feedback WHILE dragging -- the readout and
// the shaded window following the handles -- and the rule that the two ends
// cannot cross, which is the only way the control can be set to a window that
// holds nothing.
(function () {
  "use strict";
  document.querySelectorAll("form.timebar").forEach(function (form) {
    var from = form.querySelector('[data-tb="from"]');
    var to = form.querySelector('[data-tb="to"]');
    if (!from || !to) return;
    var out = form.querySelector("[data-tb-out]");
    var win = form.querySelector("[data-tb-window]");
    var lo = Number(from.min);
    var span = Number(from.max) - lo || 1;
    function paint() {
      var a = Number(from.value);
      var b = Number(to.value);
      if (out) out.textContent = a + " to " + b;
      if (win) {
        win.style.left = ((a - lo) * 100 / span) + "%";
        win.style.width = ((b - a) * 100 / span) + "%";
      }
    }
    // Pushed, not swapped: a handle dragged past its partner takes the partner
    // with it, so the window narrows to nothing and never turns inside out.
    from.addEventListener("input", function () {
      if (Number(from.value) > Number(to.value)) to.value = from.value;
      paint();
    });
    to.addEventListener("input", function () {
      if (Number(to.value) < Number(from.value)) from.value = to.value;
      paint();
    });
    paint();
  });
})();

// THE TIMELINE IS THE INDEX TO THE ENTRIES.
//
// "i also want the ability to click on an entry on hover from the timeline /
// maybe have it highlighted below -- some kind of interactivity". The picture
// and the list were two separate things sharing a page; hovering a year on the
// timeline now lights the entries that year holds, and clicking goes to them.
//
// IT ENHANCES, IT DOES NOT PROVIDE. Every year is already in the HTML the
// server sent -- on the marks as `data-year`, on the entry rows as `data-year`
// -- so with this file switched off the page is exactly what it was: a picture
// and a complete list. Nothing here fetches anything or builds an index.
//
// A YEAR IS THE TARGET, NOT AN ENTRY. That is what makes it hittable: the
// 1.5px-link problem was per-ENTRY targets, and a year on a full-width strip
// is a band a pointer can find. Event ROWS are the keyboard's way in, because
// they are already links in the tab order and carry the same year.
(function () {
  "use strict";
  document.querySelectorAll(".lifechart").forEach(function (chart) {
    var list = document.getElementById("person-entries");
    if (!list) return;
    var cursor = chart.querySelector("[data-timeline-cursor]");
    var strip = chart.querySelector(".lifebar[data-index]");
    var lit = [];

    function clear() {
      lit.forEach(function (el) { el.classList.remove("is-lit"); });
      lit = [];
    }

    // `to` lets an event that spans years light the whole span, which is the
    // honest reading: "wife of X, 1316 to 1349" is not a fact about 1316.
    function light(from, to) {
      clear();
      if (!from) { if (cursor) cursor.textContent = ""; return 0; }
      to = to || from;
      list.querySelectorAll("[data-year]").forEach(function (row) {
        var y = Number(row.getAttribute("data-year"));
        if (y >= from && y <= to) { row.classList.add("is-lit"); lit.push(row); }
      });
      if (strip) {
        strip.querySelectorAll("[data-year]").forEach(function (ink) {
          var y = Number(ink.getAttribute("data-year"));
          if (y >= from && y <= to) { ink.classList.add("is-lit"); lit.push(ink); }
        });
      }
      // The list stops at 500 rows and the strip draws every year, so a busy
      // record has years on it that are not in the rows below. Saying "nothing
      // here" would be false -- 1327 holds 256 entries -- so it says which of
      // the two it is.
      if (cursor) {
        var span = from === to ? from : from + " to " + to;
        cursor.textContent = lit.length
          ? span + ", " + countOf() + " below"
          : span + ", not among the rows shown";
      }
      return lit.length;
    }

    function countOf() {
      var n = lit.filter(function (el) {
        return el.classList.contains("result");
      }).length;
      return n === 1 ? "1 entry" : n + " entries";
    }

    function yearOf(el) {
      var host = el.closest ? el.closest("[data-year]") : null;
      return host ? [Number(host.getAttribute("data-year")),
                     Number(host.getAttribute("data-year-to")) || 0] : null;
    }

    function onto(el) {
      var y = yearOf(el);
      if (y) light(y[0], y[1]);
    }

    chart.addEventListener("mouseover", function (e) { onto(e.target); });
    chart.addEventListener("mouseleave", function () { clear(); if (cursor) cursor.textContent = ""; });
    // Focus is the keyboard's hover: the event rows are links, so tabbing the
    // timeline lights the same entries a pointer would.
    chart.addEventListener("focusin", function (e) { onto(e.target); });

    // Click takes you there. On an event row the anchor's own destination wins
    // (it goes to the entry or person the claim was read from); on the strip,
    // which has no destination, it scrolls the list to the year.
    if (strip) {
      strip.addEventListener("click", function (e) {
        var y = yearOf(e.target);
        if (!y || !light(y[0], y[1])) return;
        var first = lit.filter(function (el) {
          return el.classList.contains("result");
        })[0];
        if (first) {
          first.scrollIntoView({ block: "center",
            behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
              ? "auto" : "smooth" });
        }
      });
    }
  });
})();

/* SHOW THE THINLY-ATTESTED ROWS WHERE THEY BELONG.
 *
 * "if we're collapsing stuff it can't just be chronological (either we need to
 * collapse the less-attested info + have it show up in its correct position
 * (chronological) when you click expand more or we always need it expanded ..."
 *
 * A <details> holding the tail of a list appends a block at the end when it
 * opens, so a life read 1273, 1275, 1281 ... and then jumped back to 1276. The
 * server marks the thinnest-attested rows `is-weak` and leaves EVERY row in
 * date order; this hides the weak ones and adds one button per section. Opening
 * them puts each back in its own place in the sequence.
 *
 * PROGRESSIVE, and that is the point: with scripting off nothing is hidden and
 * nothing is out of order, which is the owner's other option ("or we always
 * need it expanded") rather than a degraded page.
 */
(function () {
  "use strict";
  Array.prototype.forEach.call(
    document.querySelectorAll("[data-lifesec-rows][data-weak]"), function (ul) {
      var n = parseInt(ul.getAttribute("data-weak"), 10);
      if (!n) return;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lifesec-more";
      ul.classList.add("is-folded");
      function label() {
        btn.textContent = ul.classList.contains("is-folded")
          ? String(n) + " more" : "fewer";
        btn.setAttribute("aria-expanded",
                         ul.classList.contains("is-folded") ? "false" : "true");
      }
      btn.addEventListener("click", function () {
        ul.classList.toggle("is-folded");
        label();
      });
      label();
      ul.insertAdjacentElement("afterend", btn);
    });
})();





/* Person-page timeline: a section heading folds its section, and any row that
 * names its years lights them on the pinned timebar (span faint, the years
 * holding its own entries full). Rows and bar are server-rendered; script
 * only adds the coupling. */
(function () {
  "use strict";
  document.querySelectorAll(".lifesec > .sec-h").forEach(function (h) {
    var sec = h.parentElement;
    h.setAttribute("data-collapsible", "");
    h.setAttribute("role", "button");
    h.setAttribute("tabindex", "0");
    h.setAttribute("aria-expanded", "true");
    function toggle() {
      var open = !sec.hasAttribute("data-closed");
      if (open) { sec.setAttribute("data-closed", ""); }
      else { sec.removeAttribute("data-closed"); }
      h.setAttribute("aria-expanded", open ? "false" : "true");
    }
    h.addEventListener("click", toggle);
    h.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); }
    });
  });

  var plot = document.querySelector(".person-head .timebar-plot");
  if (!plot) return;
  var tick = {};
  plot.querySelectorAll("[data-year]").forEach(function (el) {
    tick[el.getAttribute("data-year")] = el;
  });
  var lit = [];
  function clear() {
    lit.forEach(function (el) { el.classList.remove("lit", "lit-on"); });
    lit = [];
  }
  document.addEventListener("mouseover", function (e) {
    var row = e.target.closest && e.target.closest(".lifemark-row");
    clear();
    if (!row) return;
    var a = parseInt(row.getAttribute("data-year"), 10);
    if (isNaN(a)) return;
    var b = parseInt(row.getAttribute("data-year-to"), 10) || a;
    for (var y = a; y <= b; y++) {
      if (tick[y]) { tick[y].classList.add("lit"); lit.push(tick[y]); }
    }
    (row.getAttribute("data-entry-years") || "").split(",").forEach(function (d) {
      var el = tick[parseInt(d, 10)];
      if (el) { el.classList.add("lit-on"); lit.push(el); }
    });
  });
})();

/* "/" PUTS THE CURSOR IN THE SEARCH BOX.
 *
 * Every page carries a real search input (R-54), but not always the same one:
 * the search page hides the masthead's and keeps its own. So this finds the
 * first search input actually on the page rather than naming an id, and the
 * shortcut means the same thing everywhere.
 *
 * IT DOES NOTHING WHILE THE READER IS TYPING. A page that swallows "/" in the
 * middle of a word is worse than a page with no shortcut at all, and a reader
 * who types "/" into a date field should get "/".
 *
 * ENHANCEMENT ONLY: the box is reachable by tab and by pointer without this.
 */
(function () {
  "use strict";
  var TYPING = /^(input|textarea|select)$/i;
  document.addEventListener("keydown", function (e) {
    if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
    var at = document.activeElement;
    if (at && (TYPING.test(at.tagName) || at.isContentEditable)) return;
    var box = null;
    Array.prototype.forEach.call(
      document.querySelectorAll('input[type="search"]'), function (i) {
        if (!box && i.offsetParent !== null) box = i;
      });
    if (!box) return;
    e.preventDefault();          // or the "/" itself lands in the box
    box.focus();
    box.select();
  });
})();

/* "[" AND "]" WALK THE RESULT SET.
 *
 * Only where there is a result set to walk: the keys follow the Previous and
 * Next links the result cursor has already rendered, so they can only ever go
 * where a pointer could go, and on a record opened by permalink they do
 * nothing at all because there is nothing to follow.
 *
 * This is the one place on the site where the keyboard genuinely beats the
 * mouse: reading twenty records in sequence is otherwise twenty trips to a
 * link two inches from where the eye already is.
 */
(function () {
  "use strict";
  var TYPING = /^(input|textarea|select)$/i;
  var KEYS = { "[": "prev", "]": "next" };
  document.addEventListener("keydown", function (e) {
    var want = KEYS[e.key];
    if (!want || e.metaKey || e.ctrlKey || e.altKey) return;
    var at = document.activeElement;
    if (at && (TYPING.test(at.tagName) || at.isContentEditable)) return;
    var link = document.querySelector('.result-cursor [data-rc="' + want + '"]');
    if (!link) return;
    e.preventDefault();
    link.click();
  });
})();

// THE WAY BACK LANDS BELOW THE PINNED NAME. "All results" ends `#r<n>` on the
// reader's own row, and on a person page the name is pinned over the list:
// 190 to 262px tall at 1280, measured over twelve people, against the 64px
// every `[id]` is given. So the browser's own scroll to the row left it under
// the name. The head's own height goes into `--pinned-h`, which the `[id]`
// rule adds, and the row is scrolled to again with it, instantly.
(function () {
  "use strict";
  var head = document.querySelector(".person-head");
  if (!head) return;
  function pin() {
    var h = getComputedStyle(head).position === "sticky" ? head.offsetHeight : 0;
    document.documentElement.style.setProperty("--pinned-h", h + "px");
  }
  pin();
  window.addEventListener("resize", pin);
  var id = location.hash.slice(1);
  var at = id && document.getElementById(decodeURIComponent(id));
  if (at && !head.contains(at)) at.scrollIntoView({ block: "start" });
})();
