(async function () {
  var api0 = document.getElementById("ctx").dataset.api;
  var meta = await api("GET", "/api/v1/objects/" + api0);
  var fields = {}; meta.fields.forEach(function (f) { fields[f.api_name] = f; });
  var first = null;
  // Every readable field can be shown; the object's configured list columns are visible by default.
  var listCols = meta.list_columns && meta.list_columns.length ? meta.list_columns : ["name"];
  var order = [meta.name_field || "name"].concat(listCols.filter(function (c) { return c !== (meta.name_field || "name"); }))
    .concat(meta.fields.map(function (f) { return f.api_name; }).filter(function (n) { return listCols.indexOf(n) < 0 && n !== (meta.name_field || "name"); }));
  var seen = {}, cols = [];
  order.forEach(function (n) {
    if (seen[n]) return; seen[n] = 1;
    var f = fields[n], isName = n === (meta.name_field || "name") || n === "name";
    if (!f && !isName) return;
    var t = f ? f.type : "text", c = { key: n, label: f ? f.label : "Name", hidden: listCols.indexOf(n) < 0 && !isName };
    if (isName && !f) c.label = "Name";
    if (isName) c.filter = true;
    if (isName) c.render = function (r) { return el("a", { href: "/workspace/o/" + api0 + "/" + r.id, text: r.name || "(no name)" }); };
    else if (t === "picklist") { c.type = "badge"; c.filter = "select"; c.options = f.picklist_values; c.value = function (r) { return r.data[n]; }; }
    else if (t === "number" || t === "currency" || t === "percent") { c.type = "number"; c.filter = "range"; c.total = true; c.money = t === "currency"; c.value = function (r) { return r.data[n]; };
      c.render = function (r) { var v = r.data[n]; return v == null || v === "" ? "" : fmt(f, v, null); }; }
    else if (t === "date" || t === "datetime") { c.type = "date"; c.filter = "range"; c.value = function (r) { return r.data[n]; }; c.render = function (r) { return r.data[n] ? fmt(f, r.data[n], null) : ""; }; }
    else if (t === "checkbox") { c.type = "badge"; c.filter = "select"; c.options = ["Yes", "No"]; c.value = function (r) { return r.data[n] === undefined ? "" : r.data[n] ? "Yes" : "No"; }; }
    else if (t === "lookup") { c.filter = false; c.sortable = false; c.value = function (r) { return r.data[n] ? "linked" : ""; }; c.render = function (r) { return r.data[n] ? el("a", { href: "/workspace/o/" + f.lookup_object + "/" + r.data[n], text: "Open" }) : ""; }; }
    else { c.filter = true; c.value = function (r) { return r.data[n]; }; if (t === "email" || t === "phone" || t === "url") c.render = function (r) { return r.data[n] ? fmt(f, r.data[n], null) : ""; }; }
    cols.push(c);
  });
  cols.push({ key: "owner_name", label: "Owner", sortable: false, filter: false, value: function (r) { return r.owner_name; }, render: function (r) { return el("span", { class: "owner-chip", text: r.owner_name }); } });
  cols.push({ key: "created_at", label: "Created", type: "date", hidden: true, filter: "range", value: function (r) { return r.created_at; }, render: function (r) { return new Date(r.created_at).toLocaleDateString(); } });

  function query(st) {
    var qs = "?q=" + encodeURIComponent(st.q) + "&sort=" + encodeURIComponent(st.sort || "created_at") + "&dir=" + (st.sort ? st.dir : "desc") + "&page=" + st.page + "&page_size=" + st.size;
    Object.keys(st.filters).forEach(function (k) {
      var f = st.filters[k], key = k === "owner_name" ? null : k;
      if (!key) return;
      if (f.v) qs += "&f_" + encodeURIComponent(key) + "=" + encodeURIComponent(fields[key] && fields[key].type === "checkbox" ? (f.v === "Yes" ? "true" : "false") : f.v);
      if (f.from) qs += "&f_" + encodeURIComponent(key) + "_from=" + encodeURIComponent(f.from);
      if (f.to) qs += "&f_" + encodeURIComponent(key) + "_to=" + encodeURIComponent(f.to);
    });
    return qs;
  }
  Grid({
    root: document.getElementById("grid"), id: "obj:" + api0, columns: cols, pageSize: 25, exportName: api0 + "-export",
    searchPlaceholder: "Search " + meta.plural_label.toLowerCase() + "…", empty: "No " + meta.plural_label.toLowerCase() + " yet",
    rowHref: function (r) { return "/workspace/o/" + api0 + "/" + r.id; },
    fetch: async function (st) { return api("GET", "/api/v1/objects/" + api0 + "/records" + query(st)); },
    onData: function (d) { document.getElementById("count").textContent = d.total.toLocaleString() + (d.total === 1 ? " record" : " records"); }
  });
})();
