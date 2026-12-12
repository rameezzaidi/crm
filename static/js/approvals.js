(function () {
  var scope = "mine", grid;
  async function decide(r, approve, ta) {
    show("appr-error", "");
    try { await api("POST", "/api/v1/approvals/" + r.id + "/decide", { approve: approve, comment: ta.value }); load(); } catch (e) { show("appr-error", e.message); }
  }
  async function load() {
    var rows = (await api("GET", "/api/v1/approvals?scope=" + scope)).requests;
    if (grid) return grid.setRows(rows);
    grid = Grid({ root: document.getElementById("appr"), id: "approvals", rows: rows, sort: "created_at", dir: "desc", exportName: "approvals", searchPlaceholder: "Search approvals…", empty: "No approval requests",
      columns: [
        { key: "record_name", label: "Record", filter: true, render: function (r) { return el("a", { href: "/workspace/o/" + r.object + "/" + r.record_id, text: r.record_name || "(no name)" }); } },
        { key: "object_label", label: "Object", filter: true },
        { key: "process", label: "Process", filter: true },
        { key: "requested_by", label: "Requested by", filter: true },
        { key: "approver", label: "Approver", filter: true },
        { key: "created_at", label: "Submitted", type: "date", filter: "range", value: function (r) { return r.created_at; }, render: function (r) { return new Date(r.created_at).toLocaleString(); } },
        { key: "status", label: "Status", type: "badge", filter: "select", options: ["pending", "approved", "rejected"] },
        { key: "act", label: "Decision", sortable: false, exportValue: function (r) { return r.decision_comment; }, render: function (r) {
          if (!r.can_decide) return r.decision_comment || r.submit_comment || "";
          var ta = el("input", { placeholder: "Comment (optional)", "aria-label": "Decision comment" }), ok = el("button", { type: "button", class: "btn small primary", text: "Approve" }), no = el("button", { type: "button", class: "btn small", text: "Reject" });
          ok.addEventListener("click", function () { decide(r, true, ta); }); no.addEventListener("click", function () { decide(r, false, ta); });
          return el("div", { class: "decide" }, [ta, el("div", { class: "row-actions" }, [ok, no])]); } }
      ] });
  }
  document.querySelectorAll(".tab").forEach(function (t) { t.addEventListener("click", function () { scope = t.dataset.scope; document.querySelectorAll(".tab").forEach(function (x) { x.classList.toggle("on", x === t); }); load(); }); });
  load().catch(function (e) { show("appr-error", e.message); });
})();
