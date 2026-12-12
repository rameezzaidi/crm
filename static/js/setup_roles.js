(async function () {
  var ugrid;
  var roles = [];
  function opts(sel, blank, skip) {
    sel.replaceChildren(el("option", { value: "", text: blank }));
    roles.forEach(function (r) { if (r.id !== skip) sel.appendChild(el("option", { value: r.id, text: r.name })); });
  }
  function node(r) {
    var li = el("li", {}), row = el("div", { class: "tree-row" }, [el("strong", { text: r.name }), el("span", { class: "muted", text: " · " + r.user_count + (r.user_count === 1 ? " user" : " users") })]);
    var move = el("select", { "aria-label": "Reports to" }); opts(move, "Top level", r.id); move.value = r.parent_id || "";
    move.addEventListener("change", async function () { try { await api("PATCH", "/api/v1/roles/" + r.id, { parent_id: move.value || null, set_parent: true }); show("role-error", ""); } catch (e) { show("role-error", e.message); } load(); });
    var del = el("button", { type: "button", class: "btn small", text: "Delete" }), armed = false;
    del.addEventListener("click", async function () {
      if (!armed) { armed = true; del.textContent = "Confirm"; return; }
      try { await api("DELETE", "/api/v1/roles/" + r.id); show("role-error", ""); } catch (e) { show("role-error", e.message); } load();
    });
    row.appendChild(move); row.appendChild(del); li.appendChild(row);
    var kids = roles.filter(function (x) { return x.parent_id === r.id; });
    if (kids.length) { var ul = el("ul", {}); kids.forEach(function (k) { ul.appendChild(node(k)); }); li.appendChild(ul); }
    return li;
  }
  async function load() {
    roles = (await api("GET", "/api/v1/roles")).roles;
    var tree = document.getElementById("tree"); tree.replaceChildren();
    var ids = roles.map(function (r) { return r.id; });
    roles.filter(function (r) { return !r.parent_id || ids.indexOf(r.parent_id) < 0; }).forEach(function (r) { tree.appendChild(node(r)); });
    if (!roles.length) tree.appendChild(el("li", { class: "muted", text: "No roles yet." }));
    opts(document.getElementById("parent-select"), "Top level", null);
    var users = (await api("GET", "/api/v1/users")).users.filter(function (u) { return u.status !== "deactivated"; });
    var rname = {}; roles.forEach(function (r) { rname[r.id] = r.name; });
    users.forEach(function (u) { u.role_name = u.role_id ? rname[u.role_id] || "" : "No role"; });
    if (ugrid) return ugrid.setRows(users);
    ugrid = Grid({ root: document.getElementById("users"), id: "role-users", rows: users, sort: "full_name", exportName: "user-roles", searchPlaceholder: "Search users…",
      columns: [
        { key: "full_name", label: "User", filter: true, render: function (u) { return u.full_name + " (" + u.email + ")"; }, exportValue: function (u) { return u.full_name + " (" + u.email + ")"; } },
        { key: "role_name", label: "Role", filter: true, render: function (u) {
          var sel = el("select", { "aria-label": "Role for " + u.full_name }); opts(sel, "— No role —", null); sel.value = u.role_id || "";
          sel.addEventListener("change", async function () { try { await api("PUT", "/api/v1/users/" + u.id + "/role", { role_id: sel.value || null }); show("assign-error", ""); } catch (e) { show("assign-error", e.message); } load(); });
          return sel; } }
      ] });
  }
  document.getElementById("role-form").addEventListener("submit", async function (e) {
    e.preventDefault(); var f = e.target; show("role-error", "");
    try { await api("POST", "/api/v1/roles", { name: f.name.value, parent_id: f.parent_id.value || null }); f.reset(); load(); } catch (err) { show("role-error", err.message); }
  });
  load();
})();
