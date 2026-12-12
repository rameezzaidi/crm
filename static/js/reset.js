document.getElementById("reset-form").addEventListener("submit", async function (e) {
  e.preventDefault(); var f = e.target; show("reset-error", "");
  var token = f.dataset.token.split("&")[0];
  try { await api("POST", "/api/v1/auth/password/reset", { token: token, password: f.password.value }); document.getElementById("reset-ok").hidden = false; f.password.value = ""; }
  catch (err) { show("reset-error", err.message); }
});
