(async function () {
  try {
    var d = await api("GET", "/api/v1/logistics/overview"), me = await api("GET", "/api/v1/me");
    function k(l, v, tone) { return el("div", { class: "kpi" }, [el("p", { class: "muted", text: l }), el("strong", { text: String(v), class: tone || "" })]); }
    document.getElementById("lg-kpis").replaceChildren(k("Active shipments", d.active), k("Running late", d.late_count, d.late_count ? "late" : ""), k("Customs holds", d.customs_held, d.customs_held ? "late" : ""),
      k("Open freight quotes", d.open_quotes), k("Licences due in 30 days", d.licences_due_30), k("Expired licences", d.licences_expired, d.licences_expired ? "late" : ""), k("Margin this month", d.margin_month.toLocaleString()));
    var st = document.getElementById("lg-status"), max = Math.max.apply(null, Object.values(d.by_status).concat([1]));
    if (!d.total) st.appendChild(el("p", { class: "muted", text: "No shipments yet." }));
    Object.keys(d.by_status).forEach(function (s) { var f = el("span", { class: "bar-fill" }); f.style.setProperty("width", Math.max(3, Math.round(100 * d.by_status[s] / max)) + "%"); st.appendChild(el("div", { class: "bar-row" }, [el("span", { text: s }), el("div", { class: "bar" }, [f]), el("strong", { text: String(d.by_status[s]) })])); });
    function list(id, rows, row, empty) { var b = document.getElementById(id); if (!rows.length) b.appendChild(el("p", { class: "muted", text: empty })); rows.forEach(function (r) { b.appendChild(row(r)); }); }
    list("lg-late", d.late, function (r) { return el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/shipment/" + r.id, text: r.number + " " + r.title }), el("small", { class: "late", text: r.days_late + " day(s) late · " + r.status + (r.customer ? " · " + r.customer : "") })]); }, "Nothing is late.");
    list("lg-lic", d.licences_expiring, function (r) { return el("div", { class: "act-item" }, [el("a", { href: "/workspace/o/licence/" + r.id, text: r.title }), el("small", { class: r.days_left < 0 ? "late" : "muted", text: r.days_left < 0 ? "expired " + (-r.days_left) + " day(s) ago" : r.days_left + " day(s) left" })]); }, "No licence expires soon.");
    document.getElementById("lg-track").textContent = location.origin + "/track/" + (me.tenant ? me.tenant.slug : "<company id>");
  } catch (e) { show("lg-error", e.message); }
})();
