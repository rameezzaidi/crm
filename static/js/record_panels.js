// Extra panels on a record page: activities & email (phase 6), campaign results (phase 7), AI assist (phase 8).
(function () {
  var RELATED = ["account", "contact", "lead", "opportunity", "case"];
  function when(s) { return s ? new Date(s).toLocaleString() : ""; }
  function day(s) { return s ? new Date(s + "T00:00:00").toLocaleDateString() : ""; }
  function button(label, cls, fn) { var b = el("button", { type: "button", class: "btn small " + (cls || ""), text: label }); b.addEventListener("click", fn); return b; }

  async function activities(box, p, composeApi) {
    var card = el("section", { class: "card" }, [el("h2", { text: "Activities & email" })]);
    var q = p.api + "=" + encodeURIComponent(p.id) + "&" + p.api + "_name=" + encodeURIComponent(p.rec.name || "");
    var bar = el("div", { class: "row" }, [
      el("a", { class: "btn small", href: "/workspace/o/task/new?" + q, text: "New task" }),
      el("a", { class: "btn small", href: "/workspace/o/event/new?" + q, text: "New event" })]);
    var mailBtn = button("Write email", "primary", function () { form.hidden = !form.hidden; });
    bar.appendChild(mailBtn);
    card.appendChild(bar);
    var to = el("input", { type: "email", placeholder: "To", "aria-label": "To" }), subj = el("input", { placeholder: "Subject", "aria-label": "Subject" }), body = el("textarea", { rows: "5", placeholder: "Message…", "aria-label": "Message" });
    to.value = p.rec.data.email || "";
    var err = el("p", { class: "error", role: "alert" }); err.hidden = true;
    var send = button("Queue email", "primary", async function () {
      err.hidden = true; send.disabled = true;
      try { await api("POST", "/api/v1/email/send", { to: to.value, subject: subj.value, body: body.value, related_object: p.api, related_id: p.id }); subj.value = ""; body.value = ""; form.hidden = true; load(); }
      catch (e) { err.textContent = e.message; err.hidden = false; }
      send.disabled = false;
    });
    var form = el("div", { class: "email-form" }, [to, subj, body, err, el("div", { class: "row" }, [send])]); form.hidden = true;
    card.appendChild(form);
    var list = el("div", { class: "act-list" }); card.appendChild(list);
    composeApi.fill = function (s, t) { form.hidden = false; subj.value = s || ""; body.value = t || ""; subj.scrollIntoView({ block: "center" }); };
    async function load() {
      var d = await api("GET", "/api/v1/objects/" + p.api + "/records/" + p.id + "/activities");
      list.replaceChildren();
      function group(title, items, row) {
        if (!items.length) return;
        list.appendChild(el("h3", { text: title }));
        items.forEach(function (i) { list.appendChild(row(i)); });
      }
      group("Tasks", d.tasks, function (t) {
        var done = t.status === "Completed", r = el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/task/" + t.id, text: t.title, class: done ? "done" : "" }), el("small", { class: "muted", text: (t.due_date ? "due " + day(t.due_date) : "no date") + " · " + (t.status || "Not started") })]);
        if (!done) r.appendChild(button("Done", "", async function () { await api("POST", "/api/v1/activities/tasks/" + t.id + "/complete"); load(); }));
        return r;
      });
      group("Events", d.events, function (t) { return el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/event/" + t.id, text: t.title }), el("small", { class: "muted", text: when(t.start) })]); });
      group("Emails", d.emails, function (t) { return el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/email_message/" + t.id, text: t.title }), el("small", { class: "muted", text: (t.direction || "") + " · " + (t.status || "") + " · " + when(t.when) })]); });
      if (!d.tasks.length && !d.events.length && !d.emails.length) list.appendChild(el("p", { class: "muted", text: "Nothing yet. Add a task, schedule an event or write an email." }));
    }
    box.appendChild(card);
    load().catch(function () {});
  }

  async function campaign(box, p) {
    var card = el("section", { class: "card" }, [el("h2", { text: "Campaign results" })]), kp = el("div", { class: "kpis" });
    card.appendChild(kp);
    var msg = el("p", { class: "error", role: "alert" }); msg.hidden = true;
    var kind = el("select", { "aria-label": "Add" }, [el("option", { value: "lead", text: "Leads" }), el("option", { value: "contact", text: "Contacts" })]);
    var search = el("input", { type: "search", placeholder: "Search people…", "aria-label": "Search people" });
    var pick = el("select", { multiple: "multiple", size: "6", "aria-label": "People to add" });
    var timer;
    async function find() { var r = await api("GET", "/api/v1/objects/" + kind.value + "/lookup?q=" + encodeURIComponent(search.value)); pick.replaceChildren(); r.items.forEach(function (i) { pick.appendChild(el("option", { value: i.id, text: i.name })); }); }
    search.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(find, 250); }); kind.addEventListener("change", find);
    var add = button("Add selected to campaign", "primary", async function () {
      msg.hidden = true; var ids = Array.prototype.map.call(pick.selectedOptions, function (o) { return o.value; }); if (!ids.length) return;
      try { var b = { status: "Sent" }; b[kind.value + "_ids"] = ids; var r = await api("POST", "/api/v1/marketing/campaigns/" + p.id + "/members", b); msg.textContent = r.added + " added, " + r.skipped + " already members."; msg.hidden = false; msg.className = "muted"; load(); } catch (e) { msg.textContent = e.message; msg.className = "error"; msg.hidden = false; }
    });
    card.appendChild(el("div", { class: "row" }, [kind, search])); card.appendChild(pick); card.appendChild(el("div", { class: "row" }, [add])); card.appendChild(msg);
    var members = el("div", { class: "act-list" }); card.appendChild(members);
    function k(l, v) { return el("div", { class: "kpi" }, [el("p", { class: "muted", text: l }), el("strong", { text: String(v) })]); }
    async function load() {
      var s = await api("GET", "/api/v1/marketing/campaigns/" + p.id + "/summary");
      kp.replaceChildren(k("Members", s.members), k("Responded", s.responded + " (" + s.response_rate + "%)"), k("Converted", s.converted + " (" + s.conversion_rate + "%)"), k("Actual cost", Number(s.actual_cost).toLocaleString()), k("ROI", s.roi_percent === null ? "—" : s.roi_percent + "%"));
      var m = await api("GET", "/api/v1/objects/campaign_member/records?f_campaign=" + p.id + "&page_size=50&sort=created_at&dir=desc");
      members.replaceChildren();
      m.items.forEach(function (i) {
        var st = el("select", { "aria-label": "Status of " + i.name }, ["Sent", "Responded", "Converted"].map(function (x) { return el("option", { value: x, text: x }); })); st.value = i.data.status || "Sent";
        st.addEventListener("change", async function () { await api("PATCH", "/api/v1/objects/campaign_member/records/" + i.id, { data: { status: st.value } }); load(); });
        members.appendChild(el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/campaign_member/" + i.id, text: i.name }), st]));
      });
    }
    box.appendChild(card); load().catch(function () {});
  }

  function ai(box, p, composeApi) {
    var out = el("div", { class: "ai-out" }), card = el("section", { class: "card" }, [el("h2", { text: "AI assist" }), el("p", { class: "muted", text: "Summaries and drafts from this record's own data. Always check before you send." })]);
    var row = el("div", { class: "row" });
    [["summarize", "Summarize"], ["next_step", "Suggest next step"], ["draft_email", "Draft email"]].forEach(function (t) {
      row.appendChild(button(t[1], "", async function () {
        out.replaceChildren(el("p", { class: "muted", text: "Thinking…" }));
        try {
          var r = await api("POST", "/api/v1/ai/assist", { object: p.api, record_id: p.id, task: t[0] });
          out.replaceChildren(el("p", { class: "ai-text", text: (r.subject ? "Subject: " + r.subject + "\n\n" : "") + r.text }), el("small", { class: "muted", text: r.source === "claude" ? "Written by Claude" : "Built-in assistant" + (r.note ? " · " + r.note : "") }));
          if (r.subject && composeApi.fill) out.appendChild(button("Use as email", "", function () { composeApi.fill(r.subject, r.text); }));
        } catch (e) { out.replaceChildren(el("p", { class: "error", text: e.message })); }
      }));
    });
    card.appendChild(row); card.appendChild(out); box.appendChild(card);
  }

  async function shipment(box, p) {
    var d = p.rec.data, card = el("section", { class: "card" }, [el("h2", { text: "Tracking" })]);
    card.appendChild(el("p", { class: "muted", text: "Customer tracking (no sign-in): give them the number and code." }));
    card.appendChild(el("p", {}, [el("strong", { text: d.shipment_number || "—" }), document.createTextNode("  code  "), el("code", { class: "secret", text: d.tracking_code || "—" })]));
    var list = el("div", { class: "act-list" }); card.appendChild(list);
    card.appendChild(el("a", { class: "btn small", href: "/workspace/o/shipment_event/new?shipment=" + p.id + "&shipment_name=" + encodeURIComponent(p.rec.name || "") + "&public=true", text: "Add milestone" }));
    var r = await api("GET", "/api/v1/objects/shipment_event/records?f_shipment=" + p.id + "&page_size=50&sort=created_at&dir=desc");
    r.items.forEach(function (e) { list.appendChild(el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/shipment_event/" + e.id, text: e.name }), el("small", { class: "muted", text: (e.data.event_time ? new Date(e.data.event_time).toLocaleString() : "") + (e.data.location ? " · " + e.data.location : "") + (e.data.public ? "" : " · internal") })])); });
    box.appendChild(card);
  }
  function quote(box, p) {
    if (p.rec.data.shipment) return;
    var msg = el("p", { class: "error", role: "alert" }); msg.hidden = true;
    var b = button("Book as shipment", "primary", async function () {
      b.disabled = true; msg.hidden = true;
      try { var s = await api("POST", "/api/v1/logistics/quotes/" + p.id + "/convert"); location.href = "/workspace/o/shipment/" + s.id; } catch (e) { msg.textContent = e.message; msg.hidden = false; b.disabled = false; }
    });
    box.appendChild(el("section", { class: "card" }, [el("h2", { text: "Next step" }), el("p", { class: "muted", text: "When the customer accepts, create the shipment with this route, cargo, cost and price." }), b, msg]));
  }

  window.renderPanels = function (p) {
    var box = document.getElementById("panels"); if (!box) return; box.replaceChildren();
    var composeApi = {};
    if (RELATED.indexOf(p.api) >= 0) activities(box, p, composeApi);
    if (p.api === "campaign") campaign(box, p);
    if (p.api === "shipment") shipment(box, p).catch(function () {});
    if (p.api === "freight_quote") quote(box, p);
    if (["task", "event", "email_message", "campaign_member", "shipment_event"].indexOf(p.api) < 0) ai(box, p, composeApi);
  };
})();
