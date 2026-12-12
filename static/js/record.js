(async function () {
  var root = document.getElementById("rec"), api0 = root.dataset.api, id = root.dataset.id, mode = root.dataset.mode;
  var meta = await api("GET", "/api/v1/objects/" + api0);
  var fields = {}; meta.fields.forEach(function (f) { fields[f.api_name] = f; });
  var rec = null, inputs = {}, base = "/api/v1/objects/" + api0 + "/records";
  var sections = meta.layout.length ? meta.layout : [{ title: "Information", fields: meta.fields.map(function (f) { return f.api_name; }) }];

  function renderView() {
    inputs = {};
    var box = document.getElementById("sections"); box.replaceChildren();
    document.getElementById("title").textContent = rec.name || "(no name)";
    document.getElementById("subtitle").textContent = "Updated " + new Date(rec.updated_at).toLocaleString();
    sections.forEach(function (s) {
      var fs = s.fields.filter(function (n) { return fields[n]; });
      if (!fs.length) return;
      var dl = el("dl", { class: "kv" });
      fs.forEach(function (n) { dl.appendChild(el("dt", { text: fields[n].label })); var dd = el("dd", {}); dd.appendChild(fmt(fields[n], rec.data[n], rec.lookups)); dl.appendChild(dd); });
      box.appendChild(el("section", { class: "card" }, [el("h2", { text: s.title }), dl]));
    });
    document.getElementById("form-actions").hidden = true;
    var act = document.getElementById("actions"); act.replaceChildren();
    if (rec.permissions.edit) { var e = el("button", { type: "button", class: "btn", text: "Edit" }); e.addEventListener("click", renderEdit); act.appendChild(e); }
    if (rec.permissions.delete) {
      var d = el("button", { type: "button", class: "btn danger", text: "Delete" }), armed = false;
      d.addEventListener("click", async function () {
        if (!armed) { armed = true; d.textContent = "Click again to confirm"; setTimeout(function () { armed = false; d.textContent = "Delete"; }, 4000); return; }
        try { await api("DELETE", base + "/" + id); location.href = "/workspace/o/" + api0; } catch (err) { show("form-error", err.message); }
      });
      act.appendChild(d);
    }
    if (api0 === "lead" && rec.data.status !== "Converted" && rec.permissions.edit) {
      var cv = el("button", { type: "button", class: "btn primary", text: "Convert lead" });
      cv.addEventListener("click", async function () {
        cv.disabled = true;
        try { var r = await api("POST", "/api/v1/sales/leads/" + id + "/convert", { create_opportunity: true }); location.href = r.opportunity_id ? "/workspace/o/opportunity/" + r.opportunity_id : "/workspace/o/account/" + r.account_id; }
        catch (err) { cv.disabled = false; show("form-error", err.message); }
      });
      act.insertBefore(cv, act.firstChild);
    }
    if (api0 === "case") renderCase(act);
    renderApprovals(act);
    if (["account", "contact", "lead"].indexOf(api0) >= 0) act.appendChild(el("a", { class: "btn", href: "/workspace/data?tab=dupes&object=" + api0, text: "Find duplicates" }));
    if (window.renderPanels) window.renderPanels({ api: api0, id: id, rec: rec });
    renderSide();
  }

  // ---- approvals panel (phase 5): history, lock notice, "Submit for approval"
  async function renderApprovals(act) {
    var info;
    try { info = await api("GET", base + "/" + id + "/approvals"); } catch (e) { return; }
    var box = document.getElementById("approvals"); box.replaceChildren();
    if (!info.history.length && !info.available.length) { box.hidden = true; return; }
    box.hidden = false;
    var card = el("section", { class: "card approval-panel" }, [el("h2", { text: "Approval" })]);
    if (info.locked) card.appendChild(el("p", { class: "muted", text: "This record is locked while it waits for approval." }));
    info.history.forEach(function (h) {
      card.appendChild(el("div", { class: "appr-item" }, [el("span", { text: h.process + " · " + h.requested_by + " → " + h.approver }), el("span", { class: "badge " + (h.status === "approved" ? "ok" : h.status === "rejected" ? "bad" : "warn"), text: h.status }), el("small", { class: "muted", text: h.decision_comment || h.submit_comment || "" })]));
    });
    info.available.forEach(function (p) {
      var b = el("button", { type: "button", class: "btn", text: "Submit for approval: " + p.name });
      b.addEventListener("click", async function () { b.disabled = true; try { await api("POST", base + "/" + id + "/approvals", { process_id: p.id }); renderApprovals(act); } catch (e) { b.disabled = false; show("form-error", e.message); } });
      card.appendChild(b);
    });
    box.appendChild(card);
  }

  // ---- case: quick status buttons + comment thread (phase 4)
  function renderCase(act) {
    var st = rec.data.status || "New", done = st === "Resolved" || st === "Closed";
    if (rec.permissions.edit) {
      (done ? [["Reopen", "In progress"]] : [["Resolve", "Resolved"], ["Close", "Closed"]]).forEach(function (x) {
        var b = el("button", { type: "button", class: "btn" + (x[0] === "Resolve" ? " primary" : ""), text: x[0] });
        b.addEventListener("click", async function () {
          try { rec = await api("POST", "/api/v1/service/cases/" + id + "/status", { status: x[1] }); renderView(); } catch (err) { show("form-error", err.message); }
        });
        act.insertBefore(b, act.firstChild);
      });
    }
    var box = document.getElementById("extras"); box.replaceChildren();
    var card = el("section", { class: "card" }, [el("h2", { text: "Comments" })]), list = el("div", {});
    card.appendChild(list);
    async function loadComments() {
      var r = await api("GET", "/api/v1/objects/case_comment/records?f_case=" + id + "&sort=created_at&dir=asc&page_size=100");
      list.replaceChildren();
      if (!r.items.length) list.appendChild(el("p", { class: "muted", text: "No comments yet." }));
      r.items.forEach(function (c) {
        list.appendChild(el("div", { class: "comment" }, [el("small", { text: c.owner_name + " · " + new Date(c.created_at).toLocaleString() + (c.data.is_public ? " · visible to customer" : " · internal") }), el("p", { text: c.data.body || c.name })]));
      });
    }
    var ta = el("textarea", { "aria-label": "New comment", placeholder: "Write a comment…" }), pub = el("input", { type: "checkbox" });
    var send = el("button", { type: "button", class: "btn primary", text: "Add comment" });
    send.addEventListener("click", async function () {
      show("form-error", "");
      try { await api("POST", "/api/v1/service/cases/" + id + "/comments", { body: ta.value, public: pub.checked }); ta.value = ""; loadComments(); } catch (err) { show("form-error", err.message); }
    });
    card.appendChild(el("div", { class: "comment-form" }, [ta, el("label", { class: "check" }, [pub, el("span", { text: "Visible to customer" })]), send]));
    box.appendChild(card); loadComments();
  }

  function renderEdit() {
    inputs = {};
    var box = document.getElementById("sections"); box.replaceChildren();
    sections.forEach(function (s) {
      var grid = el("div", { class: "grid2" });
      s.fields.filter(function (n) { return fields[n] && fields[n].can_edit; }).forEach(function (n) {
        var i = fieldInput(fields[n], rec ? rec.data[n] : undefined, rec ? rec.lookups : null); inputs[n] = i; grid.appendChild(i.node);
      });
      if (grid.children.length) box.appendChild(el("section", { class: "card" }, [el("h2", { text: s.title }), grid]));
    });
    document.getElementById("form-actions").hidden = false;
    document.getElementById("actions").replaceChildren();
    var first = box.querySelector("input,select,textarea"); if (first) first.focus();
  }

  document.getElementById("cancel").addEventListener("click", function () { if (rec) renderView(); else location.href = "/workspace/o/" + api0; });
  document.getElementById("form").addEventListener("submit", async function (e) {
    e.preventDefault(); show("form-error", "");
    Object.keys(inputs).forEach(function (n) { inputs[n].error(""); });
    var data = {}; Object.keys(inputs).forEach(function (n) { data[n] = inputs[n].get(); });
    try {
      if (rec) { rec = await api("PATCH", base + "/" + id, { data: data }); renderView(); }
      else { var r = await api("POST", base, { data: data }); location.href = "/workspace/o/" + api0 + "/" + r.id; }
    } catch (err) {
      var fe = (err.data && err.data.fields) || {};
      Object.keys(fe).forEach(function (n) { if (inputs[n]) inputs[n].error(fe[n]); });
      show("form-error", err.message);
    }
  });

  var users = null;
  async function renderSide() {
    var side = document.getElementById("side"); side.hidden = false;
    document.getElementById("owner").textContent = rec.owner_name;
    var canEdit = rec.permissions.edit;
    document.getElementById("owner-edit").hidden = !canEdit; document.getElementById("share-form").hidden = !canEdit;
    if (canEdit && !users) {
      users = (await api("GET", "/api/v1/directory/users")).users;
      var roles = []; try { roles = (await api("GET", "/api/v1/roles")).roles; } catch (e) {}
      var os = document.getElementById("owner-select"), st = document.getElementById("share-target");
      users.forEach(function (u) { os.appendChild(el("option", { value: u.id, text: u.name })); st.appendChild(el("option", { value: "u:" + u.id, text: "User · " + u.name })); });
      roles.forEach(function (r) { st.appendChild(el("option", { value: "r:" + r.id, text: "Role · " + r.name })); });
    }
    if (canEdit) document.getElementById("owner-select").value = rec.owner_id;
    var ul = document.getElementById("shares"); ul.replaceChildren();
    var sh = (await api("GET", base + "/" + id + "/shares")).shares;
    if (!sh.length) ul.appendChild(el("li", { class: "muted", text: "Not shared manually." }));
    sh.forEach(function (s) {
      var li = el("li", { text: s.label + " — " + (s.access === "edit" ? "read & edit" : "read") + " " });
      if (canEdit) { var b = el("button", { type: "button", class: "btn small", text: "Remove" }); b.addEventListener("click", async function () { await api("DELETE", base + "/" + id + "/shares/" + s.id); renderSide(); }); li.appendChild(b); }
      ul.appendChild(li);
    });
  }
  document.getElementById("owner-save").addEventListener("click", async function () {
    show("side-error", "");
    try { rec = await api("POST", base + "/" + id + "/owner", { owner_id: document.getElementById("owner-select").value }); renderView(); } catch (e) { show("side-error", e.message); }
  });
  document.getElementById("share-add").addEventListener("click", async function () {
    show("side-error", "");
    var v = document.getElementById("share-target").value; if (!v) return;
    var body = { access: document.getElementById("share-access").value }; body[v[0] === "u" ? "user_id" : "role_id"] = v.slice(2);
    try { await api("POST", base + "/" + id + "/shares", body); renderSide(); } catch (e) { show("side-error", e.message); }
  });

  if (mode === "new") {
    rec = null; renderEdit();
    // prefill from the address (?account=<id>&account_name=Acme&name=Call%20Bob) so "New task" on a record is already linked
    var qs = new URLSearchParams(location.search);
    Object.keys(inputs).forEach(function (n) {
      if (!qs.has(n) || !fields[n]) return;
      var f = fields[n], v = qs.get(n);
      if (f.type === "lookup") {
        var sel = inputs[n].node.querySelector("select");
        if (sel) { sel.appendChild(el("option", { value: v, text: qs.get(n + "_name") || v })); sel.value = v; }
      } else {
        var i = inputs[n].node.querySelector("input,select,textarea"); if (i) { if (i.type === "checkbox") i.checked = v === "true"; else i.value = v; }
      }
    });
  }
  else {
    try { rec = await api("GET", base + "/" + id); renderView(); } catch (e) { document.getElementById("title").textContent = "Not available"; }
  }
})();
