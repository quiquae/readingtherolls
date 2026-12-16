// /admin/curate file pages: j/k move between rows, a/r accept/reject the
// current one. Every action here already has a working mouse path (a plain
// <button> in a plain <form>, submitted with a normal page navigation, so a
// decision is never lost to a JS error); this only adds a faster way to
// reach the same submit, and if this file fails to load the buttons still
// work exactly as before.
(function () {
  "use strict";
  var rows = Array.prototype.slice.call(document.querySelectorAll("[data-curate-row]"));
  if (!rows.length) return;
  var current = -1;

  function isTyping(el) {
    if (!el) return false;
    var tag = el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  }

  function show(i) {
    if (current > -1 && rows[current]) rows[current].classList.remove("curate-current");
    current = Math.max(0, Math.min(i, rows.length - 1));
    var row = rows[current];
    row.classList.add("curate-current");
    row.scrollIntoView({ block: "center", behavior: "smooth" });
    row.focus({ preventScroll: true });
  }

  function decide(selector) {
    if (current < 0) show(0);
    var form = rows[current].querySelector(selector);
    var button = form && form.querySelector("button[type=submit]");
    if (button) button.click();
  }

  document.addEventListener("keydown", function (ev) {
    if (ev.defaultPrevented || ev.metaKey || ev.ctrlKey || ev.altKey) return;
    if (isTyping(document.activeElement)) return;
    switch (ev.key) {
      case "j": ev.preventDefault(); show(current + 1); break;
      case "k": ev.preventDefault(); show(current < 0 ? 0 : current - 1); break;
      case "a": ev.preventDefault(); decide("[data-curate-accept]"); break;
      case "r": ev.preventDefault(); decide("[data-curate-reject]"); break;
      default: return;
    }
  });
})();
