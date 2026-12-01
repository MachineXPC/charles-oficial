// Painel "Internet": diagnóstico agora, testes (roteador / lá fora / DNS) e latência do dia.
// A janela de detalhes mostra quando a internet caiu (linha do tempo) e a latência no período.
import { api } from "../api.js";
import { lineChart } from "../charts.js";
import { $, h, svg } from "../dom.js";

const LEVEL = { ok: "status-ok", warning: "status-warning", critical: "status-critical", unknown: "status-unknown" };
const SLOW_MS = 150; // mesmo limite do alerta InternetSlow e do diagnóstico do Core
const nf = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });
const when = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const hhmm = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit" });

let hours = 24;
let lastDetail = null;

export const ms = (v) => (v == null ? "—" : `${v < 10 ? nf.format(v) : Math.round(v)} ms`);

// 99,96% não pode virar "100%": arredonda para BAIXO, senão uma queda some do resumo.
export function availability(v) {
  if (v == null) return "sem dados";
  return `${nf.format(Math.floor(v * 10) / 10)}%`;
}

export function outagesText(u) {
  if (u.availability_pct == null) return "sem dados";
  if (!u.outage_count) return "sem quedas";
  const n = u.outage_count === 1 ? "1 queda" : `${u.outage_count} quedas`;
  return `${n} · ${u.down_minutes} min fora`;
}

function statusLine(data) {
  return [
    h("span", { class: `tag ${LEVEL[data.level] ?? LEVEL.unknown}`, text: data.title }),
    h("span", { class: "inet__detail", text: data.detail }),
  ];
}

// Três grupos que respondem "onde está o problema?": dentro de casa, lá fora ou só nomes (DNS).
const GROUPS = [
  { label: "Roteador", test: (p) => p.kind === "lan" && p.method === "icmp", value: (ps) => ms(ps[0].latency_ms) },
  { label: "Lá fora", test: (p) => p.kind === "internet" && p.method !== "dns", value: (_, data) => ms(data.latency_ms) },
  { label: "DNS", test: (p) => p.method === "dns", value: (ps) => `${ps.filter((p) => p.up).length}/${ps.length} ok` },
];

function groupItem(group, probes, data) {
  const up = probes.filter((p) => p.up);
  const dots = probes.map((p) =>
    h("span", {
      class: `dot${p.up ? "" : " dot--down"}`,
      title: `${p.name} (${p.method_label}): ${p.up ? ms(p.latency_ms) : "falhou"}`,
    }),
  );
  const value = up.length ? group.value(up, data) : "falhou";
  return h(
    "li",
    {
      class: "inet__group",
      "aria-label": `${group.label}: ${up.length} de ${probes.length} testes respondendo${up.length ? `, ${value}` : ""}`,
    },
    h("b", { text: group.label }),
    h("span", { class: "inet__dots", "aria-hidden": "true" }, ...dots),
    h("span", { class: "inet__value", text: value }),
  );
}

function drawSpark(svgEl, points) {
  const width = svgEl.clientWidth || 300;
  const height = 26;
  svgEl.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svgEl.setAttribute("preserveAspectRatio", "none");
  const values = points.map((p) => p[1]);
  if (values.length < 3) {
    svgEl.replaceChildren();
    return;
  }
  // Escala mínima de 60 ms: uma linha quase reta não deve parecer uma montanha.
  const top = Math.max(60, ...values);
  const step = (width - 8) / (values.length - 1);
  const y = (v) => height - 4 - (v / top) * (height - 8);
  const pts = values.map((v, i) => `${(4 + i * step).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const min = Math.min(...values);
  const max = Math.max(...values);
  const label = `Latência nas últimas 24 horas: mínima ${ms(min)}, máxima ${ms(max)}`;
  svgEl.setAttribute("aria-label", label);
  svgEl.replaceChildren(
    svg("title", {}, label),
    svg("polyline", { class: "spark__line", points: pts }),
    svg("circle", { class: "spark__dot", cx: (width - 4).toFixed(1), cy: y(values[values.length - 1]).toFixed(1), r: 4 }),
  );
}

export function renderInternet(data) {
  $("internet-status").replaceChildren(...statusLine(data));
  const u = data.uptime;
  const quedas = u.availability_pct == null || !u.outage_count ? "" : ` · ${u.outage_count === 1 ? "1 queda" : `${u.outage_count} quedas`}`;
  $("internet-meta").textContent = `hoje ${availability(u.availability_pct)}${quedas}`;
  const groups = GROUPS.map((g) => [g, data.probes.filter(g.test)])
    .filter(([, probes]) => probes.length)
    .map(([g, probes]) => groupItem(g, probes, data));
  $("internet-probes").replaceChildren(
    ...(groups.length ? groups : [h("li", { class: "empty", text: "Nenhum teste ainda." })]),
  );
  drawSpark($("internet-spark"), data.latency);
  if ($("net-dialog").open && hours === data.hours) fillDetail(data);
}

// ------------------------------------------------------------------ janela de detalhes
export function bindInternet() {
  $("internet-open").addEventListener("click", () => {
    $("net-dialog").showModal();
    load();
  });
  $("net-close").addEventListener("click", () => $("net-dialog").close());
  for (const button of document.querySelectorAll("#net-range .chip")) {
    button.addEventListener("click", () => {
      hours = Number(button.dataset.hours);
      load();
    });
  }
  new ResizeObserver(() => lastDetail && $("net-dialog").open && fillDetail(lastDetail)).observe($("chart-latency"));
}

async function load() {
  for (const button of document.querySelectorAll("#net-range .chip")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.hours) === hours));
  }
  $("net-msg").textContent = "Carregando…";
  try {
    fillDetail(await api(`/api/v1/internet?hours=${hours}`));
    $("net-msg").textContent = "";
  } catch (err) {
    $("net-msg").textContent = err.message;
  }
}

function stat(label, value, cls = "") {
  return h("div", { class: `inet__stat ${cls}` }, h("span", { class: "inet__stat-label", text: label }), h("b", { text: value }));
}

function fillDetail(data) {
  lastDetail = data;
  const u = data.uptime;
  const period = data.hours <= 24 ? "24 h" : "7 dias";
  $("net-summary").replaceChildren(
    h("div", { class: "inet__status" }, ...statusLine(data)),
    h(
      "div",
      { class: "inet__stats" },
      stat(`No ar (${period})`, availability(u.availability_pct)),
      stat("Quedas", u.availability_pct == null ? "—" : String(u.outage_count)),
      stat("Tempo fora", u.availability_pct == null ? "—" : `${u.down_minutes} min`),
      stat("Latência agora", ms(data.latency_ms)),
      stat("Perda (10 min)", data.loss_pct == null ? "—" : `${Math.round(data.loss_pct)}%`),
    ),
  );
  timeline(data);
  lineChart($("chart-latency"), {
    title: "Latência média até a internet",
    hours: data.hours,
    format: ms,
    tickFormat: (v) => `${Math.round(v)}`,
    threshold: { value: SLOW_MS, label: "lenta" },
    series: [{ name: "Latência", color: getComputedStyle(document.documentElement).getPropertyValue("--accent").trim(), points: data.latency }],
  });
  const outages = u.outages.slice(0, 8).map((o) => {
    const start = new Date(o.start);
    const end = o.end ? hhmm.format(new Date(o.end)) : "agora";
    return h(
      "li",
      {},
      h("span", { class: "list__main" }, h("b", { text: when.format(start) }), ` → ${end}`),
      h("span", { class: "list__time", text: o.end ? `${o.minutes} min` : "em andamento" }),
    );
  });
  $("net-outages").replaceChildren(
    ...(outages.length
      ? outages
      : [h("li", { class: "empty", text: u.availability_pct == null ? "Sem dados no período." : "Nenhuma queda no período." })]),
  );
  $("net-probes").replaceChildren(
    ...data.probes.map((p) =>
      h(
        "tr",
        {},
        h("td", {}, h("b", { text: p.name }), h("br"), h("span", { class: "muted", text: p.target })),
        h("td", { text: `${p.method_label} · ${p.kind === "lan" ? "casa" : "lá fora"}` }),
        h("td", {}, h("span", { class: `tag ${p.up ? "status-ok" : "status-critical"}`, text: p.up ? "OK" : "Falhou" })),
        h("td", { class: "num", text: p.up ? ms(p.latency_ms) : "—" }),
        h("td", { class: "num", text: p.loss_pct == null ? "—" : `${Math.round(p.loss_pct)}%` }),
      ),
    ),
  );
}

// Faixa do período inteiro; cada queda vira um trecho vermelho na posição em que aconteceu.
function timeline(data) {
  const box = $("net-timeline");
  const end = new Date(data.measured_at).getTime();
  const start = end - data.hours * 3600 * 1000;
  const span = end - start;
  const marks = data.uptime.outages.map((o) => {
    const a = Math.max(start, new Date(o.start).getTime());
    const b = o.end ? new Date(o.end).getTime() : end;
    const left = ((a - start) / span) * 100;
    const width = Math.max(0.4, ((b - a) / span) * 100); // quedas curtas ainda ficam visíveis
    return h("i", {
      class: "timeline__out",
      vars: { "--left": `${left.toFixed(2)}%`, "--width": `${width.toFixed(2)}%` },
      title: `${when.format(new Date(o.start))} — ${o.end ? `${o.minutes} min` : "em andamento"}`,
    });
  });
  const labels = [0, 0.5, 1].map((f) => {
    const d = new Date(start + span * f);
    return h("span", { text: f === 1 ? "agora" : data.hours > 24 ? when.format(d) : hhmm.format(d) });
  });
  const none = data.uptime.availability_pct == null;
  box.setAttribute("role", "img");
  box.setAttribute(
    "aria-label",
    none ? "Sem dados no período" : `${outagesText(data.uptime)} no período. A lista ao lado tem os horários.`,
  );
  box.classList.toggle("timeline--empty", none);
  box.replaceChildren(h("div", { class: "timeline__bar" }, ...marks), h("div", { class: "timeline__labels" }, ...labels));
}
