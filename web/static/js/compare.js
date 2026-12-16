// Family page: live count for the "compare people" selection bar.
// Progressive enhancement only; the form submits fine without JavaScript.
(function () {
  "use strict";
  var form = document.getElementById("cmp-form");
  if (!form) return;
  var count = document.getElementById("cmp-count");
  var boxes = form.querySelectorAll('input[name="people"]');
  function update() {
    var n = 0;
    boxes.forEach(function (b) { if (b.checked) n += 1; });
    // the action bar exists only once there is something to act on
    form.classList.toggle("has-picks", n > 0);
    if (!count) return;
    if (n === 1) count.textContent = "1 selected; pick at least one more";
    else count.textContent = n + " people selected";
  }
  boxes.forEach(function (b) { b.addEventListener("change", update); });
  update();
})();
