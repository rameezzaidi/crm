(async function () {
  var SH = { private: "Private", public_read: "Public read only", public_rw: "Public read/write" };
  var grid;
  async function load() {
    var objs = (await api("GET", "/api/v1/objects")).objects;
    if (grid) return grid.setRows(objs);
    grid = Grid({ root: document.getElementById("objs"), id: "setup-objects", rows: objs, sort: "label", exportName: "objects", searchPlaceholder: "Search objects…",
      columns: [
        { key: "label", label: "Object", filter: true, render: function (o) { return el("a", { href: "/workspace/setup/objects/" + o.api_name, text: o.label }); } },
        { key: "api_name", label: "API name", filter: true },
        { key: "type", label: "Type", type: "badge", filter: "select", options: ["Standard", "Custom"], value: function (o) { return o.is_standard ? "Standard" : "Custom"; } },
        { key: "sharing_model", label: "Default sharing", type: "badge", filter: "select", options: ["Private", "Public read only", "Public read/write"], value: function (o) { return SH[o.sharing_model]; } },
        { key: "open", label: "", sortable: false, render: function (o) { return el("a", { class: "btn small", href: "/workspace/o/" + o.api_name, text: "Open records" }); } }
      ] });
  }
  var f = document.getElementById("obj-form");
  f.label.addEventListener("input", function () { if (!f.api_name.dataset.touched) f.api_name.value = f.label.value.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, ""); });
  f.api_name.addEventListener("input", function () { f.api_name.dataset.touched = "1"; });
  f.addEventListener("submit", async function (e) {
    e.preventDefault(); show("obj-error", "");
    try { await api("POST", "/api/v1/objects", { api_name: f.api_name.value, label: f.label.value, plural_label: f.plural_label.value, sharing_model: f.sharing_model.value }); location.href = "/workspace/setup/objects/" + f.api_name.value; }
    catch (err) { show("obj-error", err.message + (err.data && err.data.fields ? " " + Object.values(err.data.fields).join(" ") : "")); }
  });
  load();
})();
