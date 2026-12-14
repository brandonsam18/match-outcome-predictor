// Small, dependency-free SVG chart helpers.
// Text from data is always inserted with textContent, never innerHTML.

const SVG_NS = "http://www.w3.org/2000/svg";

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") {
      for (const [prop, val] of Object.entries(v)) {
        if (prop.startsWith("--")) el.style.setProperty(prop, val);
        else el.style[prop] = val;
      }
    }
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "text") el.textContent = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function s(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c) el.append(c);
  return el;
}

export const pct = (v, d = 0) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);
const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

// ------------------------------------------------------------------ tooltip

const tip = () => document.getElementById("tooltip");

export function showTip(evt, title, rows) {
  const t = tip();
  t.replaceChildren(
    title ? h("div", { class: "tt-title", text: title }) : null,
    ...rows.map((r) =>
      h("div", { class: "tt-row" },
        h("span", { class: "tt-key" }, r.color ? h("i", { style: { background: r.color } }) : null, r.label),
        h("span", { class: "tt-val", text: r.value }),
      ),
    ),
  );
  t.hidden = false;
  let x, y;
  if (evt.clientX != null && evt.type !== "focus") {
    x = evt.clientX; y = evt.clientY;
  } else {
    const r = evt.target.getBoundingClientRect();
    x = r.left + r.width / 2; y = r.top;
  }
  const w = t.offsetWidth, ht = t.offsetHeight;
  let left = x + 14, top = y - ht - 12;
  if (left + w > innerWidth - 8) left = x - w - 14;
  if (top < 8) top = y + 16;
  t.style.left = `${Math.max(8, left)}px`;
  t.style.top = `${top}px`;
}
export const hideTip = () => { tip().hidden = true; };

// Attach hover + keyboard tooltip to an element.
export function withTip(el, title, rows) {
  el.setAttribute("tabindex", "0");
  const show = (e) => showTip(e, typeof title === "function" ? title() : title, typeof rows === "function" ? rows() : rows);
  el.addEventListener("pointermove", show);
  el.addEventListener("focus", show);
  el.addEventListener("pointerleave", hideTip);
  el.addEventListener("blur", hideTip);
  return el;
}

// ------------------------------------------------------------------ scales

function linear([d0, d1], [r0, r1]) {
  const f = (v) => r0 + ((v - d0) / (d1 - d0 || 1)) * (r1 - r0);
  f.domain = [d0, d1];
  return f;
}

function niceTicks(min, max, count = 5) {
  const span = max - min;
  const step0 = span / count;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) || mag * 10;
  const ticks = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) ticks.push(+v.toFixed(10));
  return ticks;
}

// Re-render a chart when its container changes width.
function responsive(container, draw) {
  let last = 0;
  const run = () => {
    const w = Math.round(container.clientWidth);
    if (w && w !== last) { last = w; draw(w); }
  };
  new ResizeObserver(run).observe(container);
  run();
}

// ------------------------------------------------------------------ outcome bar

const OUTCOMES = [
  { key: "h", label: "Home win", color: "--home" },
  { key: "d", label: "Draw", color: "--draw" },
  { key: "a", label: "Away win", color: "--away" },
];

export function outcomeBar(p, { home, away, size = "", minLabel = 0.12 } = {}) {
  const names = [home ? `${home} win` : "Home win", "Draw", away ? `${away} win` : "Away win"];
  const bar = h("div", {
    class: `obar ${size}`,
    role: "img",
    "aria-label": names.map((n, i) => `${n} ${pct(p[i])}`).join(", "),
  });
  OUTCOMES.forEach((o, i) => {
    if (p[i] <= 0) return;
    const seg = h("div", { class: o.key, style: { flex: `${p[i]} 1 0` } },
      size === "thin" || p[i] < minLabel ? null : pct(p[i]));
    withTip(seg, null, [{ label: names[i], value: pct(p[i], 1), color: `var(${o.color})` }]);
    if (size === "thin") seg.removeAttribute("tabindex");
    bar.append(seg);
  });
  return bar;
}

export function outcomeLegend(home, away) {
  return h("div", { class: "legend" },
    h("span", {}, h("i", { style: { background: "var(--home)" } }), home ? `${home} win` : "Home win"),
    h("span", {}, h("i", { style: { background: "var(--draw)" } }), "Draw"),
    h("span", {}, h("i", { style: { background: "var(--away)" } }), away ? `${away} win` : "Away win"),
  );
}

// ------------------------------------------------------------------ table view

export function tableView(columns, rows, label = "Show data table") {
  const wrap = h("div");
  const table = h("div", { class: "sr-table table-wrap", hidden: true },
    h("table", { class: "data" },
      h("thead", {}, h("tr", {}, columns.map((c) => h("th", { class: c.num ? "num" : "", text: c.label })))),
      h("tbody", {}, rows.map((r) => h("tr", {}, columns.map((c) => h("td", { class: c.num ? "num" : "", text: c.format ? c.format(r[c.key], r) : r[c.key] }))))),
    ),
  );
  const btn = h("button", { class: "table-toggle", type: "button", "aria-expanded": "false", text: label });
  btn.addEventListener("click", () => {
    table.hidden = !table.hidden;
    btn.setAttribute("aria-expanded", String(!table.hidden));
    btn.textContent = table.hidden ? label : "Hide data table";
  });
  wrap.append(btn, table);
  return wrap;
}

// ------------------------------------------------------------------ line chart

/**
 * series: [{ label, color (css var), values: [{x, y}], dashed }]
 * opts: { xLabel, yFormat, yMin, yMax, height, xTickFormat, refs: [{y, label}], tooltipTitle }
 */
export function lineChart(container, series, opts = {}) {
  const height = opts.height || 280;
  const fmt = opts.yFormat || ((v) => pct(v));
  responsive(container, (width) => {
    const m = { top: 16, right: series.length <= 4 && !opts.noEndLabels ? 96 : 16, bottom: 36, left: 44 };
    const xs = series.flatMap((s) => s.values.map((v) => v.x));
    const ys = series.flatMap((s) => s.values.map((v) => v.y)).concat((opts.refs || []).map((r) => r.y));
    const xMin = Math.min(...xs), xMax = Math.max(...xs);
    let yMin = opts.yMin ?? Math.min(...ys), yMax = opts.yMax ?? Math.max(...ys);
    const pad = (yMax - yMin) * 0.08 || 0.05;
    if (opts.yMin == null) yMin -= pad;
    if (opts.yMax == null) yMax += pad;
    const x = linear([xMin, xMax], [m.left, width - m.right]);
    const y = linear([yMin, yMax], [height - m.bottom, m.top]);
    const ticks = niceTicks(yMin, yMax, 5);
    const xticks = niceTicks(xMin, xMax, Math.max(2, Math.floor(width / 70))).filter((v) => Number.isInteger(v));

    const svg = s("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": opts.ariaLabel || "Line chart" });
    svg.append(s("g", { class: "grid" }, ticks.map((t) => s("line", { x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }))));
    svg.append(s("g", { class: "tick" },
      ticks.map((t) => s("text", { x: m.left - 8, y: y(t) + 4, "text-anchor": "end", text: fmt(t) })),
      xticks.map((t) => s("text", { x: x(t), y: height - m.bottom + 18, "text-anchor": "middle", text: opts.xTickFormat ? opts.xTickFormat(t) : t })),
    ));
    svg.append(s("line", { class: "axis-line", x1: m.left, x2: width - m.right, y1: height - m.bottom, y2: height - m.bottom }));
    if (opts.xLabel) svg.append(s("text", { x: (m.left + width - m.right) / 2, y: height - 2, "text-anchor": "middle", text: opts.xLabel }));

    for (const r of opts.refs || []) {
      svg.append(s("line", { class: "ref", x1: m.left, x2: width - m.right, y1: y(r.y), y2: y(r.y) }));
      svg.append(s("text", { x: width - m.right + 6, y: y(r.y) + 4, text: `${r.label} ${fmt(r.y)}` }));
    }

    for (const ser of series) {
      const d = ser.values.map((v, i) => `${i ? "L" : "M"}${x(v.x).toFixed(1)},${y(v.y).toFixed(1)}`).join("");
      svg.append(s("path", { class: "series-line", d, stroke: `var(${ser.color})`, "stroke-dasharray": ser.dashed ? "5 4" : null }));
      const last = ser.values[ser.values.length - 1];
      svg.append(s("circle", { class: "dot", cx: x(last.x), cy: y(last.y), r: 4, fill: `var(${ser.color})` }));
    }

    // End labels, nudged apart; dropped in favour of the legend if they'd collide badly.
    if (m.right > 16) {
      const ends = series.map((ser) => ({ ser, v: ser.values[ser.values.length - 1] }))
        .map((e) => ({ ...e, ty: y(e.v.y) })).sort((a, b) => a.ty - b.ty);
      for (let i = 1; i < ends.length; i++) if (ends[i].ty - ends[i - 1].ty < 15) ends[i].ty = ends[i - 1].ty + 15;
      for (const e of ends) {
        if (Math.abs(e.ty - y(e.v.y)) > 2) svg.append(s("line", { x1: x(e.v.x) + 6, x2: x(e.v.x) + 12, y1: y(e.v.y), y2: e.ty - 4, stroke: "var(--axis)" }));
        svg.append(s("text", { class: "end-label", x: x(e.v.x) + 14, y: e.ty, text: `${e.ser.short || e.ser.label} ${fmt(e.v.y)}` }));
      }
    }

    // Crosshair + tooltip snapping to the nearest x.
    const allX = [...new Set(xs)].sort((a, b) => a - b);
    const cross = s("line", { class: "crosshair", y1: m.top, y2: height - m.bottom, visibility: "hidden" });
    const hover = s("g", {});
    svg.append(cross, hover);
    const hit = s("rect", { class: "hit", x: m.left, y: m.top, width: width - m.left - m.right, height: height - m.top - m.bottom, tabindex: 0 });
    let focusIdx = allX.length - 1;
    const place = (xv, evt) => {
      cross.setAttribute("x1", x(xv)); cross.setAttribute("x2", x(xv)); cross.setAttribute("visibility", "visible");
      hover.replaceChildren();
      const rows = [];
      for (const ser of series) {
        const v = ser.values.find((p) => p.x === xv);
        if (!v) continue;
        hover.append(s("circle", { class: "dot", cx: x(xv), cy: y(v.y), r: 4, fill: `var(${ser.color})` }));
        rows.push({ label: ser.label, value: fmt(v.y), color: `var(${ser.color})`, y: v.y });
      }
      rows.sort((a, b) => b.y - a.y);
      showTip(evt, opts.tooltipTitle ? opts.tooltipTitle(xv) : `${opts.xLabel || "x"} ${xv}`, rows);
    };
    hit.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect();
      const px = ((e.clientX - r.left) / r.width) * width;
      const xv = allX.reduce((best, v) => (Math.abs(x(v) - px) < Math.abs(x(best) - px) ? v : best), allX[0]);
      place(xv, e);
    });
    hit.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      focusIdx = Math.max(0, Math.min(allX.length - 1, focusIdx + (e.key === "ArrowRight" ? 1 : -1)));
      const r = svg.getBoundingClientRect();
      place(allX[focusIdx], { clientX: r.left + (x(allX[focusIdx]) / width) * r.width, clientY: r.top + 20, type: "key" });
      e.preventDefault();
    });
    const clear = () => { cross.setAttribute("visibility", "hidden"); hover.replaceChildren(); hideTip(); };
    hit.addEventListener("pointerleave", clear);
    hit.addEventListener("blur", clear);
    svg.append(hit);
    container.replaceChildren(svg);
  });
}

// ------------------------------------------------------------------ grouped columns

/** groups: [{label, values: {key: number}}]; keys: [{key, label, color}] */
export function groupedColumns(container, groups, keys, opts = {}) {
  const height = opts.height || 260;
  const fmt = opts.yFormat || ((v) => pct(v));
  responsive(container, (width) => {
    const m = { top: 22, right: 8, bottom: 30, left: 44 };
    const vals = groups.flatMap((g) => keys.map((k) => g.values[k.key])).filter((v) => v != null);
    const yMin = opts.yMin ?? 0, yMax = opts.yMax ?? Math.max(...vals) * 1.08;
    const y = linear([yMin, yMax], [height - m.bottom, m.top]);
    const band = (width - m.left - m.right) / groups.length;
    const barW = Math.min(24, (band * 0.7) / keys.length - 2);
    const svg = s("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": opts.ariaLabel || "Column chart" });
    const ticks = niceTicks(yMin, yMax, 4);
    svg.append(s("g", { class: "grid" }, ticks.map((t) => s("line", { x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }))));
    svg.append(s("g", { class: "tick" }, ticks.map((t) => s("text", { x: m.left - 8, y: y(t) + 4, "text-anchor": "end", text: fmt(t) }))));
    groups.forEach((g, gi) => {
      const cx = m.left + band * gi + band / 2;
      const total = keys.length * barW + (keys.length - 1) * 2;
      keys.forEach((k, ki) => {
        const v = g.values[k.key];
        if (v == null) return;
        const bx = cx - total / 2 + ki * (barW + 2);
        const by = y(v), bh = y(yMin) - by;
        const r = Math.min(4, barW / 2, bh);
        const d = `M${bx},${by + bh}V${by + r}Q${bx},${by} ${bx + r},${by}H${bx + barW - r}Q${bx + barW},${by} ${bx + barW},${by + r}V${by + bh}Z`;
        const bar = s("path", { class: "bar", d, fill: `var(${k.color})` });
        bar.addEventListener("pointermove", (e) => showTip(e, g.label, keys.map((kk) => ({ label: kk.label, value: fmt(g.values[kk.key]), color: `var(${kk.color})` }))));
        bar.addEventListener("pointerleave", hideTip);
        svg.append(bar);
      });
      svg.append(s("text", { x: cx, y: height - m.bottom + 18, "text-anchor": "middle", text: g.label }));
    });
    svg.append(s("line", { class: "axis-line", x1: m.left, x2: width - m.right, y1: y(yMin), y2: y(yMin) }));
    container.replaceChildren(svg);
  });
}

// ------------------------------------------------------------------ horizontal bars

/** rows: [{label, value}] — one series, one colour. */
export function horizontalBars(container, rows, opts = {}) {
  const fmt = opts.format || ((v) => pct(v, 1));
  const rowH = 30;
  responsive(container, (width) => {
    const labelW = Math.min(230, width * 0.45);
    const height = rows.length * rowH + 6;
    const max = Math.max(...rows.map((r) => r.value));
    const x = linear([0, max * 1.12], [labelW, width - 8]);
    const svg = s("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": opts.ariaLabel || "Bar chart" });
    rows.forEach((r, i) => {
      const y0 = i * rowH + 6, bh = 14, by = y0 + (rowH - bh) / 2 - 3;
      const w = Math.max(2, x(r.value) - labelW);
      const rr = Math.min(4, w);
      svg.append(s("text", { x: labelW - 10, y: by + bh - 3, "text-anchor": "end", text: r.label }));
      const d = `M${labelW},${by}H${labelW + w - rr}Q${labelW + w},${by} ${labelW + w},${by + rr}V${by + bh - rr}Q${labelW + w},${by + bh} ${labelW + w - rr},${by + bh}H${labelW}Z`;
      const bar = s("path", { class: "bar", d, fill: `var(${opts.color || "--s1"})` });
      bar.addEventListener("pointermove", (e) => showTip(e, r.label, [{ label: opts.valueLabel || "Value", value: fmt(r.value) }]));
      bar.addEventListener("pointerleave", hideTip);
      svg.append(bar, s("text", { x: labelW + w + 6, y: by + bh - 3, text: fmt(r.value) }));
    });
    svg.append(s("line", { class: "axis-line", x1: labelW, x2: labelW, y1: 0, y2: height }));
    container.replaceChildren(svg);
  });
}

// ------------------------------------------------------------------ calibration

/** points: [{predicted, actual, n}] — a reliability diagram with the y=x reference. */
export function calibrationChart(container, points, opts = {}) {
  const height = opts.height || 300;
  responsive(container, (width) => {
    const size = Math.min(width, 520);
    const m = { top: 14, right: 18, bottom: 40, left: 62 };
    const w = size, ht = height;
    const top = Math.max(0.8, Math.ceil(Math.max(...points.flatMap((p) => [p.predicted, p.actual])) * 10) / 10);
    const x = linear([0, top], [m.left, w - m.right]);
    const y = linear([0, top], [ht - m.bottom, m.top]);
    const svg = s("svg", { viewBox: `0 0 ${w} ${ht}`, role: "img", "aria-label": "Calibration chart", style: `max-width:${w}px` });
    const ticks = [0, 0.2, 0.4, 0.6, 0.8, 1].filter((v) => v <= top + 1e-9);
    svg.append(s("g", { class: "grid" },
      ticks.map((t) => s("line", { x1: m.left, x2: w - m.right, y1: y(t), y2: y(t) })),
    ));
    svg.append(s("g", { class: "tick" },
      ticks.map((t) => s("text", { x: m.left - 8, y: y(t) + 4, "text-anchor": "end", text: pct(t) })),
      ticks.map((t) => s("text", { x: x(t), y: ht - m.bottom + 18, "text-anchor": "middle", text: pct(t) })),
    ));
    svg.append(s("line", { class: "axis-line", x1: m.left, x2: w - m.right, y1: y(0), y2: y(0) }));
    svg.append(s("line", { class: "ref", x1: x(0), y1: y(0), x2: x(top), y2: y(top) }));
    svg.append(s("text", { x: x(top * 0.72), y: y(top * 0.86), "text-anchor": "end", text: "Perfect calibration" }));
    svg.append(s("text", { x: (m.left + w - m.right) / 2, y: ht - 4, "text-anchor": "middle", text: "Predicted probability" }));
    svg.append(s("text", { x: 12, y: (m.top + ht - m.bottom) / 2, "text-anchor": "middle", transform: `rotate(-90 12 ${(m.top + ht - m.bottom) / 2})`, text: "How often it happened" }));
    const d = points.map((p, i) => `${i ? "L" : "M"}${x(p.predicted)},${y(p.actual)}`).join("");
    svg.append(s("path", { class: "series-line", d, stroke: "var(--s1)" }));
    for (const p of points) {
      const g = s("g", { tabindex: 0 });
      g.append(s("circle", { cx: x(p.predicted), cy: y(p.actual), r: 12, fill: "transparent" }));
      g.append(s("circle", { class: "dot", cx: x(p.predicted), cy: y(p.actual), r: 4.5, fill: "var(--s1)" }));
      const rows = () => [
        { label: "Predicted", value: pct(p.predicted, 1) },
        { label: "Actual", value: pct(p.actual, 1) },
        { label: "Outcomes", value: p.n.toLocaleString() },
      ];
      g.addEventListener("pointermove", (e) => showTip(e, "Calibration bin", rows()));
      g.addEventListener("focus", (e) => showTip(e, "Calibration bin", rows()));
      g.addEventListener("pointerleave", hideTip);
      g.addEventListener("blur", hideTip);
      svg.append(g);
    }
    container.replaceChildren(svg);
  });
}

// ------------------------------------------------------------------ sparkline

export function sparkline(values, { width = 96, height = 28 } = {}) {
  const min = Math.min(...values), max = Math.max(...values);
  const x = linear([0, values.length - 1], [2, width - 4]);
  const y = linear([min, max], [height - 4, 4]);
  const d = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const last = values[values.length - 1];
  return s("svg", { width, height, viewBox: `0 0 ${width} ${height}`, "aria-hidden": "true", style: "overflow:visible" },
    s("path", { d, fill: "none", stroke: "var(--text-3)", "stroke-width": 1.5, "stroke-linejoin": "round", "stroke-linecap": "round" }),
    s("circle", { cx: x(values.length - 1), cy: y(last), r: 3, fill: "var(--s1)", stroke: "var(--surface)", "stroke-width": 1.5 }),
  );
}

export { cssVar };
