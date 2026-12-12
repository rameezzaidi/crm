(async function () {
  var monthEl = document.getElementById("tg-month"), spanEl = document.getElementById("tg-span"), status = document.getElementById("tg-status");
  var d = new Date(), q = new URLSearchParams(location.search);
  monthEl.value = q.get("month") || d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0");
  var grid = null;

  async function load() {
    show("tg-error", "");
    try { grid = await api("GET", "/api/v1/targets?month=" + monthEl.value); } catch (e) { show("tg-error", e.message); return; }
    var head = document.querySelector("#tg-table thead"), body = document.querySelector("#tg-table tbody");
    head.replaceChildren(); body.replaceChildren();
    head.appendChild(el("tr", {}, [el("th", { text: "Person" })].concat(grid.metrics.map(function (m) { return el("th", { text: m.label + (m.unit === "money" ? " (" + grid.currency + ")" : "") }); }))));
    if (!grid.users.length) body.appendChild(el("tr", {}, [el("td", { colspan: String(grid.metrics.length + 1), class: "muted", text: "You have nobody in your team yet. Users are added under Users, and their role decides who reports to whom." })]));
    grid.users.forEach(function (u) {
      var tds = [el("td", {}, [el("strong", { text: u.name }), el("small", { class: "muted", text: (u.role || "No role") + (u.team ? " · team target" : "") })])];
      grid.metrics.forEach(function (m) {
        var inp = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal", "aria-label": u.name + " " + m.label });
        if (u.targets[m.key] != null) inp.value = u.targets[m.key];
        inp.dataset.saved = inp.value;
        inp.addEventListener("change", function () { save(u, m, inp); });
        tds.push(el("td", {}, [inp]));
      });
      body.appendChild(el("tr", {}, tds));
    });
  }
  function span() {
    var v = spanEl.value, mo = parseInt(monthEl.value.split("-")[1], 10);
    return v === "rest" ? 13 - mo : parseInt(v, 10);
  }
  async function save(u, m, inp) {
    var v = inp.value.trim();
    if (v === inp.dataset.saved) return;
    show("tg-error", "");
    try {
      await api("PUT", "/api/v1/targets", { user_id: u.id, metric: m.key, month: monthEl.value, months: span(), value: v === "" ? null : Number(v) });
      inp.dataset.saved = v; inp.classList.add("saved");
      status.textContent = "Saved " + u.name + " · " + m.label + " from " + monthEl.value + " for " + span() + " month" + (span() === 1 ? "" : "s") + ".";
      setTimeout(function () { inp.classList.remove("saved"); }, 1500);
    } catch (e) { show("tg-error", e.message); inp.value = inp.dataset.saved; }
  }
  monthEl.addEventListener("change", function () { if (monthEl.value) load(); });
  load();
})();
