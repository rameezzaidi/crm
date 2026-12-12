(function () {
  // JS-driven forms never submit natively (a click before the page script is ready must not reload the page)
  document.addEventListener("submit", function (e) { e.preventDefault(); }, true);
  function cookie(name) {
    var m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
    return m ? decodeURIComponent(m[1]) : "";
  }
  window.api = async function (method, url, body) {
    var opts = { method: method, credentials: "same-origin", headers: { "X-CSRFToken": cookie("csrftoken") } };
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    var res = await fetch(url, opts);
    var data = {};
    try { data = await res.json(); } catch (e) {}
    if (!res.ok) { var e = new Error((data.error && data.error.message) || "Something went wrong."); e.status = res.status; e.data = data.error || {}; throw e; }
    return data;
  };
  window.show = function (id, text) { var el = document.getElementById(id); if (!el) return; el.textContent = text || ""; el.hidden = !text; };
  window.text = function (s) { return document.createTextNode(s == null ? "" : String(s)); };
  window.el = function (tag, attrs, children) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === "text") n.textContent = attrs[k]; else n.setAttribute(k, attrs[k]); });
    (children || []).forEach(function (c) { n.appendChild(c); });
    return n;
  };
})();
