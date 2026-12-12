(async function () {
  var grid, sel = document.getElementById("profile-select");
  var profiles = (await api("GET", "/api/v1/profiles")).profiles, pname = {};
  profiles.forEach(function (p) { pname[p.id] = p.name; });
  profiles.forEach(function (p) { var o = el("option", { value: p.id, text: p.name }); sel.appendChild(o); });
  function btn(label, fn) { var b = el("button", { type: "button", class: "btn small", text: label }); b.addEventListener("click", fn); return b; }
  function btn(label, fn) { var b = el("button", { type: "button", class: "btn small", text: label }); b.addEventListener("click", fn); return b; }
  async function load() {
    var users = (await api("GET", "/api/v1/users")).users;
    if (grid) return grid.setRows(users);
    grid = Grid({
      root: document.getElementById("grid"), id: "users", rows: users, sort: "full_name", exportName: "users", searchPlaceholder: "Search users…",
      columns: [
        { key: "full_name", label: "Name", filter: true },
        { key: "email", label: "Email", filter: true },
        { key: "profile", label: "Profile", filter: true, value: function (u) { return pname[u.profile_id] || ""; } },
        { key: "status", label: "Status", type: "badge", filter: "select", options: ["active", "invited", "frozen", "deactivated"] },
        { key: "mfa_enabled", label: "Two-step", type: "badge", filter: "select", options: ["On", "Off"], value: function (u) { return u.mfa_enabled ? "On" : "Off"; } },
        { key: "last_login_at", label: "Last sign-in", type: "date", filter: "range", value: function (u) { return u.last_login_at; }, render: function (u) { return u.last_login_at ? new Date(u.last_login_at).toLocaleString() : ""; } },
        { key: "actions", label: "Actions", sortable: false, exportValue: function () { return ""; }, render: function (u) {
          var actions = el("div", { class: "row-actions" });
          if (u.status === "active") actions.appendChild(btn("Freeze", function () { act(u.id, { status: "frozen" }); }));
          else if (u.status !== "invited") actions.appendChild(btn("Activate", function () { act(u.id, { status: "active" }); }));
          if (u.status !== "deactivated") actions.appendChild(btn("Deactivate", function () { act(u.id, { status: "deactivated" }); }));
          if (u.mfa_enabled) actions.appendChild(btn("Reset MFA", async function () { await api("POST", "/api/v1/users/" + u.id + "/reset-mfa"); load(); }));
          return actions; } }
      ]
    });
  }
  async function act(id, body) { try { await api("PATCH", "/api/v1/users/" + id, body); show("user-error", ""); } catch (e) { show("user-error", e.message); } load(); }
  document.getElementById("user-form").addEventListener("submit", async function (e) {
    e.preventDefault(); var f = e.target; show("user-error", "");
    try { await api("POST", "/api/v1/users", { full_name: f.full_name.value, email: f.email.value, profile_id: f.profile_id.value }); f.reset(); load(); }
    catch (err) { show("user-error", err.message); }
  });
  load();
})();
