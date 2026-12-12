(async function () {
  var api0 = document.getElementById("setup").dataset.api, meta, TYPES = ["text", "longtext", "number", "currency", "percent", "date", "datetime", "checkbox", "picklist", "email", "phone", "url", "lookup"];
  var ff = document.getElementById("field-form"), sf = document.getElementById("set-form"), fgrid;
  TYPES.forEach(function (t) { document.getElementById("ftype").appendChild(el("option", { value: t, text: t })); });
  api("GET", "/api/v1/objects").then(function (r) { r.objects.forEach(function (o) { document.getElementById("flook").appendChild(el("option", { value: o.api_name, text: o.label })); }); });
  ff.type.addEventListener("change", function () { document.getElementById("pick-wrap").hidden = ff.type.value !== "picklist"; document.getElementById("look-wrap").hidden = ff.type.value !== "lookup"; });
  ff.label.addEventListener("input", function () { if (!ff.api_name.dataset.touched) ff.api_name.value = ff.label.value.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, ""); });
  ff.api_name.addEventListener("input", function () { ff.api_name.dataset.touched = "1"; });
  var layout = [];

  async function load() {
    meta = await api("GET", "/api/v1/objects/" + api0);
    sf.label.value = meta.label; sf.plural_label.value = meta.plural_label; sf.sharing_model.value = meta.sharing_model;
    var cfg = {
      root: document.getElementById("fields"), id: "fields:" + api0, rows: meta.fields, exportName: api0 + "-fields", searchPlaceholder: "Search fields…",
      columns: [
        { key: "label", label: "Label", filter: true },
        { key: "api_name", label: "API name", filter: true },
        { key: "type", label: "Type", type: "badge", filter: "select", options: TYPES, value: function (f) { return f.type + (f.lookup_object ? " → " + f.lookup_object : ""); } },
        { key: "required", label: "Required", type: "badge", filter: "select", options: ["Yes", "No"], value: function (f) { return f.required ? "Yes" : "No"; } },
        { key: "list", label: "List column", sortable: false, value: function (f) { return meta.list_columns.indexOf(f.api_name) >= 0 ? "Yes" : "No"; }, render: function (f) {
          var col = el("input", { type: "checkbox", "aria-label": "List column " + f.label }); col.checked = meta.list_columns.indexOf(f.api_name) >= 0;
          col.addEventListener("change", async function () {
            var cols = meta.list_columns.filter(function (c) { return c !== f.api_name; }); if (col.checked) cols.push(f.api_name);
            await api("PATCH", "/api/v1/objects/" + api0, { list_columns: cols }); meta.list_columns = cols;
          });
          return col; } },
        { key: "del", label: "", sortable: false, exportValue: function () { return ""; }, render: function (f) {
          if (f.is_standard) return "";
          var d = el("button", { type: "button", class: "btn small", text: "Delete" }), armed = false;
          d.addEventListener("click", async function () {
            if (!armed) { armed = true; d.textContent = "Confirm"; return; }
            await api("DELETE", "/api/v1/objects/" + api0 + "/fields/" + f.id); load();
          });
          return d; } }
      ]
    };
    if (fgrid) fgrid.setRows(meta.fields); else fgrid = Grid(cfg);
    layout = JSON.parse(JSON.stringify(meta.layout)); drawLayout();
  }

  function drawLayout() {
    var box = document.getElementById("layout"); box.replaceChildren();
    var names = meta.fields.map(function (f) { return f.api_name; });
    var label = function (n) { var f = meta.fields.filter(function (x) { return x.api_name === n; })[0]; return f ? f.label : n; };
    layout.forEach(function (s, si) {
      var title = el("input", { value: s.title, "aria-label": "Section title" }); title.addEventListener("input", function () { s.title = title.value; });
      var ul = el("ul", { class: "plain chips" });
      s.fields.forEach(function (n, i) {
        var up = el("button", { type: "button", class: "btn small", text: "↑", "aria-label": "Move up" }), dn = el("button", { type: "button", class: "btn small", text: "↓", "aria-label": "Move down" }), rm = el("button", { type: "button", class: "btn small", text: "✕", "aria-label": "Remove" });
        up.addEventListener("click", function () { if (i > 0) { s.fields.splice(i - 1, 0, s.fields.splice(i, 1)[0]); drawLayout(); } });
        dn.addEventListener("click", function () { if (i < s.fields.length - 1) { s.fields.splice(i + 1, 0, s.fields.splice(i, 1)[0]); drawLayout(); } });
        rm.addEventListener("click", function () { s.fields.splice(i, 1); drawLayout(); });
        ul.appendChild(el("li", {}, [el("span", { text: label(n) }), up, dn, rm]));
      });
      var used = {}; layout.forEach(function (x) { x.fields.forEach(function (n) { used[n] = 1; }); });
      var add = el("select", { "aria-label": "Add field to section" }, [el("option", { value: "", text: "+ Add field…" })].concat(names.filter(function (n) { return !used[n]; }).map(function (n) { return el("option", { value: n, text: label(n) }); })));
      add.addEventListener("change", function () { if (add.value) { s.fields.push(add.value); drawLayout(); } });
      var del = el("button", { type: "button", class: "btn small", text: "Remove section" }); del.addEventListener("click", function () { layout.splice(si, 1); drawLayout(); });
      box.appendChild(el("div", { class: "card inner" }, [title, ul, el("div", { class: "row" }, [add, del])]));
    });
  }
  document.getElementById("add-section").addEventListener("click", function () { layout.push({ title: "New section", fields: [] }); drawLayout(); });
  document.getElementById("save-layout").addEventListener("click", async function () {
    show("layout-error", ""); document.getElementById("layout-ok").hidden = true;
    try { await api("PATCH", "/api/v1/objects/" + api0, { layout: layout }); document.getElementById("layout-ok").hidden = false; } catch (e) { show("layout-error", e.message); }
  });
  sf.addEventListener("submit", async function (e) {
    e.preventDefault(); show("set-error", ""); document.getElementById("set-ok").hidden = true;
    try { await api("PATCH", "/api/v1/objects/" + api0, { label: sf.label.value, plural_label: sf.plural_label.value, sharing_model: sf.sharing_model.value }); document.getElementById("set-ok").hidden = false; }
    catch (err) { show("set-error", err.message); }
  });
  ff.addEventListener("submit", async function (e) {
    e.preventDefault(); show("field-error", "");
    var body = { api_name: ff.api_name.value, label: ff.label.value, type: ff.type.value, required: ff.required.checked, unique: ff.unique.checked };
    if (ff.type.value === "picklist") body.picklist_values = ff.picklist.value.split("\n").map(function (x) { return x.trim(); }).filter(Boolean);
    if (ff.type.value === "lookup") body.lookup_object = ff.lookup_object.value;
    try { await api("POST", "/api/v1/objects/" + api0 + "/fields", body); ff.reset(); ff.api_name.dataset.touched = ""; load(); }
    catch (err) { show("field-error", err.message + (err.data && err.data.fields ? " " + Object.values(err.data.fields).join(" ") : "")); }
  });
  load();
})();
