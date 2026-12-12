document.getElementById("forgot-form").addEventListener("submit", async function (e) {
  e.preventDefault(); var f = e.target; show("forgot-error", ""); show("forgot-ok", "");
  try { var r = await api("POST", "/api/v1/auth/password/forgot", { tenant: f.tenant.value, email: f.email.value }); show("forgot-ok", r.message); }
  catch (err) { show("forgot-error", err.message); }
});
