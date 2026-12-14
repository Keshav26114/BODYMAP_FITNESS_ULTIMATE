/* Bodymap Fitness Ultimate: site-wide behaviour. No dependencies. */
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.add("js");
  var $ = function (s, el) {
    return (el || document).querySelector(s);
  };
  var $$ = function (s, el) {
    return Array.prototype.slice.call((el || document).querySelectorAll(s));
  };
  var store = {
    get: function (k) {
      try {
        return localStorage.getItem(k);
      } catch (e) {
        return null;
      }
    },
    set: function (k, v) {
      try {
        localStorage.setItem(k, v);
      } catch (e) {}
    },
  };
  var reduced = function () {
    return (
      root.dataset.motion === "reduce" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  };
  window.BM = { $: $, $$: $$, store: store, reduced: reduced };

  /* ---- nav burger ---- */
  var burger = $("#burger"),
    nav = $("#nav");
  if (burger && nav)
    burger.addEventListener("click", function () {
      var open = nav.classList.toggle("is-open");
      burger.setAttribute("aria-expanded", String(open));
    });

  /* ---- light / dark toggle (device-local override) ---- */
  var isDark = function () {
    var m = root.dataset.mode;
    return (
      m === "dark" || (m === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches)
    );
  };
  var modeBtn = $("#modeToggle");
  if (modeBtn)
    modeBtn.addEventListener("click", function () {
      var next = isDark() ? "light" : "dark";
      root.dataset.mode = next;
      store.set("bm-mode", next);
    });

  /* ---- clock ---- */
  var clock = $("#clock");
  function tick() {
    if (clock)
      clock.textContent = new Date().toLocaleString([], {
        weekday: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
  }
  tick();
  setInterval(tick, 15000);

  /* ---- top bar shadow + back-to-top ---- */
  var topbar = $(".topbar"),
    toTop = $("#toTop");
  function onScroll() {
    var y = window.scrollY;
    if (topbar) topbar.classList.toggle("is-scrolled", y > 4);
    if (toTop) toTop.classList.toggle("is-on", y > 600);
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
  if (toTop)
    toTop.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: reduced() ? "auto" : "smooth" });
    });

  /* ---- reveal on scroll, meters, tapes, rings, count-up ---- */
  function countUp(el) {
    var target = parseFloat(el.dataset.count);
    if (!isFinite(target) || reduced()) return;
    var first = el.firstChild,
      start = performance.now(),
      dur = 900;
    if (!first || first.nodeType !== 3) return;
    (function step(now) {
      var t = Math.min(1, (now - start) / dur),
        v = Math.round(target * (1 - Math.pow(1 - t, 3)));
      first.nodeValue = String(v);
      if (t < 1) requestAnimationFrame(step);
    })(start);
  }
  function show(el) {
    el.classList.add("is-in");
    $$(".meter, .tape", el).forEach(function (m) {
      m.classList.add("is-in");
    });
    $$("[data-ring]", el)
      .concat(el.matches("[data-ring]") ? [el] : [])
      .forEach(function (r) {
        r.style.setProperty("--p", r.dataset.ring);
      });
    $$("[data-count]", el).forEach(countUp);
  }
  var watched = $$(".reveal, .meter, .tape, [data-ring], .stat");
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (e) {
          if (e.isIntersecting) {
            show(e.target);
            io.unobserve(e.target);
          }
        });
      },
      { threshold: 0.12 },
    );
    watched.forEach(function (el) {
      io.observe(el);
    });
  } else watched.forEach(show);
  window.BM.show = show;

  /* ---- carousels ---- */
  $$("[data-rail]").forEach(function (wrap) {
    var rail = $(".rail", wrap),
      prev = $(".rail-btn--prev", wrap),
      next = $(".rail-btn--next", wrap);
    function update() {
      prev.disabled = rail.scrollLeft < 8;
      next.disabled = rail.scrollLeft + rail.clientWidth >= rail.scrollWidth - 8;
    }
    function go(dir) {
      rail.scrollBy({
        left: dir * rail.clientWidth * 0.85,
        behavior: reduced() ? "auto" : "smooth",
      });
    }
    prev.addEventListener("click", function () {
      go(-1);
    });
    next.addEventListener("click", function () {
      go(1);
    });
    rail.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
  });

  /* ---- toasts ---- */
  function dismiss(t) {
    t.classList.add("is-out");
    setTimeout(function () {
      t.remove();
    }, 320);
  }
  $$(".toast").forEach(function (t) {
    $(".toast__close", t).addEventListener("click", function () {
      dismiss(t);
    });
    // credentials stay until dismissed so they can be copied
    if (!t.classList.contains("toast--credential"))
      setTimeout(
        function () {
          dismiss(t);
        },
        t.classList.contains("toast--error") ? 9000 : 5000,
      );
  });
  window.BM.toast = function (msg, kind) {
    var box = $(".toasts");
    if (!box) return;
    var t = document.createElement("div");
    t.className = "toast toast--" + (kind || "success");
    t.innerHTML =
      '<p></p><button type="button" class="toast__close" aria-label="Dismiss">×</button>';
    t.firstChild.textContent = msg;
    t.lastChild.addEventListener("click", function () {
      dismiss(t);
    });
    box.appendChild(t);
    setTimeout(function () {
      dismiss(t);
    }, 3000);
  };

  /* ---- copy buttons ---- */
  function copy(text) {
    var done = function () {
      window.BM.toast("Copied");
    };
    if (navigator.clipboard && window.isSecureContext)
      navigator.clipboard.writeText(text).then(done);
    else {
      var ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        done();
      } catch (e) {}
      ta.remove();
    }
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-copy-text]");
    if (b) {
      copy(b.dataset.copyText);
      return;
    }
    b = e.target.closest("[data-copy-from]");
    if (b) {
      var inp = document.getElementById(b.dataset.copyFrom);
      if (inp && inp.value) copy(inp.value);
      return;
    }
    b = e.target.closest("[data-print]");
    if (b) {
      window.print();
      return;
    }
    b = e.target.closest("[data-dialog]");
    if (b) {
      var d = document.getElementById(b.dataset.dialog);
      if (d && d.showModal) d.showModal();
      return;
    }
    b = e.target.closest("dialog [data-close]");
    if (b) {
      b.closest("dialog").close();
    }
  });
  // click on the backdrop closes a dialog
  $$("dialog.modal").forEach(function (d) {
    d.addEventListener("click", function (e) {
      if (e.target === d) d.close();
    });
  });

  /* ---- login modal ---- */
  var modal = $("#loginModal");
  if (modal) {
    var tabs = $$(".tab", modal);
    function setTab(name) {
      tabs.forEach(function (t) {
        var on = t.dataset.tab === name;
        t.classList.toggle("is-on", on);
        t.setAttribute("aria-selected", String(on));
      });
      $$("[data-panel]", modal).forEach(function (p) {
        p.hidden = p.dataset.panel !== name;
      });
    }
    tabs.forEach(function (t) {
      t.addEventListener("click", function () {
        setTab(t.dataset.tab);
      });
    });
    $$("[data-open-login]").forEach(function (b) {
      b.addEventListener("click", function () {
        modal.showModal();
      });
    });
    var want = modal.dataset.openOnLoad;
    if (want) {
      setTab(want === "admin" ? "admin" : "member");
      modal.showModal();
    }
    // remembered member IDs
    var ids = [];
    try {
      ids = JSON.parse(store.get("bm-ids") || "[]");
    } catch (e) {}
    var list = $("#recentIds"),
      idInput = $("#login_id");
    ids.forEach(function (id) {
      var o = document.createElement("option");
      o.value = id;
      list.appendChild(o);
    });
    if (ids[0] && idInput && !idInput.value) idInput.value = ids[0];
    var form = $('[data-panel="member"]', modal);
    form.addEventListener("submit", function () {
      var id = idInput.value.trim().toUpperCase();
      if ($("#rememberId").checked && id)
        store.set(
          "bm-ids",
          JSON.stringify(
            [id]
              .concat(
                ids.filter(function (x) {
                  return x !== id;
                }),
              )
              .slice(0, 5),
          ),
        );
    });
  }

  /* ---- password tools ---- */
  var RULES = [
    [
      "8+ characters",
      function (v) {
        return v.length >= 8;
      },
    ],
    [
      "Uppercase letter",
      function (v) {
        return /[A-Z]/.test(v);
      },
    ],
    [
      "Lowercase letter",
      function (v) {
        return /[a-z]/.test(v);
      },
    ],
    [
      "Number",
      function (v) {
        return /[0-9]/.test(v);
      },
    ],
    [
      "Symbol (! @ # …)",
      function (v) {
        return /[^A-Za-z0-9]/.test(v);
      },
    ],
  ];
  function generate() {
    var sets = ["ABCDEFGHJKLMNPQRSTUVWXYZ", "abcdefghijkmnopqrstuvwxyz", "23456789", "!@#$%&*?"],
      all = sets.join("");
    var rnd = function (n) {
      var a = new Uint32Array(1);
      crypto.getRandomValues(a);
      return a[0] % n;
    };
    var out = sets.map(function (s) {
      return s[rnd(s.length)];
    });
    while (out.length < 14) out.push(all[rnd(all.length)]);
    for (var i = out.length - 1; i > 0; i--) {
      var j = rnd(i + 1),
        t = out[i];
      out[i] = out[j];
      out[j] = t;
    }
    return out.join("");
  }
  $$(".pw__eye").forEach(function (b) {
    b.addEventListener("click", function () {
      var inp = b.parentNode.querySelector("input"),
        show = inp.type === "password";
      inp.type = show ? "text" : "password";
      b.classList.toggle("is-on", show);
      b.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });
  $$("[data-pw-rules]").forEach(function (inp) {
    var wrap = inp.closest(".pw");
    var ul = document.createElement("ul");
    ul.className = "pw-rules";
    RULES.forEach(function (r) {
      var li = document.createElement("li");
      li.textContent = r[0];
      ul.appendChild(li);
    });
    var meter = document.createElement("div");
    meter.className = "pw-meter";
    meter.innerHTML = "<span></span>";
    var tools =
      wrap.nextElementSibling && wrap.nextElementSibling.classList.contains("pw-tools")
        ? wrap.nextElementSibling
        : wrap;
    tools.after(meter);
    meter.after(ul);
    function check() {
      var v = inp.value,
        n = 0;
      RULES.forEach(function (r, i) {
        var ok = r[1](v);
        ul.children[i].classList.toggle("ok", ok);
        n += ok;
      });
      if (v.length >= 12) n += 1;
      var bar = meter.firstChild;
      bar.style.width = (v ? Math.min(100, (n / 6) * 100) : 0) + "%";
      bar.style.background = n >= 6 ? "var(--good)" : n >= 4 ? "var(--warn)" : "var(--bad)";
      var form = inp.form,
        conf = form && $("[data-pw-confirm]", form);
      if (conf) conf.dispatchEvent(new Event("input"));
    }
    inp.addEventListener("input", check);
    check();
  });
  $$("[data-pw-generate]").forEach(function (b) {
    b.addEventListener("click", function () {
      var form = b.closest("form"),
        main = $("[data-pw-rules]", form),
        conf = $("[data-pw-confirm]", form),
        pw = generate();
      main.value = pw;
      main.type = "text";
      var eye = main.parentNode.querySelector(".pw__eye");
      if (eye) eye.classList.add("is-on");
      if (conf) {
        conf.value = pw;
        conf.type = "text";
      }
      main.dispatchEvent(new Event("input"));
    });
  });
  $$("[data-pw-confirm]").forEach(function (conf) {
    var form = conf.form,
      main = $("[data-pw-main]", form),
      msg = $("[data-match]", form);
    conf.addEventListener("input", function () {
      if (!conf.value) {
        msg.textContent = "";
        msg.className = "match";
        return;
      }
      var ok = conf.value === main.value;
      msg.textContent = ok ? "Passwords match" : "Passwords don't match yet";
      msg.className = "match " + (ok ? "ok" : "no");
    });
  });

  /* ---- confetti ---- */
  window.BM.confetti = function () {
    if (reduced()) return;
    var box = document.createElement("div"),
      colours = [
        getComputedStyle(root).getPropertyValue("--accent"),
        getComputedStyle(root).getPropertyValue("--accent-2"),
        "#16A34A",
        "#F59E0B",
        "#0EA5E9",
      ];
    box.className = "confetti";
    for (var i = 0; i < 90; i++) {
      var p = document.createElement("i");
      p.style.left = Math.random() * 100 + "%";
      p.style.background = colours[i % colours.length];
      p.style.setProperty("--d", 1.8 + Math.random() * 1.8 + "s");
      p.style.setProperty("--r", Math.random() * 900 - 450 + "deg");
      p.style.animationDelay = Math.random() * 0.4 + "s";
      box.appendChild(p);
    }
    document.body.appendChild(box);
    setTimeout(function () {
      box.remove();
    }, 4200);
  };
  if ($('[data-celebrate="1"]')) setTimeout(window.BM.confetti, 350);
})();
