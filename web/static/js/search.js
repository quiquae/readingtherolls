// Search page enhancements: accept/reject suggestion chips before searching.
// Clicking a chip appends the term to the query box (it does not auto-submit),
// so the user stays in control of what gets counted.
(function () {
  "use strict";
  var q = document.getElementById("q");
  if (!q) return;

  document.querySelectorAll(".suggest-box .chip[data-word]").forEach(function (chip) {
    chip.setAttribute("aria-pressed", "false");
    chip.addEventListener("click", function () {
      var word = chip.getAttribute("data-word");
      var on = chip.getAttribute("aria-pressed") === "true";
      var current = q.value.trim();
      // phrase-quote multi-word concepts
      var token = /\s/.test(word) ? '"' + word + '"' : word;
      // add as an OR alternative so it BROADENS the search (catches more
      // spellings) instead of narrowing it the way a bare extra word would.
      var esc = token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      if (on) {
        q.value = current
          .replace(new RegExp("\\s*OR\\s+" + esc + "(?=\\s|$)"), "")
          .replace(new RegExp("(^|\\s)" + esc + "\\s+OR\\s+"), "$1")
          .replace(new RegExp("(^|\\s)" + esc + "(?=\\s|$)"), "$1")
          .trim();
        chip.setAttribute("aria-pressed", "false");
      } else {
        q.value = current ? current + " OR " + token : token;
        chip.setAttribute("aria-pressed", "true");
      }
      q.focus();
    });
  });
})();
