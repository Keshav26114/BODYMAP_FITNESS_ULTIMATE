/* Settings: live theme preview + goal-change note. */
(function () {
  "use strict";
  var root = document.documentElement,
    form = document.querySelector("[data-theme-form]");
  if (form)
    form.addEventListener("change", function (e) {
      var t = e.target;
      if (t.name === "palette") {
        root.dataset.palette = t.value;
        root.style.setProperty("--accent", t.dataset.accent);
        root.style.setProperty("--accent-2", t.dataset.accent2);
      } else if (t.name === "mode") {
        root.dataset.mode = t.value;
        try {
          localStorage.removeItem("bm-mode");
        } catch (err) {} // saved choice wins over the quick toggle
      } else if (t.name === "font_size") {
        root.dataset.font = t.value;
      } else if (t.name === "reduce_motion") {
        if (t.checked) root.dataset.motion = "reduce";
        else delete root.dataset.motion;
      }
    });
  var goal = document.getElementById("pf_goal"),
    note = document.getElementById("goalNote");
  if (goal && note)
    goal.addEventListener("change", function () {
      note.hidden = goal.value === goal.dataset.current;
    });
})();
