(async function () {
  var PRESETS = [["Gold", "#b8860b"], ["Royal blue", "#1d4ed8"], ["Emerald", "#059669"], ["Violet", "#7c3aed"], ["Rose", "#e11d48"], ["Slate", "#334155"], ["Teal", "#0f766e"], ["Orange", "#ea580c"]];
  var BOOL = ["allow_remember_me", "lockout_enabled", "password_require_mixed"], NUM = ["max_remember_days", "idle_timeout_minutes", "lockout_attempts", "lockout_minutes", "password_min_length"];
  var data = await api("GET", "/api/v1/settings"), color = data.appearance.brand_primary;
  var name = document.getElementById("s-name"), picker = document.getElementById("s-color"), box = document.getElementById("swatches");
  function paint() {
    box.replaceChildren();
    PRESETS.forEach(function (p) {
      var b = el("button", { type: "button", class: "swatch" + (p[1].toLowerCase() === color.toLowerCase() ? " on" : ""), "aria-label": p[0], title: p[0], role: "radio", "aria-checked": String(p[1].toLowerCase() === color.toLowerCase()) });
      b.style.background = p[1];
      b.addEventListener("click", function () { color = p[1]; picker.value = color; paint(); preview(); });
      box.appendChild(b);
    });
  }
  function preview() { document.documentElement.style.setProperty("--brand", color); }
  function fill(sec) {
    BOOL.forEach(function (k) { document.getElementById("o-" + k).checked = !!sec[k]; });
    NUM.forEach(function (k) { document.getElementById("o-" + k).value = sec[k]; });
  }
  name.value = data.appearance.name; picker.value = color; paint(); fill(data.security);
  picker.addEventListener("input", function () { color = picker.value; paint(); preview(); });
  document.getElementById("reset").addEventListener("click", function () { fill(data.defaults); });
  document.getElementById("save").addEventListener("click", async function () {
    show("s-error", ""); document.getElementById("saved").hidden = true;
    var sec = {};
    BOOL.forEach(function (k) { sec[k] = document.getElementById("o-" + k).checked; });
    NUM.forEach(function (k) { sec[k] = parseInt(document.getElementById("o-" + k).value, 10); });
    try {
      await api("PATCH", "/api/v1/settings", { name: name.value, brand_primary: color, security: sec });
      document.getElementById("saved").hidden = false;
    } catch (e) {
      var f = (e.data && e.data.fields) || {};
      show("s-error", e.message + " " + Object.keys(f).map(function (k) { return k.replace(/_/g, " ") + ": " + f[k]; }).join(" · "));
    }
  });
})();
