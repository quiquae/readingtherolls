/* THE DESK: the reader's own state, and the only file on the site that writes
 * to storage.
 *
 * The site answers "where is this page?" with crumbs and tabs. It never
 * answered "where was I?", because the reader's own path through the corpus
 * was not modelled anywhere. With one continuous session the back button
 * covers that. Under context switching the back button is the first thing to
 * go: it dies with the tab, and tomorrow it never existed.
 *
 * THE ARCHIVE HAS SHELVES, THE READER HAS A DESK. Three things live here:
 *
 *   the trail     the records, people and places you opened
 *   the searches  the queries you ran, as links that run them again
 *   the folds     which disclosures you had open on a page
 *
 * All three are ephemeral by nature, so all three live in THIS BROWSER and
 * nothing is sent to the server. There is no account, no session cookie and
 * no row written anywhere. See /privacy.
 *
 * NOTHING HERE ASKS THE READER TO REMEMBER ANYTHING. The trail and the
 * searches fill themselves; the folds restore themselves. A feature that
 * needed a keystroke memorised or a button pressed on every find would be the
 * wrong feature for the reader this was built for.
 *
 * ENHANCEMENT ONLY. With this file switched off the site is exactly what the
 * server sent: /desk renders its own empty state and says why, every fold
 * opens as authored, and no other page behaves differently.
 */
(function () {
  "use strict";

  var KEY = "rolls:desk";
  var TRAIL_MAX = 15;
  var SEARCH_MAX = 10;
  var FOLD_PATHS = 40;        // bounded: a researcher visits thousands of pages

  /* Chrome, not research. A trail that fills up with /about and /privacy has
     stopped being a record of where the reader was working. The front door is
     on the list for the same reason and because it is the one page already
     reachable from every masthead. */
  var SKIP = /^\/(desk|admin|help|about|privacy|cite|report|flag)(\/|$)|^\/$/;

  /* What kind of thing a path names, read off the path itself. Doing it here
     rather than in the templates means NO route has to be told the desk
     exists: the trail costs the server nothing and cannot drift out of step
     with the routing table. Prefixes are anchored, and the singular forms are
     tested before the plurals they are a prefix of. */
  var KINDS = [
    [/^\/entry\//, "entry"],
    [/^\/person\//, "person"],
    [/^\/place\//, "place"],
    [/^\/county\//, "county"],
    [/^\/king\//, "reign"],
    [/^\/office\//, "office"],
    [/^\/volume\//, "volume"],
    [/^\/(family|name)\//, "family"],
    [/^\/topic\//, "topic"],
    [/^\/people/, "people"],
    [/^\/places/, "places"],
    [/^\/families/, "families"],
    [/^\/titles/, "titles"],
    [/^\/counties/, "counties"],
    [/^\/kings/, "reigns"],
    [/^\/volumes/, "volumes"],
    [/^\/document-types/, "document types"],
    [/^\/itinerary/, "the itinerary"],
    [/^\/network/, "the network"],
    [/^\/coverage/, "coverage"],
    [/^\/browse/, "browse"],
    [/^\/map/, "the map"],
    [/^\/viz/, "charts"],
    [/^\/compare/, "comparison"]
  ];

  function kindOf(path) {
    for (var i = 0; i < KINDS.length; i++) {
      if (KINDS[i][0].test(path)) return KINDS[i][1];
    }
    return "page";
  }

  /* Storage can throw on read in a locked-down browser and on write when the
     quota is full. Both are swallowed: the desk is a convenience and must
     never be a mechanism, so a browser that refuses it simply has no desk. */
  function blank() { return { v: 1, trail: [], searches: [], folds: {} }; }

  function load() {
    try {
      var o = JSON.parse(localStorage.getItem(KEY));
      if (!o || o.v !== 1) return blank();
      o.trail = o.trail || [];
      o.searches = o.searches || [];
      o.folds = o.folds || {};
      return o;
    } catch (e) { return blank(); }
  }

  function save(d) {
    try { localStorage.setItem(KEY, JSON.stringify(d)); } catch (e) {}
  }

  /* The page's own title, minus the site name the masthead already carries.
     base.html joins the two with a middle dot. */
  function titleNow() {
    return (document.title || "").split(" · ")[0].slice(0, 120);
  }

  /* "4 minutes ago" is what tells this morning's thread from last week's. A
     clock time would not: the reader does not remember when they opened it. */
  function ago(then) {
    var s = Math.max(0, (Date.now() - then) / 1000);
    if (s < 90) return "just now";
    var m = s / 60;
    if (m < 60) return Math.round(m) + " minutes ago";
    var h = m / 60;
    if (h < 24) {
      var n = Math.round(h);
      return n === 1 ? "an hour ago" : n + " hours ago";
    }
    var days = Math.round(h / 24);
    return days === 1 ? "yesterday" : days + " days ago";
  }

  // ---------------------------------------------------------------- recording

  function record() {
    var path = location.pathname;
    if (SKIP.test(path)) return;

    /* A PAGE THAT WAS NOT FOUND IS NOT A PLACE YOU WERE. The desk listed
       "Page not found" on the trail, under the kind "page", beside the real
       records. SKIP cannot catch it: a 404 answers at ANY path, so no path
       pattern will do. Read off the rendered page instead, which is the same
       thing this file already does with the path and keeps the rule intact
       that no route has to be told the desk exists. */
    if (document.querySelector(".error2")) return;
    var d = load();

    /* A SEARCH IS NOT A PLACE YOU WERE, it is a question you asked. Putting
       it in both lists would fill the trail with five near-identical rows
       every time the reader refined a query, and bury the records they were
       actually reading. So a search goes in the searches list ONLY. */
    if (path === "/search") {
      var q = "";
      try { q = new URLSearchParams(location.search).get("q") || ""; }
      catch (e) { return; }
      if (!q) return;
      d.searches = d.searches.filter(function (r) {
        return r.qs !== location.search;
      });
      d.searches.unshift({ q: q.slice(0, 120), qs: location.search,
                           seen: Date.now() });
      d.searches = d.searches.slice(0, SEARCH_MAX);
      save(d);
      return;
    }

    /* ONE ROW PER RECORD, NOT PER ADDRESS, newest first. The path is the
       identity and the query string is not: a record reached as result 2 of a
       search and then again as result 17 of another is one record, and
       de-duplicating on the whole address would have filled the trail with
       the same entry under three different cursors.

       The stored link keeps the query string anyway, so returning to a record
       from the desk also returns the result cursor the reader last had on it.
       Re-reading a record moves it up the trail rather than adding to it. */
    d.trail = d.trail.filter(function (r) { return r.path !== path; });
    d.trail.unshift({ path: path, at: path + location.search,
                      title: titleNow(), kind: kindOf(path),
                      seen: Date.now() });
    d.trail = d.trail.slice(0, TRAIL_MAX);
    save(d);
  }

  // ------------------------------------------------------------------- folds

  function rememberFold(path, name, open) {
    var d = load();
    var slot = d.folds[path] || { t: 0, o: {} };
    slot.o[name] = open;
    slot.t = Date.now();
    d.folds[path] = slot;
    var paths = Object.keys(d.folds);
    if (paths.length > FOLD_PATHS) {
      paths.sort(function (a, b) { return d.folds[b].t - d.folds[a].t; })
           .slice(FOLD_PATHS)
           .forEach(function (p) { delete d.folds[p]; });
    }
    save(d);
  }

  /* A FOLD THE READER OPENED IS STILL OPEN WHEN THEY COME BACK.
   *
   * Opening six disclosures to read a record, leaving, and opening the same
   * six an hour later is a tax this reader pays more than most.
   *
   * KEYED BY WHAT THE READER SEES, never by position: a fold is remembered
   * under its own summary text, so a section added above it does not inherit
   * its state. */
  function wireFolds() {
    var path = location.pathname;
    var slot = (load().folds[path] || {}).o || {};
    var has = function (k) {
      return Object.prototype.hasOwnProperty.call(slot, k);
    };

    /* details.fold is the site's one disclosure component. */
    Array.prototype.forEach.call(
      document.querySelectorAll("details.fold"), function (el) {
        var s = el.querySelector("summary");
        if (!s) return;
        var name = "d:" + (s.textContent || "").trim().slice(0, 80);
        var restoring = false;
        if (has(name) && el.open !== !!slot[name]) {
          restoring = true;
          el.open = !!slot[name];
        }
        el.addEventListener("toggle", function () {
          if (restoring) { restoring = false; return; }
          rememberFold(path, name, el.open);
        });
      });

    /* .lifesec is the person page's life section. Its open state is an
       attribute set by the collapsing code in site.js, so this restores the
       attribute and listens for the same click rather than owning a second
       toggle. Running on DOMContentLoaded is what keeps the two in order:
       both files are deferred, so site.js has already wired the heading and
       set aria-expanded by the time this runs. */
    Array.prototype.forEach.call(
      document.querySelectorAll(".lifesec"), function (sec) {
        var h = sec.querySelector(".sec-h");
        if (!h) return;
        var name = "s:" + (h.textContent || "").trim().slice(0, 80);
        if (slot[name] === false) {
          sec.setAttribute("data-closed", "");
          h.setAttribute("aria-expanded", "false");
        }
        /* Watching the attribute rather than the click, because site.js
           toggles this section from a click AND from Enter AND from Space. A
           click listener here would have remembered what a mouse did and
           quietly forgotten what a keyboard did, which is the kind of
           half-working memory that is worse than none. */
        if (typeof MutationObserver === "function") {
          new MutationObserver(function () {
            rememberFold(path, name, !sec.hasAttribute("data-closed"));
          }).observe(sec, { attributes: true,
                            attributeFilter: ["data-closed"] });
        }
      });
  }

  // -------------------------------------------------------------- the /desk page

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  /* One row shape for both lists, because a reader should learn it once: what
     kind of thing it is, its name as a link, and when they last saw it. */
  function row(kind, label, href, seen) {
    var li = el("li", "desk-row");
    li.appendChild(el("span", "desk-kind", kind));
    var a = el("a", "desk-name", label);
    a.href = href;
    li.appendChild(a);
    li.appendChild(el("span", "desk-when", seen ? ago(seen) : ""));
    return li;
  }

  function fill(host, rows) {
    if (!host || !rows.length) return;          // the empty state stays
    var ul = el("ul", "desk-list");
    rows.forEach(function (r) { ul.appendChild(r); });
    host.textContent = "";
    host.appendChild(ul);
  }

  function paintDesk() {
    var trailHost = document.querySelector('[data-desk="trail"]');
    var searchHost = document.querySelector('[data-desk="searches"]');
    if (!trailHost && !searchHost) return;      // not the desk page
    var d = load();

    fill(trailHost, d.trail.map(function (r) {
      return row(r.kind || "page", r.title || r.at, r.at, r.seen);
    }));

    fill(searchHost, d.searches.map(function (r) {
      return row("search", r.q, "/search" + r.qs, r.seen);
    }));

    /* Emptying the desk is the reader's own data in their own browser, so it
       needs no dialog. It does need not to happen on a stray click, so the
       button asks once in its own label rather than in a box over the page. */
    var clear = document.querySelector("[data-desk-clear]");
    if (clear) {
      var armed = false;
      clear.addEventListener("click", function () {
        if (!armed) {
          armed = true;
          clear.textContent = "Really empty it?";
          return;
        }
        try { localStorage.removeItem(KEY); } catch (e) {}
        location.reload();
      });
    }
  }

  record();
  document.addEventListener("DOMContentLoaded", function () {
    wireFolds();
    paintDesk();
  });
})();
