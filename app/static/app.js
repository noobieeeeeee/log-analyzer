const $ = (sel) => document.querySelector(sel);

const LEVEL_COLORS = {
  DEBUG: "#9ca3af",
  INFO: "#2563eb",
  WARNING: "#d97706",
  ERROR: "#dc2626",
  CRITICAL: "#7c3aed",
  FATAL: "#7c3aed",
  TRACE: "#a3a3a3",
  UNPARSED: "#6b7280",
};

const state = {
  uploadId: null,
  offset: 0,
  limit: 50,
  total: 0,
  filters: { levels: new Set(), q: "", from: "", to: "" },
  charts: { levels: null, timeline: null },
};

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`${res.status} ${body || res.statusText}`);
  }
  if (res.status === 204) return null;
  return res.json();
}

async function refreshUploads(preferred) {
  const items = await api("/api/uploads");
  const sel = $("#upload-select");
  sel.innerHTML = '<option value="">Select an upload…</option>';
  for (const u of items) {
    const opt = document.createElement("option");
    opt.value = u.id;
    opt.textContent = `#${u.id} — ${u.filename} (${u.line_count} lines, ${u.format || "unknown"})`;
    sel.appendChild(opt);
  }
  if (preferred != null) sel.value = String(preferred);
}

$("#upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const format = fd.get("format");
  const status = $("#upload-status");
  status.textContent = "Uploading…";
  try {
    const url = format && format !== "auto" ? `/api/uploads?format=${format}` : "/api/uploads";
    const r = await api(url, { method: "POST", body: fd });
    status.textContent = `Parsed ${r.line_count} lines · format=${r.format || "unknown"}`;
    await refreshUploads(r.id);
    await selectUpload(r.id);
    e.target.reset();
  } catch (err) {
    status.textContent = "Error: " + err.message;
  }
});

$("#upload-select").addEventListener("change", (e) => {
  const id = e.target.value;
  if (id) selectUpload(Number(id));
  else hideAnalysis();
});

$("#delete-upload").addEventListener("click", async () => {
  if (!state.uploadId) return;
  if (!confirm("Delete this upload and all its entries?")) return;
  await api(`/api/uploads/${state.uploadId}`, { method: "DELETE" });
  state.uploadId = null;
  await refreshUploads();
  hideAnalysis();
});

$("#apply-filters").addEventListener("click", () => {
  state.filters.q = $("#filter-search").value.trim();
  state.filters.from = $("#filter-from").value;
  state.filters.to = $("#filter-to").value;
  state.offset = 0;
  loadEntries();
});

$("#clear-filters").addEventListener("click", () => {
  $("#filter-search").value = "";
  $("#filter-from").value = "";
  $("#filter-to").value = "";
  state.filters = { levels: new Set(), q: "", from: "", to: "" };
  document.querySelectorAll("#level-filters input").forEach((cb) => (cb.checked = false));
  state.offset = 0;
  loadEntries();
});

$("#prev-page").addEventListener("click", () => {
  state.offset = Math.max(0, state.offset - state.limit);
  loadEntries();
});

$("#next-page").addEventListener("click", () => {
  if (state.offset + state.limit < state.total) {
    state.offset += state.limit;
    loadEntries();
  }
});

function hideAnalysis() {
  $("#analysis").hidden = true;
  $("#delete-upload").disabled = true;
  $("#upload-meta").textContent = "";
}

async function selectUpload(id) {
  state.uploadId = id;
  state.offset = 0;
  state.filters = { levels: new Set(), q: "", from: "", to: "" };
  $("#filter-search").value = "";
  $("#filter-from").value = "";
  $("#filter-to").value = "";
  $("#delete-upload").disabled = false;

  const meta = await api(`/api/uploads/${id}`);
  $("#upload-meta").textContent =
    `Uploaded ${meta.uploaded_at} · ${meta.line_count} lines · format=${meta.format || "unknown"}`;
  $("#analysis").hidden = false;

  await renderMetrics();
  await loadEntries();
}

async function renderMetrics() {
  const m = await api(`/api/uploads/${state.uploadId}/metrics`);

  const lf = $("#level-filters");
  lf.innerHTML = "";
  for (const row of m.level_counts) {
    const wrap = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.value = row.level;
    cb.addEventListener("change", () => {
      if (cb.checked) state.filters.levels.add(row.level);
      else state.filters.levels.delete(row.level);
      state.offset = 0;
      loadEntries();
    });
    wrap.appendChild(cb);
    wrap.appendChild(document.createTextNode(` ${row.level} (${row.n})`));
    lf.appendChild(wrap);
  }

  const levels = m.level_counts.map((r) => r.level);
  const counts = m.level_counts.map((r) => r.n);
  const colors = levels.map((l) => LEVEL_COLORS[l] || "#888");

  if (state.charts.levels) state.charts.levels.destroy();
  state.charts.levels = new Chart($("#chart-levels"), {
    type: "doughnut",
    data: { labels: levels, datasets: [{ data: counts, backgroundColor: colors }] },
    options: {
      maintainAspectRatio: false,
      plugins: {
        title: { display: true, text: "Entries by level" },
        legend: { position: "bottom", labels: { boxWidth: 12 } },
      },
    },
  });

  const buckets = [...new Set(m.timeline.map((r) => r.bucket))];
  const seriesByLevel = {};
  for (const row of m.timeline) {
    if (!seriesByLevel[row.level]) {
      seriesByLevel[row.level] = Object.fromEntries(buckets.map((b) => [b, 0]));
    }
    seriesByLevel[row.level][row.bucket] = row.n;
  }
  const datasets = Object.entries(seriesByLevel).map(([lvl, byB]) => ({
    label: lvl,
    data: buckets.map((b) => byB[b] || 0),
    backgroundColor: LEVEL_COLORS[lvl] || "#888",
  }));

  if (state.charts.timeline) state.charts.timeline.destroy();
  state.charts.timeline = new Chart($("#chart-timeline"), {
    type: "bar",
    data: { labels: buckets, datasets },
    options: {
      maintainAspectRatio: false,
      plugins: {
        title: { display: true, text: `Timeline (by ${m.bucket})` },
        legend: { position: "bottom", labels: { boxWidth: 12 } },
      },
      scales: {
        x: { stacked: true, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 10 } },
        y: { stacked: true, beginAtZero: true, ticks: { precision: 0 } },
      },
    },
  });
}

async function loadEntries() {
  const params = new URLSearchParams();
  for (const l of state.filters.levels) params.append("level", l);
  if (state.filters.q) params.set("q", state.filters.q);
  if (state.filters.from) params.set("ts_from", state.filters.from);
  if (state.filters.to) params.set("ts_to", state.filters.to);
  params.set("limit", state.limit);
  params.set("offset", state.offset);

  const data = await api(`/api/uploads/${state.uploadId}/entries?${params}`);
  state.total = data.total;

  const tbody = $("#entries-table tbody");
  tbody.innerHTML = "";
  for (const e of data.entries) {
    const tr = document.createElement("tr");
    tr.className = `lvl-${e.level || "UNPARSED"}`;
    const td = (text) => {
      const el = document.createElement("td");
      el.textContent = text == null ? "" : text;
      return el;
    };
    tr.appendChild(td(e.line_no));
    tr.appendChild(td(e.ts || ""));
    tr.appendChild(td(e.level || ""));
    tr.appendChild(td(e.message != null ? e.message : e.raw));
    tbody.appendChild(tr);
  }

  const start = state.total === 0 ? 0 : state.offset + 1;
  const end = Math.min(state.offset + state.limit, state.total);
  $("#page-info").textContent = `${start}–${end} of ${state.total}`;
  $("#entries-meta").textContent = `${state.total} matching entr${state.total === 1 ? "y" : "ies"}`;
  $("#prev-page").disabled = state.offset === 0;
  $("#next-page").disabled = state.offset + state.limit >= state.total;
}

refreshUploads();
