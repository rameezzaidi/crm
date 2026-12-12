(async function () {
  var when = function (x) { return x.created_at; }, fmtWhen = function (x) { return new Date(x.created_at).toLocaleString(); };
  var a = (await api("GET", "/api/v1/audit?limit=200")).entries;
  Grid({ root: document.getElementById("audit-grid"), id: "audit", rows: a, sort: "created_at", dir: "desc", pageSize: 25, exportName: "audit-log", searchPlaceholder: "Search the audit log…",
    columns: [
      { key: "created_at", label: "When", type: "date", filter: "range", value: when, render: fmtWhen },
      { key: "action", label: "Action", type: "badge", filter: true },
      { key: "object_type", label: "Object", filter: true },
      { key: "record_id", label: "Record", hidden: true, filter: true },
      { key: "ip", label: "IP address", filter: true }
    ] });
  var h = (await api("GET", "/api/v1/login-history")).entries;
  Grid({ root: document.getElementById("history-grid"), id: "history", rows: h, sort: "created_at", dir: "desc", pageSize: 10, exportName: "sign-in-history", searchPlaceholder: "Search sign-ins…",
    columns: [
      { key: "created_at", label: "When", type: "date", filter: "range", value: when, render: fmtWhen },
      { key: "email", label: "Email", filter: true },
      { key: "outcome", label: "Outcome", type: "badge", filter: true },
      { key: "ip", label: "IP address", filter: true }
    ] });
})();
