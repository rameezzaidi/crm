(function () {
  var lf = document.getElementById("login-form"), mf = document.getElementById("mfa-form");
  var pw = document.getElementById("password"), keep = document.getElementById("keep");
  var keepWrap = document.getElementById("keep-wrap"), keepDays = document.getElementById("keep-days");
  var saveId = document.getElementById("save-id");
  function store(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) {} }
  function load(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

  // restore non-secret preferences (never the password)
  if (load("tig.tenant")) lf.tenant.value = load("tig.tenant");
  if (load("tig.email")) { lf.email.value = load("tig.email"); }
  if (load("tig.keepDays")) { keep.checked = true; keepDays.value = load("tig.keepDays"); }
  saveId.checked = load("tig.saveId") !== "0";
  keepWrap.hidden = !keep.checked;
  keep.addEventListener("change", function () { keepWrap.hidden = !keep.checked; });

  document.getElementById("pw-toggle").addEventListener("click", function (e) {
    var show = pw.type === "password";
    pw.type = show ? "text" : "password";
    e.currentTarget.setAttribute("aria-pressed", String(show));
    e.currentTarget.setAttribute("aria-label", show ? "Hide password" : "Show password");
    document.querySelector("#pw-eye use").setAttribute("href", show ? "#i-eye-off" : "#i-eye");
  });

  function showMfa() { lf.hidden = true; mf.hidden = false; mf.code.focus(); }
  if (new URLSearchParams(location.search).get("mfa")) showMfa();

  lf.addEventListener("submit", async function (e) {
    e.preventDefault(); show("login-error", "");
    var btn = document.getElementById("login-btn"); btn.disabled = true; btn.textContent = "Signing in…";
    try {
      var days = keep.checked ? parseInt(keepDays.value, 10) : 0;
      var r = await api("POST", "/api/v1/auth/login", { tenant: lf.tenant.value, email: lf.email.value, password: lf.password.value, remember_days: days });
      if (saveId.checked) { store("tig.tenant", lf.tenant.value); store("tig.email", lf.email.value); store("tig.saveId", "1"); }
      else { store("tig.tenant", null); store("tig.email", null); store("tig.saveId", "0"); }
      store("tig.keepDays", keep.checked ? String(days) : null);
      if (r.mfa_required) showMfa();
      else location.href = r.mfa_enrolment_required ? "/workspace/security" : "/workspace";
    } catch (err) { show("login-error", err.message); }
    btn.disabled = false; btn.textContent = "Sign in";
  });
  mf.addEventListener("submit", async function (e) {
    e.preventDefault(); show("mfa-error", "");
    try { await api("POST", "/api/v1/auth/mfa/verify", { code: mf.code.value }); location.href = "/workspace"; }
    catch (err) { show("mfa-error", err.message); }
  });

  // live clock for the "digital" look
  var clock = document.getElementById("clock");
  function tick() { var d = new Date(); clock.textContent = "System online · " + d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }) + " " + d.toLocaleTimeString(); }
  tick(); setInterval(tick, 1000);
})();
