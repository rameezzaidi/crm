(async function () {
  var form = document.getElementById("rep-form"), objects = [], cache = {}, grid, current = null, lastResult = null;
  var OPS = [["eq", "is"], ["neq", "is not"], ["contains", "contains"], ["gt", "greater than"], ["lt", "less than"], ["empty", "is empty"], ["not_empty", "is not empty"]];
  function fill(sel, items, first) { sel.replaceChildren(); if (first) sel.appendChild(el("option", { value: "", text: first })); items.forEach(function (i) { sel.appendChild(el("option", { value: i[0], text: i[1] })); }); }
  async function fieldsOf(o) { if (!cache[o]) cache[o] = (await api("GET", "/api/v1/objects/" + o)).fields; return cache[o]; }
  objects = (await api("GET", "/api/v1/objects")).objects || [];
  fill(form.object, objects.map(function (o) { return [o.api_name, o.label]; }));
  var condBox = form.querySelector(".cond-box");
  function addCond(fields) {
    var f = el("select", { "aria-label": "Field" }), op = el("select", { "aria-label": "Operator" }), v = el("input", { placeholder: "Value", "aria-label": "Value" }), rm = el("button", { type: "button", class: "btn small", text: "✕", "aria-label": "Remove filter" });
    fill(f, fields.map(function (x) { return [x.api_name, x.label]; })); fill(op, OPS);
    op.addEventListener("change", function () { v.hidden = op.value === "empty" || op.value === "not_empty"; });
    var row = el("div", { class: "cond-row" }, [f, op, v, rm]); rm.addEventListener("click", function () { row.remove(); });
    row.get = function () { return { field: f.value, op: op.value, value: v.value }; }; condBox.appendChild(row);
  }
  var seq = 0;
  async function reset() {
    var mine = ++seq, fields = await fieldsOf(form.object.value);
    if (mine !== seq) return;  // a newer object choice is already being drawn
    condBox.replaceChildren(el("p", { class: "muted", text: "Only records that match ALL of these filters are used." }));
    var add = el("button", { type: "button", class: "btn small", text: "Add filter" }); add.addEventListener("click", function () { addCond(fields); }); condBox.appendChild(add);
    fill(form.group_by, fields.map(function (x) { return [x.api_name, x.label]; }), "— No grouping —");
    fill(form.agg_field, fields.filter(function (x) { return ["number", "currency", "percent"].indexOf(x.type) >= 0; }).map(function (x) { return [x.api_name, x.label]; }));
    fill(form.columns, fields.map(function (x) { return [x.api_name, x.label]; }));
  }
  form.object.addEventListener("change", reset); await reset();

  async function run(rep) {
    current = rep; show("rep-error", "");
    try {
      var r = await api("GET", "/api/v1/reports/" + rep.id + "/run"); lastResult = r;
      document.getElementById("rep-out").hidden = false; document.getElementById("rep-title").textContent = rep.name;
      renderReport(document.getElementById("rep-result"), r); document.getElementById("rep-out").scrollIntoView({ block: "nearest" });
    } catch (e) { show("rep-error", e.message); }
  }
  async function load() {
    var reps = (await api("GET", "/api/v1/reports")).reports;
    if (grid) return grid.setRows(reps);
    grid = Grid({ root: document.getElementById("rep-list"), id: "reports", rows: reps, exportName: "reports", searchPlaceholder: "Search reports…", empty: "No reports yet — build the first one above", pageSize: 10,
      columns: [
        { key: "name", label: "Report", filter: true, render: function (r) { var a = el("a", { href: "#", text: r.name }); a.addEventListener("click", function (e) { e.preventDefault(); run(r); }); return a; } },
        { key: "object", label: "Object", filter: true },
        { key: "chart", label: "Shown as", filter: "select", options: ["table", "bar", "metric"] },
        { key: "group_by", label: "Grouped by", filter: true },
        { key: "agg_op", label: "Calculation" }] });
  }
  form.addEventListener("submit", async function (e) {
    e.preventDefault(); show("rep-error", "");
    var body = { object: form.object.value, name: form.name.value, chart: form.chart.value, group_by: form.group_by.value, agg_op: form.agg_op.value, agg_field: form.agg_op.value === "count" ? "" : form.agg_field.value,
      columns: Array.prototype.map.call(form.columns.selectedOptions, function (o) { return o.value; }), filters: Array.prototype.map.call(condBox.querySelectorAll(".cond-row"), function (r) { return r.get(); }) };
    try { var rep = await api("POST", "/api/v1/reports", body); form.name.value = ""; await load(); run(rep); } catch (err) { show("rep-error", err.message + (err.data && err.data.fields ? " (" + Object.keys(err.data.fields).join(", ") + ")" : "")); }
  });
  document.getElementById("rep-del").addEventListener("click", async function () {
    if (!current || !confirmTwice(this)) return;
    try { await api("DELETE", "/api/v1/reports/" + current.id); document.getElementById("rep-out").hidden = true; current = null; load(); } catch (e) { show("rep-error", e.message); }
  });
  var armed = null;
  function confirmTwice(b) { if (armed === b) { armed = null; b.textContent = "Delete report"; return true; } armed = b; b.textContent = "Click again to confirm"; setTimeout(function () { armed = null; b.textContent = "Delete report"; }, 4000); return false; }
  document.getElementById("rep-csv").addEventListener("click", function () {
    if (!lastResult) return;
    function q(v) { v = v == null ? "" : String(v); if (/^[=+\-@\t\r]/.test(v)) v = "'" + v; return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
    var lines = [lastResult.columns.map(function (c) { return q(c.label); }).join(",")];
    lastResult.rows.forEach(function (r) { lines.push(lastResult.columns.map(function (c) { return q(r.values[c.api_name]); }).join(",")); });
    if (lastResult.groups.length) { lines.push(""); lines.push("Group,Value,Records"); lastResult.groups.forEach(function (g) { lines.push([q(g.label), g.value, g.count].join(",")); }); }
    var a = el("a", { href: URL.createObjectURL(new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv" })), download: "report.csv" }); document.body.appendChild(a); a.click(); a.remove();
  });
  load().catch(function (e) { show("rep-error", e.message); });
})();
