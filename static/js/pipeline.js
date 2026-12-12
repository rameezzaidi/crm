(async function () {
  var board = document.getElementById("board");
  function money(n) { return "$" + Number(n || 0).toLocaleString(undefined, { maximumFractionDigits: 0 }); }
  var dragId = null, canEdit = false;

  async function move(id, stage) {
    show("board-error", "");
    try { await api("POST", "/api/v1/sales/opportunities/" + id + "/stage", { stage: stage }); } catch (e) { show("board-error", e.message); }
    load();
  }

  function card(it, stages) {
    var c = el("article", { class: "deal", draggable: canEdit ? "true" : "false" });
    c.appendChild(el("a", { href: "/workspace/o/opportunity/" + it.id, class: "deal-name", text: it.name }));
    if (it.account) c.appendChild(el("p", { class: "muted", text: it.account }));
    c.appendChild(el("p", { class: "deal-amt", text: money(it.amount) + (it.close_date ? " · " + it.close_date : "") }));
    if (canEdit) {
      var sel = el("select", { "aria-label": "Move " + it.name + " to stage" });
      stages.forEach(function (s) { sel.appendChild(el("option", { value: s.stage, text: s.stage })); });
      sel.value = c.dataset.stage = "";
      sel.insertBefore(el("option", { value: "", text: "Move to…" }), sel.firstChild); sel.value = "";
      sel.addEventListener("change", function () { if (sel.value) move(it.id, sel.value); });
      c.appendChild(sel);
      c.addEventListener("dragstart", function (e) { dragId = it.id; e.dataTransfer.setData("text/plain", it.id); });
    }
    return c;
  }

  async function load() {
    var p = await api("GET", "/api/v1/sales/pipeline"), s = await api("GET", "/api/v1/sales/summary");
    canEdit = p.can_edit;
    var k = document.getElementById("kpis"); k.replaceChildren();
    [["Open pipeline", money(s.open_pipeline)], ["Weighted forecast", money(s.weighted_forecast)], ["Won", money(s.won_amount)],
     ["Win rate", s.win_rate == null ? "–" : s.win_rate + "%"], ["Open leads", String((s.leads.New || 0) + (s.leads.Contacted || 0) + (s.leads.Qualified || 0))]].forEach(function (x) {
      k.appendChild(el("div", { class: "kpi" }, [el("p", { class: "muted", text: x[0] }), el("strong", { text: x[1] })]));
    });
    board.replaceChildren();
    p.stages.forEach(function (st) {
      var col = el("section", { class: "col", "data-stage": st.stage });
      col.appendChild(el("h2", { text: st.stage }));
      col.appendChild(el("p", { class: "muted", text: st.count + " deal" + (st.count === 1 ? "" : "s") + " · " + money(st.amount) }));
      st.items.forEach(function (it) { col.appendChild(card(it, p.stages)); });
      if (!st.items.length) col.appendChild(el("p", { class: "muted empty", text: "No deals" }));
      if (canEdit) {
        col.addEventListener("dragover", function (e) { e.preventDefault(); col.classList.add("over"); });
        col.addEventListener("dragleave", function () { col.classList.remove("over"); });
        col.addEventListener("drop", function (e) { e.preventDefault(); col.classList.remove("over"); if (dragId) move(dragId, st.stage); dragId = null; });
      }
      board.appendChild(col);
    });
  }
  load().catch(function (e) { show("board-error", e.message); });
})();
