(function () {
  var slug = document.getElementById("track-root").dataset.slug, form = document.getElementById("track-form"), out = document.getElementById("track-result");
  var qs = new URLSearchParams(location.search);
  if (qs.get("number")) form.number.value = qs.get("number");
  if (qs.get("code")) form.code.value = qs.get("code");
  async function go() {
    show("track-error", ""); out.replaceChildren();
    try {
      var r = await api("GET", "/api/public/track/" + encodeURIComponent(slug) + "?number=" + encodeURIComponent(form.number.value) + "&code=" + encodeURIComponent(form.code.value));
      out.appendChild(el("h2", { text: r.number + " · " + (r.status || "") }));
      out.appendChild(el("p", { class: "muted", text: [r.mode, (r.origin || "?") + " → " + (r.destination || "?"), r.eta ? "ETA " + r.eta : "", r.container_no ? "Container " + r.container_no : ""].filter(Boolean).join(" · ") }));
      var list = el("ol", { class: "timeline" });
      r.events.forEach(function (e) { list.appendChild(el("li", {}, [el("strong", { text: e.name }), el("small", { class: "muted", text: " " + new Date(e.when).toLocaleString() + (e.location ? " · " + e.location : "") })])); });
      out.appendChild(r.events.length ? list : el("p", { class: "muted", text: "No updates yet." }));
    } catch (e) { show("track-error", e.message); }
  }
  form.addEventListener("submit", function (e) { e.preventDefault(); go(); });
  if (qs.get("number") && qs.get("code")) go();
})();
