(function () {
  function cur(n) { try { return Number(n).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 2 }); } catch (e) { return String(n); } }
  window.fmt = function (f, v, lookups) {
    if (v === undefined || v === null || v === "") return el("span", { class: "muted", text: "—" });
    switch (f.type) {
      case "currency": return text(cur(v));
      case "percent": return text(v + "%");
      case "number": return text(Number(v).toLocaleString());
      case "checkbox": return text(v ? "Yes" : "No");
      case "date": return text(new Date(v + "T00:00:00").toLocaleDateString());
      case "datetime": return text(new Date(v).toLocaleString());
      case "url": return el("a", { href: v, target: "_blank", rel: "noopener noreferrer", text: v });
      case "email": return el("a", { href: "mailto:" + v, text: v });
      case "lookup": var l = lookups && lookups[f.api_name]; return l ? el("a", { href: "/workspace/o/" + l.object + "/" + l.id, text: l.name }) : text(v);
      default: return text(v);
    }
  };
  // Returns {node, get(), error(msg)} for a field.
  window.fieldInput = function (f, value, lookups) {
    var wrap = el("div", { class: "fld" }), input, get;
    var id = "f_" + f.api_name;
    var label = el("label", { for: id, text: f.label + (f.required ? " *" : "") });
    var t = f.type;
    if (t === "longtext") { input = el("textarea", { id: id, rows: "4" }); input.value = value || ""; get = function () { return input.value; }; }
    else if (t === "checkbox") { input = el("input", { id: id, type: "checkbox" }); input.checked = !!value; get = function () { return input.checked; }; }
    else if (t === "picklist") {
      input = el("select", { id: id }, [el("option", { value: "", text: "— Select —" })].concat((f.picklist_values || []).map(function (v) { return el("option", { value: v, text: v }); })));
      input.value = value || ""; get = function () { return input.value; };
    } else if (t === "lookup") {
      var box = el("div", { class: "lookup" });
      var search = el("input", { type: "search", placeholder: "Search…", "aria-label": "Search " + f.label });
      input = el("select", { id: id });
      var cur0 = lookups && lookups[f.api_name];
      input.appendChild(el("option", { value: "", text: "— None —" }));
      if (cur0) { input.appendChild(el("option", { value: cur0.id, text: cur0.name })); input.value = cur0.id; }
      var timer;
      search.addEventListener("input", function () {
        clearTimeout(timer);
        timer = setTimeout(async function () {
          var r = await api("GET", "/api/v1/objects/" + f.lookup_object + "/lookup?q=" + encodeURIComponent(search.value));
          var keep = input.value; input.replaceChildren(el("option", { value: "", text: "— None —" }));
          r.items.forEach(function (i) { input.appendChild(el("option", { value: i.id, text: i.name })); });
          input.value = keep && r.items.some(function (i) { return i.id === keep; }) ? keep : "";
        }, 250);
      });
      box.appendChild(search); box.appendChild(input); input = box; get = function () { return box.querySelector("select").value; };
      // preload first page so the user sees choices immediately
      api("GET", "/api/v1/objects/" + f.lookup_object + "/lookup").then(function (r) {
        var sel = box.querySelector("select"), keep = sel.value;
        r.items.forEach(function (i) { if (i.id !== keep) sel.appendChild(el("option", { value: i.id, text: i.name })); });
      }).catch(function () {});
    } else {
      var type = { number: "number", currency: "number", percent: "number", date: "date", email: "email", url: "url", phone: "tel", datetime: "datetime-local" }[t] || "text";
      input = el("input", { id: id, type: type }); if (type === "number") input.setAttribute("step", "any");
      if (value !== undefined && value !== null) input.value = t === "datetime" ? String(value).slice(0, 16) : value;
      get = function () { return input.value; };
    }
    var err = el("small", { class: "error", role: "alert" }); err.hidden = true;
    if (t === "checkbox") { wrap.appendChild(el("label", { class: "check" }, [input, text(" " + f.label)])); } else { wrap.appendChild(label); wrap.appendChild(input); }
    if (f.help_text) wrap.appendChild(el("small", { class: "muted", text: f.help_text }));
    wrap.appendChild(err);
    return { node: wrap, get: get, error: function (m) { err.textContent = m || ""; err.hidden = !m; } };
  };
})();
