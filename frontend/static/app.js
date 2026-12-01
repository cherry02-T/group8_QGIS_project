"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, text) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; return e; };

const map = L.map("map", { preferCanvas: true, zoomControl: false }).setView([-16.15, 35.15], 11);
L.control.zoom({ position: "bottomleft" }).addTo(map);
const basemaps = {
  osm: L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    { maxZoom: 19, attribution: "&copy; OpenStreetMap contributors" }),
  satellite: L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    { maxZoom: 19, attribution: "Imagery &copy; Esri and its data providers" })
};
basemaps.osm.addTo(map);
const overlays = {};

function syncBoundaryWithBasemap(basemapValue) {
  const isPlain = basemapValue === "none";
  const boundaryCheckbox = document.querySelector('input[data-layer="boundary"]');
  if (boundaryCheckbox) boundaryCheckbox.checked = isPlain;

  if (overlays.boundary) {
    if (isPlain) {
      overlays.boundary.addTo(map);
    } else {
      overlays.boundary.remove();
    }
  }
}

document.querySelectorAll("input[name=basemap]").forEach((i) => i.onchange = () => {
  Object.values(basemaps).forEach((b) => b.remove());
  if (basemaps[i.value]) basemaps[i.value].addTo(map);
  syncBoundaryWithBasemap(i.value);
});
document.querySelectorAll("input[data-layer]").forEach((i) => i.onchange = () => {
  const names = i.dataset.layer === "results" ? ["results", "risk"] : [i.dataset.layer];
  names.forEach((n) => { if (overlays[n]) i.checked ? overlays[n].addTo(map) : overlays[n].remove(); });
});

for (const [name, order] of [["cells", 410], ["lines", 420], ["points", 430]]) {
  map.createPane(name).style.zIndex = order;
}
const renderers = { cells: L.canvas({ pane: "cells" }), lines: L.canvas({ pane: "lines" }), points: L.canvas({ pane: "points" }) };
const results = L.layerGroup().addTo(map);
const risk = L.layerGroup().addTo(map);
const marks = L.layerGroup().addTo(map);
const picked = L.layerGroup().addTo(map);
overlays.results = results;
overlays.risk = risk;

const NOTES = {
  hospital: "Near homes and roads, far from existing health facilities and rivers.",
  tea: "Elevation, slope, road and water access on land with few houses.",
  housing: "Away from river banks, on gentle slopes, near roads and health care."
};
let use = "hospital", meta = null, runId = 0;

async function api(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) {
    const text = await res.text();
    let message = "Request failed (" + res.status + ")";
    try { message = JSON.parse(text).error || message; } catch (e) { /* HTML error page */ }
    throw new Error(message);
  }
  return res.status === 204 ? null : res.json();
}

function query() {
  const q = new URLSearchParams();
  document.querySelectorAll("#params input").forEach((i) => q.set(i.name, i.value));
  return q;
}

function buildParams() {
  const groups = [["Constraints and buffers", (p) => !p.name.startsWith("w_")], ["Weights", (p) => p.name.startsWith("w_")]];
  $("params").replaceChildren(...groups.map(([title, test]) => {
    const set = el("fieldset");
    set.append(el("legend", title));
    for (const p of meta.params[use].filter(test)) {
      const label = el("label", p.label.replace(/^Weight: (.)/, (all, c) => c.toUpperCase())), out = el("output", p.value), input = el("input");
      Object.assign(input, { type: "range", id: "p_" + p.name, name: p.name, min: p.min, max: p.max, step: p.step, value: p.value });
      label.htmlFor = input.id;
      const paint = () => {
        out.textContent = Number(input.value).toLocaleString();
        input.style.setProperty("--progress", (100 * (input.value - p.min) / (p.max - p.min)) + "%");
      };
      input.oninput = paint;
      paint();
      label.append(out);
      set.append(label, input);
    }
    return set;
  }));
  let note = NOTES[use];
  if (use === "tea" && meta.tea_reference.cells >= 20) note += " Default thresholds come from existing tea estates.";
  if (meta.counts.terrain_cells === 0) note += " Warning: no terrain data loaded" + (use === "tea" ? ", so tea cannot run." : ", so slope is ignored.");
  $("note").textContent = note;
}

function status(message, badge) {
  $("result").textContent = message;
  $("badge").textContent = badge;
}

function setTop(items) {
  $("top").replaceChildren(...items);
  $("topCount").textContent = items.length;
  $("topEmpty").hidden = items.length > 0;
  if (items.length) $("top").closest("details").open = true;
}

function emptyInfo() {
  const p = el("p", "Click the map.");
  p.className = "empty";
  $("info").replaceChildren(p);
}

// returns false (and shows why) if the minimum score box is invalid
function validScore() {
  const box = $("minScore");
  if (box.value !== "" && box.reportValidity()) return true;
  box.focus();
  return false;
}

const colour = (s) => s >= 75 ? "#245a40" : s >= 60 ? "#88a76d" : "#d7dfb5";

async function run() {
  if (!validScore()) return;
  const mine = ++runId, q = query();
  q.set("min_score", $("minScore").value);
  status("Analysing…", "WORKING");
  try {
    const data = await api(`/api/suitability/${use}?${q}`);
    if (mine !== runId) return;
    results.clearLayers();
    risk.clearLayers();
    L.geoJSON(data.cells, {
      renderer: renderers.cells, pane: "cells", interactive: false,
      style: (f) => ({ stroke: false, fillColor: colour(f.properties.score), fillOpacity: 0.65 })
    }).addTo(results);
    status(data.eligible_cells
      ? `${data.eligible_cells} suitable cells (${data.area_km2} km²).`
      : "No cell meets these criteria. Relax a constraint or lower the minimum score.", "DONE");
    setTop(data.top.map((t, n) => {
      const li = el("li"), b = el("button", `Score ${t.score}, ${t.houses_1km} houses within 1 km`);
      b.onclick = () => { map.setView([t.lat, t.lon], 14); inspect(L.latLng(t.lat, t.lon)); };
      L.marker([t.lat, t.lon], { icon: L.divIcon({ className: "", html: `<b class="rank">${n + 1}</b>`, iconSize: [22, 22] }) })
        .on("click", () => inspect(L.latLng(t.lat, t.lon))).addTo(results);
      li.append(b);
      return li;
    }));
  } catch (e) { if (mine === runId) status(e.message, "ERROR"); }
}

async function showArea() {
  const mine = ++runId, kind = use;
  status("Buffering and subtracting…", "WORKING");
  try {
    const data = await api(`/api/suitable-area/${kind}?${query()}`);
    if (mine !== runId) return;
    results.clearLayers(); risk.clearLayers(); setTop([]);
    L.geoJSON(data.area, { renderer: renderers.cells, pane: "cells", interactive: false,
      style: () => ({ color: "#14532d", weight: 1, fillColor: "#22c55e", fillOpacity: 0.55 }) }).addTo(results);
    status(data.area_km2 ? `Suitable area: ${data.area_km2} km².` : "No suitable area with these criteria.", "DONE");
  } catch (e) { if (mine === runId) status(e.message, "ERROR"); }
}

async function showRisk() {
  const buf = document.querySelector("#params input[name=river_buf]").value;
  runId++;
  try {
    const data = await api(`/api/houses-at-risk?river_buf=${buf}`);
    results.clearLayers(); risk.clearLayers(); setTop([]);
    L.geoJSON(data.points, {
      pointToLayer: (f, ll) => L.circleMarker(ll, { renderer: renderers.points, pane: "points", radius: 3, color: "#b91c1c", weight: 1, fillOpacity: 0.8 })
    }).addTo(risk);
    const pct = data.total ? (100 * data.at_risk / data.total).toFixed(1) : 0;
    $("badge").textContent = "DONE";
    $("result").textContent = `${data.at_risk} of ${data.total} houses (${pct}%) are within ${buf} m of a river.` +
      (data.shown < data.at_risk ? ` Map shows the closest ${data.shown}.` : "");
  } catch (e) { status(e.message, "ERROR"); }
}

async function inspect(latlng) {
  picked.clearLayers();
  $("info").closest("details").open = true;
  L.circleMarker(latlng, { renderer: renderers.points, pane: "points", radius: 8, color: "#111827" }).addTo(picked);
  const q = query(), kind = use;
  q.set("lat", latlng.lat); q.set("lon", latlng.lng);
  try {
    const d = await api(`/api/inspect/${kind}?${q}`);
    const m = (v) => v === null ? "no data" : Math.round(v) + " m";
    const rows = [
      ["Verdict", d.eligible ? `Suitable, score ${d.score.toFixed(1)}` : "Fails a constraint"],
      ["Distance to river", m(d.river_dist_m)], ["Distance to road", m(d.road_dist_m)],
      ["Distance to health facility", m(d.health_dist_m)],
      ["Houses in cell / within 1 km", `${d.houses_in} / ${d.houses_1km}`],
      ["Elevation", m(d.elev_m)],
      ["Slope", d.slope_deg === null ? "no data" : d.slope_deg.toFixed(1) + "°"],
      ["Existing tea estate", d.in_tea ? "yes" : "no"]];
    const table = el("table");
    table.className = "result-table";
    for (const [k, v] of rows) { const tr = el("tr"); tr.append(el("td", k), el("td", v)); table.append(tr); }
    $("info").replaceChildren(table);
    if (d.eligible) {
      const save = el("button", "＋ Save this site");
      save.className = "secondary save-button";
      save.onclick = async () => {
        const name = prompt("Name for this site:");
        if (!name || !name.trim()) return;
        try {
          await api("/api/sites", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: name.trim().slice(0, 80), use_type: kind, score: d.score, lat: latlng.lat, lon: latlng.lng }) });
          await loadSites();
          $("saved").closest("details").open = true;
        } catch (e) { alert(e.message); }
      };
      $("info").append(save);
    }
  } catch (e) { $("info").textContent = e.message; }
}

async function loadSites() {
  const sites = await api("/api/sites");
  $("savedCount").textContent = sites.length;
  $("savedEmpty").hidden = sites.length > 0;
  marks.clearLayers();
  $("saved").replaceChildren(...sites.map((s) => {
    L.circleMarker([s.lat, s.lon], { renderer: renderers.points, pane: "points", radius: 6, color: "#7c3aed", fillOpacity: 0.9 })
      .bindTooltip(el("span", s.name)).addTo(marks);
    const li = el("li"), go = el("button", `${s.name} (${s.use_type}, ${Math.round(s.score)})`), del = el("button", "remove");
    go.onclick = () => map.setView([s.lat, s.lon], 14);
    del.onclick = async () => { await api(`/api/sites/${s.id}`, { method: "DELETE" }); await loadSites(); };
    li.append(go, " · ", del);
    return li;
  }));
}

const STYLES = {
  boundary: { color: "#111827", weight: 2, fill: false },
  tea_estates: { color: "#065f46", weight: 1, fillColor: "#10b981", fillOpacity: 0.25 },
  roads: { color: "#6b4f2a", weight: 1 },
  rivers: { color: "#1d4ed8", weight: 1.5 }
};
const FACILITY = { health: "#dc2626", school: "#d97706", other: "#6b7280" };

async function loadLayer(name) {
  const data = await api(`/api/layer/${name}`);
  const renderer = name === "facilities" ? renderers.points : renderers.lines;
  const layer = L.geoJSON(data, {
    renderer, pane: name === "facilities" ? "points" : "lines", interactive: name === "facilities",
    style: () => STYLES[name],
    pointToLayer: (f, ll) => L.circleMarker(ll, { renderer, pane: "points", radius: 5, color: "#fff", weight: 1, fillColor: FACILITY[f.properties.kind], fillOpacity: 1 }),
    onEachFeature: (f, l) => { if (name === "facilities") l.bindTooltip(el("span", `${f.properties.name || "Unnamed"} (${f.properties.kind})`)); }
  });
  overlays[name] = layer;
  const selectedBasemap = document.querySelector("input[name=basemap]:checked")?.value;
  const shouldShow = name === "boundary"
    ? selectedBasemap === "none"
    : Boolean(document.querySelector(`input[data-layer=${name}]`)?.checked);
  if (shouldShow) layer.addTo(map);
  if (name === "boundary" && data.features.length) map.fitBounds(layer.getBounds());
}

async function start() {
  try {
    meta = await api("/api/meta");
    const c = meta.counts;
    $("stats").textContent = `${c.houses.toLocaleString()} houses · ${c.health} health facilities · ${c.cells.toLocaleString()} grid cells (250 m)`;
    buildParams();
    await Promise.all([...Object.keys(STYLES), "facilities"].map(loadLayer).concat(loadSites()));
    run();
  } catch (e) { $("stats").textContent = "Cannot load data: " + e.message + ". Check the database."; }
}

document.querySelectorAll("button[data-use]").forEach((b) => b.onclick = () => {
  use = b.dataset.use;
  document.querySelectorAll("button[data-use]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  emptyInfo();
  picked.clearLayers();
  buildParams(); run();
});
$("minScore").oninput = () => { $("minOut").textContent = ($("minScore").value || "—") + " / 100"; };
$("run").onclick = run;
$("risk").onclick = showRisk;
$("area").onclick = showArea;
map.on("click", (e) => { if (meta) inspect(e.latlng); });
emptyInfo();
start();