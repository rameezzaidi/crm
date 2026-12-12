(async function () {
  var me = await api("GET", "/api/v1/me");
  var status = document.getElementById("mfa-status"), start = document.getElementById("mfa-start"), setup = document.getElementById("mfa-setup");
  function render() {
    status.textContent = me.mfa_enabled ? "Two-step sign-in is ON." : "Two-step sign-in is OFF.";
    start.hidden = me.mfa_enabled; setup.hidden = true;
  }
  render();
  start.addEventListener("click", async function () {
    show("mfa-error", "");
    try {
      var r = await api("POST", "/api/v1/auth/mfa/enroll");
      document.getElementById("mfa-qr").src = r.qr_data_url;
      document.getElementById("mfa-secret").textContent = r.secret;
      setup.hidden = false; start.hidden = true;
    } catch (e) { show("mfa-error", e.message); }
  });
  document.getElementById("mfa-confirm").addEventListener("submit", async function (e) {
    e.preventDefault(); show("mfa-error", "");
    try { await api("POST", "/api/v1/auth/mfa/enroll/confirm", { code: e.target.code.value }); location.href = "/workspace"; }
    catch (err) { show("mfa-error", err.message); }
  });
  document.getElementById("pw-form").addEventListener("submit", async function (e) {
    e.preventDefault(); var f = e.target; show("pw-error", ""); document.getElementById("pw-ok").hidden = true;
    try { await api("POST", "/api/v1/auth/password/change", { current: f.current.value, new: f.new.value }); f.reset(); document.getElementById("pw-ok").hidden = false; }
    catch (err) { show("pw-error", err.message); }
  });
  async function sessions() {
    var ul = document.getElementById("sessions"); ul.replaceChildren();
    (await api("GET", "/api/v1/auth/sessions")).sessions.forEach(function (s) {
      var li = el("li", { text: (s.ip || "unknown IP") + " · " + new Date(s.last_seen_at).toLocaleString() + (s.current ? " (this device) " : " ") });
      if (!s.current) { var b = el("button", { type: "button", class: "btn small", text: "Revoke" }); b.addEventListener("click", async function () { await api("DELETE", "/api/v1/auth/sessions/" + s.id); sessions(); }); li.appendChild(b); }
      ul.appendChild(li);
    });
  }
  sessions();
})();
