document.getElementById("logout").addEventListener("click", async function () {
  try { await api("POST", "/api/v1/auth/logout"); } catch (e) {}
  location.href = "/login";
});
(function () {
  var ORDER = ["light", "dark"], ICON = { light: "#i-sun", dark: "#i-moon" };
  var btn = document.getElementById("theme-toggle"), root = document.documentElement;
  function apply(v) {
    root.dataset.theme = v;
    document.querySelector("#theme-icon use").setAttribute("href", ICON[v]);
    btn.setAttribute("title", "Theme: " + v);
  }
  apply(ORDER.indexOf(root.dataset.theme) >= 0 ? root.dataset.theme : "light");
  btn.addEventListener("click", function () {
    var next = ORDER[(ORDER.indexOf(root.dataset.theme) + 1) % ORDER.length];
    apply(next);
    document.cookie = "theme=" + next + "; path=/; max-age=31536000; SameSite=Lax";
  });
})();
(function () {
  var app = document.getElementById("app"), btn = document.getElementById("menu-btn");
  function toggle(open) { app.classList.toggle("nav-open", open); btn.setAttribute("aria-expanded", String(open)); }
  btn.addEventListener("click", function () { toggle(!app.classList.contains("nav-open")); });
  document.getElementById("scrim").addEventListener("click", function () { toggle(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") toggle(false); });
})();

// ---- sidebar: collapsible groups and a mini (icons only) mode, remembered per browser
(function () {
  var app = document.getElementById("app");
  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  if (get("tig.sideMini") === "1") app.classList.add("mini");
  document.getElementById("collapse-btn").addEventListener("click", function () {
    var on = app.classList.toggle("mini"); set("tig.sideMini", on ? "1" : "0");
  });
  var saved = {};
  try { saved = JSON.parse(get("tig.navOpen") || "{}"); } catch (e) {}
  document.querySelectorAll(".nav-group").forEach(function (g) {
    var name = g.dataset.group, head = g.querySelector(".nav-head");
    if (saved[name] === true) g.classList.add("open");
    head.setAttribute("aria-expanded", String(g.classList.contains("open")));
    head.addEventListener("click", function () {
      if (app.classList.contains("mini")) { app.classList.remove("mini"); set("tig.sideMini", "0"); g.classList.add("open"); }
      else g.classList.toggle("open");
      head.setAttribute("aria-expanded", String(g.classList.contains("open")));
      saved[name] = g.classList.contains("open"); set("tig.navOpen", JSON.stringify(saved));
    });
  });
  var cur = document.querySelector('.nav-items a[aria-current="page"]');
  if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: "nearest" });
})();

// ---- dropdown menus (New, user)
(function () {
  var pairs = [["new-btn", "new-menu"], ["user-btn", "user-menu"]];
  function closeAll() { pairs.forEach(function (p) { var b = document.getElementById(p[0]), m = document.getElementById(p[1]); if (b && m) { m.hidden = true; b.setAttribute("aria-expanded", "false"); } }); }
  pairs.forEach(function (p) {
    var b = document.getElementById(p[0]), m = document.getElementById(p[1]);
    if (!b || !m) return;
    b.addEventListener("click", function (e) { e.stopPropagation(); var open = m.hidden; closeAll(); m.hidden = !open; b.setAttribute("aria-expanded", String(open)); });
  });
  document.addEventListener("click", closeAll);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeAll(); });
})();

// ---- command palette (Ctrl+K or "/"): jump to any page, list or "new ..." action
(function () {
  var box = document.getElementById("palette"), input = document.getElementById("palette-input"), list = document.getElementById("palette-list");
  var items = [], shown = [], sel = 0;
  function collect() {
    items = [];
    document.querySelectorAll(".nav-group").forEach(function (g) {
      var grp = g.dataset.group;
      g.querySelectorAll(".nav-items a").forEach(function (a) { items.push({ label: a.dataset.title, hint: grp, href: a.getAttribute("href"), kind: "go" }); });
    });
    document.querySelectorAll("#new-menu a").forEach(function (a) { items.push({ label: "New " + a.textContent.trim().toLowerCase(), hint: "Create", href: a.getAttribute("href"), kind: "new" }); });
    items.push({ label: "Account security", hint: "Account", href: "/workspace/security", kind: "go" });
  }
  function draw() {
    var q = input.value.trim().toLowerCase();
    shown = items.filter(function (i) { return !q || (i.label + " " + i.hint).toLowerCase().indexOf(q) >= 0; }).slice(0, 12);
    if (sel >= shown.length) sel = 0;
    list.replaceChildren();
    if (!shown.length) list.appendChild(el("p", { class: "muted pal-empty", text: "Nothing matches “" + input.value + "”." }));
    shown.forEach(function (i, n) {
      var row = el("a", { href: i.href, role: "option", class: "pal-row" + (n === sel ? " sel" : "") + (i.kind === "new" ? " new" : "") }, [el("span", { text: i.label }), el("small", { text: i.hint })]);
      row.addEventListener("mousemove", function () { sel = n; mark(); });
      list.appendChild(row);
    });
  }
  function mark() { list.querySelectorAll(".pal-row").forEach(function (r, n) { r.classList.toggle("sel", n === sel); }); }
  function open() { collect(); input.value = ""; sel = 0; box.hidden = false; draw(); input.focus(); }
  function close() { box.hidden = true; }
  document.getElementById("search-open").addEventListener("click", open);
  box.addEventListener("click", function (e) { if (e.target === box) close(); });
  input.addEventListener("input", function () { sel = 0; draw(); });
  input.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(sel + 1, shown.length - 1); mark(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(sel - 1, 0); mark(); }
    else if (e.key === "Enter" && shown[sel]) { location.href = shown[sel].href; }
  });
  document.addEventListener("keydown", function (e) {
    var typing = /^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || "");
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); box.hidden ? open() : close(); }
    else if (e.key === "/" && !typing && box.hidden) { e.preventDefault(); open(); }
    else if (e.key === "Escape" && !box.hidden) close();
  });
})();
