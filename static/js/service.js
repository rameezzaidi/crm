(async function () {
  var STATUS = ["New", "In progress", "Waiting on customer", "Escalated", "Resolved", "Closed"], grid;
  var SLA = { breached: "Breached", due_soon: "Due soon", ok: "On track", done: "Done" };
  function kpi(label, value, tone) { return el("div", { class: "kpi " + (tone || "") }, [el("p", { class: "muted", text: label }), el("strong", { text: String(value) })]); }
  function bars(title, map, tone) {
    var max = Math.max.apply(null, Object.keys(map).map(function (k) { return map[k]; }).concat([1])), box = el("section", { class: "card bar-card" }, [el("h2", { text: title })]);
    Object.keys(map).forEach(function (k) {
      var fill = el("span", { class: "bar-fill " + (tone || "") }); fill.style.setProperty("width", Math.round(100 * map[k] / max) + "%");
      box.appendChild(el("div", { class: "bar-row" }, [el("span", { text: k }), el("div", { class: "bar" }, [fill]), el("strong", { text: String(map[k]) })]));
    });
    return box;
  }
  async function move(id, status) {
    show("svc-error", "");
    try { await api("POST", "/api/v1/service/cases/" + id + "/status", { status: status }); } catch (e) { show("svc-error", e.message); }
    load();
  }
  async function load() {
    var d = await api("GET", "/api/v1/service/console");
    var k = document.getElementById("kpis"); k.replaceChildren(kpi("Open cases", d.open), kpi("SLA breached", d.breached, d.breached ? "alert" : ""), kpi("Due in 4 hours", d.due_soon, d.due_soon ? "warn" : ""), kpi("Resolved / closed", d.resolved));
    var b = document.getElementById("bars"); b.replaceChildren(bars("Open by priority", d.by_priority, "pri"), bars("All cases by status", d.by_status));
    if (grid) return grid.setRows(d.queue);
    grid = Grid({ root: document.getElementById("queue"), id: "svc-queue", rows: d.queue, exportName: "case-queue", searchPlaceholder: "Search cases…", empty: "No open cases", pageSize: 25,
      rowHref: function (r) { return "/workspace/o/case/" + r.id; },
      columns: [
        { key: "number", label: "Case", filter: true, render: function (r) { return el("a", { href: "/workspace/o/case/" + r.id, text: r.number || "—" }); } },
        { key: "subject", label: "Subject", filter: true },
        { key: "account", label: "Account", filter: true },
        { key: "priority", label: "Priority", type: "badge", filter: "select", options: ["Critical", "High", "Medium", "Low"] },
        { key: "queue", label: "Queue", filter: "select", options: ["General support", "Technical", "Billing", "Logistics"] },
        { key: "sla_state", label: "SLA", type: "badge", filter: "select", options: ["Breached", "Due soon", "On track"], value: function (r) { return SLA[r.sla_state]; } },
        { key: "sla_due", label: "Due", type: "date", filter: "range", value: function (r) { return r.sla_due; }, render: function (r) { return r.sla_due ? new Date(r.sla_due).toLocaleString() : ""; } },
        { key: "owner", label: "Owner", filter: true },
        { key: "status", label: "Status", sortable: false, exportValue: function (r) { return r.status; }, render: function (r) {
          if (!d.can_edit) return r.status;
          var s = el("select", { "aria-label": "Status of " + r.number }, STATUS.map(function (x) { return el("option", { value: x, text: x }); })); s.value = r.status;
          s.addEventListener("change", function () { move(r.id, s.value); }); return s; } }
      ] });
  }
  load().catch(function (e) { show("svc-error", e.message); });
})();
