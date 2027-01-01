(function () {
  "use strict";
  // Tooltips, for any element with data-tip.
  var tip = document.getElementById("tip");
  function show(el) {
    var box = el.getBoundingClientRect();
    tip.textContent = el.getAttribute("data-tip");
    tip.hidden = false;
    var half = tip.offsetWidth / 2, mid = box.left + box.width / 2;
    tip.style.left = Math.max(half + 8, Math.min(document.documentElement.clientWidth - half - 8, mid)) + "px";
    tip.style.top = (box.top - 8) + "px";
  }
  function hide() { tip.hidden = true; }
  document.querySelectorAll("[data-tip]").forEach(function (el) {
    el.addEventListener("mouseenter", function () { show(el); });
    el.addEventListener("mouseleave", hide);
    el.addEventListener("click", function () { show(el); });
  });
  window.addEventListener("scroll", hide, { passive: true });

  var source = document.getElementById("data");
  if (!source) { return; }
  var D = JSON.parse(source.textContent), T = D.text, out = document.getElementById("out");
  var state = { team: "female", view: "summary", tour: "", measure: "xg", match: null, all: false };
  var $ = function (id) { return document.getElementById(id); };

  // Text only ever goes in through textContent, so data can never become markup.
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (text !== undefined) { e.textContent = text; }
    for (var i = 3; i < arguments.length; i++) { if (arguments[i]) { e.appendChild(arguments[i]); } }
    return e;
  }
  function fill(t, v) { return t.replace(/\{(\w+)\}/g, function (_, k) { return v[k]; }); }
  function num(v, m, mean) {
    // An average of whole numbers needs a decimal, or 3.6 and 4.4 both read as 4.
    var digits = mean && !m.digits && !m.pct && v < 100 ? 1 : m.digits;
    var text = (m.pct ? 100 * v : v).toLocaleString(D.locale, { minimumFractionDigits: digits, maximumFractionDigits: digits });
    return m.pct ? text + (D.lang === "fr" ? "\u00a0%" : "%") : text;
  }
  function count(n, words) { return n + " " + words[n === 1 || (n === 0 && D.lang === "fr") ? 0 : 1]; }
  function options(select, list, chosen) {
    select.textContent = "";
    list.forEach(function (o) {
      var e = el("option", "", o[1]); e.value = o[0]; e.selected = o[0] === String(chosen); select.appendChild(e);
    });
  }

  // Ratios are worked out from totals, so an average never gives a short match extra weight.
  function parts(m, side, key) {
    var a = m[side], b = m[side === "a" ? "b" : "a"], g = m.s[side === "a" ? 0 : 1];
    var share = { possession: "passes", field_tilt: "final_third_passes" }[key];
    if (share) { return a[share] === null ? null : [a[share], a[share] + b[share]]; }
    if (key === "pass_rate") { return [a.passes_completed, a.passes]; }
    if (key === "conversion") { return [g, a.shots]; }
    return a[key] === null ? null : [a[key], 1];
  }
  function average(list, side, key) {
    var top = 0, base = 0, n = 0;
    list.forEach(function (m) { var p = parts(m, side, key); if (p) { top += p[0]; base += p[1]; n += 1; } });
    return { v: n && base ? top / base : null, n: n };
  }
  function chosen() {
    return D.matches.filter(function (m) { return m.g === state.team && (!state.tour || m.t === state.tour); });
  }

  // Two-sided bars: Canada on the left, the other team on the right.
  function pairs(list, rightName) {
    var box = el("div", "pairs");
    box.appendChild(el("div", "pair top", undefined, el("b", "", D.team), el("span"), el("b", "", rightName)));
    var shown = D.measures.filter(function (m) { return state.all || m.core; }), group = "";
    shown.forEach(function (m) {
      if (m.g !== group) { group = m.g; box.appendChild(el("h3", "", D.groups[group])); }
      var a = average(list, "a", m.k), b = average(list, "b", m.k), name = el("span", "name", m.n);
      if (a.v === null) {
        name.appendChild(el("small", "", T.missing));
        box.appendChild(el("div", "pair none", undefined, el("span", "", "–"), name, el("span", "", "–")));
        return;
      }
      if (a.n < list.length) { name.appendChild(el("small", "", fill(T.covered, { a: a.n, b: list.length }))); }
      var max = Math.max(a.v, b.v) || 1, left = el("i", "bar on"), right = el("i", "bar");
      left.style.width = (100 * a.v / max) + "%"; right.style.width = (100 * b.v / max) + "%";
      box.appendChild(el("div", "pair", undefined,
        el("span", "side", undefined, el("b", "", num(a.v, m, a.n > 1)), el("span", "rail", undefined, left)), name,
        el("span", "side", undefined, el("span", "rail", undefined, right), el("b", "", num(b.v, m, b.n > 1)))));
    });
    var more = el("button", "more", state.all ? T.less : T.more);
    more.type = "button";
    more.addEventListener("click", function () { state.all = !state.all; draw(); out.querySelector(".more").focus(); });
    box.appendChild(more);
    return box;
  }

  function summary() {
    var list = chosen(), w = 0, d = 0, l = 0, f = 0, a = 0;
    list.forEach(function (m) {
      f += m.s[0]; a += m.s[1];
      if (m.s[0] > m.s[1]) { w += 1; } else if (m.s[0] < m.s[1]) { l += 1; } else { d += 1; }
    });
    out.appendChild(el("p", "headline", list.length + " " + (list.length === 1 ? T.match : T.matches) + " · " + count(w, T.won) + ", " +
      count(d, T.drawn) + ", " + count(l, T.lost) + " · " + fill(T.goals, { a: f, b: a })));
    out.appendChild(el("p", "fine", T.average));
    out.appendChild(pairs(list, T.opponents));
  }

  function trend() {
    var m = D.measures.filter(function (x) { return x.k === state.measure; })[0], list = chosen(), max = 0, tour = "", any = false;
    out.appendChild(el("p", "headline", m.n));
    out.appendChild(el("p", "fine", m.d));
    var legend = el("p", "legend", undefined, el("i", "bar on"), el("span", "", D.team), el("i", "bar"), el("span", "", T.opponents));
    var rows = list.map(function (x) {
      var v = ["a", "b"].map(function (s) { var p = parts(x, s, m.k); return p && p[1] ? p[0] / p[1] : p ? 0 : null; });
      if (v[0] !== null) { any = true; max = Math.max(max, v[0], v[1]); }
      return [x, v];
    });
    if (!any) { out.appendChild(el("p", "", T.none_trend)); return; }
    out.appendChild(legend);
    rows.forEach(function (r) {
      var x = r[0], v = r[1];
      if (x.t !== tour) { tour = x.t; out.appendChild(el("h3", "tour", tour)); }
      var go = el("button", "go-match", x.o + " " + x.s[0] + "–" + x.s[1]);
      go.type = "button"; go.title = T.open;
      go.addEventListener("click", function () { state.view = "match"; state.match = x.id; draw(); $("match").focus(); });
      var label = el("span", "who", undefined, go, el("small", "", x.day + (x.src === "FIFA" && m.both ? " · " + T.fifa_row : "")));
      var bars = el("span", "bars");
      if (v[0] === null) { bars.appendChild(el("small", "", T.missing)); } else {
        v.forEach(function (value, i) {
          var bar = el("i", i ? "bar" : "bar on"); bar.style.width = (84 * value / (max || 1)) + "%";
          bars.appendChild(el("span", "one", undefined, bar, el("b", "", num(value, m))));
        });
      }
      out.appendChild(el("div", "trend", undefined, label, bars));
    });
  }

  function match() {
    var x = D.matches[state.match];
    out.appendChild(el("p", "headline", D.team + " " + x.s[0] + "–" + x.s[1] + " " + x.o));
    out.appendChild(el("p", "fine", x.t + " · " + x.day + ". " +
      (x.src === "FIFA" ? T.from_fifa : fill(T.from_sb, { p: x.a.distance_km === null ? T.phys_no : T.phys_yes }))));
    out.appendChild(pairs([x], x.o));
  }

  function draw() {
    var own = D.matches.filter(function (m) { return m.g === state.team; }), tours = [];
    own.forEach(function (m) { if (tours.indexOf(m.t) < 0) { tours.push(m.t); } });
    if (tours.indexOf(state.tour) < 0) { state.tour = ""; }
    options($("tour"), [["", T.all_tournaments]].concat(tours.map(function (t) { return [t, t]; })), state.tour);
    options($("measure"), D.measures.map(function (m) { return [m.k, m.n]; }), state.measure);
    var pick = chosen().slice().reverse();
    if (state.match === null || !pick.some(function (m) { return m.id === state.match; })) { state.match = pick[0].id; }
    options($("match"), pick.map(function (m) { return [String(m.id), m.o + " " + m.s[0] + "–" + m.s[1] + ", " + m.day]; }), state.match);
    $("c-measure").hidden = state.view !== "trend";
    $("c-match").hidden = state.view !== "match";
    document.querySelectorAll("[data-team]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.team === state.team)); });
    document.querySelectorAll("[data-view]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.view === state.view)); });
    out.textContent = "";
    ({ summary: summary, trend: trend, match: match })[state.view]();
  }

  document.querySelectorAll("[data-team]").forEach(function (b) {
    b.addEventListener("click", function () { state.team = b.dataset.team; state.match = null; draw(); });
  });
  document.querySelectorAll("[data-view]").forEach(function (b) {
    b.addEventListener("click", function () { state.view = b.dataset.view; draw(); });
  });
  $("tour").addEventListener("change", function (e) { state.tour = e.target.value; draw(); });
  $("measure").addEventListener("change", function (e) { state.measure = e.target.value; draw(); });
  $("match").addEventListener("change", function (e) { state.match = Number(e.target.value); draw(); });
  $("app").hidden = false;
  draw();
})();
