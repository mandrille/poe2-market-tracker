const REFRESH_MS = 30_000;

const FIB_LEVELS = [
  { pct: 0,     label: "0%",     color: "#787b86" },
  { pct: 23.6,  label: "23.6%",  color: "#2962ff" },
  { pct: 38.2,  label: "38.2%",  color: "#26a69a" },
  { pct: 50,    label: "50%",    color: "#f0b90b" },
  { pct: 61.8,  label: "61.8%",  color: "#ef5350" },
  { pct: 78.6,  label: "78.6%",  color: "#9c27b0" },
  { pct: 100,   label: "100%",   color: "#787b86" },
];

// Pretty labels for poe2scout category slugs (the API returns raw slugs).
const CATEGORY_LABELS = {
  "Currency": "Currency",
  "fragments": "Fragments",
  "runes": "Runes",
  "essences": "Essences",
  "ultimatum": "Soul Cores",
  "expedition": "Expedition",
  "ritual": "Ritual Omens",
  "vaultkeys": "Reliquary Keys",
  "breach": "Breach",
  "abyss": "Abyssal Bones",
  "uncutgems": "Uncut Gems",
  "lineagesupportgems": "Lineage Support Gems",
  "delirium": "Delirium",
  "incursion": "Incursion",
  "idol": "Idols",
};
function categoryLabel(slug) {
  return CATEGORY_LABELS[slug] || slug.charAt(0).toUpperCase() + slug.slice(1);
}

const state = {
  currencies: [],
  predictions: {},   // keyed by currency id
  exRateInDiv: null, // value of 1 Exalted Orb in Divine Orbs
  category: "Currency", // active category filter
  sortKey: "primary_value",
  sortDir: "desc",
  selectedId: null,
  rangeHours: 168,
  searchQuery: "",
  priceChart: null,
  volumeChart: null,
  priceSeries: null,
  volumeSeries: null,
};

function fmtPrice(divValue) {
  if (divValue === null || divValue === undefined) return "—";
  if (divValue <= 1 && state.exRateInDiv && state.exRateInDiv > 0) {
    const ex = divValue / state.exRateInDiv;
    return `${fmtValue(ex)} ex`;
  }
  return `${fmtValue(divValue)} div`;
}

function fmtValue(v) {
  if (v === null || v === undefined) return "—";
  if (Math.abs(v) >= 1000) return v.toFixed(0);
  if (Math.abs(v) >= 100) return v.toFixed(1);
  if (Math.abs(v) >= 1) return v.toFixed(2);
  return v.toFixed(4);
}
function fmtPct(v) {
  if (v === null || v === undefined) return "—";
  return `${v > 0 ? "+" : ""}${v.toFixed(2)}%`;
}
function pctClass(v) {
  if (v === null || v === undefined) return "neutral";
  return v > 0 ? "up" : v < 0 ? "down" : "neutral";
}

async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} -> ${res.status}`);
  return res.json();
}

async function refreshStatus() {
  try {
    const s = await fetchJSON("/api/status");
    document.getElementById("league-badge").textContent = s.league;
    document.getElementById("status-dot").classList.toggle("ok", !!s.last_success_at && !s.last_error);
    const when = s.last_success_at ? new Date(s.last_success_at).toLocaleTimeString() : "never";
    document.getElementById("last-updated").textContent = `${when}`;
  } catch {
    document.getElementById("status-dot").classList.remove("ok");
    document.getElementById("last-updated").textContent = "offline";
  }
}

function renderTicker(list) {
  const track = document.getElementById("ticker-track");
  if (!list.length) return;
  const items = list
    .filter(c => c.change_24h_pct !== null)
    .sort((a, b) => Math.abs(b.change_24h_pct) - Math.abs(a.change_24h_pct))
    .slice(0, 30)
    .map(c => {
      const cls = pctClass(c.change_24h_pct);
      const arrow = cls === "up" ? "▲" : cls === "down" ? "▼" : "•";
      return `<span class="ticker-item">
        <span class="t-name">${c.name}</span>
        <span class="t-value">${fmtValue(c.primary_value)}</span>
        <span class="t-change ${cls}">${arrow}${fmtPct(c.change_24h_pct)}</span>
      </span>`;
    });
  track.innerHTML = items.join("") + items.join("");
}

function enrichWithPredictions(list) {
  return list.map(c => ({
    ...c,
    delta_24h_pct: state.predictions[c.id]?.delta_24h_pct ?? null,
    delta_7d_pct: state.predictions[c.id]?.delta_7d_pct ?? null,
    predicted_24h: state.predictions[c.id]?.predicted_24h ?? null,
    r2: state.predictions[c.id]?.r2 ?? null,
  }));
}

function sortedFiltered(list) {
  const enriched = enrichWithPredictions(list);
  const q = state.searchQuery.toLowerCase();
  let result = enriched.filter(c => {
    if (state.category && (c.category || "Currency") !== state.category) return false;
    if (q && !c.name.toLowerCase().includes(q)) return false;
    return true;
  });
  result.sort((a, b) => {
    let av = a[state.sortKey], bv = b[state.sortKey];
    if (typeof av === "string") av = av.toLowerCase();
    if (typeof bv === "string") bv = bv.toLowerCase();
    av = av ?? (state.sortKey === "name" ? "" : -Infinity);
    bv = bv ?? (state.sortKey === "name" ? "" : -Infinity);
    if (av < bv) return state.sortDir === "asc" ? -1 : 1;
    if (av > bv) return state.sortDir === "asc" ? 1 : -1;
    return 0;
  });
  return result;
}

function renderSidebar(list) {
  const container = document.getElementById("currency-list");
  const sorted = sortedFiltered(list);
  if (!sorted.length) {
    container.innerHTML = `<div style="padding:20px;color:var(--text-dim);text-align:center">No results</div>`;
    return;
  }
  const showPred = state.sortKey === "delta_24h_pct";
  container.innerHTML = sorted.map(c => {
    const selected = c.id === state.selectedId ? " selected" : "";
    const icon = `<img class="cr-icon" src="/api/icon/${c.id}" alt="" onerror="this.style.display='none'">`;
    let changeHtml;
    if (showPred && c.delta_24h_pct !== null) {
      const cls = pctClass(c.delta_24h_pct);
      const arrow = c.delta_24h_pct >= 0 ? "▲" : "▼";
      const r2tag = c.r2 !== null ? ` <span style="color:var(--text-dim);font-size:9px">R²${Math.round(c.r2*100)}%</span>` : "";
      changeHtml = `<div class="cr-change ${cls}">${arrow} ${fmtPct(c.delta_24h_pct)}${r2tag}</div>`;
    } else {
      const cls = pctClass(c.change_24h_pct);
      const arrow = cls === "up" ? "▲" : cls === "down" ? "▼" : "";
      changeHtml = `<div class="cr-change ${cls}">${arrow} ${fmtPct(c.change_24h_pct)}</div>`;
    }
    const priceLabel = c.primary_value != null ? fmtPrice(c.primary_value) : "—";
    const sub2 = showPred && c.predicted_24h != null
      ? `→ ${fmtPrice(c.predicted_24h)} in 24h`
      : `vol: ${c.volume_primary ?? "—"}`;
    return `<div class="currency-row${selected}" data-id="${c.id}">
      ${icon}
      <div class="cr-info">
        <div class="cr-name">${c.name}</div>
        <div class="cr-vol"><span class="cr-ratio">${priceLabel}</span> · ${sub2}</div>
      </div>
      <div class="cr-right">
        ${changeHtml}
      </div>
    </div>`;
  }).join("");

  container.querySelectorAll(".currency-row[data-id]").forEach(row => {
    row.addEventListener("click", () => selectCurrency(row.dataset.id));
  });
}

function initCharts() {
  const chartOpts = {
    layout: { background: { color: "#131722" }, textColor: "#787b86" },
    grid: { vertLines: { color: "#1e222d" }, horzLines: { color: "#1e222d" } },
    crosshair: { mode: 1 },
    rightPriceScale: { borderColor: "#2a2e39" },
    timeScale: { borderColor: "#2a2e39", timeVisible: true, secondsVisible: false },
    handleScroll: true,
    handleScale: true,
  };

  const priceEl = document.getElementById("price-chart-container");
  state.priceChart = LightweightCharts.createChart(priceEl, {
    ...chartOpts,
    height: priceEl.clientHeight || 300,
    width: priceEl.clientWidth || 600,
  });
  state.priceSeries = state.priceChart.addAreaSeries({
    lineColor: "#2962ff",
    topColor: "rgba(41,98,255,0.3)",
    bottomColor: "rgba(41,98,255,0.0)",
    lineWidth: 2,
    priceLineVisible: true,
    lastValueVisible: true,
  });

  const volEl = document.getElementById("volume-chart-container");
  state.volumeChart = LightweightCharts.createChart(volEl, {
    ...chartOpts,
    height: 80,
    width: volEl.clientWidth || 600,
    rightPriceScale: { visible: false },
    timeScale: { visible: false },
  });
  state.volumeSeries = state.volumeChart.addHistogramSeries({
    color: "rgba(41,98,255,0.4)",
    priceFormat: { type: "volume" },
  });

  // Sync crosshair between charts
  state.priceChart.timeScale().subscribeVisibleLogicalRangeChange(range => {
    if (range) state.volumeChart.timeScale().setVisibleLogicalRange(range);
  });

  // Resize observer
  const ro = new ResizeObserver(() => {
    state.priceChart.applyOptions({ width: priceEl.clientWidth, height: priceEl.clientHeight });
    state.volumeChart.applyOptions({ width: volEl.clientWidth });
  });
  ro.observe(priceEl);
  ro.observe(volEl);
}

function toUnixSec(ts) {
  return Math.floor(new Date(ts).getTime() / 1000);
}

function updateCharts(points) {
  const priceData = points
    .filter(p => p.primary_value !== null)
    .map(p => ({ time: toUnixSec(p.timestamp), value: p.primary_value }))
    .sort((a, b) => a.time - b.time);

  const volData = points
    .filter(p => p.volume_primary !== null)
    .map(p => ({ time: toUnixSec(p.timestamp), value: p.volume_primary }))
    .sort((a, b) => a.time - b.time);

  // Deduplicate by time (keep last)
  const dedup = arr => {
    const seen = new Map();
    arr.forEach(p => seen.set(p.time, p));
    return Array.from(seen.values()).sort((a, b) => a.time - b.time);
  };

  state.priceSeries.setData(dedup(priceData));
  state.volumeSeries.setData(dedup(volData));
  state.priceChart.timeScale().fitContent();
}

function computeFib(points) {
  const prices = points.map(p => p.primary_value).filter(v => v !== null);
  if (prices.length < 2) return null;
  const high = Math.max(...prices);
  const low = Math.min(...prices);
  const range = high - low;
  if (range === 0) return null;
  const current = prices[prices.length - 1];
  return { high, low, range, current };
}

// ---- Prediction ----

function linearRegression(points) {
  // Returns {slope (value/sec), intercept, r2} from (timestamp_sec, value) pairs
  const n = points.length;
  if (n < 3) return null;
  const xs = points.map(p => toUnixSec(p.timestamp));
  const ys = points.map(p => p.primary_value);
  const mx = xs.reduce((a, b) => a + b, 0) / n;
  const my = ys.reduce((a, b) => a + b, 0) / n;
  let num = 0, den = 0, ssTot = 0, ssRes = 0;
  for (let i = 0; i < n; i++) {
    num += (xs[i] - mx) * (ys[i] - my);
    den += (xs[i] - mx) ** 2;
    ssTot += (ys[i] - my) ** 2;
  }
  if (den === 0) return null;
  const slope = num / den;
  const intercept = my - slope * mx;
  for (let i = 0; i < n; i++) {
    ssRes += (ys[i] - (slope * xs[i] + intercept)) ** 2;
  }
  const r2 = ssTot === 0 ? 1 : Math.max(0, 1 - ssRes / ssTot);
  return { slope, intercept, r2 };
}

function exponentialSmoothing(points, alpha = 0.3) {
  // Returns smoothed series; last value is the "current level"
  const vals = points.map(p => p.primary_value);
  let s = vals[0];
  for (let i = 1; i < vals.length; i++) s = alpha * vals[i] + (1 - alpha) * s;
  return s;
}

function runPrediction(points) {
  const valid = points.filter(p => p.primary_value !== null);
  if (valid.length < 3) return;

  const reg = linearRegression(valid);
  if (!reg) return;

  const nowSec = toUnixSec(valid[valid.length - 1].timestamp);
  const currentPrice = valid[valid.length - 1].primary_value;
  const smoothed = exponentialSmoothing(valid);

  // Blend linear regression trend with EMA-smoothed level
  // Use reg slope for direction, smoothed for current baseline
  const horizons = [
    { label: "24H",  secs: 86400 },
    { label: "3D",   secs: 86400 * 3 },
    { label: "7D",   secs: 86400 * 7 },
  ];

  const targets = horizons.map(h => {
    const rawPred = smoothed + reg.slope * h.secs;
    // Dampen: predictions further out regress toward current smoothed level
    const damping = Math.exp(-h.secs / (86400 * 5));
    const predicted = smoothed + (rawPred - smoothed) * damping;
    const delta = ((predicted - currentPrice) / currentPrice) * 100;
    return { ...h, predicted, delta };
  });

  const r2Pct = Math.round(reg.r2 * 100);
  const trend = reg.slope > 0 ? "UPTREND" : "DOWNTREND";
  const trendColor = reg.slope > 0 ? "var(--up)" : "var(--down)";

  // Draw dashed prediction line on the chart
  clearPredictionLine();
  const predPoints = [];
  [0, ...horizons.map(h => h.secs)].forEach(secs => {
    const t = nowSec + secs;
    const rawPred = smoothed + reg.slope * secs;
    const damping = Math.exp(-secs / (86400 * 5));
    const v = smoothed + (rawPred - smoothed) * damping;
    predPoints.push({ time: t, value: Math.max(0, v) });
  });
  state._predSeries = state.priceChart.addLineSeries({
    color: "rgba(240,185,11,0.7)",
    lineWidth: 1,
    lineStyle: 1, // dashed
    lastValueVisible: false,
    priceLineVisible: false,
    crosshairMarkerVisible: false,
  });
  state._predSeries.setData(predPoints);

  // Render panel
  const panel = document.getElementById("prediction-panel");
  const confEl = document.getElementById("pred-confidence");
  const methodEl = document.getElementById("pred-method");
  const targetsEl = document.getElementById("pred-targets");

  confEl.textContent = `R² ${r2Pct}% · ${valid.length} pts`;
  confEl.style.color = r2Pct > 70 ? "var(--up)" : r2Pct > 40 ? "var(--accent-gold)" : "var(--text-muted)";

  const slopePerDay = reg.slope * 86400;
  methodEl.innerHTML = `Linear regression + EMA blend &nbsp;·&nbsp; trend: <span style="color:${trendColor}">${trend}</span> &nbsp;·&nbsp; slope: ${slopePerDay >= 0 ? "+" : ""}${slopePerDay.toFixed(4)}/day`;

  targetsEl.innerHTML = targets.map(t => {
    const dir = t.delta >= 0 ? "bullish" : "bearish";
    const cls = t.delta >= 0 ? "up" : "down";
    const arrow = t.delta >= 0 ? "▲" : "▼";
    return `<div class="pred-card ${dir}">
      <div class="pred-horizon">${t.label} forecast</div>
      <div class="pred-value">${fmtValue(t.predicted)}</div>
      <div class="pred-delta ${cls}">${arrow} ${Math.abs(t.delta).toFixed(2)}%</div>
    </div>`;
  }).join("");

  panel.style.display = "block";
  document.getElementById("predict-btn").classList.add("active");
}

function clearPredictionLine() {
  if (state._predSeries) {
    try { state.priceChart.removeSeries(state._predSeries); } catch {}
    state._predSeries = null;
  }
}

function setupPredictButton() {
  const btn = document.getElementById("predict-btn");
  document.getElementById("pred-close").addEventListener("click", () => {
    document.getElementById("prediction-panel").style.display = "none";
    btn.classList.remove("active");
    clearPredictionLine();
  });
  btn.addEventListener("click", () => {
    if (btn.classList.contains("active")) {
      document.getElementById("prediction-panel").style.display = "none";
      btn.classList.remove("active");
      clearPredictionLine();
    } else if (state._lastPoints) {
      runPrediction(state._lastPoints);
    }
  });
}

function renderFib(points) {
  const panel = document.getElementById("analysis-panel");
  const levelsEl = document.getElementById("fib-levels");
  const signalEl = document.getElementById("fib-signal");

  const fib = computeFib(points);
  if (!fib) { panel.style.display = "none"; return; }

  panel.style.display = "block";

  const { high, low, range, current } = fib;
  // Determine trend: if price is above 50% level, trend is up (retracing down), else down
  const midpoint = low + range * 0.5;
  const trendUp = current > midpoint;

  // Fib levels: if trending down, measure from high to low; if up, from low to high
  const levels = FIB_LEVELS.map(f => {
    const value = trendUp
      ? low + range * (f.pct / 100)
      : high - range * (f.pct / 100);
    return { ...f, value };
  });

  // Find current zone
  const sortedLevels = [...levels].sort((a, b) => a.value - b.value);
  let zoneLabel = "";
  let zoneColor = "var(--text-muted)";
  for (let i = 0; i < sortedLevels.length - 1; i++) {
    if (current >= sortedLevels[i].value && current <= sortedLevels[i + 1].value) {
      zoneLabel = `${sortedLevels[i].label} – ${sortedLevels[i + 1].label}`;
      zoneColor = sortedLevels[i].color;
      break;
    }
  }

  // Draw fib lines on price chart
  const fibLineIds = state._fibLines || [];
  fibLineIds.forEach(id => {
    try { state.priceSeries.removePriceLine(id); } catch {}
  });
  state._fibLines = levels.map(f =>
    state.priceSeries.createPriceLine({
      price: f.value,
      color: f.color,
      lineWidth: 1,
      lineStyle: 2, // dashed
      axisLabelVisible: true,
      title: f.label,
    })
  );

  // Signal
  const pctFromLow = ((current - low) / range * 100).toFixed(1);
  const signal = trendUp ? "UPTREND" : "DOWNTREND";
  const signalColor = trendUp ? "var(--up)" : "var(--down)";
  signalEl.textContent = `${signal} · ${pctFromLow}% from swing low`;
  signalEl.style.color = signalColor;

  levelsEl.innerHTML = levels.map(f => {
    const isZone = Math.abs(f.value - current) / range < 0.05;
    return `<div class="fib-level${isZone ? " current-zone" : ""}">
      <div class="fib-dot" style="background:${f.color}"></div>
      <span class="fib-label">${f.label}</span>
      <span class="fib-value">${fmtValue(f.value)}</span>
    </div>`;
  }).join("");
}

async function selectCurrency(id) {
  state.selectedId = id;
  renderSidebar(state.currencies);

  const c = state.currencies.find(x => x.id === id);
  if (c) {
    const nameEl = document.getElementById("detail-name");
    const priceEl = document.getElementById("detail-price");
    const changeEl = document.getElementById("detail-change");
    const iconEl = document.getElementById("detail-icon");
    nameEl.textContent = c.name;
    priceEl.textContent = fmtValue(c.primary_value);
    const cls = pctClass(c.change_24h_pct);
    changeEl.textContent = fmtPct(c.change_24h_pct);
    changeEl.className = `detail-change ${cls}`;
    iconEl.src = `/api/icon/${id}`;
    iconEl.style.display = "";
    iconEl.onerror = () => { iconEl.style.display = "none"; };
  }

  document.getElementById("chart-placeholder").style.display = "none";
  await loadHistory(id);
}

async function loadHistory(id) {
  try {
    const data = await fetchJSON(`/api/currencies/${id}/history?hours=${state.rangeHours}`);
    if (data.points.length) {
      state._lastPoints = data.points;
      updateCharts(data.points);
      renderFib(data.points);
      document.getElementById("predict-btn").style.display = "";
      // Refresh prediction if it's open
      if (document.getElementById("prediction-panel").style.display !== "none") {
        runPrediction(data.points);
      }
    }
  } catch (e) {
    console.error("history load failed", e);
  }
}

async function refreshPredictions() {
  try {
    const preds = await fetchJSON("/api/predictions");
    state.predictions = Object.fromEntries(preds.map(p => [p.id, p]));
    if (state.sortKey === "delta_24h_pct") renderSidebar(state.currencies);
  } catch (e) {
    console.error("predictions load failed", e);
  }
}

async function loadCategories() {
  try {
    const cats = await fetchJSON("/api/categories");
    const sel = document.getElementById("category-select");
    if (!cats.length) return;
    const prev = state.category;
    sel.innerHTML = cats.map(c =>
      `<option value="${c.category}">${categoryLabel(c.category)} (${c.count})</option>`
    ).join("");
    // Preserve current selection if still present, else fall back to first.
    if (cats.some(c => c.category === prev)) {
      sel.value = prev;
    } else {
      state.category = cats[0].category;
      sel.value = state.category;
    }
  } catch (e) {
    console.error("categories load failed", e);
  }
}

async function refreshCurrencies() {
  try {
    const list = await fetchJSON("/api/currencies");
    state.currencies = list;
    const exalted = list.find(c => c.id === "exalted");
    if (exalted?.primary_value) state.exRateInDiv = exalted.primary_value;
    renderTicker(list);
    renderSidebar(list);
    if (state.selectedId) await loadHistory(state.selectedId);
  } catch (e) {
    console.error("currencies load failed", e);
  }
}

function setupControls() {
  document.querySelectorAll(".sort-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.sort;
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = key === "name" ? "asc" : "desc";
      }
      document.querySelectorAll(".sort-btn").forEach(b => b.classList.toggle("active", b === btn));
      if (key === "delta_24h_pct" && Object.keys(state.predictions).length === 0) {
        refreshPredictions();
      } else {
        renderSidebar(state.currencies);
      }
    });
  });

  document.querySelectorAll(".range-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      state.rangeHours = Number(btn.dataset.hours);
      document.querySelectorAll(".range-btn").forEach(b => b.classList.toggle("active", b === btn));
      if (state.selectedId) loadHistory(state.selectedId);
    });
  });

  document.getElementById("search-box").addEventListener("input", e => {
    state.searchQuery = e.target.value;
    renderSidebar(state.currencies);
  });

  document.getElementById("category-select").addEventListener("change", e => {
    state.category = e.target.value;
    renderSidebar(state.currencies);
  });
}

function boot() {
  setupControls();
  setupPredictButton();
  initCharts();
  refreshStatus();
  loadCategories();
  refreshCurrencies();
  refreshPredictions();
  setInterval(refreshStatus, REFRESH_MS);
  setInterval(refreshCurrencies, REFRESH_MS);
  setInterval(loadCategories, REFRESH_MS * 4); // category list/counts change slowly
  setInterval(refreshPredictions, REFRESH_MS * 6); // predictions are heavier, refresh less often
}

boot();
