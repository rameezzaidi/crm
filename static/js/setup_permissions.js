(async function () {
  var sel = document.getElementById("profile"), data, pid, mgrid, fgrid;
  (await api("GET", "/api/v1/profiles")).profiles.forEach(function (p) { sel.appendChild(el("option", { value: p.id, text: p.name })); });
  var FLAGS = ["read", "create", "edit", "delete", "view_all", "modify_all"];
  async function load() {
    pid = sel.value; data = await api("GET", "/api/v1/profiles/" + pid + "/permissions");
    document.getElementById("admin-note").hidden = !data.profile.is_admin; document.getElementById("require-mfa").checked = data.profile.require_mfa; document.getElementById("fields-card").hidden = true;
    var FL = { read: "Read", create: "Create", edit: "Edit", delete: "Delete", view_all: "View all", modify_all: "Modify all" };
    var rows = data.objects;
    if (mgrid) return mgrid.setRows(rows);
    var cols = [{ key: "label", label: "Object", filter: true }];
    FLAGS.forEach(function (fl) {
      cols.push({ key: fl, label: FL[fl], type: "badge", filter: "select", options: ["Yes", "No"], value: function (o) { return data.profile.is_admin || o[fl] ? "Yes" : "No"; }, render: function (o) {
        var cb = el("input", { type: "checkbox", "aria-label": o.label + " " + fl }); cb.checked = data.profile.is_admin || o[fl]; cb.disabled = data.profile.is_admin;
        cb.addEventListener("change", async function () {
          var body = {}; body[fl] = cb.checked;
          try { await api("PUT", "/api/v1/profiles/" + pid + "/permissions/objects/" + o.api_name, body); show("perm-error", ""); } catch (e) { show("perm-error", e.message); }
          load();
        });
        return cb; } });
    });
    cols.push({ key: "fields", label: "Fields", sortable: false, exportValue: function () { return ""; }, render: function (o) { var b = el("button", { type: "button", class: "btn small", text: "Fields" }); b.addEventListener("click", function () { showFields(o); }); return b; } });
    mgrid = Grid({ root: document.getElementById("matrix"), id: "perm-matrix", rows: rows, exportName: "permissions", searchPlaceholder: "Search objects…", columns: cols, pageSize: 25 });
  }
  function showFields(o) {
    var card = document.getElementById("fields-card"); card.hidden = false;
    document.getElementById("fields-title").textContent = "Field security · " + o.label;
    var rows = o.fields;
    var cfg = [{ key: "label", label: "Field", filter: true },
      { key: "can_read", label: "Visible", type: "badge", filter: "select", options: ["Yes", "No"], value: function (f) { return f.can_read ? "Yes" : "No"; }, render: function (f) { return f._r; } },
      { key: "can_edit", label: "Editable", type: "badge", filter: "select", options: ["Yes", "No"], value: function (f) { return f.can_edit ? "Yes" : "No"; }, render: function (f) { return f._w; } }];
    rows.forEach(function (f) {
      var r = el("input", { type: "checkbox", "aria-label": f.label + " visible" }), w = el("input", { type: "checkbox", "aria-label": f.label + " editable" });
      r.checked = f.can_read; w.checked = f.can_read && f.can_edit; r.disabled = w.disabled = data.profile.is_admin;
      async function save() { try { await api("PUT", "/api/v1/profiles/" + pid + "/permissions/fields/" + f.id, { can_read: r.checked, can_edit: w.checked }); show("perm-error", ""); } catch (e) { show("perm-error", e.message); } f.can_read = r.checked; f.can_edit = w.checked && r.checked; w.checked = f.can_edit; }
      r.addEventListener("change", function () { if (!r.checked) w.checked = false; save(); }); w.addEventListener("change", function () { if (w.checked) r.checked = true; save(); });
      f._r = r; f._w = w;
    });
    document.getElementById("fields").replaceChildren(); fgrid = Grid({ root: document.getElementById("fields"), id: "perm-fields", rows: rows, exportName: "field-security", searchPlaceholder: "Search fields…", columns: cfg, pageSize: 50 });
    card.scrollIntoView({ behavior: "smooth" });
  }
  document.getElementById("require-mfa").addEventListener("change", async function (e) {
    try { await api("PUT", "/api/v1/profiles/" + pid + "/require-mfa", { require_mfa: e.target.checked }); show("perm-error", ""); } catch (err) { show("perm-error", err.message); e.target.checked = !e.target.checked; }
  });
  sel.addEventListener("change", load);
  var std = Array.prototype.filter.call(sel.options, function (o) { return o.text === "Standard User"; })[0]; if (std) sel.value = std.value;
  load();
})();
