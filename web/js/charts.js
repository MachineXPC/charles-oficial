// Gráfico de linha em SVG, sem bibliotecas: grade discreta, uma escala, cursor com dica,
// teclado (setas) e limite de alerta tracejado. Os valores também ficam na tabela da janela.
import { h, svg } from "./dom.js";

const M = { left: 46, right: 14, top: 12, bottom: 24 };

function niceMax(value) {
  if (value <= 0) return 1;
  const exp = 10 ** Math.floor(Math.log10(value));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * exp >= value) return m * exp;
  return 10 * exp;
}

function timeLabel(ts, spanHours) {
  const d = new Date(ts * 1000);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  if (spanHours > 48) return `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`;
  return `${hh}:${mm}`;
}

/**
 * @param {HTMLElement} host
 * @param {{series: {name: string, color: string, points: [number, number][]}[], format: (v:number)=>string,
 *          yMax?: number, threshold?: {value: number, label: string}, hours: number, title: string}} opts
 */
export function lineChart(host, opts) {
  const { series, format, threshold, hours, title } = opts;
  const tick = opts.tickFormat ?? format; // rótulo curto no eixo; valor completo na dica
  const width = Math.max(260, host.clientWidth || 520);
  const height = 150;
  const plotW = width - M.left - M.right;
  const plotH = height - M.top - M.bottom;

  const all = series.flatMap((s) => s.points);
  if (!all.length) {
    host.replaceChildren(h("p", { class: "empty chart__empty", text: "Sem dados neste período." }));
    return;
  }
  const t0 = Math.min(...all.map((p) => p[0]));
  const t1 = Math.max(...all.map((p) => p[0]));
  const vMax = Math.max(...all.map((p) => p[1]), threshold ? threshold.value * 1.05 : 0);
  const unit = opts.niceUnit ?? 1; // arredonda na unidade exibida (ex.: KiB) para ticks "redondos"
  const yMax = opts.yMax ?? niceMax((vMax * 1.1) / unit) * unit;
  const x = (t) => M.left + (t1 === t0 ? plotW : ((t - t0) / (t1 - t0)) * plotW);
  const y = (v) => M.top + plotH - (Math.min(v, yMax) / yMax) * plotH;

  const chart = svg("svg", {
    class: "chart",
    viewBox: `0 0 ${width} ${height}`,
    width,
    height,
    role: "img",
    tabindex: "0",
    "aria-label": `${title}: gráfico das últimas ${hours} horas. Use as setas para percorrer os valores.`,
  });

  for (let i = 0; i <= 4; i++) {
    const v = (yMax / 4) * i;
    chart.append(
      svg("line", { class: "chart__grid", x1: M.left, x2: width - M.right, y1: y(v), y2: y(v) }),
      svg("text", { class: "chart__tick", x: M.left - 6, y: y(v) + 4, "text-anchor": "end" }, tick(v)),
    );
  }
  for (let i = 0; i <= 4; i++) {
    const t = t0 + ((t1 - t0) / 4) * i;
    chart.append(
      svg("text", { class: "chart__tick", x: x(t), y: height - 6, "text-anchor": i === 0 ? "start" : i === 4 ? "end" : "middle" }, timeLabel(t, hours)),
    );
  }
  if (threshold && threshold.value < yMax) {
    chart.append(
      svg("line", { class: "chart__threshold", x1: M.left, x2: width - M.right, y1: y(threshold.value), y2: y(threshold.value) }),
      svg("text", { class: "chart__tick", x: width - M.right, y: y(threshold.value) - 4, "text-anchor": "end" }, threshold.label),
    );
  }
  for (const s of series) {
    const pts = s.points.map((p) => `${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ");
    chart.append(svg("polyline", { class: "chart__line", points: pts, stroke: s.color }));
  }

  // ---- cursor + dica (mouse, toque e teclado)
  const cursor = svg("line", { class: "chart__cursor", y1: M.top, y2: M.top + plotH, visibility: "hidden" });
  const dots = series.map((s) => svg("circle", { class: "chart__dot", r: 4, fill: s.color, visibility: "hidden" }));
  const hit = svg("rect", { class: "chart__hit", x: M.left, y: M.top, width: plotW, height: plotH });
  chart.append(cursor, ...dots, hit);
  const tip = h("div", { class: "tooltip chart__tip", hidden: true });
  const ref = series[0].points;
  let index = -1;

  const showAt = (i) => {
    index = Math.max(0, Math.min(ref.length - 1, i));
    const t = ref[index][0];
    cursor.setAttribute("x1", x(t));
    cursor.setAttribute("x2", x(t));
    cursor.setAttribute("visibility", "visible");
    const lines = [h("b", { text: new Date(t * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) })];
    series.forEach((s, k) => {
      const p = s.points[Math.min(index, s.points.length - 1)];
      if (!p) return;
      dots[k].setAttribute("cx", x(p[0]));
      dots[k].setAttribute("cy", y(p[1]));
      dots[k].setAttribute("visibility", "visible");
      lines.push(h("div", {}, h("span", { class: "key", vars: { "--key": s.color } }), ` ${s.name}: ${format(p[1])}`));
    });
    tip.replaceChildren(...lines);
    tip.hidden = false;
    const left = (x(t) / width) * host.clientWidth;
    tip.style.setProperty("left", `${Math.min(left + 12, host.clientWidth - 170)}px`);
    tip.style.setProperty("top", "4px");
  };
  const hide = () => {
    cursor.setAttribute("visibility", "hidden");
    dots.forEach((d) => d.setAttribute("visibility", "hidden"));
    tip.hidden = true;
  };
  const nearest = (clientX) => {
    const rect = chart.getBoundingClientRect();
    const tx = t0 + (((clientX - rect.left) * (width / rect.width) - M.left) / plotW) * (t1 - t0);
    let best = 0;
    for (let i = 1; i < ref.length; i++) if (Math.abs(ref[i][0] - tx) < Math.abs(ref[best][0] - tx)) best = i;
    return best;
  };
  hit.addEventListener("pointermove", (e) => showAt(nearest(e.clientX)));
  hit.addEventListener("pointerdown", (e) => showAt(nearest(e.clientX)));
  chart.addEventListener("pointerleave", hide);
  chart.addEventListener("blur", hide);
  chart.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, Home: -1e9, End: 1e9 }[e.key];
    if (step === undefined) return;
    e.preventDefault();
    showAt(index < 0 ? ref.length - 1 : index + step);
  });

  host.replaceChildren(chart, tip);
}
