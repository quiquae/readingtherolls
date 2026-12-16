// Entry page: toggle between "only the relevant acts" and the full entry.
(function () {
  "use strict";
  var toggle = document.getElementById("focus-toggle");
  var list = document.getElementById("item-list");
  if (!toggle || !list) return;
  function apply() {
    if (toggle.checked) { list.classList.add("items-hide-irrelevant"); }
    else { list.classList.remove("items-hide-irrelevant"); }
  }
  toggle.addEventListener("change", apply);
  apply();
})();
