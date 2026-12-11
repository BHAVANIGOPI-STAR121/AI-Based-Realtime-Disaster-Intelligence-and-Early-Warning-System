/* India Disaster Early Warning – dashboard client */
(() => {
  "use strict";

  const COLOR = { green: "#0aac23", yellow: "#fbb315", orange: "#f18a59", red: "#dc3c3d" };
  const LEVEL = {
    red: { name: "Warning", act: "Take action" },
    orange: { name: "Alert", act: "Be prepared" },
    yellow: { name: "Watch", act: "Be aware" },
    green: { name: "Normal", act: "No action needed" },
  };
  const S = {
    meta: null, ov: null, quakes: [], tsunami: [], news: [], official: [], events: null, sources: [],
    hazard: "composite", locId: localStorage.getItem("city") || "delhi", alertFilter: "all",
    newsHazard: null, newsQuery: "", seen: new Set(), firstLoad: true, notify: false, version: -1, charts: {},
  };
  const $ = (id) => document.getElementById(id);

  // ---------- helpers ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? esc(u) : "#");
  const levelOf = (s) => (s >= 75 ? "red" : s >= 50 ? "orange" : s >= 25 ? "yellow" : "green");
  const hz = (id) => (S.meta?.hazards || []).find((h) => h.id === id) || { id, name: id === "other" ? "General" : id, icon: "📰" };
  const advice = (id) => S.meta?.advice?.[id] || "";
  const badge = (lv, withAction = true) => `<span class="badge ${lv}">${LEVEL[lv].name}${withAction ? " · " + LEVEL[lv].act : ""}</span>`;
  const fmtIST = (iso) => iso ? new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: true }) : "—";
  function ago(iso) {
    if (!iso) return "—";
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.floor(s / 60)} min ago`;
    if (s < 86400) return `${Math.floor(s / 3600)} hours ago`;
    return `${Math.floor(s / 86400)} days ago`;
  }
  const niceDate = (d) => d ? new Date(d + "T12:00:00").toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" }) : "";
  const aqiText = (a) => a == null ? "—" : a <= 50 ? "Good" : a <= 100 ? "Satisfactory" : a <= 200 ? "Moderate" : a <= 300 ? "Poor" : a <= 400 ? "Very poor" : "Severe";
  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return r.json();
  }

  // ---------- tabs ----------
  function showTab(name) {
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.dataset.tab === name));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("on", v.id === `view-${name}`));
    history.replaceState(null, "", `#${name}`);
    if (name === "map") setTimeout(() => map.invalidateSize(), 50);
    window.scrollTo({ top: 0 });
  }
  $("tabs").addEventListener("click", (e) => { const t = e.target.closest(".tab"); if (t) showTab(t.dataset.tab); });
  document.addEventListener("click", (e) => { const g = e.target.closest("[data-goto]"); if (g) showTab(g.dataset.goto); });

  setInterval(() => { if (S.ov?.updated_at) $("updatedAgo").textContent = ago(S.ov.updated_at); }, 5000);

  // ---------- map ----------
  const map = L.map("map", { minZoom: 4 }).setView([22.5, 82], 5);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors', maxZoom: 18,
  }).addTo(map);
  const layers = { cities: L.layerGroup().addTo(map), quakes: L.layerGroup().addTo(map), rivers: L.layerGroup().addTo(map), events: L.layerGroup().addTo(map) };
  L.control.layers(null, { Cities: layers.cities, Earthquakes: layers.quakes, "River stations": layers.rivers, "Global events": layers.events }).addTo(map);

  function renderMap() {
    layers.cities.clearLayers();
    S.ov.locations.forEach((l) => {
      const sc = S.hazard === "composite" ? l.composite : l.scores[S.hazard]?.score ?? 0;
      const lv = levelOf(sc);
      const risks = Object.entries(l.scores).filter(([, s]) => s.score >= 25).sort((a, b) => b[1].score - a[1].score).slice(0, 4);
      L.circleMarker([l.lat, l.lon], { radius: lv === "green" ? 6 : 8 + sc / 12, color: "#fff", weight: 2, fillColor: COLOR[lv], fillOpacity: 0.95 })
        .bindTooltip(`${esc(l.name)}: ${LEVEL[lv].name}`, { direction: "top" })
        .bindPopup(`<h4>${esc(l.name)}</h4><div class="muted">${esc(l.state)}</div>
          <div class="pop-list">${risks.length ? risks.map(([h, s]) => `<div><span>${hz(h).icon} ${esc(hz(h).name)}</span>${badge(s.level, false)}</div>`).join("")
            : "<div>✅ No significant risks</div>"}</div>
          <a href="#" class="pop-city" data-id="${esc(l.id)}">View city details →</a>`)
        .addTo(layers.cities);
    });

    layers.quakes.clearLayers();
    S.quakes.forEach((q) => {
      const recent = Date.now() - q.time_ms < 86400000;
      L.circleMarker([q.lat, q.lon], { radius: Math.max(5, (q.mag || 2) ** 1.5), color: recent ? COLOR.red : "#80858f", weight: 2, fillOpacity: 0.1 })
        .bindPopup(`<h4>Magnitude ${q.mag?.toFixed(1)} earthquake</h4><div class="muted">${esc(q.place)}</div>
          <div class="muted">${fmtIST(q.time)} · ${q.nearest.distance_km} km from ${esc(q.nearest.name)}</div>
          <a href="${safeUrl(q.url)}" target="_blank" rel="noopener">More on USGS →</a>`).addTo(layers.quakes);
    });

    layers.rivers.clearLayers();
    (S.ov.rivers || []).forEach((r) => {
      const icon = L.divIcon({ className: "", html: `<div style="width:12px;height:12px;transform:rotate(45deg);background:${COLOR[r.level]};border:2px solid #fff;box-shadow:0 0 0 1px #80858f"></div>`, iconSize: [12, 12] });
      L.marker([r.lat, r.lon], { icon }).bindPopup(`<h4>${esc(r.river)} river at ${esc(r.name)}</h4>
        <div class="muted">Flow is ${r.ratio}× its recent normal and ${esc(r.trend)}.</div><div style="margin-top:8px">${badge(r.level)}</div>`).addTo(layers.rivers);
    });

    layers.events.clearLayers();
    (S.events?.gdacs || []).forEach((e) => {
      L.marker([e.lat, e.lon], { icon: L.icon({ iconUrl: e.icon, iconSize: [26, 26] }) })
        .bindPopup(`<h4>${esc(e.name)}</h4><div class="muted">${esc(e.severity || "")}</div><a href="${safeUrl(e.url)}" target="_blank" rel="noopener">GDACS report →</a>`).addTo(layers.events);
    });
  }
  map.on("popupopen", (e) => {
    const a = e.popup.getElement().querySelector(".pop-city");
    if (a) a.addEventListener("click", (ev) => { ev.preventDefault(); selectCity(a.dataset.id); showTab("city"); });
  });
  $("hazardSelect").addEventListener("change", (e) => { S.hazard = e.target.value; renderMap(); });

  // ---------- overview ----------
  function renderOverview() {
    const k = S.ov.kpis;
    const lv = k.national_level;
    const headline = k.red > 0 ? `${k.red} warning${k.red > 1 ? "s" : ""} active: take action in the affected areas`
      : k.orange > 0 ? "No warnings. Some areas should be prepared"
      : k.yellow > 0 ? "Mostly calm: a few areas to watch"
      : "All clear: no significant hazards expected";
    const top = S.ov.alerts[0];
    $("hero").className = `hero card ${lv}`;
    $("hero").innerHTML = `
      <div class="hero-gauge" style="--p:${k.national_index}"><div><span><b>${k.national_index}</b><small>risk index</small></span></div></div>
      <div class="hero-text">
        <h2>${headline}</h2>
        <p>Across ${S.ov.locations.length} monitored cities and regions, <b>${k.red}</b> warnings and <b>${k.orange}</b> alerts are active for the next 5 days.</p>
        ${top ? `<p>Most serious: <b>${esc(hz(top.hazard).name)}</b> in <b>${esc(top.location)}</b>. ${esc(top.summary)}.</p>` : ""}
      </div>`;

    const stat = (lv, label, val, sub) => `<div class="stat"><div class="s-top"><i style="--c:${COLOR[lv] || "#1b64be"}"></i>${label}</div><b>${val}</b><span class="s-sub">${sub}</span></div>`;
    $("stats").innerHTML =
      stat("red", "Warnings", k.red, "Take action") +
      stat("orange", "Alerts", k.orange, "Be prepared") +
      stat("yellow", "Watches", k.yellow, "Be aware") +
      stat("blue", "Earthquakes today", k.quakes_24h, k.max_quake ? `Largest: magnitude ${k.max_quake.toFixed(1)}` : `${k.quakes_7d} this week`);

    // top alerts, one per hazard+place
    const seen = new Set();
    const top5 = S.ov.alerts.filter((a) => { const key = a.hazard + a.location; if (seen.has(key)) return false; seen.add(key); return true; }).slice(0, 5);
    $("topAlerts").innerHTML = top5.length ? top5.map(alertCard).join("") : `<div class="empty"><span class="big">✅</span>No active warnings. Nothing needs attention right now.</div>`;

    const active = S.ov.hazards.filter((h) => h.max_score >= 25).sort((a, b) => b.max_score - a.max_score);
    const clear = S.ov.hazards.filter((h) => h.max_score < 25);
    $("activeHazards").innerHTML = active.length ? active.map((h) => `
      <div class="hz-row" data-h="${h.id}" title="Show on map">
        <span class="ico">${h.icon}</span>
        <div><div class="name">${esc(h.name)}</div><div class="where">Worst in ${esc(h.top_location)}${h.affected > 1 ? ` · ${h.affected} places affected` : ""}</div></div>
        ${badge(h.level, false)}</div>`).join("") : `<div class="empty"><span class="big">✅</span>No hazards above normal level</div>`;
    $("clearHazards").innerHTML = clear.length ? `✅ <b>No risk now:</b> ${clear.map((h) => esc(h.name)).join(", ")}` : "";
    $("tabAlertCount").textContent = S.ov.alerts.length;
    $("tabAlertCount").classList.toggle("zero", !S.ov.alerts.length);
  }
  $("activeHazards").addEventListener("click", (e) => {
    const r = e.target.closest(".hz-row");
    if (!r) return;
    S.hazard = r.dataset.h; $("hazardSelect").value = S.hazard; renderMap(); showTab("map");
  });

  function alertCard(a) {
    const h = hz(a.hazard);
    const where = a.kind === "official" ? "Official warning" : a.location;
    return `<div class="alert ${a.level}">
      <div class="a-head"><div class="a-title">${h.icon} ${esc(h.name)}${a.kind === "official" ? "" : ` in ${esc(where)}`}</div>${badge(a.level)}</div>
      <div class="a-what">${esc(a.summary)}</div>
      ${a.advice ? `<div class="a-do"><b>What to do:</b> ${esc(a.advice)}</div>` : ""}
      <div class="a-meta">${a.state ? `<span>📍 ${esc(a.state)}</span>` : ""}<span>Source: ${esc(a.source === "model" ? "forecast model" : a.source)}</span>
        ${a.url ? `<a href="${safeUrl(a.url)}" target="_blank" rel="noopener">More details →</a>` : ""}</div></div>`;
  }

  // ---------- alerts tab ----------
  function renderAlerts() {
    const f = S.alertFilter;
    let list = S.ov.alerts;
    if (f === "red" || f === "orange") list = list.filter((a) => a.level === f);
    if (f === "official") list = list.filter((a) => a.source === "NDMA SACHET");
    $("alertList").innerHTML = list.length ? list.map(alertCard).join("") : `<div class="empty"><span class="big">✅</span>Nothing in this category right now</div>`;
  }
  $("alertFilter").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    S.alertFilter = b.dataset.f;
    [...$("alertFilter").children].forEach((x) => x.classList.toggle("on", x === b));
    renderAlerts();
  });

  // ---------- city ----------
  async function selectCity(id) {
    S.locId = id;
    localStorage.setItem("city", id);
    $("locationSelect").value = id;
    let d;
    try { d = await getJSON(`/api/location/${encodeURIComponent(id)}`); } catch { return; }
    const l = d.computed;
    if (!l) return;
    const c = l.current || {};
    const box = (label, val) => `<div class="now-box"><span>${label}</span><b>${val}</b></div>`;
    $("cityNow").innerHTML =
      `<div class="now-box overall"><span>Overall risk</span><b>${badge(l.level, false)}</b></div>` +
      box("Temperature", c.temp != null ? `${c.temp}°C` : "—") +
      box("Feels like", c.feels != null ? `${c.feels}°C` : "—") +
      box("Humidity", c.rh != null ? `${c.rh}%` : "—") +
      box("Wind", c.wind != null ? `${c.wind} km/h` : "—") +
      box("Air quality", c.aqi != null ? `${c.aqi} <small style="font-size:13px;font-weight:500">${aqiText(c.aqi)}</small>` : "—");

    const risks = Object.entries(l.scores).filter(([, s]) => s.score >= 25).sort((a, b) => b[1].score - a[1].score);
    $("cityRisks").innerHTML = risks.length ? risks.map(([h, s]) => `
      <div class="risk"><span class="ico">${hz(h).icon}</span>
        <div><div class="name">${esc(hz(h).name)}</div><div class="why">${esc(s.summary)}</div>
        ${s.level !== "yellow" ? `<div class="do"><b>What to do:</b> ${esc(advice(h))}</div>` : ""}</div>
        ${badge(s.level, false)}</div>`).join("")
      : `<div class="empty"><span class="big">✅</span>No significant risks expected in ${esc(l.name)} for the next 5 days.</div>`;

    const labels = d.forecast.map((f) => f.label.replace(/ \d+ \w+$/, ""));
    Chart.defaults.font.family = "Inter, system-ui, sans-serif";
    Chart.defaults.color = "#555a63";
    const base = {
      responsive: true, maintainAspectRatio: false, animation: { duration: 250 },
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false }, tooltip: { backgroundColor: "#191919", padding: 10 } },
      scales: { x: { grid: { display: false } }, y: { grid: { color: "#eef0f3" }, border: { display: false } } },
    };
    const temp = { labels, datasets: [
      { label: "Max", data: d.forecast.map((f) => f.temperature_2m_max), borderColor: "#f47230", backgroundColor: "#f47230", borderWidth: 2, pointRadius: 4, tension: 0.3 },
      { label: "Min", data: d.forecast.map((f) => f.temperature_2m_min), borderColor: "#257de0", backgroundColor: "#257de0", borderWidth: 2, pointRadius: 4, tension: 0.3 },
    ] };
    const rain = { labels, datasets: [{ label: "Rain", data: d.forecast.map((f) => f.precipitation_sum), backgroundColor: "#00b894", borderRadius: 4, maxBarThickness: 32 }] };
    if (S.charts.temp) { S.charts.temp.data = temp; S.charts.temp.update(); }
    else S.charts.temp = new Chart($("tempChart"), { type: "line", data: temp, options: { ...base, plugins: { ...base.plugins, tooltip: { ...base.plugins.tooltip, callbacks: { label: (x) => ` ${x.dataset.label}: ${x.parsed.y}°C` } } } } });
    if (S.charts.rain) { S.charts.rain.data = rain; S.charts.rain.update(); }
    else S.charts.rain = new Chart($("rainChart"), { type: "bar", data: rain, options: { ...base, scales: { ...base.scales, y: { ...base.scales.y, beginAtZero: true, suggestedMax: 10 } }, plugins: { ...base.plugins, tooltip: { ...base.plugins.tooltip, callbacks: { label: (x) => ` Rain: ${x.parsed.y} mm` } } } } });
  }
  $("locationSelect").addEventListener("change", (e) => selectCity(e.target.value));

  // ---------- earthquakes ----------
  function renderQuakes() {
    const ts = S.tsunami.filter((q) => q.tsunamigenic);
    $("tsunamiBanner").className = `banner ${ts.length ? "danger" : "ok"}`;
    $("tsunamiBanner").innerHTML = ts.length
      ? `⚠️ <span><b>Possible tsunami threat:</b> ${ts.length} large undersea earthquake(s) in the Indian Ocean. Coastal residents should follow INCOIS bulletins and move to high ground if advised.</span>`
      : `✅ <span><b>No tsunami threat</b> for Indian coasts right now.</span>`;
    $("quakeTable").querySelector("tbody").innerHTML = S.quakes.length ? S.quakes.slice(0, 100).map((q) => {
      const lv = q.mag >= 6 ? "red" : q.mag >= 4.5 ? "orange" : q.mag >= 3.5 ? "yellow" : "green";
      return `<tr><td>${ago(q.time)}<div class="meta">${fmtIST(q.time)}</div></td>
        <td><span class="mag">${q.mag?.toFixed(1)}</span> <span class="badge ${lv}">${lv === "green" ? "Minor" : lv === "yellow" ? "Light" : lv === "orange" ? "Moderate" : "Strong"}</span></td>
        <td>${esc(q.place)}</td><td>${esc(q.nearest.name)} (${q.nearest.distance_km} km)</td><td>${q.depth_km?.toFixed(0)} km</td></tr>`;
    }).join("") : `<tr><td colspan="5" class="empty">No earthquakes this week</td></tr>`;
  }

  // ---------- news ----------
  function renderNews() {
    const counts = {};
    S.news.forEach((n) => { if (n.hazard !== "other") counts[n.hazard] = (counts[n.hazard] || 0) + 1; });
    const ids = Object.keys(counts).sort((a, b) => counts[b] - counts[a]).slice(0, 10);
    $("newsChips").innerHTML = `<span class="chip ${!S.newsHazard ? "on" : ""}" data-h="">All</span>` +
      ids.map((h) => `<span class="chip ${S.newsHazard === h ? "on" : ""}" data-h="${esc(h)}">${hz(h).icon} ${esc(hz(h).name)} (${counts[h]})</span>`).join("");
    const q = S.newsQuery.toLowerCase();
    const list = S.news.filter((n) => (S.newsHazard ? n.hazard === S.newsHazard : true) && (!q || n.title.toLowerCase().includes(q)));
    $("newsList").innerHTML = list.length ? list.slice(0, 120).map((n) => `<div class="news">
      <a href="${safeUrl(n.url)}" target="_blank" rel="noopener">${esc(n.title)}</a>
      <div class="meta"><span class="tag">${hz(n.hazard).icon} ${esc(hz(n.hazard).name)}</span>
        ${n.severity >= 50 ? `<span class="impact">High impact</span>` : ""}${n.state ? `<span>📍 ${esc(n.state)}</span>` : ""}
        <span>${esc(n.source)}</span><span>${ago(n.time)}</span></div></div>`).join("") : `<div class="empty">No matching news</div>`;

    $("officialList").innerHTML = S.official.length ? S.official.slice(0, 80).map((a) => `<div class="off">
      <a href="${safeUrl(a.url)}" target="_blank" rel="noopener">${hz(a.hazard).icon} ${esc(a.title)}</a>
      <div class="meta">${badge(levelOf(a.severity), false)}<span>${ago(a.time)}</span></div></div>`).join("")
      : `<div class="empty">No official warnings in the last 3 days</div>`;
  }
  $("newsChips").addEventListener("click", (e) => { const c = e.target.closest(".chip"); if (c) { S.newsHazard = c.dataset.h || null; renderNews(); } });
  $("newsSearch").addEventListener("input", (e) => { S.newsQuery = e.target.value; renderNews(); });

  // ---------- data & AI ----------
  const SOURCE_NAMES = { earthquakes: "Earthquakes (USGS)", tsunami: "Tsunami scan (USGS)", sachet: "Official alerts (NDMA)", gdacs: "GDACS", eonet: "NASA EONET",
    fires: "Fire hotspots (NASA FIRMS)", news: "News", weather: "Weather forecast", air: "Air quality", marine: "Sea waves", flood: "River flow (GloFAS)",
    history: "Weather history", climatology: "Rainfall normals" };
  function renderData() {
    $("briefing").innerHTML = (S.ov.briefing || []).map((p) => `<p>${esc(p)}</p>`).join("");
    const an = S.ov.anomalies || [];
    $("anomalyList").innerHTML = an.length ? an.slice(0, 12).map((a) => `<div class="row">
      <div><b>${esc(a.location)}</b><div class="sub">${a.direction === "above" ? "▲" : "▼"} ${esc(a.detail)}</div></div>
      <span class="muted">${esc(niceDate(a.date))}</span></div>`).join("") : `<div class="empty">No unusual weather detected</div>`;
    const rs = (S.ov.rivers || []).slice().sort((a, b) => b.score - a.score);
    $("riverTable").querySelector("tbody").innerHTML = rs.map((r) => `<tr><td><b>${esc(r.river)}</b><div class="meta">${esc(r.name)}</div></td>
      <td>${r.ratio}×</td><td>${r.trend === "rising" ? "↗ Rising" : r.trend === "falling" ? "↘ Falling" : "→ Steady"}</td><td>${badge(r.level, false)}</td></tr>`).join("");
    $("marineList").innerHTML = (S.ov.marine || []).map((m) => `<div class="row"><div>${esc(m.name)}</div>
      <div>${m.wave_max != null ? `<b>${m.wave_max.toFixed(1)} m</b>` : "—"} ${badge(m.level, false)}</div></div>`).join("");
    const ev = S.events?.gdacs || [];
    $("eventList").innerHTML = ev.length ? ev.map((e) => `<div class="row"><div><a href="${safeUrl(e.url)}" target="_blank" rel="noopener">${hz(e.hazard).icon} ${esc(e.name)}</a>
      <div class="sub">${esc(e.severity || "")}</div></div><span class="badge ${e.alert === "red" ? "red" : e.alert === "orange" ? "orange" : "green"}">${esc(e.alert)}</span></div>`).join("")
      : `<div class="empty">No major events nearby</div>`;
    $("sources").innerHTML = S.sources.slice().sort((a, b) => (SOURCE_NAMES[a.name] || a.name).localeCompare(SOURCE_NAMES[b.name] || b.name)).map((s) => {
      const cls = s.error && s.ok ? "off" : s.ok ? "ok" : "err";
      return `<div class="src ${cls}" title="${esc(s.error || "")}">${esc(SOURCE_NAMES[s.name] || s.name)} <span class="muted">· ${s.ok && !s.error ? ago(s.last_success) : s.ok ? "off (optional)" : "error"}</span></div>`;
    }).join("");
  }

  // ---------- notifications ----------
  function checkNewAlerts() {
    const fresh = S.ov.alerts.filter((a) => a.level === "red" && !S.seen.has(a.id));
    S.ov.alerts.forEach((a) => S.seen.add(a.id));
    if (S.firstLoad) return;
    fresh.slice(0, 3).forEach((a) => {
      const el = document.createElement("div");
      el.className = "toast red";
      el.innerHTML = `<b>${hz(a.hazard).icon} New warning: ${esc(hz(a.hazard).name)}</b><br>${esc(a.location)}: ${esc(a.summary)}`;
      $("toasts").appendChild(el);
      setTimeout(() => el.remove(), 10000);
      if (S.notify && Notification.permission === "granted") new Notification(`Warning: ${hz(a.hazard).name}`, { body: `${a.location}: ${a.summary}` });
    });
  }

  $("refreshBtn").addEventListener("click", async () => {
    $("refreshBtn").textContent = "Refreshing…";
    await fetch("/api/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    setTimeout(() => ($("refreshBtn").textContent = "Refresh"), 4000);
  });

  // ---------- load cycle ----------
  let busy = false;
  async function loadAll() {
    if (busy) return;
    busy = true;
    try {
      const [ov, eq, news, off, ev, src] = await Promise.all([
        getJSON("/api/overview"), getJSON("/api/earthquakes"), getJSON("/api/news"),
        getJSON("/api/official"), getJSON("/api/events"), getJSON("/api/sources"),
      ]);
      if (!ov.ready) { setTimeout(loadAll, 3000); return; }
      Object.assign(S, { ov, quakes: eq.earthquakes, tsunami: eq.tsunami, news, official: off, events: ev, sources: src });
      $("loading").classList.add("hidden");
      $("updatedAgo").textContent = ago(ov.updated_at);
      if (!$("locationSelect").options.length) {
        $("locationSelect").innerHTML = ov.locations.slice().sort((a, b) => a.name.localeCompare(b.name))
          .map((l) => `<option value="${esc(l.id)}">${esc(l.name)}, ${esc(l.state)}</option>`).join("");
        if (!ov.locations.some((l) => l.id === S.locId)) S.locId = "delhi";
      }
      renderOverview(); renderAlerts(); renderMap(); renderQuakes(); renderNews(); renderData();
      selectCity(S.locId);
      checkNewAlerts();
      S.firstLoad = false;
    } catch (e) {
      console.error(e);
    } finally {
      busy = false;
    }
  }

  function connectStream() {
    const es = new EventSource("/api/stream");
    es.addEventListener("open", () => { $("liveState").className = "live on"; $("liveText").textContent = "Live"; });
    es.addEventListener("update", (e) => {
      const d = JSON.parse(e.data);
      if (d.version !== S.version) { S.version = d.version; clearTimeout(connectStream.t); connectStream.t = setTimeout(loadAll, 1000); }
    });
    es.addEventListener("error", () => { $("liveState").className = "live off"; $("liveText").textContent = "Reconnecting…"; });
  }

  async function init() {
    S.meta = await getJSON("/api/meta");
    $("hazardSelect").innerHTML = `<option value="composite">Worst hazard (all types)</option>` +
      S.meta.hazards.map((h) => `<option value="${h.id}">${h.icon} ${esc(h.name)}</option>`).join("");
    const start = location.hash.slice(1);
    if (start && $(`view-${start}`)) showTab(start);
    if (!new URLSearchParams(location.search).has("nostream")) connectStream();
    await loadAll();
    setInterval(loadAll, 120000);
  }
  init();
})();
