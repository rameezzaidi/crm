(async function () {
  var keyForm = document.getElementById("key-form"), hookForm = document.getElementById("hook-form"), kg, hg, dg;
  document.querySelectorAll("button.tab").forEach(function (t) { t.addEventListener("click", function () {
    document.querySelectorAll("button.tab").forEach(function (x) { x.classList.toggle("on", x === t); });
    document.querySelectorAll("[data-pane]").forEach(function (p) { p.hidden = p.dataset.pane !== t.dataset.tab; });
    document.getElementById("secret-box").hidden = true;
  }); });
  function secret(title, value) { document.getElementById("secret-title").textContent = title; document.getElementById("secret-val").textContent = value; document.getElementById("secret-box").hidden = false; document.getElementById("secret-box").scrollIntoView({ block: "nearest" }); }
  function toggle(label, onClick) { var b = el("button", { type: "button", class: "btn small", text: label }); b.addEventListener("click", onClick); return b; }
  var users = (await api("GET", "/api/v1/directory/users")).users, objs = (await api("GET", "/api/v1/objects")).objects;
  users.forEach(function (u) { keyForm.user_id.appendChild(el("option", { value: u.id, text: u.name })); });
  document.getElementById("hook-object").appendChild(el("option", { value: "", text: "Every object" }));
  objs.forEach(function (o) { document.getElementById("hook-object").appendChild(el("option", { value: o.api_name, text: o.label })); });

  async function loadKeys() {
    var rows = (await api("GET", "/api/v1/api-keys")).keys;
    if (kg) return kg.setRows(rows);
    kg = Grid({ root: document.getElementById("key-grid"), id: "keys", rows: rows, exportName: "api-keys", empty: "No API keys", pageSize: 10, columns: [
      { key: "name", label: "Name", filter: true }, { key: "prefix", label: "Key" }, { key: "user", label: "Acts as", filter: true }, { key: "scope", label: "Access", type: "badge", filter: "select", options: ["read", "write"] },
      { key: "active", label: "Active", type: "badge", value: function (r) { return r.active ? "on" : "off"; } },
      { key: "last_used_at", label: "Last used", render: function (r) { return r.last_used_at ? new Date(r.last_used_at).toLocaleString() : "never"; } },
      { key: "act", label: "", sortable: false, render: function (r) { return el("div", { class: "row-actions" }, [
        toggle(r.active ? "Switch off" : "Switch on", async function () { await api("PATCH", "/api/v1/api-keys/" + r.id, { active: !r.active }); loadKeys(); }),
        toggle("Delete", async function () { if (confirm_(this)) { await api("DELETE", "/api/v1/api-keys/" + r.id); loadKeys(); } })]); } }] });
  }
  var armed = null;
  function confirm_(b) { if (armed === b) { armed = null; return true; } armed = b; var t = b.textContent; b.textContent = "Sure?"; setTimeout(function () { armed = null; b.textContent = t; }, 3000); return false; }
  keyForm.addEventListener("submit", async function (e) {
    e.preventDefault(); show("int-error", "");
    try { var k = await api("POST", "/api/v1/api-keys", { name: keyForm.name.value, user_id: keyForm.user_id.value, scope: keyForm.scope.value }); secret("Your new API key", k.key); keyForm.name.value = ""; loadKeys(); } catch (err) { show("int-error", err.message); }
  });

  async function loadHooks() {
    var rows = (await api("GET", "/api/v1/webhooks")).webhooks;
    if (hg) hg.setRows(rows); else hg = Grid({ root: document.getElementById("hook-grid"), id: "hooks", rows: rows, exportName: "webhooks", empty: "No webhooks", pageSize: 10, columns: [
      { key: "name", label: "Name", filter: true }, { key: "url", label: "Address" }, { key: "object", label: "Object", render: function (r) { return r.object || "all"; } },
      { key: "events", label: "Events", render: function (r) { return r.events.join(", "); } },
      { key: "active", label: "Active", type: "badge", value: function (r) { return r.active ? "on" : "off"; } },
      { key: "act", label: "", sortable: false, render: function (r) { return el("div", { class: "row-actions" }, [
        toggle("Send test", async function () { show("int-error", ""); try { await api("POST", "/api/v1/webhooks/" + r.id + "/test"); loadDeliveries(); } catch (e) { show("int-error", e.message); } }),
        toggle(r.active ? "Switch off" : "Switch on", async function () { await api("PATCH", "/api/v1/webhooks/" + r.id, { active: !r.active }); loadHooks(); }),
        toggle("Delete", async function () { if (confirm_(this)) { await api("DELETE", "/api/v1/webhooks/" + r.id); loadHooks(); } })]); } }] });
    loadDeliveries();
  }
  async function loadDeliveries() {
    var rows = (await api("GET", "/api/v1/webhook-deliveries")).deliveries;
    if (dg) return dg.setRows(rows);
    dg = Grid({ root: document.getElementById("del-grid"), id: "deliveries", rows: rows, exportName: "webhook-deliveries", empty: "No deliveries yet", pageSize: 10, sort: "created_at", dir: "desc", columns: [
      { key: "created_at", label: "When", type: "date", value: function (r) { return r.created_at; }, render: function (r) { return new Date(r.created_at).toLocaleString(); } },
      { key: "webhook", label: "Webhook", filter: true }, { key: "event", label: "Event", filter: true }, { key: "object", label: "Object" },
      { key: "status", label: "Status", type: "badge", filter: "select", options: ["pending", "sent", "failed"] }, { key: "attempts", label: "Tries", type: "number" },
      { key: "error", label: "Last error" }] });
  }
  hookForm.addEventListener("submit", async function (e) {
    e.preventDefault(); show("int-error", "");
    var events = Array.prototype.filter.call(hookForm.querySelectorAll("input[name=ev]"), function (c) { return c.checked; }).map(function (c) { return c.value; });
    try { var h = await api("POST", "/api/v1/webhooks", { name: hookForm.name.value, url: hookForm.url.value, events: events, object: hookForm.object.value }); secret("Your webhook secret (use it to verify signatures)", h.secret); hookForm.name.value = ""; hookForm.url.value = ""; loadHooks(); } catch (err) { show("int-error", err.message + (err.data && err.data.fields && err.data.fields.url ? " (" + err.data.fields.url + ")" : "")); }
  });
  document.getElementById("deliver-now").addEventListener("click", async function () { show("int-error", ""); try { await api("POST", "/api/v1/webhooks/deliver-now"); loadDeliveries(); } catch (e) { show("int-error", e.message); } });

  async function mail() { var r = await api("GET", "/api/v1/email/inbound-token"); document.getElementById("mail-path").textContent = location.origin + r.path; document.getElementById("mail-state").textContent = r.set ? "(a token exists)" : "(no token yet)"; }
  document.getElementById("mail-token").addEventListener("click", async function () { show("int-error", ""); try { var r = await api("POST", "/api/v1/email/inbound-token"); secret("Your inbound-mail token (header X-Inbound-Token)", r.token); mail(); } catch (e) { show("int-error", e.message); } });
  await Promise.all([loadKeys(), loadHooks(), mail()]).catch(function (e) { show("int-error", e.message); });
})();
