(async function () {
  var OPS = [["eq", "is"], ["neq", "is not"], ["gt", "is greater than"], ["lt", "is less than"], ["contains", "contains"], ["empty", "is empty"], ["not_empty", "is not empty"]];
  var objects = (await api("GET", "/api/v1/objects")).objects, users = (await api("GET", "/api/v1/directory/users")).users;
  var metaCache = {}, grids = {};
  async function fieldsOf(obj) { if (!metaCache[obj]) metaCache[obj] = (await api("GET", "/api/v1/objects/" + obj)).fields; return metaCache[obj]; }
  function opt(v, t) { return el("option", { value: v, text: t }); }
  function fill(sel, items, blank) { sel.replaceChildren(); if (blank) sel.appendChild(opt("", blank)); items.forEach(function (i) { sel.appendChild(opt(i[0], i[1])); }); }
  document.querySelectorAll(".obj-select").forEach(function (s) { fill(s, objects.map(function (o) { return [o.api_name, o.label]; })); });
  document.querySelectorAll(".user-select").forEach(function (s) { fill(s, users.map(function (u) { return [u.id, u.name]; })); });

  // ---- tabs
  document.querySelectorAll(".tab").forEach(function (t) {
    t.addEventListener("click", function () {
      document.querySelectorAll(".tab").forEach(function (x) { x.classList.toggle("on", x === t); x.setAttribute("aria-selected", String(x === t)); });
      document.querySelectorAll("[data-pane]").forEach(function (p) { p.hidden = p.dataset.pane !== t.dataset.tab; });
      if (t.dataset.tab === "log") loadLog();
    });
  });

  // ---- condition builder
  function condBuilder(box, getObj) {
    var rows = el("div", { class: "cond-rows" }), add = el("button", { type: "button", class: "btn small", text: "Add condition" });
    box.append(el("h3", { text: "Conditions" }), rows, add);
    async function addRow() {
      if (rows.children.length >= 8) return;
      var f = (await fieldsOf(getObj())).map(function (x) { return [x.api_name, x.label]; });
      var fs = el("select", { "aria-label": "Field" }), os = el("select", { "aria-label": "Operator" }), v = el("input", { placeholder: "Value", "aria-label": "Value" }), rm = el("button", { type: "button", class: "btn small", text: "✕", "aria-label": "Remove condition" });
      fill(fs, f); fill(os, OPS);
      os.addEventListener("change", function () { v.hidden = os.value === "empty" || os.value === "not_empty"; });
      var row = el("div", { class: "cond-row" }, [fs, os, v, rm]); rm.addEventListener("click", function () { row.remove(); }); rows.appendChild(row);
    }
    add.addEventListener("click", addRow);
    return { get: function () { return Array.prototype.map.call(rows.children, function (r) { var s = r.querySelectorAll("select,input"); return { field: s[0].value, op: s[1].value, value: s[2].value }; }); },
             reset: function () { rows.replaceChildren(); }, rebuild: function () { rows.replaceChildren(); } };
  }
  function bind(form) {
    var cb = condBuilder(form.querySelector(".cond-box"), function () { return form.object.value; });
    form.object.addEventListener("change", function () { cb.rebuild(); if (form.error_field) loadErrField(); if (form.id === "flow-form") actions.rebuild(); });
    return cb;
  }
  var valForm = document.getElementById("val-form"), flowForm = document.getElementById("flow-form"), apprForm = document.getElementById("appr-form");
  async function loadErrField() { fill(valForm.error_field, (await fieldsOf(valForm.object.value)).map(function (x) { return [x.api_name, x.label]; }), "— Top of the form —"); }
  var valCond = bind(valForm), flowCond = bind(flowForm), apprCond = bind(apprForm);
  loadErrField();

  // ---- flow action builder
  var actBox = flowForm.querySelector(".act-box"), actions = { rebuild: function () { actBox.replaceChildren(); addAction(); } };
  async function addAction() {
    var fields = (await fieldsOf(flowForm.object.value)).filter(function (f) { return f.type !== "lookup"; }).map(function (x) { return [x.api_name, x.label]; });
    var type = el("select", { "aria-label": "Action" }), body = el("div", { class: "act-body" }), rm = el("button", { type: "button", class: "btn small", text: "✕", "aria-label": "Remove action" });
    fill(type, [["set_field", "Update a field"], ["send_email", "Send an email"], ["assign_owner", "Change owner"], ["create_record", "Create a record"], ["start_approval", "Start an approval"]]);
    var row = el("div", { class: "act-row" }, [type, body, rm]), parts = {};
    function draw() {
      body.replaceChildren(); parts = {};
      if (type.value === "set_field") { parts.field = el("select", { "aria-label": "Field" }); fill(parts.field, fields); parts.value = el("input", { placeholder: "New value, e.g. Approved or {{name}}", "aria-label": "Value" }); body.append(parts.field, parts.value); }
      else if (type.value === "send_email") { parts.to = el("input", { placeholder: "owner, me or an email address", value: "owner", "aria-label": "To" }); parts.subject = el("input", { placeholder: "Subject (merge: {{name}})", "aria-label": "Subject" }); parts.body = el("textarea", { rows: "2", placeholder: "Body (merge: {{amount}})", "aria-label": "Body" }); body.append(parts.to, parts.subject, parts.body); }
      else if (type.value === "assign_owner") { parts.user = el("select", { "aria-label": "New owner" }); fill(parts.user, users.map(function (u) { return [u.id, u.name]; })); body.appendChild(parts.user); }
      else if (type.value === "create_record") { parts.obj = el("select", { "aria-label": "Object" }); fill(parts.obj, objects.map(function (o) { return [o.api_name, o.label]; })); parts.data = el("textarea", { rows: "3", placeholder: "One field=value per line, e.g.\nname=Follow up {{name}}\npriority=High", "aria-label": "Values" }); body.append(parts.obj, parts.data); }
      else if (type.value === "start_approval") { parts.proc = el("select", { "aria-label": "Process" }); api("GET", "/api/v1/automation/approval-processes").then(function (r) { fill(parts.proc, r.processes.filter(function (p) { return p.object === flowForm.object.value; }).map(function (p) { return [p.id, p.name]; })); }); body.appendChild(parts.proc); }
    }
    type.addEventListener("change", draw); rm.addEventListener("click", function () { row.remove(); }); draw();
    row.get = function () {
      var t = type.value;
      if (t === "set_field") return { type: t, field: parts.field.value, value: parts.value.value };
      if (t === "send_email") return { type: t, to: parts.to.value, subject: parts.subject.value, body: parts.body.value };
      if (t === "assign_owner") return { type: t, user_id: parts.user.value };
      if (t === "create_record") return { type: t, object: parts.obj.value, data: kv(parts.data.value) };
      return { type: t, process_id: parts.proc.value };
    };
    actBox.appendChild(row);
  }
  document.getElementById("add-action").addEventListener("click", addAction); addAction();
  function kv(text) { var o = {}; text.split("\n").forEach(function (l) { var i = l.indexOf("="); if (i > 0) o[l.slice(0, i).trim()] = l.slice(i + 1).trim(); }); return o; }
  function pairs(text) { var o = kv(text); return Object.keys(o).map(function (k) { return { field: k, value: o[k] }; }); }

  // ---- submit
  async function save(url, body, form, cond, after) {
    show("auto-error", "");
    try { await api("POST", url, body); form.reset(); if (cond) cond.reset(); after(); }
    catch (e) { show("auto-error", e.message + (e.data && e.data.fields ? " " + Object.values(e.data.fields).join(" ") : "")); }
  }
  valForm.addEventListener("submit", function (e) { e.preventDefault(); save("/api/v1/automation/rules", { object: valForm.object.value, kind: "validation", name: valForm.name.value, conditions: valCond.get(), error_message: valForm.error_message.value, error_field: valForm.error_field.value }, valForm, valCond, loadAll); });
  flowForm.addEventListener("submit", function (e) { e.preventDefault(); save("/api/v1/automation/rules", { object: flowForm.object.value, kind: "flow", name: flowForm.name.value, trigger: flowForm.trigger.value, conditions: flowCond.get(), actions: Array.prototype.map.call(actBox.children, function (r) { return r.get(); }) }, flowForm, flowCond, function () { actions.rebuild(); loadAll(); }); });
  apprForm.addEventListener("submit", function (e) { e.preventDefault(); save("/api/v1/automation/approval-processes", { object: apprForm.object.value, name: apprForm.name.value, approver_id: apprForm.approver_id.value, conditions: apprCond.get(), on_approve: pairs(apprForm.on_approve.value), on_reject: pairs(apprForm.on_reject.value), lock_record: apprForm.lock_record.checked }, apprForm, apprCond, loadAll); });

  // ---- lists
  function condText(cs) { return (cs || []).map(function (c) { return c.field + " " + (OPS.filter(function (o) { return o[0] === c.op; })[0] || [0, c.op])[1] + (c.value ? " " + c.value : ""); }).join(" AND ") || "Always"; }
  function actText(as) { return as.map(function (a) { return a.type === "set_field" ? "set " + a.field + " = " + a.value : a.type === "send_email" ? "email " + a.to : a.type === "assign_owner" ? "change owner" : a.type === "create_record" ? "create " + a.object : "start approval"; }).join("; "); }
  function toggle(url) { return function (r) { var cb = el("input", { type: "checkbox", "aria-label": "Active: " + r.name }); cb.checked = r.active; cb.addEventListener("change", async function () { try { await api("PATCH", url + r.id, { active: cb.checked }); show("auto-error", ""); } catch (e) { cb.checked = !cb.checked; show("auto-error", e.message); } }); return cb; }; }
  function del(url) { return function (r) { var d = el("button", { type: "button", class: "btn small", text: "Delete" }), armed = false; d.addEventListener("click", async function () { if (!armed) { armed = true; d.textContent = "Confirm"; return; } try { await api("DELETE", url + r.id); loadAll(); } catch (e) { show("auto-error", e.message); armed = false; d.textContent = "Delete"; } }); return d; }; }
  function mk(id, rows, columns, name) { if (grids[id]) return grids[id].setRows(rows); grids[id] = Grid({ root: document.getElementById(id), id: id, rows: rows, columns: columns, exportName: name, searchPlaceholder: "Search…", empty: "Nothing here yet" }); }
  async function loadAll() {
    var rules = (await api("GET", "/api/v1/automation/rules")).rules, procs = (await api("GET", "/api/v1/automation/approval-processes")).processes;
    var base = function (extra) { return [{ key: "name", label: "Name", filter: true }, { key: "object", label: "Object", filter: "select", options: objects.map(function (o) { return o.api_name; }) }].concat(extra); };
    var ctl = function (url) { return [{ key: "active", label: "On", type: "badge", filter: "select", options: ["Yes", "No"], value: function (r) { return r.active ? "Yes" : "No"; }, render: toggle(url) }, { key: "del", label: "", sortable: false, exportValue: function () { return ""; }, render: del(url) }]; };
    mk("val-grid", rules.filter(function (r) { return r.kind === "validation"; }), base([{ key: "cond", label: "When", filter: true, value: function (r) { return condText(r.conditions); } }, { key: "error_message", label: "Message", filter: true }].concat(ctl("/api/v1/automation/rules/"))), "validation-rules");
    mk("flow-grid", rules.filter(function (r) { return r.kind === "flow"; }), base([{ key: "trigger", label: "Runs", type: "badge", filter: "select", options: ["create", "update", "create_update"] }, { key: "cond", label: "When", filter: true, value: function (r) { return condText(r.conditions); } }, { key: "act", label: "Actions", filter: true, value: function (r) { return actText(r.actions); } }].concat(ctl("/api/v1/automation/rules/"))), "flows");
    mk("appr-grid", procs, base([{ key: "approver_name", label: "Approver", filter: true }, { key: "cond", label: "Entry criteria", value: function (r) { return condText(r.conditions); } }, { key: "lock", label: "Locks record", type: "badge", value: function (r) { return r.lock_record ? "Yes" : "No"; } }].concat(ctl("/api/v1/automation/approval-processes/"))), "approval-processes");
  }
  async function loadLog() {
    var e = (await api("GET", "/api/v1/automation/log")).entries;
    mk("log-grid", e, [{ key: "created_at", label: "When", type: "date", filter: "range", value: function (x) { return x.created_at; }, render: function (x) { return new Date(x.created_at).toLocaleString(); } }, { key: "rule", label: "Rule", filter: true }, { key: "status", label: "Result", type: "badge", filter: "select", options: ["ok", "error"] }, { key: "detail", label: "Detail", filter: true }], "automation-log");
  }
  loadAll().catch(function (e) { show("auto-error", e.message); });
})();
