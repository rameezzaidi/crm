(async function () {
  var NS = "http://www.w3.org/2000/svg";
  document.getElementById("today").textContent = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  var d;
  try { d = await api("GET", "/api/v1/dashboard"); } catch (e) { return; }

  function kpi(name, value, sub) {
    var c = document.querySelector('[data-kpi="' + name + '"]');
    if (!c) return;
    if (value === null) { c.hidden = true; return; }
    c.querySelector(".num").textContent = value;
    if (sub !== undefined) c.querySelector("small").textContent = sub;
  }
  if (d.users) {
    kpi("users", d.users.active, d.users.invited + " invited · " + d.users.frozen + " frozen");
    kpi("live", d.live_sessions);
    kpi("mfa", d.users.mfa_percent + "%");
  } else {
    kpi("users", null); kpi("mfa", null);
    kpi("live", d.my_sessions, "your active sessions");
  }
  if (d.signins) kpi("failed", d.failed_7d); else kpi("failed", null);

  // bar chart (SVG, no inline styles so the strict CSP is happy)
  var chart = document.getElementById("chart"), card = document.getElementById("chart-card");
  if (!d.signins) { card.hidden = true; } else {
    var W = 560, H = 220, pad = 28, max = Math.max.apply(null, d.signins.map(function (s) { return s.ok + s.failed; }).concat([4]));
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.setAttribute("class", "chart-svg"); svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    function mk(tag, attrs) { var n = document.createElementNS(NS, tag); Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); }); return n; }
    for (var g = 0; g <= 4; g++) {
      var y = pad + (H - pad * 2) * g / 4;
      svg.appendChild(mk("line", { x1: pad, x2: W - 8, y1: y, y2: y, class: "grid-line" }));
      var t = mk("text", { x: pad - 6, y: y + 4, class: "axis", "text-anchor": "end" }); t.textContent = Math.round(max * (1 - g / 4)); svg.appendChild(t);
    }
    var bw = (W - pad - 16) / d.signins.length;
    d.signins.forEach(function (s, i) {
      var x = pad + 8 + i * bw, inner = bw - 18, hOk = (H - pad * 2) * s.ok / max, hBad = (H - pad * 2) * s.failed / max;
      var base = H - pad;
      if (s.ok) svg.appendChild(mk("rect", { x: x, y: base - hOk, width: inner, height: hOk, rx: 4, class: "bar ok" }));
      if (s.failed) svg.appendChild(mk("rect", { x: x, y: base - hOk - hBad, width: inner, height: hBad, rx: 4, class: "bar bad" }));
      var lab = mk("text", { x: x + inner / 2, y: H - 8, class: "axis", "text-anchor": "middle" });
      lab.textContent = new Date(s.date + "T00:00:00").toLocaleDateString(undefined, { weekday: "short" }); svg.appendChild(lab);
      var tip = mk("title", {}); tip.textContent = s.date + ": " + s.ok + " successful, " + s.failed + " failed";
      var hit = mk("rect", { x: x, y: pad, width: inner, height: H - pad * 2, class: "hit" }); hit.appendChild(tip); svg.appendChild(hit);
    });
    chart.appendChild(svg);
  }

  // activity timeline
  var ul = document.getElementById("activity"); ul.replaceChildren();
  if (!d.recent) { document.getElementById("activity-card").hidden = true; return; }
  if (!d.recent.length) ul.appendChild(el("li", { class: "muted", text: "No activity yet." }));
  d.recent.forEach(function (a) {
    var label = a.action.replace(/[._]/g, " ");
    ul.appendChild(el("li", {}, [el("span", { class: "tl-dot" }), el("div", {}, [el("strong", { text: label }),
      el("small", { class: "muted", text: new Date(a.created_at).toLocaleString() })])]));
  });
})();
