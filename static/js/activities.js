(function () {
  var cur = new Date(); cur.setDate(1);
  function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function link(it) { return "/workspace/o/" + (it.kind === "task" ? "task" : "event") + "/" + it.id; }

  // ---- agenda
  async function agenda() {
    var d = await api("GET", "/api/v1/activities/agenda"), box = document.getElementById("agenda"); box.replaceChildren();
    function section(title, items, tone) {
      var card = el("section", { class: "card" }, [el("h2", { text: title + " (" + items.length + ")" })]);
      if (!items.length) card.appendChild(el("p", { class: "muted", text: "Nothing here." }));
      items.forEach(function (it) {
        var row = el("div", { class: "act-item" }, [el("a", { href: link(it), text: it.title }), el("small", { class: "muted " + (tone || ""), text: it.kind === "event" ? new Date(it.start).toLocaleString() + (it.type ? " · " + it.type : "") : (it.due_date ? new Date(it.due_date + "T00:00:00").toLocaleDateString() : "no date") + (it.priority ? " · " + it.priority : "") })]);
        if (it.kind === "task") { var b = el("button", { type: "button", class: "btn small", text: "Done" }); b.addEventListener("click", async function () { b.disabled = true; try { await api("POST", "/api/v1/activities/tasks/" + it.id + "/complete"); agenda(); } catch (e) { show("act-error", e.message); b.disabled = false; } }); row.appendChild(b); }
        card.appendChild(row);
      });
      box.appendChild(card);
    }
    section("Overdue", d.overdue, "late"); section("Due today", d.due_today); section("Events in the next 7 days", d.events); section("Upcoming tasks", d.upcoming); section("Tasks without a date", d.no_date);
  }

  // ---- month calendar
  async function calendar() {
    var first = new Date(cur), start = new Date(first); start.setDate(1 - first.getDay());
    var end = new Date(start); end.setDate(start.getDate() + 42);
    document.getElementById("cal-title").textContent = first.toLocaleDateString(undefined, { month: "long", year: "numeric" });
    var r = await api("GET", "/api/v1/activities/calendar?from=" + iso(start) + "&to=" + iso(end) + "&scope=" + (document.getElementById("cal-all").checked ? "all" : "mine"));
    var by = {};
    r.items.forEach(function (it) { var k = (it.kind === "task" ? it.start : String(it.start).slice(0, 10)); (by[k] = by[k] || []).push(it); });
    var box = document.getElementById("cal"); box.replaceChildren();
    ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].forEach(function (n) { box.appendChild(el("div", { class: "cal-h", text: n })); });
    var todayIso = iso(new Date());
    for (var i = 0; i < 42; i++) {
      var d = new Date(start); d.setDate(start.getDate() + i);
      var cell = el("div", { class: "cal-d" + (d.getMonth() !== first.getMonth() ? " off" : "") + (iso(d) === todayIso ? " today" : "") });
      cell.appendChild(el("a", { class: "cal-n", href: "/workspace/o/event/new?start=" + iso(d) + "T09:00", text: String(d.getDate()), title: "New event on this day" }));
      (by[iso(d)] || []).slice(0, 4).forEach(function (it) {
        var t = it.kind === "event" ? new Date(it.start).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) + " " : "☑ ";
        cell.appendChild(el("a", { class: "chip " + it.kind + (it.status === "Completed" ? " done" : ""), href: link(it), text: t + it.title, title: it.title }));
      });
      if ((by[iso(d)] || []).length > 4) cell.appendChild(el("small", { class: "muted", text: "+" + ((by[iso(d)] || []).length - 4) + " more" }));
      box.appendChild(cell);
    }
  }
  document.getElementById("cal-prev").addEventListener("click", function () { cur.setMonth(cur.getMonth() - 1); calendar(); });
  document.getElementById("cal-next").addEventListener("click", function () { cur.setMonth(cur.getMonth() + 1); calendar(); });
  document.getElementById("cal-today").addEventListener("click", function () { cur = new Date(); cur.setDate(1); calendar(); });
  document.getElementById("cal-all").addEventListener("change", calendar);
  document.querySelectorAll("button.tab").forEach(function (t) {
    t.addEventListener("click", function () {
      document.querySelectorAll("button.tab").forEach(function (x) { x.classList.toggle("on", x === t); });
      document.querySelectorAll("[data-pane]").forEach(function (p) { p.hidden = p.dataset.pane !== t.dataset.tab; });
      if (t.dataset.tab === "calendar") calendar().catch(function (e) { show("act-error", e.message); });
    });
  });
  agenda().catch(function (e) { show("act-error", e.message); });
})();
