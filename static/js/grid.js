/* TIG DataGrid - a report-style table: search, per-column filters, sort, column chooser, density, totals, pagination, CSV export.
   window.Grid({ root, id, columns, rows | fetch, pageSize, rowHref, empty, exportName })
   column: { key, label, type: text|number|date|select|badge, filter: true|"select"|"range"|false, options, align, total, sortable,
             value(row) -> primitive used for sort/filter/export, render(row) -> Node|string, hidden } */
(function () {
  var SIZES = [10, 25, 50, 100];
  function store(k, v) { try { if (v === undefined) return JSON.parse(localStorage.getItem("grid:" + k) || "null"); localStorage.setItem("grid:" + k, JSON.stringify(v)); } catch (e) { return null; } }
  function num(v) { var n = parseFloat(v); return isNaN(n) ? null : n; }
  function money(n) { return Number(n).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 2 }); }
  function badgeClass(v) {
    var s = String(v).toLowerCase();
    if (/(won|active|accepted|success|^ok|yes|^on|converted|delivered|qualified|on track|resolved|published|done)/.test(s)) return "ok";
    if (/(lost|reject|fail|locked|deactiv|unqualified|no$|off$|breach|critical|escalat)/.test(s)) return "bad";
    if (/(frozen|warn|proposal|negotiat|contacted|sent|transit|invited|draft|pending|due soon|high|waiting|in progress)/.test(s)) return "warn";
    return "info";
  }
  function ico(id) { var s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("class", "i"); var u = document.createElementNS("http://www.w3.org/2000/svg", "use"); u.setAttribute("href", "#" + id); s.appendChild(u); return s; }

  window.Grid = function (cfg) {
    var root = cfg.root, cols = cfg.columns, server = typeof cfg.fetch === "function";
    var saved = (cfg.id && store(cfg.id)) || {};
    var st = { q: "", sort: cfg.sort || null, dir: cfg.dir || "asc", page: 1, size: saved.size || cfg.pageSize || 25, filters: {}, dense: !!saved.dense, hidden: saved.hidden || cols.filter(function (c) { return c.hidden; }).map(function (c) { return c.key; }) };
    var data = { items: [], total: 0, totals: {} }, timer, busy = 0;
    function persist() { if (cfg.id) store(cfg.id, { size: st.size, dense: st.dense, hidden: st.hidden }); }
    function visible() { return cols.filter(function (c) { return st.hidden.indexOf(c.key) < 0; }); }
    function val(c, row) { return c.value ? c.value(row) : row[c.key]; }

    // ---------- skeleton ----------
    root.classList.add("grid-card"); root.replaceChildren();
    var search = el("input", { type: "search", class: "g-search", placeholder: cfg.searchPlaceholder || "Search…", "aria-label": "Search table" });
    var btnCols = el("button", { type: "button", class: "btn small", "aria-haspopup": "true", "aria-expanded": "false" }); btnCols.append(ico("i-sliders"), text(" Columns"));
    var btnDense = el("button", { type: "button", class: "btn small", title: "Toggle row density" }); btnDense.append(ico("i-grid"), text(" Density"));
    var btnExport = el("button", { type: "button", class: "btn small", title: "Download CSV" }); btnExport.append(ico("i-log"), text(" Export CSV"));
    var btnReset = el("button", { type: "button", class: "btn small", hidden: "" }); btnReset.textContent = "Clear filters";
    var menu = el("div", { class: "g-menu", hidden: "", role: "menu" });
    var tools = el("div", { class: "g-tools" }, [el("div", { class: "g-search-wrap" }, [search]), el("div", { class: "g-actions" }, [btnReset, btnDense, btnCols, btnExport, menu])]);
    var table = el("table", { class: "g-table" }), thead = el("thead"), tbody = el("tbody"), tfoot = el("tfoot");
    table.append(thead, tbody, tfoot);
    var scroller = el("div", { class: "g-scroll", tabindex: "0", role: "region", "aria-label": "Data table, scrollable" }, [table]);
    var info = el("span", { class: "muted g-info", "aria-live": "polite" });
    var sizeSel = el("select", { "aria-label": "Rows per page", class: "g-size" }, SIZES.map(function (n) { return el("option", { value: String(n), text: n + " / page" }); }));
    sizeSel.value = String(st.size);
    var pager = el("nav", { class: "g-pages", "aria-label": "Pagination" });
    root.append(tools, scroller, el("div", { class: "g-foot" }, [info, pager, sizeSel]));

    // ---------- header ----------
    function buildHead() {
      var vis = visible(), r1 = el("tr"), r2 = el("tr", { class: "g-filters" }), any = false;
      vis.forEach(function (c) {
        var th = el("th", { scope: "col", class: (c.align === "right" || c.type === "number" ? "r" : "") });
        if (c.sortable === false) th.textContent = c.label;
        else {
          var b = el("button", { type: "button", class: "th-btn" + (st.sort === c.key ? " on" : "") }); b.append(text(c.label + " "), el("span", { class: "sort", "aria-hidden": "true", text: st.sort === c.key ? (st.dir === "asc" ? "▲" : "▼") : "↕" }));
          th.setAttribute("aria-sort", st.sort === c.key ? (st.dir === "asc" ? "ascending" : "descending") : "none");
          b.addEventListener("click", function () { st.dir = st.sort === c.key && st.dir === "asc" ? "desc" : "asc"; st.sort = c.key; st.page = 1; refresh(); buildHead(); });
          th.appendChild(b);
        }
        r1.appendChild(th);
        var fc = el("th", {}); var f = st.filters[c.key] || {};
        if (c.filter) {
          any = true;
          if (c.filter === "select") {
            var s = el("select", { "aria-label": "Filter " + c.label }, [el("option", { value: "", text: "All" })].concat((c.options || []).map(function (o) { return el("option", { value: o, text: o }); })));
            s.value = f.v || ""; s.addEventListener("change", function () { setFilter(c.key, { v: s.value }); }); fc.appendChild(s);
          } else if (c.filter === "range") {
            var t = c.type === "date" ? "date" : "number";
            var a = el("input", { type: t, "aria-label": c.label + " from", placeholder: "From", step: "any" }), z = el("input", { type: t, "aria-label": c.label + " to", placeholder: "To", step: "any" });
            a.value = f.from || ""; z.value = f.to || "";
            [a, z].forEach(function (i) { i.addEventListener("input", function () { setFilter(c.key, { from: a.value, to: z.value }, true); }); });
            fc.appendChild(el("div", { class: "g-range" }, [a, z]));
          } else {
            var i = el("input", { type: "search", placeholder: "Filter…", "aria-label": "Filter " + c.label }); i.value = f.v || "";
            i.addEventListener("input", function () { setFilter(c.key, { v: i.value }, true); }); fc.appendChild(i);
          }
        }
        r2.appendChild(fc);
      });
      thead.replaceChildren(r1); if (any) thead.appendChild(r2);
    }
    function setFilter(k, f, debounce) {
      st.filters[k] = f; st.page = 1;
      var on = Object.keys(st.filters).some(function (x) { var q = st.filters[x]; return q.v || q.from || q.to; }) || !!st.q;
      btnReset.hidden = !on;
      if (debounce) { clearTimeout(timer); timer = setTimeout(refresh, 250); } else refresh();
    }

    // ---------- data ----------
    function localView() {
      var rows = cfg.rows.slice(), q = st.q.trim().toLowerCase();
      if (q) rows = rows.filter(function (r) { return cols.some(function (c) { return String(val(c, r) == null ? "" : val(c, r)).toLowerCase().indexOf(q) >= 0; }); });
      cols.forEach(function (c) {
        var f = st.filters[c.key]; if (!f) return;
        if (f.v) rows = rows.filter(function (r) { var v = String(val(c, r) == null ? "" : val(c, r)).toLowerCase(); return c.filter === "select" ? v === f.v.toLowerCase() : v.indexOf(f.v.toLowerCase()) >= 0; });
        if (f.from || f.to) rows = rows.filter(function (r) { var v = val(c, r); if (c.type === "date") { v = String(v || "").slice(0, 10); return (!f.from || v >= f.from) && (!f.to || v <= f.to); } v = num(v); return v != null && (!f.from || v >= num(f.from)) && (!f.to || v <= num(f.to)); });
      });
      if (st.sort) { var c = cols.filter(function (x) { return x.key === st.sort; })[0]; if (c) rows.sort(function (a, b) { var x = val(c, a), y = val(c, b); if (c.type === "number") { x = num(x) || 0; y = num(y) || 0; } else { x = String(x == null ? "" : x).toLowerCase(); y = String(y == null ? "" : y).toLowerCase(); } return (x < y ? -1 : x > y ? 1 : 0) * (st.dir === "asc" ? 1 : -1); }); }
      return rows;
    }
    function totalsOf(rows) { var t = {}; cols.forEach(function (c) { if (c.total) t[c.key] = rows.reduce(function (s, r) { return s + (num(val(c, r)) || 0); }, 0); }); return t; }
    async function refresh() {
      var my = ++busy;
      if (server) {
        root.classList.add("loading");
        try { var r = await cfg.fetch(st); if (my !== busy) return; data = r; } catch (e) { if (my === busy) { tbody.replaceChildren(el("tr", {}, [el("td", { class: "empty err", colspan: String(visible().length), text: e.message })])); } root.classList.remove("loading"); return; }
        root.classList.remove("loading");
        data.pageRows = data.items;
      } else {
        var all = localView(); data = { total: all.length, totals: totalsOf(all) };
        data.pageRows = all.slice((st.page - 1) * st.size, st.page * st.size);
      }
      var pages = Math.max(1, Math.ceil(data.total / st.size)); if (st.page > pages) { st.page = pages; return refresh(); }
      draw(pages);
    }

    // ---------- body ----------
    function cell(c, row, first) {
      var td = el("td", { class: (c.align === "right" || c.type === "number" ? "r" : "") + (first ? " sticky" : ""), "data-label": c.label });
      var out = c.render ? c.render(row) : val(c, row);
      if (out instanceof Node) td.appendChild(out);
      else if (out == null || out === "") td.appendChild(el("span", { class: "muted", text: "—" }));
      else if (c.type === "badge") td.appendChild(el("span", { class: "badge " + badgeClass(out), text: String(out) }));
      else td.appendChild(text(String(out)));
      return td;
    }
    function draw(pages) {
      var vis = visible(); tbody.replaceChildren();
      table.classList.toggle("dense", st.dense);
      if (!data.pageRows.length) tbody.appendChild(el("tr", {}, [el("td", { class: "empty", colspan: String(vis.length) }, [el("div", { class: "empty-box" }, [el("strong", { text: st.q || Object.keys(st.filters).length ? "No matching results" : (cfg.empty || "Nothing here yet") }), el("span", { class: "muted", text: st.q || Object.keys(st.filters).length ? "Try a different search or clear the filters." : "" })])])]));
      data.pageRows.forEach(function (row) {
        var tr = el("tr", cfg.rowHref ? { class: "link-row" } : {});
        vis.forEach(function (c, i) { tr.appendChild(cell(c, row, i === 0)); });
        if (cfg.rowHref) { var h = cfg.rowHref(row); if (h) tr.addEventListener("click", function (e) { if (!e.target.closest("a,button,input,select")) location.href = h; }); }
        tbody.appendChild(tr);
      });
      // totals (report footer)
      tfoot.replaceChildren();
      if (cols.some(function (c) { return c.total; }) && data.pageRows.length) {
        var pt = totalsOf(data.pageRows), fmtT = function (c, n) { return c.type === "money" || c.money ? money(n) : n.toLocaleString(undefined, { maximumFractionDigits: 2 }); };
        [["Page total", pt, 0], ["Grand total", data.totals || {}, 1]].forEach(function (x) {
          var tr = el("tr", { class: x[2] ? "grand" : "sub" }), done = false;
          vis.forEach(function (c, i) { var td = el("td", { class: c.total ? "r" : "" }); if (i === 0) td.textContent = x[0]; else if (c.total && x[1][c.key] != null) td.textContent = fmtT(c, x[1][c.key]); tr.appendChild(td); });
          tfoot.appendChild(tr);
        });
      }
      var from = data.total ? (st.page - 1) * st.size + 1 : 0, to = Math.min(st.page * st.size, data.total);
      info.textContent = data.total ? "Showing " + from + "–" + to + " of " + data.total.toLocaleString() : "0 results";
      buildPager(pages);
      if (cfg.onData) cfg.onData(data);
    }
    function pbtn(label, page, opts) {
      opts = opts || {}; var b = el("button", { type: "button", class: "pg" + (opts.cur ? " cur" : ""), "aria-label": opts.aria || "Page " + label, text: label });
      if (opts.cur) b.setAttribute("aria-current", "page"); if (opts.dis) b.disabled = true;
      b.addEventListener("click", function () { st.page = page; refresh(); scroller.scrollTop = 0; }); return b;
    }
    function buildPager(pages) {
      pager.replaceChildren(); var p = st.page, list = [1];
      for (var i = Math.max(2, p - 1); i <= Math.min(pages - 1, p + 1); i++) list.push(i);
      if (pages > 1) list.push(pages);
      pager.appendChild(pbtn("«", 1, { dis: p <= 1, aria: "First page" })); pager.appendChild(pbtn("‹", p - 1, { dis: p <= 1, aria: "Previous page" }));
      var last = 0; list.forEach(function (n) { if (n - last > 1) pager.appendChild(el("span", { class: "gap", text: "…" })); pager.appendChild(pbtn(String(n), n, { cur: n === p })); last = n; });
      pager.appendChild(pbtn("›", p + 1, { dis: p >= pages, aria: "Next page" })); pager.appendChild(pbtn("»", pages, { dis: p >= pages, aria: "Last page" }));
    }

    // ---------- toolbar ----------
    search.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { st.q = search.value; st.page = 1; btnReset.hidden = !st.q && !Object.keys(st.filters).some(function (x) { var q = st.filters[x]; return q.v || q.from || q.to; }); refresh(); }, 250); });
    sizeSel.addEventListener("change", function () { st.size = parseInt(sizeSel.value, 10); st.page = 1; persist(); refresh(); });
    btnDense.addEventListener("click", function () { st.dense = !st.dense; persist(); table.classList.toggle("dense", st.dense); });
    btnReset.addEventListener("click", function () { st.filters = {}; st.q = ""; search.value = ""; st.page = 1; btnReset.hidden = true; buildHead(); refresh(); });
    function buildMenu() {
      menu.replaceChildren(el("p", { class: "muted g-menu-t", text: "Show columns" }));
      cols.forEach(function (c) {
        var cb = el("input", { type: "checkbox" }); cb.checked = st.hidden.indexOf(c.key) < 0;
        cb.addEventListener("change", function () {
          if (cb.checked) st.hidden = st.hidden.filter(function (k) { return k !== c.key; }); else if (visible().length > 1) st.hidden.push(c.key); else cb.checked = true;
          persist(); buildHead(); refresh();
        });
        menu.appendChild(el("label", { class: "check" }, [cb, el("span", { text: c.label })]));
      });
    }
    btnCols.addEventListener("click", function (e) { e.stopPropagation(); menu.hidden = !menu.hidden; btnCols.setAttribute("aria-expanded", String(!menu.hidden)); });
    document.addEventListener("click", function (e) { if (!menu.hidden && !menu.contains(e.target)) { menu.hidden = true; btnCols.setAttribute("aria-expanded", "false"); } });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") menu.hidden = true; });
    btnExport.addEventListener("click", async function () {
      btnExport.disabled = true;
      try {
        var rows = [], vis = visible();
        if (server) { for (var p = 1; p <= 50; p++) { var r = await cfg.fetch({ q: st.q, sort: st.sort, dir: st.dir, page: p, size: 100, filters: st.filters }); rows = rows.concat(r.items); if (rows.length >= r.total) break; } }
        else rows = localView();
        var esc = function (v) { v = v == null ? "" : String(v); if (/^[=+\-@\t\r]/.test(v)) v = "'" + v; return '"' + v.replace(/"/g, '""') + '"'; };
        var csv = [vis.map(function (c) { return esc(c.label); }).join(",")].concat(rows.map(function (r) { return vis.map(function (c) { var v = c.exportValue ? c.exportValue(r) : val(c, r); return esc(v); }).join(","); })).join("\r\n");
        var a = el("a", { href: URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" })), download: (cfg.exportName || "export") + ".csv" });
        document.body.appendChild(a); a.click(); a.remove();
      } finally { btnExport.disabled = false; }
    });

    buildMenu(); buildHead(); refresh();
    return { refresh: refresh, setRows: function (rows) { cfg.rows = rows; st.page = 1; refresh(); } };
  };
})();
