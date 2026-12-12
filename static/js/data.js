(async function () {
  var headers = [], csvText = "", fieldsCache = {}, objects = (await api("GET", "/api/v1/objects")).objects || [];
  var objSel = document.getElementById("imp-object");
  objects.forEach(function (o) { objSel.appendChild(el("option", { value: o.api_name, text: o.plural_label })); });
  var qs = new URLSearchParams(location.search);
  function tab(name) {
    document.querySelectorAll("button.tab").forEach(function (x) { x.classList.toggle("on", x.dataset.tab === name); });
    document.querySelectorAll("[data-pane]").forEach(function (p) { p.hidden = p.dataset.pane !== name; });
  }
  document.querySelectorAll("button.tab").forEach(function (t) { t.addEventListener("click", function () { tab(t.dataset.tab); }); });

  // ---- import
  async function fields(o) { if (!fieldsCache[o]) fieldsCache[o] = (await api("GET", "/api/v1/objects/" + o)).fields.filter(function (f) { return f.can_edit; }); return fieldsCache[o]; }
  function norm(s) { return String(s).toLowerCase().replace(/[^a-z0-9]/g, ""); }
  document.getElementById("imp-file").addEventListener("change", function (e) {
    var f = e.target.files[0]; if (!f) return; var r = new FileReader(); r.onload = function () { document.getElementById("imp-text").value = String(r.result); }; r.readAsText(f);
  });
  document.getElementById("imp-read").addEventListener("click", async function () {
    show("data-error", ""); csvText = document.getElementById("imp-text").value;
    if (!csvText.trim()) { show("data-error", "Choose a CSV file or paste its text first."); return; }
    try {
      var p = await api("POST", "/api/v1/objects/" + objSel.value + "/import/preview", { csv: csvText }), fs = await fields(objSel.value); headers = p.headers;
      document.getElementById("imp-info").textContent = p.rows + " data row(s) found. Pick which field each column goes into; leave “Ignore” for columns you do not need.";
      var rows = document.getElementById("imp-rows"); rows.replaceChildren();
      headers.forEach(function (h, i) {
        var s = el("select", { "aria-label": "Field for column " + h }, [el("option", { value: "", text: "Ignore" })].concat(fs.map(function (f) { return el("option", { value: f.api_name, text: f.label + (f.required ? " *" : "") }); })));
        var guess = fs.filter(function (f) { return norm(f.label) === norm(h) || norm(f.api_name) === norm(h); })[0]; if (guess) s.value = guess.api_name;
        s.dataset.header = h; rows.appendChild(el("div", { class: "map-row" }, [el("strong", { text: h }), el("small", { class: "muted", text: (p.preview[0] && p.preview[0][i]) || "" }), s]));
      });
      var key = document.getElementById("imp-key"); key.replaceChildren(el("option", { value: "name", text: "Name" })); fs.forEach(function (f) { if (f.api_name !== "name") key.appendChild(el("option", { value: f.api_name, text: f.label })); });
      if (fs.some(function (f) { return f.api_name === "email"; })) key.value = "email";
      document.getElementById("imp-map").hidden = false; document.getElementById("imp-result").replaceChildren(); document.getElementById("imp-go").disabled = true;
    } catch (e) { show("data-error", e.message); }
  });
  document.getElementById("imp-dedupe").addEventListener("change", function () { document.getElementById("imp-key-wrap").hidden = this.value === "create"; });
  function body(dry) {
    var m = {}; document.querySelectorAll("#imp-rows select").forEach(function (s) { if (s.value) m[s.dataset.header] = s.value; });
    return { csv: csvText, mapping: m, dry_run: dry, dedupe: document.getElementById("imp-dedupe").value, dedupe_field: document.getElementById("imp-key").value };
  }
  async function run(dry) {
    show("data-error", ""); var out = document.getElementById("imp-result");
    try {
      var r = await api("POST", "/api/v1/objects/" + objSel.value + "/import", body(dry)); out.replaceChildren();
      out.appendChild(el("div", { class: "kpis" }, [["Will create / created", r.created], ["Update", r.updated], ["Skipped", r.skipped], ["Problems", r.errors]].map(function (x) { return el("div", { class: "kpi" }, [el("p", { class: "muted", text: x[0] }), el("strong", { text: String(x[1]) })]); })));
      if (r.problems.length) { var t = el("table", { class: "g-table" }, [el("thead", {}, [el("tr", {}, [el("th", { text: "Row" }), el("th", { text: "Problem" })])]), el("tbody", {}, r.problems.map(function (p) { return el("tr", {}, [el("td", { text: String(p.row) }), el("td", { text: p.message })]); }))]); out.appendChild(el("div", { class: "g-scroll" }, [t])); }
      if (dry) { out.appendChild(el("p", { class: "muted", text: r.errors ? "Rows with problems will be left out. Fix the file, or import the good rows." : "Everything looks fine." })); document.getElementById("imp-go").disabled = !(r.created || r.updated); }
      else { out.appendChild(el("p", { text: "Import finished. " })); out.lastChild.appendChild(el("a", { href: "/workspace/o/" + objSel.value, text: "Open the list" })); document.getElementById("imp-go").disabled = true; }
    } catch (e) { show("data-error", e.message); }
  }
  document.getElementById("imp-check").addEventListener("click", function () { run(true); });
  document.getElementById("imp-go").addEventListener("click", function () { run(false); });

  // ---- duplicates
  async function dupes() {
    show("data-error", ""); var o = document.getElementById("dup-object").value, out = document.getElementById("dup-out"); out.replaceChildren(el("p", { class: "muted", text: "Searching…" }));
    try {
      var r = await api("GET", "/api/v1/objects/" + o + "/duplicates"); out.replaceChildren();
      if (!r.groups.length) { out.appendChild(el("p", { class: "card", text: "No duplicates found." })); return; }
      r.groups.forEach(function (g) {
        var pick = "master-" + Math.random().toString(36).slice(2), boxes = [];
        var card = el("section", { class: "card" }, [el("h2", { text: g.reason + ": " + g.key })]);
        g.records.forEach(function (rec, i) {
          var radio = el("input", { type: "radio", name: pick, value: rec.id }); if (i === 0) radio.checked = true;
          var summary = r.columns.map(function (c) { return rec.data[c]; }).filter(function (v) { return v; }).join(" · ");
          card.appendChild(el("label", { class: "dup-row" }, [radio, el("a", { href: "/workspace/o/" + o + "/" + rec.id, text: rec.name || "(no name)" }), el("small", { class: "muted", text: summary + " · owner " + rec.owner_name + " · created " + new Date(rec.created_at).toLocaleDateString() })])); boxes.push(radio);
        });
        var btn = el("button", { type: "button", class: "btn primary small", text: "Merge into the selected record" });
        btn.addEventListener("click", async function () {
          var master = boxes.filter(function (b) { return b.checked; })[0].value, others = g.records.map(function (x) { return x.id; }).filter(function (i) { return i !== master; });
          btn.disabled = true;
          try { var m = await api("POST", "/api/v1/objects/" + o + "/merge", { master_id: master, duplicate_ids: others }); card.replaceChildren(el("p", { text: "Merged " + m.merged + " record(s). Filled: " + (m.filled_fields.join(", ") || "nothing") + ". Links moved: " + m.repointed + "." })); }
          catch (e) { btn.disabled = false; show("data-error", e.message); }
        });
        card.appendChild(btn); out.appendChild(card);
      });
    } catch (e) { out.replaceChildren(); show("data-error", e.message); }
  }
  document.getElementById("dup-go").addEventListener("click", dupes);
  if (qs.get("tab") === "dupes") { tab("dupes"); if (qs.get("object")) document.getElementById("dup-object").value = qs.get("object"); dupes(); }
})();
