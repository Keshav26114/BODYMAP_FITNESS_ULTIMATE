/* Log page: test picker, week picker, copy-a-week, live validation and the live analysis panel. */
(function () {
  "use strict";
  var $ = BM.$,
    $$ = BM.$$;
  var form = $("#logForm");
  if (!form) return;
  var data = JSON.parse($("#logData").textContent);
  var tests = $$('input[name="tests"]', form),
    fusion = $("#useFusion");
  var submitBtn = $("#submitBtn"),
    submitHint = $("#submitHint");

  /* ---- dates (local time, ISO) ---- */
  function iso(d) {
    return (
      d.getFullYear() +
      "-" +
      String(d.getMonth() + 1).padStart(2, "0") +
      "-" +
      String(d.getDate()).padStart(2, "0")
    );
  }
  function monday(d) {
    var x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
    x.setDate(x.getDate() - ((x.getDay() + 6) % 7));
    return x;
  }
  var today = new Date(),
    thisMonday = monday(today),
    week = new Date(thisMonday);
  $("#testDate").value = iso(today);
  var MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
  // Same shape as the server's fmt_week filter: "7–13 Dec" or "28 Nov – 4 Dec"
  function weekRange(a, b) {
    return a.getMonth() === b.getMonth()
      ? a.getDate() + "–" + b.getDate() + " " + MONTHS[b.getMonth()]
      : a.getDate() + " " + MONTHS[a.getMonth()] + " – " + b.getDate() + " " + MONTHS[b.getMonth()];
  }
  function renderWeek() {
    var end = new Date(week);
    end.setDate(end.getDate() + 6);
    var key = iso(week);
    $("#weekStart").value = key;
    $("#weekLabel").textContent =
      (key === iso(thisMonday) ? "This week · " : "") + weekRange(week, end);
    $("#weekNext").disabled = week >= thisMonday;
    $("#weekNote").hidden = data.logged.indexOf(key) === -1;
  }
  $("#weekPrev").addEventListener("click", function () {
    week.setDate(week.getDate() - 7);
    renderWeek();
  });
  $("#weekNext").addEventListener("click", function () {
    if (week < thisMonday) {
      week.setDate(week.getDate() + 7);
      renderWeek();
    }
  });
  renderWeek();

  /* ---- which tests ---- */
  function chosen() {
    return tests
      .filter(function (t) {
        return t.checked;
      })
      .map(function (t) {
        return t.value;
      });
  }
  function syncTests() {
    var on = chosen();
    tests.forEach(function (t) {
      $('[data-section="' + t.value + '"]', form).hidden = !t.checked;
    });
    fusion.disabled = on.length === 0;
    $("#fusionHint").textContent = on.length
      ? "Body profile from " +
        on.length +
        " test" +
        (on.length > 1 ? "s" : "") +
        (on.length < 4 ? ". Add more for a sharper read." : ".")
      : "Tick a test first; the body profile fuses them.";
    submitHint.textContent = on.length
      ? on.length + " test" + (on.length > 1 ? "s" : "") + " selected"
      : "Tick at least one test.";
    if (submitBtn.dataset.ready !== "0") submitBtn.disabled = on.length === 0;
  }
  if (submitBtn.disabled) submitBtn.dataset.ready = "0";
  tests.forEach(function (t) {
    t.addEventListener("change", function () {
      syncTests();
      schedule();
    });
  });
  fusion.addEventListener("change", schedule);
  syncTests();

  /* ---- live validation (mirrors config.INPUT_RANGES; green = typical, yellow = unusual, red = ignored) ---- */
  var RANGES = {
    height_cm: [140, 210, 50, 250, "cm"],
    weight_kg: [40, 150, 20, 400, "kg"],
    neck_cm: [25, 55, 15, 80, "cm"],
    waist_cm: [55, 140, 30, 250, "cm"],
    hip_cm: [70, 150, 40, 250, "cm"],
    current_intake: [1200, 4500, 300, 10000, "kcal"],
    exercise_sets: [0, 40, 0, 200, ""],
  };
  function validate(inp) {
    var r = RANGES[inp.dataset.field],
      st = inp.parentNode.querySelector("[data-status]");
    inp.classList.remove("is-green", "is-yellow", "is-red");
    if (st) {
      st.className = "status";
      st.textContent = "";
    }
    if (!r || inp.value === "") return;
    var v = parseFloat(inp.value),
      cls,
      msg;
    if (!isFinite(v) || v < r[2] || v > r[3]) {
      cls = "red";
      msg = "Outside " + r[2] + "–" + r[3] + " " + r[4] + "; it will be ignored";
    } else if (v < r[0] || v > r[1]) {
      cls = "yellow";
      msg = "Unusual value: double-check it";
    } else {
      cls = "green";
      msg = "Looks right";
    }
    inp.classList.add("is-" + cls);
    if (st) {
      st.className = "status status--" + cls;
      st.textContent = msg;
    }
  }

  /* ---- exercise group totals ---- */
  function groupTotals() {
    $$(".group", form).forEach(function (g) {
      var total = 0;
      $$("input[data-ex]", g).forEach(function (i) {
        var v = parseFloat(i.value);
        if (isFinite(v) && v > 0 && v <= 200) total += v;
      });
      var base = parseFloat(g.dataset.baseline),
        ratio = total / base;
      $("[data-group-total]", g).textContent = Math.round(total);
      var m = $(".meter", g);
      m.classList.add("is-in");
      m.className =
        "meter is-in " +
        (total === 0 ? "" : ratio < 0.5 || ratio > 1.5 ? "meter--warn" : "meter--good");
      m.firstElementChild.style.setProperty("--w", Math.min(100, ratio * 50) + "%");
    });
  }

  form.addEventListener("input", function (e) {
    if (e.target.dataset.field) validate(e.target);
    if (e.target.hasAttribute("data-ex")) groupTotals();
    schedule();
  });
  $$("[data-field]", form).forEach(validate);
  groupTotals();

  /* ---- copy a previous week ---- */
  var auto = $("#autofill");
  if (auto)
    auto.addEventListener("change", function () {
      var w = data.weeks[auto.value];
      if (!w) return;
      $$("input[data-ex]", form).forEach(function (i) {
        i.value = "";
      });
      if (w.exercise)
        Object.keys(w.exercise).forEach(function (k) {
          var inp = form.elements["ex_" + k.replace(/_sets$/, "")];
          if (inp) inp.value = w.exercise[k];
        });
      [
        "bmi_height_cm",
        "bmi_weight_kg",
        "bf_neck_cm",
        "bf_waist_cm",
        "bf_hip_cm",
        "cal_current_intake",
      ].forEach(function (k) {
        if (w[k] != null && form.elements[k]) form.elements[k].value = w[k];
      });
      if (w.cal_activity_level) form.elements.cal_activity_level.value = w.cal_activity_level;
      tests.forEach(function (t) {
        t.checked = w.tests_included.indexOf(t.value) !== -1;
      });
      syncTests();
      groupTotals();
      $$("[data-field]", form).forEach(validate);
      BM.toast("Copied " + auto.options[auto.selectedIndex].text + ". Edit anything that changed.");
      auto.value = "";
      schedule();
    });

  /* ---- live analysis ---- */
  var live = $("#live"),
    body = $("#liveBody"),
    timer = null,
    seq = 0;
  var csrf = document.querySelector('meta[name="csrf-token"]').content;
  var OUT = { good: "Helps your goal", neutral: "Neutral", bad: "Against your goal" };
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function row(icon, art, name, value, sub, outcome) {
    return (
      '<div class="live-row"><span class="reading__top"><span class="reading__icon ' +
      art +
      '" style="width:34px;height:34px"><svg><use href="#' +
      icon +
      '"/></svg></span>' +
      "<span><b>" +
      esc(name) +
      '</b><br><span class="muted small">' +
      esc(sub) +
      "</span></span></span>" +
      '<span style="text-align:right"><b>' +
      esc(value) +
      "</b><br>" +
      (outcome ? '<span class="chip chip--' + outcome + '">' + OUT[outcome] + "</span>" : "") +
      "</span></div>"
    );
  }
  function render(j) {
    var r = j.results || {},
      o = j.outcomes || {},
      html = "";
    if (!Object.keys(r).length) {
      body.innerHTML =
        '<div class="empty"><svg><use href="#i-orbit"/></svg><p>Keep typing: results appear once a test has enough to go on.</p></div>';
      return;
    }
    if (j.verdict) {
      var st = j.verdict.status;
      html +=
        '<div class="verdict verdict--' +
        st +
        '" style="box-shadow:none;padding:.8rem 1rem;margin:.6rem 0"><div><p style="font-size:.95rem">' +
        esc(j.verdict.message) +
        "</p><small>" +
        esc(j.verdict.score || "") +
        "</small></div></div>";
    }
    var e = r.exercise_result,
      b = r.bmi_result,
      f = r.bodyfat_result,
      c = r.calorie_result,
      p = r.fused_result;
    if (e)
      html += row(
        "i-dumbbell",
        "art-ex",
        "Exercise",
        e.label,
        Math.round(e.volume_score * 100) + "% of a typical week",
        o.exercise,
      );
    if (b)
      html += row(
        "i-scale",
        "art-bmi",
        "BMI",
        b.bmi_value ? b.bmi_value.toFixed(1) : "·",
        b.bmi_value ? b.label : "Needs height and weight",
        b.bmi_value ? o.bmi : null,
      );
    if (f)
      html += row(
        "i-ruler",
        "art-bf",
        "Body fat",
        f.bodyfat_value != null ? f.bodyfat_value.toFixed(1) + "%" : "·",
        f.bodyfat_value != null
          ? f.label
          : "Needs neck, waist" + (form.dataset.gender === "female" ? ", hip" : "") + " and height",
        f.bodyfat_value != null ? o.bodyfat : null,
      );
    if (c)
      html += row(
        "i-flame",
        "art-cal",
        "Calories",
        c.current_intake ? Math.round(c.current_intake) + " kcal" : "·",
        "Target " + c.target_intake + " · " + c.label,
        o.calories,
      );
    if (p)
      html += row(
        "i-orbit",
        "art-ai",
        "Body profile",
        p.archetype,
        Math.round(p.confidence * 100) + "% · " + p.alignment,
        o.profile,
      );
    html +=
      '<p class="hint">Judged against your goal: ' +
      esc(data.goalLabels[j.goal] || "") +
      ". Not saved yet.</p>";
    body.innerHTML = html;
  }
  function run() {
    if (!chosen().length) {
      body.innerHTML =
        '<div class="empty"><svg><use href="#i-orbit"/></svg><p>Tick a test and start typing. Results appear here.</p></div>';
      return;
    }
    var fd = new FormData(form),
      mine = ++seq;
    if (data.member) fd.set("member", data.member);
    live.classList.add("is-busy");
    fetch(data.preview, {
      method: "POST",
      body: fd,
      headers: { "X-CSRF-Token": csrf },
      credentials: "same-origin",
    })
      .then(function (res) {
        return res.json().then(function (j) {
          return { ok: res.ok, j: j };
        });
      })
      .then(function (x) {
        if (mine !== seq) return; // a newer request is on its way
        if (!x.ok) {
          body.innerHTML =
            '<div class="empty"><p>' + esc(x.j.error || "Couldn't analyse yet.") + "</p></div>";
          return;
        }
        render(x.j);
      })
      .catch(function () {
        if (mine === seq)
          body.innerHTML =
            '<div class="empty"><p>Live analysis is offline. You can still save.</p></div>';
      })
      .then(function () {
        if (mine === seq) live.classList.remove("is-busy");
      });
  }
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(run, 350);
  }

  /* Same checks as _required_missing() in routes/main.py, run here first so a refusal
     doesn't reload the page and wipe what was typed. */
  function usable(id) {
    var inp = $("#" + id),
      r = inp && RANGES[inp.dataset.field],
      v = inp ? parseFloat(inp.value) : NaN;
    return isFinite(v) && (!r || (v >= r[2] && v <= r[3]));
  }
  function missing(tests) {
    var female = ($("[data-gender]") || {}).dataset.gender === "female";
    if (
      tests.indexOf("exercise") > -1 &&
      !$$("input[data-ex]", form).some(function (i) {
        return usable(i.id);
      })
    )
      return "Enter at least one exercise, or untick Exercise.";
    if (tests.indexOf("bmi") > -1 && !(usable("bmi_height_cm") && usable("bmi_weight_kg")))
      return "BMI needs both height and weight.";
    if (tests.indexOf("bodyfat") > -1 && !(usable("bf_neck_cm") && usable("bf_waist_cm")))
      return "Body fat needs at least neck and waist measurements.";
    if (tests.indexOf("bodyfat") > -1 && female && !usable("bf_hip_cm"))
      return "Body fat for women also needs a hip measurement.";
    if (tests.indexOf("calories") > -1 && !usable("cal_current_intake"))
      return "Calories needs your average daily intake.";
    return null;
  }

  form.addEventListener("submit", function (e) {
    var tests = chosen();
    var problem = tests.length ? missing(tests) : "Tick at least one test.";
    if (problem) {
      e.preventDefault();
      BM.toast(problem, "error");
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "Saving…";
  });
})();
