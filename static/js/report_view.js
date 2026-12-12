// Draws one report result: a big number, bars (pure CSS) and/or a detail table. Used by Reports and Dashboards.
(function () {
  function num(n) { return Number(n).toLocaleString(undefined, { maximumFractionDigits: 2 }); }
  window.reportValueLabel = function (rep) { return rep.agg_op === "count" ? "Records" : ({ sum: "Total", avg: "Average", min: "Lowest", max: "Highest" }[rep.agg_op] + " " + rep.agg_field.replace(/_/g, " ")); };
  window.renderReport = function (box, r, opts) {
    opts = opts || {}; box.replaceChildren();
    var rep = r.report;
    box.appendChild(el("div", { class: "kpi rep-kpi" }, [el("p", { class: "muted", text: reportValueLabel(rep) }), el("strong", { text: num(r.value) }), el("small", { class: "muted", text: r.count + " matching record(s)" + (r.truncated ? " · first 5,000 records only" : "") })]));
    if (r.groups.length && rep.chart !== "metric") {
      var max = Math.max.apply(null, r.groups.map(function (g) { return g.value; }).concat([1])), bars = el("div", { class: "bar-card" });
      r.groups.slice(0, opts.maxBars || 15).forEach(function (g) {
        var fill = el("span", { class: "bar-fill" }); fill.style.setProperty("width", Math.max(2, Math.round(100 * g.value / max)) + "%");
        bars.appendChild(el("div", { class: "bar-row" }, [el("span", { text: g.label }), el("div", { class: "bar" }, [fill]), el("strong", { text: num(g.value) })]));
      });
      box.appendChild(bars);
    }
    if (opts.table !== false && r.rows.length && rep.chart !== "metric" && !(rep.chart === "bar" && opts.compact)) {
      var shown = opts.compact ? r.rows.slice(0, 6) : r.rows;
      var tbl = el("table", { class: "g-table" }, [el("thead", {}, [el("tr", {}, r.columns.map(function (c) { return el("th", { text: c.label }); }))]),
        el("tbody", {}, shown.map(function (row) { return el("tr", {}, r.columns.map(function (c, i) {
          var v = row.values[c.api_name], td = el("td", {});
          if (i === 0) td.appendChild(el("a", { href: "/workspace/o/" + rep.object + "/" + row.id, text: v == null || v === "" ? "(no name)" : String(v) }));
          else td.appendChild(text(v == null ? "" : (typeof v === "boolean" ? (v ? "Yes" : "No") : String(v))));
          return td; })); }))]);
      box.appendChild(el("div", { class: "g-scroll" }, [tbl]));
      if (opts.compact && r.rows.length > 6) box.appendChild(el("small", { class: "muted", text: "Showing 6 of " + r.count }));
    }
  };
})();
