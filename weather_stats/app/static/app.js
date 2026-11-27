const PALETTE = ["#0284c7", "#ea580c", "#16a34a", "#a855f7", "#eab308", "#ec4899", "#14b8a6", "#ef4444", "#64748b"];
const ICONS = { thermo: "🌡️", rain: "🌧️", sun: "☀️", frost: "❄️", hot: "🔥", moon: "🌙", house: "🏠", calendar: "📅" };
const MONTHS_SHORT = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];

const state = { range: "30", bucket: null, meta: null, calKind: "temp", calYear: null, marker: null, quiet: false };
const charts = {};

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const fmt = (n, d = 1) => (n == null ? "–" : Number(n).toLocaleString("da-DK", { minimumFractionDigits: d, maximumFractionDigits: d }));
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parseIso = (s) => new Date(s + "T00:00:00");
const dayLink = (s) => `#/day/${s}`;

function fmtDate(s, withYear = false) {
  const d = parseIso(s);
  const year = withYear || d.getFullYear() !== new Date().getFullYear();
  return d.toLocaleDateString("da-DK", { day: "numeric", month: "short", ...(year ? { year: "numeric" } : {}) });
}

function rangeParams() {
  const today = new Date();
  const p = new URLSearchParams({ end: iso(today) });
  if (state.range === "year") p.set("start", `${today.getFullYear()}-01-01`);
  else if (state.range !== "all") {
    const start = new Date(today);
    start.setDate(start.getDate() - Number(state.range) + 1);
    p.set("start", iso(start));
  }
  return p;
}

function autoBucket() {
  if (state.range === "7" || state.range === "30") return "day";
  if (state.range !== "all") return "week";
  const first = state.meta?.first_day;
  return first && Date.now() - parseIso(first) > 400 * 86400e3 ? "month" : "week";
}

async function api(path, extra = {}, withRange = true) {
  const p = withRange ? rangeParams() : new URLSearchParams();
  for (const [k, v] of Object.entries(extra)) p.set(k, v);
  const r = await fetch(`api/${path}?${p}`);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

function chart(id) {
  const el = document.getElementById(id);
  if (charts[id] && charts[id].getDom() !== el) charts[id].dispose();
  if (!charts[id] || charts[id].isDisposed()) charts[id] = echarts.init(el, null, { renderer: "canvas" });
  return charts[id];
}

function baseOption() {
  const text = css("--muted"), line = css("--line");
  return {
    animation: !state.quiet,
    textStyle: { color: text, fontFamily: "inherit" },
    grid: { left: 44, right: 14, top: 30, bottom: 30 },
    tooltip: { trigger: "axis", backgroundColor: css("--card"), borderColor: line, textStyle: { color: css("--text") } },
    legend: { top: 0, textStyle: { color: text }, type: "scroll", itemWidth: 10, itemHeight: 10 },
    xAxis: { type: "category", axisLine: { lineStyle: { color: line } }, axisTick: { show: false } },
    yAxis: { type: "value", splitLine: { lineStyle: { color: line } } },
  };
}

function fmtLabel(s, bucket) {
  const d = parseIso(s);
  if (bucket === "month") return d.toLocaleDateString("da-DK", { month: "short", year: "2-digit" });
  return d.toLocaleDateString("da-DK", { day: "numeric", month: "short" });
}

const deg = (v) => (v == null ? "–" : `${fmt(v)}°`);
const mm = (v) => (v == null ? "–" : `${fmt(v)} mm`);

// --- now ---------------------------------------------------------------------------------------------

function renderNow(n) {
  const items = [];
  const t = n.temperature, r = n.rain, today = n.today || {};
  if (t) {
    const trend = t.trend == null ? "" : `<span class="trend ${t.trend > 0 ? "up" : t.trend < 0 ? "down" : ""}">${t.trend > 0 ? "↑" : t.trend < 0 ? "↓" : "→"} ${fmt(Math.abs(t.trend))}° på en time</span>`;
    items.push(`<div class="item"><div class="ico">🌡️</div><div>
      <div class="label">${esc(t.name || "Temperatur")}</div>
      <div class="big">${t.value == null ? "–" : `${fmt(t.value)}°`}</div>
      <div class="sub">${trend}${today.tmin != null ? ` · i dag ${deg(today.tmin)} til ${deg(today.tmax)}` : ""}</div></div></div>`);
  }
  if (r) {
    items.push(`<div class="item"><div class="ico">🌧️</div><div>
      <div class="label">Nedbør i dag</div>
      <div class="big">${today.rain == null ? (r.value == null ? "–" : `${fmt(r.value)} mm`) : `${fmt(today.rain)} mm`}</div>
      <div class="sub">${esc(r.name || "")}</div></div></div>`);
  }
  const when = Math.max(t?.ts || 0, r?.ts || 0);
  if (when) {
    items.push(`<div class="item"><div class="ico">🕒</div><div><div class="label">Seneste måling</div>
      <div class="big" style="font-size:22px">${new Date(when * 1000).toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" })}</div>
      <div class="sub">${new Date(when * 1000).toLocaleDateString("da-DK", { weekday: "long", day: "numeric", month: "long" })}</div></div></div>`);
  }
  $("#now").innerHTML = items.join("");
}

// --- dashboard ---------------------------------------------------------------------------------------

function delta(cur, prev, unit, label, invert = false) {
  if (cur == null || prev == null) return `<div class="delta">&nbsp;</div>`;
  const d = cur - prev;
  if (Math.abs(d) < 0.05) return `<div class="delta">som ${label}</div>`;
  const warm = invert ? d < 0 : d > 0;
  return `<div class="delta ${warm ? "warm" : "cold"}">${d > 0 ? "▲" : "▼"} ${fmt(Math.abs(d), unit === "°" ? 1 : 0)}${unit} vs. ${label}</div>`;
}

function renderKpis(s) {
  const ref = s.last_year.temp_days >= s.temp_days * 0.7 && s.last_year.temp_days ? s.last_year : s.previous;
  const label = ref === s.last_year ? "sidste år" : "forrige periode";
  const at = (d) => (d ? `<a href="${dayLink(d)}">${fmtDate(d)}</a>` : "&nbsp;");
  const items = [
    ["Middeltemperatur", deg(s.mean), delta(s.mean, ref.mean, "°", label)],
    ["Højeste", deg(s.max), `<div class="delta">${at(s.max_date)}</div>`],
    ["Laveste", deg(s.min), `<div class="delta">${at(s.min_date)}</div>`],
    ["Nedbør", s.rain == null ? "–" : `${fmt(s.rain, 0)} mm`, delta(s.rain, ref.rain, " mm", label)],
    ["Regnvejrsdage", s.rain == null ? "–" : `${s.rain_days}`, `<div class="delta">≥ ${fmt(state.meta.rain_day_mm)} mm · ${s.dry_days} tørre</div>`],
    ["Frostdage", `${s.frost_days}`, `<div class="delta">${s.ice_days ? `${s.ice_days} isdage` : "laveste under 0°"}</div>`],
    ["Sommerdage", `${s.summer_days}`, `<div class="delta">${s.heat_days ? `${s.heat_days} over 30°` : "højeste over 25°"}</div>`],
    ["Graddage", `${s.degree_days}`, delta(s.degree_days, ref.degree_days, "", label, true)],
  ];
  $("#kpis").innerHTML = items
    .map(([l, v, d]) => `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div>${d}</div>`)
    .join("");
}

function tempSeries(t, labels) {
  return [
    { name: "min", type: "line", data: t.tmin, stack: "band", stackStrategy: "all", symbol: "none",
      lineStyle: { opacity: 0 }, tooltip: { show: false }, silent: true },
    { name: "Min–maks", type: "line", data: t.tmax.map((v, i) => (v == null || t.tmin[i] == null ? null : +(v - t.tmin[i]).toFixed(1))),
      stack: "band", stackStrategy: "all", symbol: "none", lineStyle: { opacity: 0 },
      areaStyle: { color: css("--warm"), opacity: 0.18 }, itemStyle: { color: css("--warm") } },
    { name: "Middel", type: "line", data: t.tmean, symbol: labels.length > 60 ? "none" : "circle", symbolSize: 5,
      smooth: 0.25, connectNulls: false, lineStyle: { width: 2, color: css("--warm") }, itemStyle: { color: css("--warm") } },
  ];
}

function renderTemp(t, bucket) {
  const opt = baseOption();
  opt.legend.data = ["Middel", "Min–maks"];
  opt.xAxis.data = t.labels.map((l) => fmtLabel(l, bucket));
  opt.yAxis.axisLabel = { formatter: "{value}°" };
  opt.yAxis.scale = true;
  opt.tooltip.formatter = (ps) => {
    const i = ps[0].dataIndex;
    return `<b>${ps[0].axisValueLabel}</b><br>Middel: ${deg(t.tmean[i])}<br>Min: ${deg(t.tmin[i])}<br>Maks: ${deg(t.tmax[i])}`;
  };
  opt.series = tempSeries(t, t.labels);
  const c = chart("temp-chart");
  c.setOption(opt, true);
  clickToDay(c, t.labels, bucket);
}

function renderRain(t, bucket) {
  const opt = baseOption();
  opt.legend.show = false;
  opt.xAxis.data = t.labels.map((l) => fmtLabel(l, bucket));
  opt.yAxis.axisLabel = { formatter: "{value} mm" };
  opt.grid.left = 54;
  opt.tooltip.formatter = (ps) => {
    const i = ps[0].dataIndex;
    return `<b>${ps[0].axisValueLabel}</b><br>${mm(t.rain[i])}${bucket !== "day" ? `<br>${t.rain_days[i]} regnvejrsdage` : ""}`;
  };
  opt.series = [{ name: "Nedbør", type: "bar", data: t.rain, itemStyle: { color: css("--rain"), borderRadius: [3, 3, 0, 0] } }];
  const total = t.rain.reduce((a, b) => a + (b || 0), 0);
  $("#rain-hint").textContent = `${fmt(total, 0)} mm i alt`;
  const c = chart("rain-chart");
  c.setOption(opt, true);
  clickToDay(c, t.labels, bucket);
}

function clickToDay(c, labels, bucket) {
  c.off("click");
  if (bucket !== "day") return;
  c.getZr().off("click");
  c.getZr().on("click", (e) => {
    const [i] = c.convertFromPixel({ seriesIndex: 0 }, [e.offsetX, e.offsetY]) || [];
    if (i != null && labels[Math.round(i)]) location.hash = dayLink(labels[Math.round(i)]);
  });
}

function renderInsights(list) {
  $("#insights").innerHTML = list.length
    ? list.map((i) => `<li><span class="ico">${ICONS[i.icon] || "•"}</span><span>${esc(i.text)}</span></li>`).join("")
    : `<div class="empty">Der kommer indsigter, når der er lidt mere data</div>`;
}

function renderRecords(list) {
  $("#records").innerHTML = list.length
    ? list.map((r) => {
      const value = r.unit === "dage" ? `${r.value} dage` : r.unit === "mm" ? mm(r.value) : deg(r.value);
      const when = r.until && r.until !== r.date
        ? `<a href="${dayLink(r.date)}">${fmtDate(r.date)}</a> – <a href="${dayLink(r.until)}">${fmtDate(r.until)}</a>`
        : r.date ? `<a href="${dayLink(r.date)}">${fmtDate(r.date)}</a>` : "";
      return `<li><span class="label">${esc(r.label)}</span><span class="value">${value}</span><span class="when">${when}</span></li>`;
    }).join("")
    : `<div class="empty">Ingen data endnu</div>`;
}

function renderHours(h) {
  const labels = [...Array(24).keys()].map((x) => `${String(x).padStart(2, "0")}`);
  const t = baseOption();
  t.legend.show = false;
  t.xAxis.data = labels;
  t.yAxis.scale = true;
  t.yAxis.axisLabel = { formatter: "{value}°" };
  t.tooltip.valueFormatter = (v) => deg(v);
  t.series = [{ name: "Temperatur", type: "line", data: h.temp, smooth: 0.3, symbol: "none",
    lineStyle: { width: 2, color: css("--warm") }, areaStyle: { color: css("--warm"), opacity: 0.1 } }];
  chart("hours-temp").setOption(t, true);

  const r = baseOption();
  r.legend.show = false;
  r.xAxis.data = labels;
  r.yAxis.axisLabel = { formatter: "{value} %" };
  r.tooltip.formatter = (ps) => `<b>kl. ${ps[0].axisValue}</b><br>${fmt(h.rain_share[ps[0].dataIndex])} % · ${mm(h.rain[ps[0].dataIndex])}`;
  r.series = [{ name: "Andel", type: "bar", data: h.rain_share, itemStyle: { color: css("--rain"), borderRadius: [3, 3, 0, 0] } }];
  chart("hours-rain").setOption(r, true);
}

async function loadCalendar() {
  const cal = await api("calendar", state.calYear ? { year: state.calYear } : {}, false);
  state.calYear = cal.year;
  const sel = $("#cal-year");
  sel.innerHTML = (cal.years.length ? cal.years : [cal.year]).map((y) => `<option ${y === cal.year ? "selected" : ""}>${y}</option>`).join("");
  const temp = state.calKind === "temp";
  const values = cal.days.map((d) => [d[0], temp ? d[1] : d[2]]).filter((d) => d[1] != null);
  const nums = values.map((v) => v[1]);
  const opt = {
    animation: !state.quiet,
    tooltip: { backgroundColor: css("--card"), borderColor: css("--line"), textStyle: { color: css("--text") },
      formatter: (p) => `<b>${fmtDate(p.value[0], true)}</b><br>${temp ? deg(p.value[1]) : mm(p.value[1])}` },
    visualMap: {
      type: "continuous", orient: "horizontal", left: "center", bottom: 0, itemHeight: 220, itemWidth: 10,
      min: temp ? Math.min(-10, ...nums) : 0, max: temp ? Math.max(25, ...nums) : Math.max(10, ...nums),
      calculable: false, textStyle: { color: css("--muted") }, formatter: (v) => (temp ? `${Math.round(v)}°` : `${Math.round(v)} mm`),
      inRange: { color: temp ? ["#1e3a8a", "#3b82f6", "#bae6fd", "#fde68a", "#f97316", "#b91c1c"] : ["#ecfeff", "#67e8f9", "#0891b2", "#164e63"] },
    },
    calendar: {
      range: String(cal.year), top: 24, left: 36, right: 10, cellSize: ["auto", 16],
      splitLine: { lineStyle: { color: css("--line") } }, itemStyle: { color: css("--card"), borderColor: css("--line") },
      dayLabel: { firstDay: 1, nameMap: ["S", "M", "T", "O", "T", "F", "L"], color: css("--muted") },
      monthLabel: { nameMap: MONTHS_SHORT, color: css("--muted") }, yearLabel: { show: false },
    },
    series: [{ type: "heatmap", coordinateSystem: "calendar", data: values }],
  };
  const c = chart("calendar");
  c.setOption(opt, true);
  c.off("click");
  c.on("click", (p) => { location.hash = dayLink(p.value[0]); });
}

async function loadDashboard() {
  const bucket = state.bucket || autoBucket();
  document.querySelectorAll("#bucket button").forEach((b) => b.classList.toggle("on", b.dataset.bucket === bucket));
  const [s, t, ins, rec, h] = await Promise.all([
    api("summary"), api("timeline", { bucket }), api("insights"), api("records"), api("hours"),
  ]);
  renderKpis(s);
  renderTemp(t, bucket);
  renderRain(t, bucket);
  renderInsights(ins);
  renderRecords(rec);
  renderHours(h);
  await Promise.all([loadCalendar(), loadExtras(bucket)]);
  $("#export").href = `api/export.csv?${rangeParams()}`;
}

// --- extra sensors ---------------------------------------------------------------------------------

const EXTRA_ICONS = { humidity: "💧", atmospheric_pressure: "🧭", pressure: "🧭", wind_speed: "💨", illuminance: "🔆",
  irradiance: "🔆", dew_point: "🌫️", wind_chill: "🥶", sum: "☀️", temperature: "🌡️" };

function fmtUnit(v, unit) {
  if (v == null) return "–";
  const big = Math.abs(v) >= 1000;
  return `${fmt(v, big || unit === "timer" ? 0 : 1)}${unit === "°C" ? "°" : unit ? ` ${unit}` : ""}`;
}

async function loadExtras(bucket) {
  const box = $("#extras");
  if (!state.meta.extras.length) { box.hidden = true; return; }
  const cards = await api("extras", { bucket });
  box.hidden = !cards.length;
  $("#extras-grid").innerHTML = cards.map((c, i) => `
    <section class="card">
      <div class="card-head"><h2>${EXTRA_ICONS[c.kind] || "📈"} ${esc(c.name)}</h2>
        <span class="hint">${c.type === "sum" ? `${fmtUnit(c.total, c.unit)} i alt` : `middel ${fmtUnit(c.mean, c.unit)}`}</span></div>
      <div class="mini">${c.type === "sum"
        ? `<span>pr. dag <b>${fmtUnit(c.mean, c.unit)}</b></span><span>mest <a href="${dayLink(c.max_date)}"><b>${fmtUnit(c.max, c.unit)}</b></a></span>`
        : `<span>højeste <a href="${dayLink(c.max_date)}"><b>${fmtUnit(c.max, c.unit)}</b></a></span><span>laveste <a href="${dayLink(c.min_date)}"><b>${fmtUnit(c.min, c.unit)}</b></a></span>`}</div>
      <div id="extra-${i}" class="chart small"></div>
    </section>`).join("");
  cards.forEach((c, i) => {
    const color = PALETTE[(i + 1) % PALETTE.length];
    const opt = baseOption();
    opt.legend.show = false;
    opt.grid.left = 54;
    opt.xAxis.data = c.labels.map((l) => fmtLabel(l, bucket));
    opt.yAxis.scale = c.type !== "sum";
    opt.tooltip.valueFormatter = (v) => fmtUnit(v, c.unit);
    if (c.type === "sum") {
      opt.series = [{ name: c.name, type: "bar", data: c.series, itemStyle: { color: "#eab308", borderRadius: [3, 3, 0, 0] } }];
    } else {
      opt.tooltip.formatter = (ps) => {
        const j = ps[0].dataIndex;
        return `<b>${ps[0].axisValueLabel}</b><br>Middel: ${fmtUnit(c.series_mean[j], c.unit)}<br>Min: ${fmtUnit(c.series_min[j], c.unit)}<br>Maks: ${fmtUnit(c.series_max[j], c.unit)}`;
      };
      opt.series = [
        { name: "min", type: "line", data: c.series_min, stack: "b", stackStrategy: "all", symbol: "none", lineStyle: { opacity: 0 }, silent: true },
        { name: "spænd", type: "line", data: c.series_max.map((v, j) => (v == null || c.series_min[j] == null ? null : v - c.series_min[j])),
          stack: "b", stackStrategy: "all", symbol: "none", lineStyle: { opacity: 0 }, areaStyle: { color, opacity: 0.18 } },
        { name: "Middel", type: "line", data: c.series_mean, symbol: "none", smooth: 0.25, lineStyle: { width: 2, color }, itemStyle: { color } },
      ];
    }
    chart(`extra-${i}`).setOption(opt, true);
  });
}

// --- the year's weather -----------------------------------------------------------------------------

function stripeColor(v) {
  if (v == null) return "transparent";
  const stops = [[-10, [30, 58, 138]], [0, [59, 130, 246]], [7, [186, 230, 253]], [13, [253, 230, 138]], [18, [249, 115, 22]], [24, [185, 28, 28]]];
  if (v <= stops[0][0]) return `rgb(${stops[0][1]})`;
  for (let i = 1; i < stops.length; i++) {
    const [t1, c1] = stops[i], [t0, c0] = stops[i - 1];
    if (v <= t1) {
      const f = (v - t0) / (t1 - t0);
      return `rgb(${c0.map((c, k) => Math.round(c + (c1[k] - c) * f))})`;
    }
  }
  return `rgb(${stops[stops.length - 1][1]})`;
}

const signed = (v, unit) => (v == null ? "" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${fmt(Math.abs(v), unit === " %" ? 0 : 1)}${unit}`);

async function loadWrapped(year) {
  const w = await api("wrapped", year ? { year } : {}, false);
  const sel = $("#wrapped-year");
  sel.innerHTML = (w.years.length ? w.years : [w.year]).map((y) => `<option ${y === w.year ? "selected" : ""}>${y}</option>`).join("");
  sel.onchange = () => { location.hash = `#/wrapped/${sel.value}`; };
  const el = $("#view-wrapped-body");
  if (!w.days) { el.innerHTML = `<div class="empty">Ingen målinger for ${w.year}</div>`; return; }
  const p = w.persona;
  const vs = w.normal.temp != null ? `dit gennemsnit (${w.normal.years} år)` : "året før";
  const tempRef = w.temp_dev != null ? signed(w.temp_dev, "°") : w.previous.mean != null && w.mean != null ? signed(w.mean - w.previous.mean, "°") : "";
  const rainRef = w.rain_pct != null ? signed(w.rain_pct, " %") : w.previous.rain && w.rain != null ? signed((w.rain - w.previous.rain) / w.previous.rain * 100, " %") : "";
  const day = (d) => (d ? `<a href="${dayLink(d)}">${fmtDate(d, true)}</a>` : "–");
  const hour = (h) => (h ? new Date(h.at).toLocaleString("da-DK", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "");
  const card = (eyebrow, headline, text, cls = "") => `<div class="wr-card ${cls}"><div class="eyebrow">${eyebrow}</div><div class="headline">${headline}</div><div class="text">${text}</div></div>`;
  const m = w.months, f = w.facts;
  const facts = [["Sommerdage", w.summer_days, w.previous.summer_days], ["Frostdage", w.frost_days, w.previous.frost_days],
    ["Regnvejrsdage", w.rain_days, w.previous.rain_days], ["Graddage", w.degree_days, w.previous.degree_days],
    ["Tropenætter", w.tropical_nights, null], ["Timer over 20°", f.hours_above_20, null],
    ["Timer under 0°", f.hours_below_0, null], ["Timer med regn", f.rain_hours, null]];
  el.innerHTML = `
    <section class="wr-hero">
      <div class="eyebrow">Årets vejr ${w.year}${w.complete ? "" : " · indtil videre"}</div>
      <div class="big">${p ? `${p.icon} ${esc(p.title)}` : `${fmt(w.mean)}°`}</div>
      <div class="lead">${fmt(w.mean)}° i middel${tempRef ? ` (${tempRef} mod ${vs})` : ""}${w.rain == null ? "" : ` · ${fmt(w.rain, 0)} mm regn${rainRef ? ` (${rainRef})` : ""}`}</div>
      <div class="stripes">${w.stripes.map(([d, v]) => `<a href="${dayLink(d)}" title="${fmtDate(d, true)}: ${deg(v)}" style="background:${stripeColor(v)}"></a>`).join("")}</div>
    </section>
    <div class="wr-row">
      ${card("Varmeste dag", deg(w.max), day(w.max_date), "warm")}
      ${card("Koldeste nat", deg(w.min), day(w.min_date), "cold")}
      ${w.wettest ? card("Vådeste dag", mm(w.wettest), day(w.wettest_date), "rain") : ""}
    </div>
    <div class="wr-row">
      ${m.warmest ? card("Varmeste måned", m.warmest.name, `${fmt(m.warmest.value)}° i middel`) : ""}
      ${m.coldest ? card("Koldeste måned", m.coldest.name, `${fmt(m.coldest.value)}° i middel`) : ""}
      ${m.wettest ? card("Vådeste måned", m.wettest.name, `${fmt(m.wettest.value, 0)} mm`) : ""}
      ${m.driest ? card("Tørreste måned", m.driest.name, `${fmt(m.driest.value, 0)} mm`) : ""}
    </div>
    <div class="wr-row">
      ${w.dry_spell ? card("Længste tørre periode", `${w.dry_spell.length} dage`, `${day(w.dry_spell.start)} – ${day(w.dry_spell.end)}`) : ""}
      ${w.wet_spell ? card("Flest regnvejrsdage i træk", `${w.wet_spell.length} dage`, `${day(w.wet_spell.start)} – ${day(w.wet_spell.end)}`) : ""}
      ${card("Frost", `${w.frost_days} frostdage`, `${w.frost.last_spring ? `sidste i foråret ${day(w.frost.last_spring)}` : "ingen frost i foråret"}<br>${w.frost.first_autumn ? `første i efteråret ${day(w.frost.first_autumn)}` : "ingen frost i efteråret endnu"}`)}
    </div>
    <section class="card">
      <div class="card-head"><h2>Året i tal</h2><span class="hint">${w.previous.mean != null ? "i parentes: året før" : ""}</span></div>
      <div class="facts">
        ${facts.map(([l, v, pv]) => `<div><div class="label">${l}</div><div class="value">${fmt(v, 0)}${pv != null && w.previous.mean != null ? ` <span class="prev">(${fmt(pv, 0)})</span>` : ""}</div></div>`).join("")}
      </div>
      <ul class="insights" style="margin-top:14px">
        ${f.hottest_hour ? `<li><span class="ico">🔥</span><span>Årets varmeste time: ${deg(f.hottest_hour.value)} den ${hour(f.hottest_hour)}.</span></li>` : ""}
        ${f.wettest_hour ? `<li><span class="ico">🌧️</span><span>Mest regn på én time: ${mm(f.wettest_hour.value)} den ${hour(f.wettest_hour)}.</span></li>` : ""}
        ${w.extras.map((x) => `<li><span class="ico">📈</span><span>${esc(x.name)}: ${x.type === "sum" ? `${fmtUnit(x.total, x.unit)} i alt, mest ${fmtUnit(x.max, x.unit)}${x.max_date ? ` den ${fmtDate(x.max_date, true)}` : ""}` : `middel ${fmtUnit(x.mean, x.unit)}, fra ${fmtUnit(x.min, x.unit)} til ${fmtUnit(x.max, x.unit)}`}.</span></li>`).join("")}
      </ul>
    </section>`;
}

// --- years -------------------------------------------------------------------------------------------

function cellTemp(v) {
  return v == null ? "–" : `<span class="${v >= 25 ? "warm" : v < 0 ? "cold" : ""}">${fmt(v)}°</span>`;
}

async function loadYears() {
  const [y, months] = await Promise.all([api("years", {}, false), api("months", {}, false)]);
  const recent = y.years.slice(-6);
  const t = baseOption();
  t.xAxis.data = MONTHS_SHORT;
  t.yAxis.axisLabel = { formatter: "{value}°" };
  t.tooltip.valueFormatter = (v) => deg(v);
  t.series = recent.map((yr, i) => ({
    name: String(yr.year), type: "line", data: yr.month_temp, smooth: 0.25, symbolSize: 5,
    lineStyle: { width: i === recent.length - 1 ? 3 : 1.5 }, itemStyle: { color: PALETTE[(recent.length - 1 - i) % PALETTE.length] },
  }));
  const hasNormal = y.normal.temp.some((v) => v != null) && y.normal.years > 1;
  if (hasNormal) {
    t.series.push({ name: "Gennemsnit", type: "line", data: y.normal.temp, symbol: "none",
      lineStyle: { type: "dashed", width: 1.5, color: css("--muted") }, itemStyle: { color: css("--muted") } });
  }
  $("#normal-hint").textContent = hasNormal ? "stiplet: gennemsnit af dine hele måneder" : "";
  chart("years-temp").setOption(t, true);

  const r = baseOption();
  r.xAxis.data = MONTHS_SHORT;
  r.grid.left = 50;
  r.tooltip.valueFormatter = (v) => mm(v);
  r.series = recent.map((yr, i) => ({
    name: String(yr.year), type: "bar", data: yr.month_rain, itemStyle: { color: PALETTE[(recent.length - 1 - i) % PALETTE.length] },
  }));
  if (hasNormal && y.normal.rain.some((v) => v != null)) {
    r.series.push({ name: "Gennemsnit", type: "line", data: y.normal.rain, symbol: "none",
      lineStyle: { type: "dashed", width: 1.5, color: css("--muted") }, itemStyle: { color: css("--muted") } });
  }
  chart("years-rain").setOption(r, true);

  const head = `<tr><th>År</th><th>Middel</th><th>Højeste</th><th>Laveste</th><th>Nedbør</th><th>Regnvejrsdage</th>
    <th>Frostdage</th><th>Sommerdage</th><th>Graddage</th><th>Dage målt</th></tr>`;
  $("#years-table").innerHTML = head + y.years.slice().reverse().map((yr) => `<tr>
    <td><b>${yr.year}</b></td><td>${cellTemp(yr.mean)}</td>
    <td>${yr.max_date ? `<a href="${dayLink(yr.max_date)}">${cellTemp(yr.max)}</a>` : "–"}</td>
    <td>${yr.min_date ? `<a href="${dayLink(yr.min_date)}">${cellTemp(yr.min)}</a>` : "–"}</td>
    <td>${yr.rain == null ? "–" : `${fmt(yr.rain, 0)} mm`}</td><td>${yr.rain_days}</td>
    <td>${yr.frost_days}</td><td>${yr.summer_days}</td><td>${yr.degree_days}</td><td>${yr.temp_days}</td></tr>`).join("");

  const mhead = `<tr><th>Måned</th><th>Middel</th><th>Højeste</th><th>Laveste</th><th>Nedbør</th><th>Regnvejrsdage</th>
    <th>Frostdage</th><th>Sommerdage</th><th>Afvigelse</th></tr>`;
  $("#months-table").innerHTML = mhead + months.map((m) => {
    const normal = y.normal.temp[m.month - 1];
    const dev = normal != null && m.mean != null && y.normal.years > 1 ? m.mean - normal : null;
    return `<tr><td>${m.name} ${m.year}</td><td>${cellTemp(m.mean)}</td>
      <td>${m.max_date ? `<a href="${dayLink(m.max_date)}">${cellTemp(m.max)}</a>` : "–"}</td>
      <td>${m.min_date ? `<a href="${dayLink(m.min_date)}">${cellTemp(m.min)}</a>` : "–"}</td>
      <td>${m.rain == null ? "–" : `${fmt(m.rain, 0)} mm`}</td><td>${m.rain_days}</td><td>${m.frost_days}</td><td>${m.summer_days}</td>
      <td>${dev == null ? "–" : `<span class="${dev > 0 ? "warm" : "cold"}">${dev > 0 ? "+" : ""}${fmt(dev)}°</span>`}</td></tr>`;
  }).join("");
}

// --- one day -----------------------------------------------------------------------------------------

async function loadDay(when) {
  let d;
  try {
    d = await api("day", { date: when }, false);
  } catch {
    $("#day-title").textContent = fmtDate(when, true);
    $("#day-kpis").innerHTML = `<div class="empty">Ingen målinger den dag</div>`;
    return;
  }
  $("#day-title").textContent = parseIso(d.date).toLocaleDateString("da-DK", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  for (const [id, target] of [["#day-prev", d.prev], ["#day-next", d.next]]) {
    $(id).href = target ? dayLink(target) : "#";
    $(id).classList.toggle("off", !target);
  }
  const s = d.summary;
  $("#day-kpis").innerHTML = [
    ["Middel", deg(s.tmean)], ["Højeste", deg(s.tmax)], ["Laveste", deg(s.tmin)], ["Nedbør", mm(s.rain)],
  ].map(([l, v]) => `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div></div>`).join("");

  const start = parseIso(d.date).getTime();
  const at = (h) => start + h * 3600e3;
  const opt = baseOption();
  opt.xAxis = { type: "time", min: start, max: start + 86400e3, axisLine: { lineStyle: { color: css("--line") } },
    axisLabel: { formatter: "{HH}:{mm}" }, splitLine: { show: false } };
  opt.yAxis = [
    { type: "value", scale: true, axisLabel: { formatter: "{value}°" }, splitLine: { lineStyle: { color: css("--line") } } },
    { type: "value", min: 0, axisLabel: { formatter: "{value} mm" }, splitLine: { show: false } },
  ];
  opt.grid.right = 54;
  opt.tooltip.valueFormatter = (v) => (v == null ? "–" : fmt(v));
  const line = d.samples.length > 3 ? d.samples : d.temp_mean.map((v, h) => [at(h + 0.5), v]);
  opt.series = [
    { name: "Temperatur", type: "line", data: line, symbol: "none", smooth: 0.2, step: false,
      lineStyle: { width: 2, color: css("--warm") }, itemStyle: { color: css("--warm") } },
    { name: "Nedbør", type: "bar", yAxisIndex: 1, data: d.rain.map((v, h) => [at(h + 0.5), v || null]), barMaxWidth: 18,
      itemStyle: { color: css("--rain"), borderRadius: [3, 3, 0, 0] } },
  ];
  chart("day-chart").setOption(opt, true);

  $("#day-same-card").hidden = !d.same_day.length;
  $("#day-same").innerHTML = `<tr><th>Dato</th><th>Middel</th><th>Højeste</th><th>Laveste</th><th>Nedbør</th></tr>` +
    d.same_day.map((x) => `<tr><td><a href="${dayLink(x.date)}">${fmtDate(x.date, true)}</a></td><td>${cellTemp(x.tmean)}</td>
      <td>${cellTemp(x.tmax)}</td><td>${cellTemp(x.tmin)}</td><td>${mm(x.rain)}</td></tr>`).join("");
}

// --- routing & refresh -------------------------------------------------------------------------------

function route() {
  const hash = location.hash.replace(/^#\/?/, "");
  const [view, arg] = hash.split("/");
  const name = view === "years" ? "years" : view === "wrapped" ? "wrapped" : view === "day" && arg ? "day" : "dashboard";
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== `view-${name}`));
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.view === name));
  $("#range").hidden = name !== "dashboard";
  $("#export").hidden = name !== "dashboard";
  return { name, arg };
}

async function load() {
  const { name, arg } = route();
  try {
    if (name === "years") await loadYears();
    else if (name === "wrapped") await loadWrapped(arg);
    else if (name === "day") await loadDay(arg);
    else await loadDashboard();
  } catch (e) {
    console.error(e);
  }
  Object.values(charts).forEach((c) => !c.isDisposed() && c.resize());
}

async function loadMeta() {
  state.meta = await api("meta", {}, false);
  const c = state.meta.collector;
  const el = $("#status");
  const stale = c.last_update && Date.now() / 1000 - c.last_update > 3 * 3600;
  el.className = `status ${!c.enabled ? "" : c.connected && !stale ? "ok" : "err"}`;
  el.title = !c.enabled ? "Ingen forbindelse til Home Assistant sat op – viser gemte data"
    : c.last_error ? `Fejl: ${c.last_error}`
    : c.syncing ? "Henter historik fra Home Assistant…"
    : c.connected ? `Forbundet til Home Assistant${c.last_update ? ` · seneste ændring ${new Date(c.last_update * 1000).toLocaleTimeString("da-DK")}` : ""}`
    : "Forbinder…";
}

async function refresh() {
  try {
    const [{ marker }, n] = await Promise.all([api("latest", {}, false), api("now", {}, false)]);
    renderNow(n);
    await loadMeta();
    if (state.marker !== null && marker !== state.marker && !location.hash.startsWith("#/day")) {
      state.quiet = true;
      await load();
      state.quiet = false;
    }
    state.marker = marker;
  } catch (e) {
    console.error(e);
  }
}

function init() {
  try { state.range = localStorage.getItem("weather-range") || state.range; } catch {}
  document.querySelectorAll("#range button").forEach((b) => {
    b.classList.toggle("on", b.dataset.range === state.range);
    b.onclick = () => {
      state.range = b.dataset.range;
      state.bucket = null;
      try { localStorage.setItem("weather-range", state.range); } catch {}
      document.querySelectorAll("#range button").forEach((x) => x.classList.toggle("on", x === b));
      load();
    };
  });
  document.querySelectorAll("#bucket button").forEach((b) => (b.onclick = () => { state.bucket = b.dataset.bucket; load(); }));
  document.querySelectorAll("#cal-kind button").forEach((b) => (b.onclick = () => {
    state.calKind = b.dataset.kind;
    document.querySelectorAll("#cal-kind button").forEach((x) => x.classList.toggle("on", x === b));
    loadCalendar();
  }));
  $("#cal-year").onchange = (e) => { state.calYear = Number(e.target.value); loadCalendar(); };
  window.addEventListener("hashchange", () => { load(); window.scrollTo(0, 0); });
  window.addEventListener("resize", () => Object.values(charts).forEach((c) => !c.isDisposed() && c.resize()));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => load());

  loadMeta().then(() => Promise.all([load(), refresh()]));
  setInterval(refresh, 30000);
}

init();
