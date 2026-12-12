(async function () {
  var f = document.getElementById("rule-form"), grid;
  var objects = (await api("GET", "/api/v1/objects")).objects, roles = (await api("GET", "/api/v1/roles")).roles;
  var SH = { private: "Private", public_read: "Public read only", public_rw: "Public read/write" };
  var ul = document.getElementById("defaults");
  objects.forEach(function (o) { ul.appendChild(el("li", { text: o.label + " — " + SH[o.sharing_model] })); document.getElementById("r-obj").appendChild(el("option", { value: o.api_name, text: o.label })); });
  roles.forEach(function (r) { document.getElementById("r-role").appendChild(el("option", { value: r.id, text: r.name })); });
  async function fieldsFor() {
    var m = await api("GET", "/api/v1/objects/" + f.object.value), sel = document.getElementById("r-field"); sel.replaceChildren();
    m.fields.forEach(function (x) { sel.appendChild(el("option", { value: x.api_name, text: x.label })); });
  }
  f.object.addEventListener("change", fieldsFor);
  async function load() {
    var rules = (await api("GET", "/api/v1/sharing-rules")).rules;
    if (grid) return grid.setRows(rules);
    grid = Grid({ root: document.getElementById("rules"), id: "sharing-rules", rows: rules, exportName: "sharing-rules", searchPlaceholder: "Search rules…", empty: "No sharing rules yet",
      columns: [
        { key: "name", label: "Rule", filter: true },
        { key: "object", label: "Object", filter: "select", options: objects.map(function (o) { return o.api_name; }) },
        { key: "cond", label: "Condition", filter: true, value: function (r) { return r.criteria_field + (r.criteria_op === "eq" ? " = " : " ≠ ") + r.criteria_value; } },
        { key: "role", label: "Role", filter: true },
        { key: "access", label: "Access", type: "badge", filter: "select", options: ["Read", "Read & edit"], value: function (r) { return r.access === "edit" ? "Read & edit" : "Read"; } },
        { key: "del", label: "", sortable: false, exportValue: function () { return ""; }, render: function (r) {
          var d = el("button", { type: "button", class: "btn small", text: "Delete" }), armed = false;
          d.addEventListener("click", async function () { if (!armed) { armed = true; d.textContent = "Confirm"; return; } await api("DELETE", "/api/v1/sharing-rules/" + r.id); load(); });
          return d; } }
      ] });
  }
  f.addEventListener("submit", async function (e) {
    e.preventDefault(); show("rule-error", "");
    try {
      await api("POST", "/api/v1/sharing-rules", { name: f.name.value, object: f.object.value, criteria_field: f.criteria_field.value, criteria_op: f.criteria_op.value,
        criteria_value: f.criteria_value.value, role_id: f.role_id.value, access: f.access.value });
      f.name.value = ""; f.criteria_value.value = ""; load();
    } catch (err) { show("rule-error", err.message); }
  });
  if (objects.length) fieldsFor();
  load();
})();
