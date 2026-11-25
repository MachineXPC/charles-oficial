// Janela de detalhes de um nó: histórico (CPU, RAM, temperatura, rede) e tabela por período.
import { api } from "../api.js";
import { lineChart } from "../charts.js";
import { $, h } from "../dom.js";
import { bytes, celsius, pct } from "../format.js";

let current = null;
let hours = 24;
let thresholds = null;
let lastData = null;
let afterLoad = () => {};

// Eixo da rede: "195K" cabe na margem; "195,3 KB/s" seria cortado.
const compactRate = (v) => {
  if (v < 1024) return `${Math.round(v)}`;
  if (v < 1024 ** 2) return `${Math.round(v / 1024)}K`;
  return `${(v / 1024 ** 2).toFixed(1).replace(".", ",")}M`;
};

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function setDetailThresholds(t) {
  thresholds = t;
}

export function bindNodeDetail(onLoaded = () => {}) {
  afterLoad = onLoaded;
  $("node-close").addEventListener("click", () => $("node-dialog").close());
  for (const button of document.querySelectorAll("#node-range .chip")) {
    button.addEventListener("click", () => {
      hours = Number(button.dataset.hours);
      load();
    });
  }
  // Redesenha ao mudar o tamanho (o gráfico usa a largura disponível).
  new ResizeObserver(() => lastData && draw(lastData)).observe($("node-charts"));
}

export function openNode(name, label) {
  current = name;
  $("node-dialog-title").textContent = `${label} · histórico`;
  $("node-dialog").showModal();
  load();
}

export function currentNode() {
  return $("node-dialog").open ? current : null;
}

async function load() {
  for (const button of document.querySelectorAll("#node-range .chip")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.hours) === hours));
  }
  $("node-msg").textContent = "Carregando…";
  try {
    const data = await api(`/api/v1/nodes/${encodeURIComponent(current)}/history?hours=${hours}`);
    lastData = data;
    $("node-msg").textContent = "";
    draw(data);
    table(data);
  } catch (err) {
    $("node-msg").textContent = err.message;
  }
  afterLoad(current);
}

function draw(data) {
  const t = thresholds ?? {};
  const accent = css("--accent");
  const s = data.series;
  const span = data.hours;
  lineChart($("chart-cpu"), {
    title: "CPU",
    hours: span,
    yMax: 100,
    format: pct,
    threshold: t.cpu_warning ? { value: t.cpu_warning, label: `atenção ${t.cpu_warning}%` } : undefined,
    series: [{ name: "CPU", color: accent, points: s.cpu }],
  });
  lineChart($("chart-memory"), {
    title: "Memória",
    hours: span,
    yMax: 100,
    format: pct,
    threshold: t.memory_warning ? { value: t.memory_warning, label: `atenção ${t.memory_warning}%` } : undefined,
    series: [{ name: "RAM", color: accent, points: s.memory }],
  });
  lineChart($("chart-temperature"), {
    title: "Temperatura",
    hours: span,
    format: celsius,
    threshold: t.temp_warning ? { value: t.temp_warning, label: `atenção ${t.temp_warning}°C` } : undefined,
    series: [{ name: "Temperatura", color: accent, points: s.temperature }],
  });
  lineChart($("chart-network"), {
    title: "Rede",
    hours: span,
    format: (v) => `${bytes(v)}/s`,
    tickFormat: compactRate,
    niceUnit: 1024,
    series: [
      { name: "Recebido", color: accent, points: s.rx },
      { name: "Enviado", color: css("--series-2"), points: s.tx },
    ],
  });
}

function table(data) {
  // Médias por hora (ou por dia, na janela de 7 dias): a versão em texto dos gráficos.
  const bucket = data.hours > 48 ? 86400 : 3600;
  const groups = new Map();
  for (const [name, points] of Object.entries(data.series)) {
    for (const [ts, v] of points) {
      const key = Math.floor(ts / bucket) * bucket;
      const g = groups.get(key) ?? {};
      (g[name] ??= []).push(v);
      groups.set(key, g);
    }
  }
  const avg = (arr) => (arr && arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null);
  const max = (arr) => (arr && arr.length ? Math.max(...arr) : null);
  const fmt = new Intl.DateTimeFormat("pt-BR", bucket === 3600 ? { day: "2-digit", hour: "2-digit", minute: "2-digit" } : { weekday: "short", day: "2-digit" });
  const rows = [...groups.entries()]
    .sort((a, b) => b[0] - a[0])
    .map(([key, g]) =>
      h(
        "tr",
        {},
        h("td", { text: fmt.format(new Date(key * 1000)) }),
        h("td", { class: "num", text: pct(avg(g.cpu)) }),
        h("td", { class: "num", text: pct(avg(g.memory)) }),
        h("td", { class: "num", text: celsius(max(g.temperature)) }),
        h("td", { class: "num", text: `${bytes(avg(g.rx))}/s` }),
        h("td", { class: "num", text: `${bytes(avg(g.tx))}/s` }),
      ),
    );
  $("history-rows").replaceChildren(...rows);
  $("history-caption").textContent = bucket === 3600 ? "médias por hora" : "médias por dia";
}
