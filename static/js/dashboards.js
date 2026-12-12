(async function () {
  var sel = document.getElementById("dash-select"), form = document.getElementById("dash-form"), boxReps = document.getElementById("dash-reports"), list = [], reps = [], editing = null;
  async function load(keep) {
    list = (await api("GET", "/api/v1/dashboards")).dashboards; reps = (await api("GET", "/api/v1/reports")).reports;
    sel.replaceChildren(); list.forEach(function (d) { sel.appendChild(el("option", { value: d.id, text: d.name })); });
    if (keep) sel.value = keep;
    document.getElementById("dash-edit").hidden = document.getElementById("dash-del").hidden = !list.length;
    draw();
  }
  async function draw() {
    var box = document.getElementById("dash-widgets"); box.replaceChildren();
    var d = list.filter(function (x) { return x.id === sel.value; })[0];
    if (!d) { box.appendChild(el("p", { class: "muted", text: list.length ? "" : "No dashboards yet. Click “New dashboard”." })); return; }
    if (!d.widgets.length) box.appendChild(el("p", { class: "muted", text: "This dashboard has no reports. Click Edit to add some." }));
    d.widgets.forEach(async function (w) {
      var card = el("section", { class: "card widget" }, [el("h2", { text: w.title })]), body = el("div", {}); card.appendChild(body); box.appendChild(card);
      try { renderReport(body, await api("GET", "/api/v1/reports/" + w.report_id + "/run"), { compact: true, maxBars: 8 }); } catch (e) { body.appendChild(el("p", { class: "error", text: e.message })); }
    });
  }
  sel.addEventListener("change", draw);
  async function edit(d) {
    try { reps = (await api("GET", "/api/v1/reports")).reports; } catch (e) { show("dash-error", e.message); return; }
    editing = d; form.hidden = false; form.name.value = d ? d.name : ""; document.getElementById("dash-form-title").textContent = d ? "Edit dashboard" : "New dashboard";
    boxReps.replaceChildren(); var on = d ? d.widgets.map(function (w) { return w.report_id; }) : [];
    if (!reps.length) boxReps.appendChild(el("p", { class: "muted", text: "Build a report first (Reports page)." }));
    reps.forEach(function (r) { var c = el("input", { type: "checkbox", value: r.id }); c.checked = on.indexOf(r.id) >= 0; boxReps.appendChild(el("label", { class: "check" }, [c, el("span", { text: r.name + " · " + r.object })])); });
  }
  document.getElementById("dash-new").addEventListener("click", function () { edit(null); });
  document.getElementById("dash-edit").addEventListener("click", function () { edit(list.filter(function (x) { return x.id === sel.value; })[0]); });
  document.getElementById("dash-cancel").addEventListener("click", function () { form.hidden = true; });
  form.addEventListener("submit", async function (e) {
    e.preventDefault(); show("dash-error", "");
    var widgets = Array.prototype.filter.call(boxReps.querySelectorAll("input"), function (c) { return c.checked; }).map(function (c) { return { report_id: c.value }; });
    try { var d = await api(editing ? "PUT" : "POST", "/api/v1/dashboards" + (editing ? "/" + editing.id : ""), { name: form.name.value, widgets: widgets }); form.hidden = true; await load(d.id); } catch (err) { show("dash-error", err.message); }
  });
  var armed = false, del = document.getElementById("dash-del");
  del.addEventListener("click", async function () {
    if (!armed) { armed = true; del.textContent = "Click again to confirm"; setTimeout(function () { armed = false; del.textContent = "Delete"; }, 4000); return; }
    armed = false; del.textContent = "Delete";
    try { await api("DELETE", "/api/v1/dashboards/" + sel.value); await load(); } catch (e) { show("dash-error", e.message); }
  });
  load().catch(function (e) { show("dash-error", e.message); });
})();
