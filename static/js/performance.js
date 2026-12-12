(async function () {
  var NS = "http://www.w3.org/2000/svg";
  var q = new URLSearchParams(location.search);
  var state = { period: ["month", "quarter", "year"].indexOf(q.get("period")) >= 0 ? q.get("period") : "month", on: q.get("on") || "", user: q.get("user") || "", metric: "" };
  var data = null, currency = "USD";
  var ICONS = { revenue_won: "i-dollar", deals_won: "i-trophy", pipeline_created: "i-trend", quotes_sent: "i-file", meetings: "i-calendar", new_leads: "i-userplus", qualified_leads: "i-target", campaigns_run: "i-megaphone", shipments_booked: "i-truck", gross_margin: "i-chart" };
  var METRIC_KEYS = ["revenue_won", "deals_won", "pipeline_created", "quotes_sent", "meetings", "new_leads", "qualified_leads", "campaigns_run", "shipments_booked", "gross_margin"];
  function icon(id) { var s = document.createElementNS(NS, "svg"); s.setAttribute("class", "i"); var u = document.createElementNS(NS, "use"); u.setAttribute("href", "#" + id); s.appendChild(u); return s; }
  function initials(n) { return (n || "?").split(/\s+/).slice(0, 2).map(function (w) { return w.charAt(0); }).join("").toUpperCase(); }
  var BADGE = { achieved: ["ok", "Target reached"], on_track: ["info", "On track"], at_risk: ["warn", "At risk"], behind: ["bad", "Behind"], no_target: ["", "No target"] };

  function money(v, compact) {
    try { return new Intl.NumberFormat(undefined, { style: "currency", currency: currency, maximumFractionDigits: 0, notation: compact ? "compact" : "standard" }).format(v || 0); }
    catch (e) { return String(Math.round(v || 0)); }
  }
  function fmt(unit, v, compact) { return unit === "money" ? money(v, compact) : new Intl.NumberFormat().format(Math.round((v || 0) * 100) / 100); }
  function mk(tag, attrs) { var n = document.createElementNS(NS, tag); Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); }); return n; }
  function bar(pct, tone, mark) {
    var f = el("span", { class: "bar-fill " + (tone || "") }); f.style.setProperty("width", Math.max(0, Math.min(100, pct)) + "%");
    var b = el("div", { class: "bar" }, [f]);
    if (mark != null) { var m = el("i", { class: "bar-mark" }); m.style.setProperty("left", Math.max(0, Math.min(100, mark)) + "%"); b.appendChild(m); }
    return b;
  }
  function tone(status) { return { achieved: "good", on_track: "good", at_risk: "amber", behind: "red" }[status] || ""; }
  function url() {
    var p = new URLSearchParams(); p.set("period", state.period); if (state.on) p.set("on", state.on); if (state.user) p.set("user", state.user);
    return p.toString();
  }

  async function load() {
    show("pf-error", "");
    try { data = await api("GET", "/api/v1/performance?" + url()); } catch (e) { show("pf-error", e.message); return; }
    currency = data.currency;
    history.replaceState(null, "", "?" + url());
    render();
  }

  function render() {
    var d = data, s = d.subject;
    var levels = { executive: "Executive dashboard", manager: "Manager dashboard", member: "Team member dashboard" };
    document.getElementById("pf-eyebrow").textContent = (levels[d.level] || "Dashboard") + (s.role ? " · " + s.role : "");
    document.getElementById("pf-title").textContent = s.is_me ? "Welcome back, " + s.name.split(" ")[0] : s.name;
    document.getElementById("pf-avatar").textContent = initials(s.name);
    hero(d);
    document.getElementById("pf-sub").textContent = s.team ? "Results of " + s.name + " and " + s.team_size + " team member" + (s.team_size === 1 ? "" : "s") + " against target."
      : (s.is_me ? "Your results against your targets." : s.name + "'s results against target.");
    var acts = document.getElementById("pf-actions"); acts.replaceChildren();
    if (!s.is_me) acts.appendChild(el("button", { type: "button", class: "btn", id: "pf-back", text: "Back to my dashboard" }));
    if (d.can_set_targets) acts.appendChild(el("a", { class: "btn primary", href: "/workspace/targets", text: "Set targets" }));
    var back = document.getElementById("pf-back"); if (back) back.addEventListener("click", function () { state.user = ""; load(); });
    document.querySelectorAll("#pf-period .tab").forEach(function (t) { t.setAttribute("aria-selected", String(t.dataset.p === state.period)); });
    document.getElementById("pf-label").textContent = d.period.label;
    document.getElementById("pf-elapsed-text").textContent = d.period.elapsed_pct + "% of the period passed" + (d.period.days_left ? " · " + d.period.days_left + " day" + (d.period.days_left === 1 ? "" : "s") + " left" : "");
    document.getElementById("pf-elapsed").style.setProperty("width", d.period.elapsed_pct + "%");

    var cards = document.getElementById("pf-cards"); cards.replaceChildren();
    var empty = document.getElementById("pf-empty"), hasTarget = d.cards.some(function (c) { return c.target > 0; });
    empty.hidden = hasTarget;
    if (!hasTarget) {
      document.getElementById("pf-empty-text").textContent = d.can_set_targets ? "Set monthly targets for your team and this dashboard fills itself from the live CRM records." : "Targets are set by your manager. Results appear here as soon as targets exist.";
      document.getElementById("pf-empty-link").hidden = !d.can_set_targets;
    }
    d.cards.forEach(function (c) {
      var b = BADGE[c.status] || BADGE.no_target;
      var ico = el("span", { class: "pf-ico mc" + Math.max(0, METRIC_KEYS.indexOf(c.metric)) }, [icon(ICONS[c.metric] || "i-chart")]);
      var kids = [
        el("div", { class: "pf-card-top" }, [el("div", {}, [ico, el("span", { text: c.label })]), c.target ? el("span", { class: "badge " + b[0], text: b[1] }) : el("span")]),
        el("strong", { class: "pf-big", text: fmt(c.unit, c.actual, c.unit === "money" && c.actual >= 1e7) }),
        el("small", { class: "muted", text: c.target ? "of " + fmt(c.unit, c.target) + " target" + (c.pct != null ? " · " + c.pct + "%" : "") : "no target set" })
      ];
      if (c.target) kids.push(bar(c.pct || 0, tone(c.status), c.target ? Math.min(100, 100 * c.expected / c.target) : null));
      var foot = [];
      if (c.target && c.remaining > 0 && c.per_day) foot.push(c.unit === "count" && c.per_day < 1 ? (Math.round(1 / c.per_day) <= 1 ? "1 per day needed" : "1 every " + Math.round(1 / c.per_day) + " days needed") : fmt(c.unit, c.per_day) + " per day needed");
      else if (c.target && c.remaining > 0) foot.push(fmt(c.unit, c.remaining) + " to go");
      if (c.forecast != null && c.target) foot.push("Forecast " + fmt(c.unit, c.forecast, true));
      if (foot.length) kids.push(el("small", { class: "muted", text: foot.join(" · ") }));
      var card = el("button", { type: "button", class: "pf-card", "data-status": c.status, "data-metric": c.metric, "aria-pressed": String(state.metric === c.metric) }, kids);
      card.addEventListener("click", function () { state.metric = c.metric; document.getElementById("pf-trend-metric").value = c.metric; loadTrend(); markCards(); });
      cards.appendChild(card);
    });
    teamTable(); panels(); trendSelect();
  }
  function hero(d) {
    var withT = d.cards.filter(function (c) { return c.target > 0; });
    var overall = withT.length ? Math.round(100 * withT.reduce(function (a, c) { return a + Math.min(c.actual / c.target, 1); }, 0) / withT.length) : 0;
    document.getElementById("pf-ring-num").textContent = withT.length ? overall + "%" : "–";
    document.getElementById("pf-ring-val").style.setProperty("stroke-dasharray", overall + " 100");
    var cnt = { achieved: 0, on_track: 0, at_risk: 0, behind: 0 };
    withT.forEach(function (c) { cnt[c.status] = (cnt[c.status] || 0) + 1; });
    var box = document.getElementById("pf-stats"); box.replaceChildren();
    [["g", cnt.achieved, "Targets reached"], ["b", cnt.on_track, "On track"], ["a", cnt.at_risk, "At risk"], ["r", cnt.behind, "Behind pace"]].forEach(function (x) {
      box.appendChild(el("div", { class: "pf-stat" }, [el("i", { class: x[0] }), el("strong", { text: String(x[1]) }), el("span", { text: x[2] })]));
    });
  }
  function markCards() { document.querySelectorAll(".pf-card").forEach(function (c) { c.setAttribute("aria-pressed", String(c.dataset.metric === state.metric)); }); }

  function teamTable() {
    var card = document.getElementById("pf-team-card"), d = data;
    card.hidden = !d.team.length;
    if (!d.team.length) return;
    document.getElementById("pf-team-title").textContent = d.level === "executive" ? "Teams and people" : "My team";
    var shown = d.cards.map(function (c) { return c.metric; });
    var head = document.querySelector("#pf-team thead"), body = document.querySelector("#pf-team tbody");
    head.replaceChildren(); body.replaceChildren();
    head.appendChild(el("tr", {}, [el("th", { text: "Name" }), el("th", { text: "Overall" })].concat(shown.map(function (m) { return el("th", { text: d.metrics[m].label }); }))));
    d.team.forEach(function (r, idx) {
      var nameBtn = el("button", { type: "button", class: "link-btn", text: r.name });
      nameBtn.addEventListener("click", function () { state.user = r.id; load(); window.scrollTo({ top: 0, behavior: "smooth" }); });
      var overall = r.overall == null ? el("span", { class: "muted", text: "–" }) : el("div", { class: "pf-overall" }, [bar(r.overall, r.overall >= 100 ? "good" : r.overall >= 60 ? "" : "red"), el("strong", { text: r.overall + "%" })]);
      var who = el("div", { class: "pf-who" }, [el("span", { class: "pf-rank" + (idx < 3 && r.overall != null ? " r" + (idx + 1) : ""), text: String(idx + 1) }), el("span", { class: "pf-mini-av", text: initials(r.name) }),
        el("div", { class: "nm" }, [nameBtn, el("small", { class: "muted", text: r.role + (r.team ? " · " + r.members + " people" : "") })])]);
      var tds = [el("td", {}, [who]), el("td", {}, [overall])];
      shown.forEach(function (m) {
        var c = r.metrics[m], u = d.metrics[m].unit;
        tds.push(el("td", {}, c.target ? [el("span", { text: fmt(u, c.actual, true) + " / " + fmt(u, c.target, true) }), bar(c.pct || 0, c.pct >= 100 ? "good" : c.pct >= 60 ? "" : "red"), el("small", { class: "muted", text: c.pct + "%" })]
          : [el("span", { class: "muted", text: fmt(u, c.actual, true) })]));
      });
      body.appendChild(el("tr", {}, tds));
    });
  }

  function panels() {
    var p = data.panels, any;
    function sec(id, on) { document.getElementById(id).hidden = !on; }
    function rows(id, list, build, none) { var b = document.getElementById(id); b.replaceChildren(); if (!list.length) b.appendChild(el("p", { class: "muted", text: none })); list.forEach(function (x) { b.appendChild(build(x)); }); }
    sec("pf-pipe-card", !!p.pipeline); sec("pf-soon-card", !!p.pipeline);
    if (p.pipeline) {
      var mx = Math.max.apply(null, p.pipeline.stages.map(function (s) { return s.amount; }).concat([1]));
      rows("pf-pipe", p.pipeline.stages, function (s) { return el("div", { class: "bar-row" }, [el("span", { text: s.stage + " (" + s.count + ")" }), bar(100 * s.amount / mx), el("strong", { text: fmt("money", s.amount, true) })]); }, "");
      rows("pf-soon", p.pipeline.closing_soon, function (r) { return el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/opportunity/" + r.id, text: r.name }), el("small", { class: r.close_date && r.close_date < data.period.today ? "late" : "muted", text: fmt("money", r.amount) + " · " + r.stage + (r.close_date ? (r.close_date < data.period.today ? " · overdue since " : " · due ") + r.close_date : "") + (r.owner && !data.subject.is_me ? " · " + r.owner : "") })]); }, "No open deals.");
    }
    sec("pf-leads-card", !!p.leads);
    if (p.leads) {
      var src = Object.keys(p.leads.by_source), smx = Math.max.apply(null, Object.values(p.leads.by_source).concat([1]));
      rows("pf-leads", src, function (k) { return el("div", { class: "bar-row" }, [el("span", { text: k }), bar(100 * p.leads.by_source[k] / smx), el("strong", { text: String(p.leads.by_source[k]) })]); }, "No leads created in this period.");
    }
    sec("pf-camp-card", !!(p.campaigns && p.campaigns.length));
    if (p.campaigns) rows("pf-camp", p.campaigns, function (c) { return el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/campaign/" + c.id, text: c.name }), el("small", { class: "muted", text: c.status + " · budget " + (c.budget != null ? money(c.budget) : "–") + " · spent " + (c.actual_cost != null ? money(c.actual_cost) : "–") })]); }, "");
    var a = p.activity; sec("pf-act-card", true);
    var box = document.getElementById("pf-act"); box.replaceChildren();
    box.appendChild(el("p", {}, [el("strong", { class: a.overdue_tasks ? "late" : "", text: String(a.overdue_tasks) }), text(" overdue task" + (a.overdue_tasks === 1 ? "" : "s") + " · "), el("strong", { text: String(a.due_today) }), text(" due today")]));
    if (!a.meetings.length) box.appendChild(el("p", { class: "muted", text: "No meetings or calls in the next 7 days." }));
    a.meetings.forEach(function (m) { box.appendChild(el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/event/" + m.id, text: m.name }), el("small", { class: "muted", text: (m.start || "").replace("T", " ").slice(0, 16) + (m.type ? " · " + m.type : "") + (m.owner && !data.subject.is_me ? " · " + m.owner : "") })])); });
    sec("pf-log-card", !!p.logistics);
    if (p.logistics) {
      var l = p.logistics, lb = document.getElementById("pf-log"); lb.replaceChildren();
      [["Active shipments", l.active], ["Running late", l.late_count, l.late_count], ["Customs holds", l.customs_held, l.customs_held], ["Open freight quotes", l.open_quotes], ["Licences due in 30 days", l.licences_due_30], ["Expired licences", l.licences_expired, l.licences_expired], ["Margin this month", money(l.margin_month, true)]].forEach(function (x) {
        lb.appendChild(el("div", { class: "bar-row kv" }, [el("span", { text: x[0] }), el("span"), el("strong", { class: x[2] ? "late" : "", text: String(x[1]) })]));
      });
    }
  }

  function trendSelect() {
    var sel = document.getElementById("pf-trend-metric"), cards = data.cards;
    document.getElementById("pf-trend-card").hidden = !cards.length;
    if (!cards.length) return;
    if (!cards.some(function (c) { return c.metric === state.metric; })) state.metric = cards[0].metric;
    sel.replaceChildren();
    cards.forEach(function (c) { var o = el("option", { value: c.metric, text: c.label }); sel.appendChild(o); });
    sel.value = state.metric; markCards(); loadTrend();
  }
  var trendSeq = 0;
  async function loadTrend() {
    var seq = ++trendSeq, t;
    try { t = await api("GET", "/api/v1/performance/trend?metric=" + state.metric + "&period=" + state.period + (state.on ? "&on=" + state.on : "") + (state.user ? "&user=" + state.user : "")); } catch (e) { return; }
    if (seq !== trendSeq) return;
    var host = document.getElementById("pf-trend"); host.replaceChildren();
    var W = 560, H = 230, pad = 36, n = t.points.length;
    var max = Math.max.apply(null, t.points.map(function (p) { return Math.max(p.actual, p.target); }).concat([1]));
    var svg = mk("svg", { viewBox: "0 0 " + W + " " + H, class: "chart-svg", preserveAspectRatio: "xMidYMid meet" });
    for (var g = 0; g <= 4; g++) {
      var y = 14 + (H - 14 - 30) * g / 4;
      svg.appendChild(mk("line", { x1: pad + 20, x2: W - 6, y1: y, y2: y, class: "grid-line" }));
      var tx = mk("text", { x: pad + 14, y: y + 4, class: "axis", "text-anchor": "end" }); tx.textContent = fmt(t.unit, max * (1 - g / 4), true); svg.appendChild(tx);
    }
    var bw = (W - pad - 28) / n, base = H - 30, plot = base - 14;
    t.points.forEach(function (p, i) {
      var x = pad + 24 + i * bw, inner = bw - 16, h = plot * p.actual / max;
      svg.appendChild(mk("rect", { x: x, y: base - h, width: inner, height: Math.max(h, 0), rx: 4, class: "tbar" }));
      if (p.target) { var ty = base - plot * p.target / max; svg.appendChild(mk("line", { x1: x - 3, x2: x + inner + 3, y1: ty, y2: ty, class: "tgt-line" })); }
      var lab = mk("text", { x: x + inner / 2, y: H - 10, class: "axis", "text-anchor": "middle" }); lab.textContent = p.label.split(" ")[0] + (t.points.length > 6 ? "" : " " + p.label.split(" ")[1].slice(2)); svg.appendChild(lab);
      var tip = mk("title", {}); tip.textContent = p.label + ": " + fmt(t.unit, p.actual) + (p.target ? " of " + fmt(t.unit, p.target) : ""); var hit = mk("rect", { x: x, y: 10, width: inner, height: plot + 4, class: "hit" }); hit.appendChild(tip); svg.appendChild(hit);
    });
    host.appendChild(svg);
  }

  document.querySelectorAll("#pf-period .tab").forEach(function (t) { t.addEventListener("click", function () { state.period = t.dataset.p; load(); }); });
  document.getElementById("pf-prev").addEventListener("click", function () { state.on = data.period.prev; load(); });
  document.getElementById("pf-next").addEventListener("click", function () { state.on = data.period.next; load(); });
  document.getElementById("pf-today").addEventListener("click", function () { state.on = ""; load(); });
  document.getElementById("pf-trend-metric").addEventListener("change", function (e) { state.metric = e.target.value; markCards(); loadTrend(); });
  load();
})();
